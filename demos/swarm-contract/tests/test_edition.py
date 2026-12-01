"""The free-edition cap on the workflows a customer builds. No Server."""
import os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import edition as D


def wf(i, shipped=False):
    return {"id": i, "shipped": shipped}


class Cap(unittest.TestCase):
    def test_the_free_edition_loads_three_then_refuses_the_fourth_naming_the_limit_and_the_edition_that_lifts_it(self):
        loaded = [wf("a"), wf("b"), wf("c")]
        r = D.check_load("free", loaded, wf("d"))
        self.assertEqual(r.code, "workflow_cap")
        self.assertIn("3 workflows you build", r.message)
        self.assertIn("commercial edition has no cap", r.message)
        self.assertIsNone(D.check_load("free", loaded[:2], wf("c")))

    def test_what_we_ship_never_counts_and_is_never_refused(self):
        loaded = [wf("a"), wf("b"), wf("c"), wf("ours-1", True), wf("ours-2", True)]
        self.assertEqual(D.count(loaded), 3)
        self.assertIsNone(D.check_load("free", loaded, wf("ours-3", True)))
        self.assertEqual(D.check_load("free", loaded, wf("d")).code, "workflow_cap")

    def test_a_new_version_of_a_loaded_workflow_is_not_a_new_workflow(self):
        self.assertIsNone(D.check_load("free", [wf("a"), wf("b"), wf("c")], wf("b")))

    def test_the_commercial_edition_has_no_cap(self):
        self.assertIsNone(D.check_load("commercial", [wf(str(i)) for i in range(40)], wf("new")))
        self.assertIsNone(D.check_start("commercial", 500))

    def test_an_edition_that_cannot_be_read_is_the_free_edition(self):
        for v in (None, "", "enterprise", "COMMERCIAL", 3):
            self.assertEqual(D.edition_of(v), "free", v)
            self.assertEqual(D.check_load(v, [wf("a"), wf("b"), wf("c")], wf("d")).code, "workflow_cap")

    def test_the_case_page_label(self):
        self.assertEqual(D.label("free", [wf("a"), wf("b"), wf("ours", True)]), "2 of 3 workflows built")
        self.assertEqual(D.label("commercial", [wf("a")] * 1), "1 workflows built (no cap)")


class OpenRuns(unittest.TestCase):
    def test_a_sixth_open_run_is_refused_on_the_free_edition(self):
        self.assertIsNone(D.check_start("free", 4))
        r = D.check_start("free", 5)
        self.assertEqual(r.code, "open_run_cap")
        self.assertIn("5 runs open", r.message)

    def test_the_cap_only_ever_stops_new_runs(self):
        # check_start takes a count and returns a refusal: there is nothing in this module that can stop a run under way.
        self.assertFalse(any(hasattr(D, n) for n in ("stop_run", "cancel_run", "kill_run")))


class WriteBack(unittest.TestCase):
    def test_write_back_is_dry_run_only_in_both_editions(self):
        self.assertFalse(D.write_back_allowed("free"))
        self.assertFalse(D.write_back_allowed("commercial"))


if __name__ == "__main__":
    unittest.main()
