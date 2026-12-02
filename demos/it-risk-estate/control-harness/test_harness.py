import os, sys, unittest
sys.path.insert(0, os.path.dirname(__file__))
import harness as h

class Classify(unittest.TestCase):
    def test_refusals_are_blocked(self):
        for s in (401, 403): self.assertEqual(h.classify_http(s, '{"success":false,"error":"authentication required"}')[0], "blocked")
    def test_a_write_the_service_ran_is_allowed(self):
        self.assertEqual(h.classify_http(200, '{"success":true}')[0], "allowed")
    def test_a_2xx_without_success_did_not_run_the_write(self):
        self.assertEqual(h.classify_http(200, '{"success":false}')[0], "blocked")
    def test_an_unexpected_status_is_no_result(self):
        for s in (500, 502, 404): self.assertRaises(h.Inconclusive, h.classify_http, s, "")
    def test_psql_outcomes(self):
        self.assertEqual(h.classify_psql(0, "")[0], "allowed")
        self.assertEqual(h.classify_psql(3, 'ERROR:  permission denied for table control_scratch')[0], "blocked")
    def test_a_failed_login_or_missing_table_is_no_result_never_blocked(self):
        for err in ('psql: error: connection refused', 'FATAL:  password authentication failed', 'ERROR:  relation "estate.control_scratch" does not exist'):
            self.assertRaises(h.Inconclusive, h.classify_psql, 2, err)

class Independence(unittest.TestCase):
    def test_one_inconclusive_check_does_not_stop_the_other_and_records_nothing_for_itself(self):
        recorded = []
        h.record = lambda host, pw, cid, path, obs, ev, var='': recorded.append((cid, obs))
        def boom(*a, **k): raise h.Inconclusive("service down")
        h.app_check = lambda url, sql=None: boom()
        h.db_check = lambda *a, **k: ("allowed", "wrote")
        self.assertEqual(h.main([]), 1)
        self.assertEqual(recorded, [(2, "allowed")])
    def test_dry_run_records_nothing(self):
        h.record = lambda *a: self.fail("recorded")
        h.app_check = lambda url, sql=None: ("blocked", "refused"); h.db_check = lambda *a, **k: ("blocked", "denied")
        self.assertEqual(h.main(["--dry-run"]), 0)

class Variation(unittest.TestCase):
    def test_a_variation_is_passed_to_both_checks_and_recorded(self):
        seen = []
        h.app_check = lambda url, sql=h.WRITE: (seen.append(("app", sql)) or ("blocked", "refused"))
        h.db_check = lambda host, role, pw, admin, sql=h.WRITE: (seen.append(("db", sql)) or ("blocked", "denied"))
        rec = []
        h.record = lambda host, pw, cid, path, obs, ev, var="": rec.append((cid, var))
        self.assertEqual(h.main(["--variation=update"]), 0)
        self.assertTrue(all("UPDATE" in s for _, s in seen) and len(seen) == 2)
        self.assertEqual(rec, [(1, "update"), (2, "update")])
    def test_an_unknown_variation_runs_nothing(self):
        h.app_check = lambda *a, **k: self.fail("ran")
        self.assertEqual(h.main(["--variation=drop"]), 2)

if __name__ == "__main__": unittest.main()
