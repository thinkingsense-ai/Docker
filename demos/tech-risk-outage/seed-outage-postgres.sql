-- Technology risk: payment outage sample, the Postgres side (schema `risk`, the IT-risk pack's register). Loads after the IT-risk seed.
-- Everything here is INVENTED, and the control test results are SIMULATED (as if imported from a control testing tool).
-- The story: the records say the Payment Gateway (application 1) relies on no outside vendor. The gateway's own traffic shows it called PayLink
-- (vendor 11 in MariaDB security.vendors) about 1.2 million times in 30 days, and a PayLink outage two days ago stopped card payments for 74 minutes.
-- Three controls meant to catch this are recorded as Effective; their latest imported tests failed.

-- The outage
INSERT INTO risk.incidents VALUES
 (25, 1, CURRENT_DATE - 2, 74, 'SEV1', 'Vendor outage');

-- The risk and the three controls, as the register records them
INSERT INTO risk.risk_register VALUES
 (16, 'An undeclared payment processor fails and stops card payments', 'Third party', 1, 'Dana Whitfield', 3, 5, 15, 9, 'Mitigating');

INSERT INTO risk.controls VALUES
 (20, 'Third-party inventory reconciled for tier-1 services', 'Detective',  16, 'Dana Whitfield', 180, CURRENT_DATE - 60,  'Effective'),
 (21, 'Failover to a second payment processor',              'Corrective', 16, 'Dana Whitfield', 365, CURRENT_DATE - 120, 'Effective'),
 (22, 'Vendor outage alerting on the payment gateway',        'Detective',  16, 'Dana Whitfield', 90,  CURRENT_DATE - 30,  'Effective');

-- Outbound calls from applications, one row per application, destination and day (as a network or API gateway log would give them, summed by day).
-- vendor_id is the vendor the destination belongs to (MariaDB security.vendors), or NULL when nobody has matched the host to a vendor.
CREATE TABLE risk.gateway_traffic (
  call_date        DATE NOT NULL,
  app_id           INT NOT NULL,          -- risk.applications: the application that made the calls
  destination_host VARCHAR(60) NOT NULL,  -- where the calls went
  vendor_id        INT,                   -- security.vendors (MariaDB); NULL = host not matched to a vendor
  calls            INT NOT NULL,
  failed_calls     INT NOT NULL,          -- calls that timed out or returned an error
  PRIMARY KEY (call_date, app_id, destination_host)
);
COMMENT ON TABLE risk.gateway_traffic IS 'Observed outbound calls from our applications, summed per day, application and destination. This is what the systems actually did, which may differ from what risk.applications records. vendor_id links to security.vendors in MariaDB.';
COMMENT ON COLUMN risk.gateway_traffic.vendor_id IS 'The vendor that owns destination_host (security.vendors.vendor_id). NULL when the host has not been matched to any vendor.';

INSERT INTO risk.gateway_traffic
SELECT CURRENT_DATE - d, app_id, host, vendor_id,
       base + (d % 5) * step,
       CASE WHEN host = 'api.paylink.example' AND d = 2 THEN 28400
            WHEN host = 'settle.paylink.example' AND d = 2 THEN 2100
            ELSE (base + (d % 5) * step) / 2000 END
FROM generate_series(1, 30) AS d
CROSS JOIN (VALUES
  (1, 'api.paylink.example',        11, 40000, 500),   -- Payment Gateway -> PayLink: about 1.23 million in 30 days, not in the records
  (2, 'switch.atlascard.example',    3, 61000, 300),   -- Card Switch -> Atlas Card Networks: recorded (application 2 lists vendor 3)
  (2, 'settle.paylink.example',     11,  2700, 50),    -- Card Switch -> PayLink settlement files: not in the records either
  (3, 'score.sentinel.example',      5, 35000, 250),   -- Fraud Scoring Engine -> Sentinel: recorded
  (1, 'tokens.vaultly.example',   NULL,  1100, 20)     -- Payment Gateway -> a host nobody has matched to a vendor
) AS t(app_id, host, vendor_id, base, step);

-- Control test results, SIMULATED as an import from a control testing tool. The register above still says Effective.
CREATE TABLE risk.control_tests (
  test_id   INT PRIMARY KEY,
  control_id INT NOT NULL,                -- risk.controls
  tested_on DATE NOT NULL,
  test_result VARCHAR(10) NOT NULL CHECK (test_result IN ('Passed','Failed')),
  finding   VARCHAR(160),
  source    VARCHAR(40) NOT NULL
);
COMMENT ON TABLE risk.control_tests IS 'Results of control tests imported from a control testing tool (simulated in this sample). A Failed test_result means the control did not work when tested, whatever risk.controls.last_result says.';

INSERT INTO risk.control_tests VALUES
 (1, 20, CURRENT_DATE - 1, 'Failed', 'PayLink is called by two tier-1 applications but is not listed against either of them', 'simulated import'),
 (2, 21, CURRENT_DATE - 1, 'Failed', 'Failover drill: card traffic did not move to the second processor within the 30-minute recovery objective', 'simulated import'),
 (3, 22, CURRENT_DATE - 1, 'Failed', 'No alert fired when PayLink errors passed 5% of calls during the outage', 'simulated import'),
 (4,  1, CURRENT_DATE - 1, 'Passed', 'Warm standby for the card switch took over in 11 minutes', 'simulated import');

-- Vendor status reports: what a vendor's status page or the news said, one row per report (in a real deployment a feed or a status-page poller fills it).
-- The agent team's watcher wakes on a new row. One older, resolved report is seeded; report-outage.sql adds the PayLink outage report that wakes the team.
CREATE TABLE risk.vendor_status_reports (
  report_id   INT PRIMARY KEY,
  vendor_name VARCHAR(60) NOT NULL,
  source      VARCHAR(60) NOT NULL,
  reported_at TIMESTAMP NOT NULL,
  status      VARCHAR(20) NOT NULL CHECK (status IN ('investigating','degraded','outage','resolved')),
  headline    VARCHAR(160) NOT NULL
);
COMMENT ON TABLE risk.vendor_status_reports IS 'Reports from vendors status pages and IT news about an outage or degradation at a vendor. vendor_name is as the report gives it; match it to security.vendors.name in MariaDB.';

INSERT INTO risk.vendor_status_reports VALUES
 (1, 'Sentinel Fraud Analytics', 'status page (simulated)', CURRENT_DATE - 21 + TIME '09:10', 'resolved', 'Scoring latency raised for 12 minutes in one region; resolved');

-- The Server's read role. On a fresh volume the all-packs init script grants SELECT on every table in `risk` after this file runs;
-- on an existing stack (this file loaded by hand) the role already exists and needs the grant here.
DO $$ BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'omnigate_ro') THEN
    GRANT SELECT ON risk.gateway_traffic, risk.control_tests, risk.vendor_status_reports TO omnigate_ro;
  END IF;
END $$;
