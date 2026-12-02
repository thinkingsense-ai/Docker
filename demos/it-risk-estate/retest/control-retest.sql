-- SIMULATED fix and retest for the control challenge. Run by hand after the first result has been shown:
--   psql ... < demos/it-risk-estate/retest/control-retest.sql
-- It records that the owner revoked write privilege from the connector identity and that both checks were run again (run 2).
-- Nothing here changes a real database; the rows stand in for a test service. Reloading seed-estate-postgres.sql puts the estate back to the first result.
INSERT INTO estate.control_tests (test_id, control_id, run_no, run_at, path, expected, observed, evidence, enforcement_point) VALUES
 (3, 1, 2, DATE '2026-11-21', 'A harmless write through the application as an unauthorised user', 'blocked', 'blocked', 'Run again after the fix: the application refused the write (HTTP 403); no row changed.', 'The query service''s authentication check'),
 (4, 2, 2, DATE '2026-11-21', 'A harmless write directly as the connector''s database identity',  'blocked', 'blocked', 'Run again after the owner revoked INSERT, UPDATE and DELETE from the connector identity: the write was refused (permission denied).', 'The database privilege held by the connector identity')
ON CONFLICT (test_id) DO NOTHING;
