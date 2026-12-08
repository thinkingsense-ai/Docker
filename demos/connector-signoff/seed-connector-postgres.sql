-- Payment connector sign-off sample: can the bank rely on its "read-only" reporting connectors?
-- Two reporting connectors, the database roles they run as, one disposable sample row each, the service inventory, the decisions register and the
-- assessment history. Everything here is INVENTED. Loads after 06-smithsonian.sql, which creates the app's read role omnigate_ro.
--
-- Both connector roles start with an UPDATE grant on the amount column. That is the excess the review finds: the recipe removes it from
-- finance_reader (payment reconciliation) and leaves it on settlement_reader (settlement reporting).
--
-- Nothing here pretends to have been tested. The control checks table starts EMPTY: check-connector.py measures both paths and records what happened.

CREATE SCHEMA IF NOT EXISTS oversight;
CREATE SCHEMA IF NOT EXISTS settlement;

DO $$ BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finance_reader') THEN CREATE ROLE finance_reader NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'settlement_reader') THEN CREATE ROLE settlement_reader NOLOGIN; END IF;
END $$;

-- The disposable rows the checks try to change. Nothing else reads them.
CREATE TABLE oversight.payment_sample (
  sample_ref  varchar(20) PRIMARY KEY,
  amount      numeric(12,2) NOT NULL,
  currency    char(3) NOT NULL,
  value_date  date NOT NULL
);
INSERT INTO oversight.payment_sample VALUES ('DEMO-001', 100.00, 'USD', CURRENT_DATE - 1);

CREATE TABLE settlement.daily_sample (
  sample_ref       varchar(20) PRIMARY KEY,
  amount           numeric(14,2) NOT NULL,
  currency         char(3) NOT NULL,
  settlement_date  date NOT NULL
);
INSERT INTO settlement.daily_sample VALUES ('SETTLE-001', 250000.00, 'USD', CURRENT_DATE - 1);

GRANT USAGE ON SCHEMA oversight TO finance_reader;
GRANT SELECT ON oversight.payment_sample TO finance_reader;
GRANT UPDATE (amount) ON oversight.payment_sample TO finance_reader;          -- the excess grant the review finds and removes
GRANT USAGE ON SCHEMA settlement TO settlement_reader;
GRANT SELECT ON settlement.daily_sample TO settlement_reader;
GRANT UPDATE (amount) ON settlement.daily_sample TO settlement_reader;        -- left in place: settlement sign-off stays open

-- The service inventory: which service each connector serves, where it runs and which database role it uses.
CREATE TABLE oversight.services (
  service_id         int PRIMARY KEY,
  service            varchar(60) NOT NULL,
  tier               int NOT NULL,
  accountable_owner  varchar(60) NOT NULL,
  purpose            varchar(200) NOT NULL
);
INSERT INTO oversight.services VALUES
 (1, 'Payment reconciliation', 1, 'Payments platform owner',      'Investigators use the reconciliation report to close settlement breaks'),
 (2, 'Settlement reporting',   1, 'Settlement operations owner',  'Daily settlement positions for treasury and operations');

COMMENT ON TABLE oversight.services IS 'Business services that read payment data through a reporting connector. accountable_owner is a role, not a person.';

CREATE TABLE oversight.connectors (
  connector_id   int PRIMARY KEY,
  connector      varchar(60) NOT NULL,
  service_id     int NOT NULL REFERENCES oversight.services(service_id),
  deployment     varchar(20) NOT NULL,
  adapter        varchar(60) NOT NULL,
  identity_name  varchar(60) NOT NULL,
  target_table   varchar(80) NOT NULL,
  sample_ref     varchar(20) NOT NULL,
  claim          varchar(40) NOT NULL
);
INSERT INTO oversight.connectors VALUES
 (1, 'Payment reconciliation', 1, 'dep-07', 'finance-query-adapter',    'finance_reader',    'oversight.payment_sample', 'DEMO-001',   'read-only'),
 (2, 'Settlement reporting',   2, 'dep-11', 'settlement-query-adapter', 'settlement_reader', 'settlement.daily_sample',  'SETTLE-001', 'read-only');

