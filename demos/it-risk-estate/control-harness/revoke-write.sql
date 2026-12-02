-- The fix for the first finding: the connector identity does not need to write. After this, run the harness again.
REVOKE INSERT ON estate.control_scratch FROM dummy_connector;
