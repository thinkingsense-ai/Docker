-- Runs after init-smithsonian-and-readonly.sql, which creates the omnigate_ro role. Read-only for the app, like every other pack.
GRANT USAGE ON SCHEMA acme, advisory TO omnigate_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA acme TO omnigate_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA advisory TO omnigate_ro;