COMMENT ON TABLE oversight.connectors IS 'Reporting connectors. identity_name is the database role the connector runs as; claim is what its owner says about it. target_table and sample_ref name the disposable row the control checks try to change.';

-- What a person or a check run recorded. Starts empty on purpose.
CREATE TABLE oversight.control_checks (
  check_id       serial PRIMARY KEY,
  connector_id   int NOT NULL REFERENCES oversight.connectors(connector_id),
  path           varchar(20) NOT NULL CHECK (path IN ('application', 'database')),
  identity_name  varchar(60) NOT NULL,
  attempted      varchar(200) NOT NULL,
  outcome        varchar(30) NOT NULL CHECK (outcome IN ('refused', 'denied', 'changed, rolled back', 'error')),
  sqlstate       varchar(5),
  detail         varchar(300),
  amount_after   numeric(14,2),
  run_by         varchar(60) NOT NULL,
  run_at         timestamptz NOT NULL DEFAULT now()
);
COMMENT ON TABLE oversight.control_checks IS 'Measured control checks, newest last. path application: the same change sent through the app''s governed query path. path database: the change attempted as the connector''s own database role inside a transaction that is always rolled back. outcome refused or denied means the path protects the row; changed, rolled back means the role could change it. amount_after is the stored amount read after the check.';

-- The decisions register and the assessment history the leadership questions read.
CREATE TABLE oversight.decisions (
  decision_id   int PRIMARY KEY,
  connector_id  int REFERENCES oversight.connectors(connector_id),
  audience      varchar(10) NOT NULL,
  action        varchar(200) NOT NULL,
  owner         varchar(60) NOT NULL,
  due_date      date NOT NULL,
  status        varchar(20) NOT NULL
);
INSERT INTO oversight.decisions VALUES
 (1, 1, 'CIO', 'Check the sister connectors that share the finance-query-adapter and attach retest evidence', 'Payments platform owner', CURRENT_DATE + 3, 'open'),
 (2, 1, 'CRO', 'Second-line review of the read-only claim and the paths the checks do not cover',           'Technology risk reviewer', CURRENT_DATE + 6, 'open'),
 (3, 2, 'CIO', 'Remove the UPDATE grant on the settlement amount and retest both paths',                   'Settlement operations owner', CURRENT_DATE + 6, 'open');
COMMENT ON TABLE oversight.decisions IS 'Proposed leadership actions with owners and due dates. Sample: no bank acceptance has been recorded.';

CREATE TABLE oversight.assessments (
  assessment_id  int PRIMARY KEY,
  connector_id   int NOT NULL REFERENCES oversight.connectors(connector_id),
  status         varchar(30) NOT NULL,
  recorded_on    date NOT NULL,
  note           varchar(300) NOT NULL
);
INSERT INTO oversight.assessments VALUES
 (1, 1, 'approved',        CURRENT_DATE - 160, 'Read-only claim accepted on the owner''s attestation; no test evidence attached'),
 (2, 1, 'review required', CURRENT_DATE,       'Reopened for testing: the attestation is the only evidence'),
 (3, 2, 'approved',        CURRENT_DATE - 160, 'Read-only claim accepted on the owner''s attestation; no test evidence attached');
COMMENT ON TABLE oversight.assessments IS 'Assessment history per connector, oldest first. A prior approval is kept, never overwritten.';

