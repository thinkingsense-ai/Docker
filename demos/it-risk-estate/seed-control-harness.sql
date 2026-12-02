-- LOCAL DEMO ONLY (not copied into the cloud charts): the dummy-data target the control harness really writes to.
-- A scratch table, and a login role standing in for "the connector's database identity" that is DELIBERATELY given write permission,
-- so the database boundary fails its first real test. The password below is invented and only meaningful on a local sandbox.
-- Re-running is safe. Run after seed-estate-postgres.sql.
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'dummy_connector') THEN
    CREATE ROLE dummy_connector LOGIN PASSWORD 'dummy-connector-demo';
  END IF;
END $$;
DROP TABLE IF EXISTS estate.control_scratch;
CREATE TABLE estate.control_scratch (id SERIAL PRIMARY KEY, note VARCHAR(80) NOT NULL);
COMMENT ON TABLE estate.control_scratch IS 'Dummy data. The control harness tries a harmless INSERT here and removes the row. Nothing else reads it.';
GRANT USAGE ON SCHEMA estate TO dummy_connector;
GRANT SELECT, INSERT ON estate.control_scratch TO dummy_connector;   -- the unnecessary permission: revoke-write.sql removes it
GRANT USAGE ON SEQUENCE estate.control_scratch_id_seq TO dummy_connector;
GRANT SELECT ON estate.control_scratch TO omnigate_ro;
