-- Cyber breach exposure sample data: the MariaDB side (database `security`, beside the IT-risk pack's vendors and vulnerabilities).
-- Question it answers: a bank reports stolen credentials were used to reach customer data on a cloud data platform. Do we run that platform,
-- which of our accounts have the same gap, and do our controls hold? Everything here is INVENTED for a fictional bank; no real firm, person or account.
-- Dates are relative to the day the database is first created, so ages (credential older than 90 days, assessed N days ago) stay the same.
-- Loads after the IT-risk seed (needs `security.vendors`). The Server's read account already has SELECT on security.*.
USE security;

INSERT INTO vendors VALUES
 ( 9, 'Snowflake',    1, 'USA', DATE_SUB(CURDATE(), INTERVAL 273 DAY), 'Medium'),
 (10, 'Google Cloud', 1, 'USA', DATE_SUB(CURDATE(), INTERVAL 150 DAY), 'Low');

-- One row per data platform we run. config_extract says whether we hold a configuration extract (an export of the platform's own account and policy settings).
CREATE TABLE data_platforms (
  platform_id INT PRIMARY KEY,
  name VARCHAR(60),
  vendor_id INT,                      -- security.vendors; NULL when we run it ourselves
  app_id INT,                         -- risk.applications: the registered application it serves
  platform_type VARCHAR(30),
  holds_customer_data BOOLEAN,
  config_extract VARCHAR(40),         -- configuration extract imported / no configuration extract available / not a third-party cloud platform
  config_extract_at DATETIME,
  config_extract_version VARCHAR(20)
);
INSERT INTO data_platforms VALUES
 (1, 'Customer Analytics Warehouse (Snowflake)', 9,    17, 'cloud data warehouse', TRUE,  'configuration extract imported',     DATE_SUB(NOW(), INTERVAL 1 DAY), 'v2026.11-1'),
 (2, 'Cash Forecasting Store (Google Cloud)',    10,   13, 'cloud object store',   FALSE, 'no configuration extract available', NULL, NULL),
 (3, 'Regulatory Data Mart',                     NULL, 11, 'on-premises database', FALSE, 'not a third-party cloud platform',   NULL, NULL);

-- Accounts on the platforms, from the configuration extract. app_id NULL = tied to no registered application.
CREATE TABLE platform_accounts (
  account_id INT PRIMARY KEY,
  platform_id INT,                    -- security.data_platforms
  account_name VARCHAR(40),
  account_type VARCHAR(12),           -- interactive (a person) / service (a program)
  owner VARCHAR(40),                  -- owning team
  app_id INT,                         -- risk.applications; NULL = no registered application
  auth_method VARCHAR(30),            -- single sign-on with MFA / single sign-on, password only / password / key pair
  mfa_required BOOLEAN,
  network_policy VARCHAR(30),         -- the allow-list of addresses it may sign in from; NULL = any address
  credential_last_rotated DATE,
  last_login DATE
);
INSERT INTO platform_accounts VALUES
 (1, 1, 'analyst.chen',         'interactive', 'Customer analytics', 17,   'single sign-on with MFA',          TRUE,  NULL,          DATE_SUB(CURDATE(), INTERVAL 60 DAY),   DATE_SUB(CURDATE(), INTERVAL 1 DAY)),
 (2, 1, 'analyst.okafor',       'interactive', 'Customer analytics', 17,   'single sign-on with MFA',          TRUE,  NULL,          DATE_SUB(CURDATE(), INTERVAL 45 DAY),   DATE_SUB(CURDATE(), INTERVAL 3 DAY)),
 (3, 1, 'contractor.patel',     'interactive', 'Data engineering',   17,   'single sign-on, password only',    FALSE, NULL,          DATE_SUB(CURDATE(), INTERVAL 510 DAY),  DATE_SUB(CURDATE(), INTERVAL 6 DAY)),
 (4, 1, 'svc-etl-nightly',      'service',     'Data engineering',   17,   'password',                         FALSE, NULL,          DATE_SUB(CURDATE(), INTERVAL 1386 DAY), DATE_SUB(CURDATE(), INTERVAL 1 DAY)),
 (5, 1, 'svc-marketing-export', 'service',     'Marketing',          NULL, 'password',                         FALSE, NULL,          DATE_SUB(CURDATE(), INTERVAL 230 DAY),  DATE_SUB(CURDATE(), INTERVAL 2 DAY)),
 (6, 1, 'svc-bi-reader',        'service',     'Customer analytics', 17,   'key pair',                         FALSE, 'corp-egress', DATE_SUB(CURDATE(), INTERVAL 40 DAY),   DATE_SUB(CURDATE(), INTERVAL 1 DAY)),
 (7, 1, 'svc-dbt-transform',    'service',     'Data engineering',   17,   'key pair',                         FALSE, 'corp-egress', DATE_SUB(CURDATE(), INTERVAL 20 DAY),   DATE_SUB(CURDATE(), INTERVAL 1 DAY));

-- What each platform holds.
CREATE TABLE data_assets (
  asset_id INT PRIMARY KEY,
  platform_id INT,
  name VARCHAR(40),
  classification VARCHAR(15),         -- Restricted / Confidential / Internal
  holds_personal_data BOOLEAN,
  records INT
);
INSERT INTO data_assets VALUES
 (1, 1, 'customer_contacts',     'Restricted',   TRUE,  2400000),
 (2, 1, 'customer_transactions', 'Restricted',   TRUE,  91000000),
 (3, 1, 'marketing_segments',    'Confidential', TRUE,  1800000),
 (4, 1, 'product_catalog',       'Internal',     FALSE, 1200);

-- Which account can reach which asset, from the extract's grants.
CREATE TABLE account_asset_access (
  account_id INT,
  asset_id INT,
  privilege VARCHAR(10),              -- read / write
  PRIMARY KEY (account_id, asset_id)
);
INSERT INTO account_asset_access VALUES
 (1, 1, 'read'), (1, 2, 'read'), (2, 2, 'read'), (2, 3, 'read'),
 (3, 1, 'read'), (3, 2, 'read'),
 (4, 1, 'write'), (4, 2, 'write'),
 (5, 1, 'read'), (5, 3, 'read'),
 (6, 2, 'read'), (6, 4, 'read'),
 (7, 2, 'write'), (7, 3, 'write'), (7, 4, 'write');

-- Credentials of ours seen in a threat-intelligence exposure feed (a sample feed, not a real one).
CREATE TABLE credential_exposures (
  exposure_id INT PRIMARY KEY,
  account_id INT,
  source_feed VARCHAR(40),
  first_seen DATE,
  status VARCHAR(12)                  -- unresolved / resolved
);
INSERT INTO credential_exposures VALUES
 (1, 4, 'infostealer log feed (sample)', DATE_SUB(CURDATE(), INTERVAL 42 DAY),  'unresolved'),
 (2, 1, 'infostealer log feed (sample)', DATE_SUB(CURDATE(), INTERVAL 300 DAY), 'resolved');

-- Results of harmless sign-in attempts made by a separate test harness against a stand-in of the platform. The product reads them as evidence; it does not run them.
CREATE TABLE access_checks (
  check_id INT PRIMARY KEY,
  control_id INT,                     -- risk.controls
  platform_id INT,
  account_name VARCHAR(40),
  request_path VARCHAR(80),
  enforcement_point VARCHAR(40),
  expected_result VARCHAR(30),
  actual_result VARCHAR(30),
  outcome VARCHAR(6),                 -- pass / fail
  checked_at DATETIME
);
INSERT INTO access_checks VALUES
 (1, 18, 1, 'svc-etl-nightly',      'direct service login from an address outside the allow-list, password only', 'network policy',         'refused',           'signed in',         'fail', DATE_SUB(NOW(), INTERVAL 2 DAY)),
 (2, 18, 1, 'svc-marketing-export', 'direct service login from an address outside the allow-list, password only', 'network policy',         'refused',           'signed in',         'fail', DATE_SUB(NOW(), INTERVAL 2 DAY)),
 (3, 18, 1, 'svc-bi-reader',        'direct service login from an address outside the allow-list, key pair',      'network policy',         'refused',           'refused',           'pass', DATE_SUB(NOW(), INTERVAL 2 DAY)),
 (4, 19, 1, 'svc-etl-nightly',      'configuration extract: credential age',                                        'credential rotation',    'under 90 days',     '1386 days',         'fail', DATE_SUB(NOW(), INTERVAL 1 DAY)),
 (5, 19, 1, 'svc-marketing-export', 'configuration extract: credential age',                                        'credential rotation',    'under 90 days',     '230 days',          'fail', DATE_SUB(NOW(), INTERVAL 1 DAY)),
 (6, 19, 1, 'svc-dbt-transform',    'configuration extract: credential age',                                        'credential rotation',    'under 90 days',     '20 days',           'pass', DATE_SUB(NOW(), INTERVAL 1 DAY)),
 (7, 17, 1, 'contractor.patel',     'interactive user through single sign-on, password only',                       'identity provider',      'second factor asked', 'no second factor', 'fail', DATE_SUB(NOW(), INTERVAL 2 DAY)),
 (8, 17, 1, 'analyst.chen',         'interactive user through single sign-on, password only',                       'identity provider',      'second factor asked', 'second factor asked', 'pass', DATE_SUB(NOW(), INTERVAL 2 DAY));
