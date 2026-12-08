-- Cyber breach exposure sample data: the Postgres side (schema `risk`, the IT-risk pack's register). Loads after the IT-risk seed.
-- Adds the application the warehouse serves, the risk it carries and the three controls the access checks test. Everything here is INVENTED.
-- Controls 17 and 18 are recorded as Effective on purpose: the access checks in MariaDB say otherwise, which is what the solution shows.
INSERT INTO risk.applications VALUES
 (17, 'Customer Analytics Warehouse', 3, 'SaaS data platform', 9);

INSERT INTO risk.risk_register VALUES
 (15, 'Stolen credentials reach customer data on a cloud data platform', 'Cyber', 3, 'Priya Raman', 3, 5, 15, 8, 'Mitigating');

INSERT INTO risk.controls VALUES
 (17, 'Multi-factor sign-in for data platform users',            'Preventive', 15, 'Priya Raman', 90, CURRENT_DATE - 30, 'Effective'),
 (18, 'Network allow-list for data platform service accounts',   'Preventive', 15, 'Priya Raman', 90, CURRENT_DATE - 45, 'Effective'),
 (19, 'Service credentials rotated every 90 days',               'Preventive', 15, 'Priya Raman', 90, CURRENT_DATE - 60, 'Partially effective');
