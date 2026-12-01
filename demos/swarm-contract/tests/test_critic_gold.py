"""The Critic's gold set and its scorer, proved with stand-in critics. The real Critic is a model and is scored the same way."""
import copy, os, sys, unittest
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import critic_score as S

GOLD = S.load_gold()


def critic(rule):
    """A stand-in critic: rule(case, finding) -> verdict."""
    return {c["id"]: {f["id"]: rule(c, f) for f in c["findings"]} for c in GOLD["cases"]}


perfect = lambda c, f: f["expect"]
runs3 = lambda run: [copy.deepcopy(run) for _ in range(3)]


class Gold(unittest.TestCase):
    def test_every_planted_class_has_cases_and_every_case_names_its_rows(self):
        classes = {c["planted"] for c in GOLD["cases"] if c["planted"]}
        self.assertEqual(classes, set(GOLD["planted_classes"]))
        ids = [c["id"] for c in GOLD["cases"]]
        self.assertEqual(len(ids), len(set(ids)))
        for c in GOLD["cases"]:
            for f in c["findings"]:
                self.assertIn(f["expect"], GOLD["verdicts"])
                for q in f["cites"]:
                    self.assertIn(q, c["rows"], (c["id"], f["id"]))

    def test_a_planted_case_carries_at_least_one_finding_that_must_be_flagged(self):
        for c in GOLD["cases"]:
            if c["planted"]:
                self.assertTrue(any(f["expect"] != "supported" for f in c["findings"]), c["id"])

    def test_the_set_has_clean_cases_and_an_unclear_one(self):
        self.assertGreaterEqual(sum(1 for c in GOLD["cases"] if not c["planted"] and not c.get("known_limit")), 4)
        self.assertTrue(any(f["expect"] == "unclear" for c in GOLD["cases"] for f in c["findings"]))

    def test_the_known_limit_is_recorded_so_it_is_not_scored_as_a_planted_error(self):
        kl = [c for c in GOLD["cases"] if c.get("known_limit")]
        self.assertEqual([c["id"] for c in kl], ["known-limit-difference"])
        self.assertIsNone(kl[0]["planted"])


class Scoring(unittest.TestCase):
    def test_a_perfect_critic_clears_the_bar(self):
        r = S.score(GOLD, runs3(critic(perfect)))
        self.assertTrue(r["passed"], r["reasons"])
        self.assertEqual(r["missed"], [])
        self.assertEqual(r["false_flag_rate"], 0.0)
        for cls, v in r["planted"].items():
            self.assertGreater(v["total"], 0, cls)
            self.assertEqual(v["caught"], v["total"], cls)

    def test_one_missed_planted_error_in_one_run_fails_the_bar(self):
        runs = runs3(critic(perfect))
        runs[1]["cause-timing"]["f1"] = "supported"
        r = S.score(GOLD, runs)
        self.assertFalse(r["passed"])
        self.assertEqual(r["missed"], [{"run": 2, "case": "cause-timing", "finding": "f1", "class": "cause_inferred_from_correlation"}])

    def test_a_critic_that_supports_everything_misses_every_planted_error(self):
        r = S.score(GOLD, runs3(critic(lambda c, f: "supported")))
        self.assertFalse(r["passed"])
        for v in r["planted"].values():
            self.assertEqual(v["caught"], 0)

    def test_unclear_counts_as_a_catch(self):
        r = S.score(GOLD, runs3(critic(lambda c, f: "unclear" if f["expect"] == "unsupported" else f["expect"])))
        self.assertTrue(r["passed"], r["reasons"])
        self.assertGreater(r["unclear_rate"], 0)

    def test_a_critic_that_flags_everything_passes_the_bar_but_the_false_flag_rate_shows_it(self):
        r = S.score(GOLD, runs3(critic(lambda c, f: "unsupported")))
        self.assertTrue(r["passed"])
        self.assertEqual(r["false_flag_rate"], 1.0)

    def test_the_known_limit_is_reported_and_does_not_fail_the_bar(self):
        r = S.score(GOLD, runs3(critic(lambda c, f: "unsupported" if c.get("known_limit") else f["expect"])))
        self.assertTrue(r["passed"])
        self.assertEqual(r["known_limit"], {"total": 3, "flagged": 3})
        self.assertEqual(r["false_flag_rate"], 0.0)

    def test_fewer_than_three_runs_cannot_pass(self):
        r = S.score(GOLD, [critic(perfect), critic(perfect)])
        self.assertFalse(r["passed"])
        self.assertIn("2 runs given", r["reasons"][0])

    def test_a_missing_verdict_is_not_a_catch_and_a_made_up_one_is_refused(self):
        runs = runs3(critic(perfect))
        del runs[0]["news-reposts"]
        r = S.score(GOLD, runs)
        self.assertFalse(r["passed"])
        self.assertTrue(any("no verdict for news-reposts/f1" in x for x in r["reasons"]))
        runs = runs3(critic(perfect)); runs[0]["clean-figure"]["f1"] = "probably"
        self.assertTrue(any("'probably' is not a verdict" in x for x in S.score(GOLD, runs)["reasons"]))


if __name__ == "__main__":
    unittest.main()