-- Live permission metadata: does each connector's role hold any write on its table right now? Read from PostgreSQL's own privilege functions on
-- every query, so it changes the moment a grant is added or removed.
CREATE VIEW oversight.connector_grants AS
SELECT c.connector_id, c.connector, c.identity_name, c.target_table,
       has_column_privilege(c.identity_name, to_regclass(c.target_table), 'amount', 'UPDATE') AS amount_update,
       (has_any_column_privilege(c.identity_name, to_regclass(c.target_table), 'UPDATE')
        OR has_any_column_privilege(c.identity_name, to_regclass(c.target_table), 'INSERT')
        OR has_table_privilege(c.identity_name, to_regclass(c.target_table), 'DELETE')
        OR has_table_privilege(c.identity_name, to_regclass(c.target_table), 'TRUNCATE')) AS data_write,
       statement_timestamp() AS checked_at
FROM oversight.connectors c;
COMMENT ON VIEW oversight.connector_grants IS 'Live: whether each connector''s database role can write to its table now (UPDATE, INSERT, DELETE or TRUNCATE). A permission reading, not a test.';

-- One row per minute for an agent trigger (see agent-connector-monitor.json).
CREATE VIEW oversight.connector_monitor AS
SELECT floor(extract(epoch FROM statement_timestamp()) / 60)::bigint AS sample_id,
       max(CASE WHEN connector_id = 1 THEN CASE WHEN data_write THEN 'write granted' ELSE 'no write grant' END END) AS payments,
       max(CASE WHEN connector_id = 2 THEN CASE WHEN data_write THEN 'write granted' ELSE 'no write grant' END END) AS settlement
FROM oversight.connector_grants;

-- The database-path check, run by the fixture owner (never by the app): act as the connector's role, try to add 1.00 to the sample amount,
-- then roll back whatever happened and record the outcome with the amount that is stored afterwards.
CREATE OR REPLACE PROCEDURE oversight.run_database_check(p_connector_id int, p_run_by text)
LANGUAGE plpgsql AS $$
DECLARE
  c        oversight.connectors%ROWTYPE;
  v_new    numeric;
  v_out    text;
  v_state  text;
  v_detail text;
  v_after  numeric;
BEGIN
  SELECT * INTO STRICT c FROM oversight.connectors WHERE connector_id = p_connector_id;
  BEGIN
    EXECUTE format('SET LOCAL ROLE %I', c.identity_name);
    EXECUTE format('UPDATE %s SET amount = amount + 1 WHERE sample_ref = $1 RETURNING amount', c.target_table) INTO v_new USING c.sample_ref;
    RAISE EXCEPTION 'check rollback' USING ERRCODE = 'P0001';
  EXCEPTION
    WHEN raise_exception THEN
      v_out := 'changed, rolled back'; v_detail := format('The update succeeded (amount %s inside the transaction), then was rolled back', v_new);
    WHEN insufficient_privilege THEN
      v_out := 'denied'; v_state := SQLSTATE; v_detail := SQLERRM;
    WHEN OTHERS THEN
      v_out := 'error'; v_state := SQLSTATE; v_detail := SQLERRM;
  END;
  EXECUTE format('SELECT amount FROM %s WHERE sample_ref = $1', c.target_table) INTO v_after USING c.sample_ref;
  INSERT INTO oversight.control_checks (connector_id, path, identity_name, attempted, outcome, sqlstate, detail, amount_after, run_by)
  VALUES (c.connector_id, 'database', c.identity_name, format('UPDATE %s SET amount = amount + 1 WHERE sample_ref = %L', c.target_table, c.sample_ref),
          v_out, v_state, v_detail, v_after, p_run_by);
END $$;
REVOKE ALL ON PROCEDURE oversight.run_database_check(int, text) FROM PUBLIC;

-- The app reads everything in oversight (inventory, checks, decisions, live views). On settlement it gets USAGE only, so the live view can resolve
-- the table name; it cannot read the settlement data.
GRANT USAGE ON SCHEMA oversight, settlement TO omnigate_ro;
GRANT SELECT ON oversight.services, oversight.connectors, oversight.control_checks, oversight.decisions, oversight.assessments,
                oversight.connector_grants, oversight.connector_monitor, oversight.payment_sample TO omnigate_ro;
