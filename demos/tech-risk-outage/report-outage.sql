-- Adds the PayLink outage report that wakes the agent team's watcher (see README, "The agent team").
-- Run it by hand: docker compose ... exec -T postgres psql -U postgres -d postgres < demos/tech-risk-outage/report-outage.sql
-- Invented. Run it once; a second run fails on the primary key, which is harmless.
INSERT INTO risk.vendor_status_reports VALUES
 (2, 'PayLink Payment Services', 'IT news (simulated)', CURRENT_DATE - 2 + TIME '14:05', 'outage',
  'PayLink card authorisation API down for over an hour; merchants report failed card payments');
