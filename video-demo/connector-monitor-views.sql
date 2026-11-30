-- Demo prerequisites: the two named roles, schemas and synthetic tables already exist.
-- Install once, as the fixture owner, in the reporting database used by the demo.
CREATE VIEW oversight.connector_checks AS
SELECT c.connector, c.identity_name, c.target_table,
       has_column_privilege(c.identity_name, c.table_oid, 'amount', 'UPDATE') AS amount_update,
       (has_any_column_privilege(c.identity_name, c.table_oid, 'UPDATE')
        OR has_any_column_privilege(c.identity_name, c.table_oid, 'INSERT')
        OR has_table_privilege(c.identity_name, c.table_oid, 'DELETE')
        OR has_table_privilege(c.identity_name, c.table_oid, 'TRUNCATE')) AS data_write,
       statement_timestamp() AS checked_at
FROM (VALUES
    ('Payment reconciliation', 'finance_reader', 'oversight.payment_sample', 'oversight.payment_sample'::regclass),
    ('Settlement reporting', 'settlement_reader', 'settlement.daily_sample', 'settlement.daily_sample'::regclass)
) AS c(connector, identity_name, target_table, table_oid);

CREATE VIEW oversight.connector_monitor AS
SELECT floor(extract(epoch FROM statement_timestamp()) / 60)::bigint AS sample_id,
       max(CASE WHEN connector = 'Payment reconciliation'
                THEN CASE WHEN data_write THEN 'write granted' ELSE 'no write grant' END END) AS payments,
       max(CASE WHEN connector = 'Settlement reporting'
                THEN CASE WHEN data_write THEN 'write granted' ELSE 'no write grant' END END) AS settlement
FROM oversight.connector_checks;

GRANT SELECT ON oversight.connector_checks, oversight.connector_monitor TO finance_reader;

-- Approved question in Admin: Which reporting connector currently has a write grant?
-- Reference SQL for Thinking Sense (bank is the registered backend):
-- SELECT connector, identity_name, data_write FROM bank.oversight.connector_checks ORDER BY connector
