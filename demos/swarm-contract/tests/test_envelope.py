"""The envelope, the digest, cite-or-drop, and the fail-closed run. No model, no Server."""
import copy, json, os, sys, unittest
HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
import envelope as E

DEF = json.load(open(os.path.join(HERE, "..", "definitions", "external-signal-review.json")))
STEPS = DEF["steps"]
H = "a" * 64


def env(step, status="ok", outputs=None, evidence=None, model=None):
    e = {"step": step, "run_id": "r1", "status": status, "outputs": outputs if outputs is not None else {"n": 1},
         "evidence": evidence if evidence is not None else [{"kind": "query", "id": "q1"}], "digest": "",
         "started": "2026-12-01T10:00:00Z", "ended": "2026-12-01T10:00:05Z"}
    if model: e["model"] = model
    return E.seal(e)


def all_ok(upto):
    out = {}
    for s in STEPS[:upto]:
        out[s["id"]] = env(s["id"], model=({"id": "local-4b", "prompt_hash": H, "tokens": 10} if s["type"] == "model" else None))
    return out


class Digest(unittest.TestCase):
    def test_the_digest_covers_the_outputs_and_the_evidence(self):
        a = E.digest_of({"x": 1}, [{"kind": "query", "id": "q1"}])
        self.assertEqual(a, E.digest_of({"x": 1}, [{"kind": "query", "id": "q1"}]))
        self.assertNotEqual(a, E.digest_of({"x": 2}, [{"kind": "query", "id": "q1"}]))
        self.assertNotEqual(a, E.digest_of({"x": 1}, [{"kind": "query", "id": "q2"}]))

    def test_key_order_does_not_change_it(self):
        self.assertEqual(E.digest_of({"a": 1, "b": 2}, []), E.digest_of({"b": 2, "a": 1}, []))

    def test_a_change_after_sealing_is_a_stale_digest(self):
        e = env("watch")
        e["outputs"]["n"] = 2
        self.assertIn("digest does not match the outputs and the evidence", E.validate_envelope(e))
        e = env("watch"); e["evidence"].append({"kind": "source", "id": "s1"})
        self.assertIn("digest does not match the outputs and the evidence", E.validate_envelope(e))


class Shape(unittest.TestCase):
    def test_a_sealed_envelope_is_valid(self):
        self.assertEqual(E.validate_envelope(env("watch")), [])

    def test_every_field_is_required(self):
        for f in ("step", "run_id", "status", "outputs", "evidence", "digest", "started", "ended"):
            e = env("watch"); del e[f]
            self.assertEqual(E.validate_envelope(e), [f"missing {f}"], f)

    def test_status_evidence_and_times(self):
        e = env("watch"); e["status"] = "passed"
        self.assertTrue(any("status" in p for p in E.validate_envelope(e)))
        e = env("watch", evidence=[{"kind": "memory", "id": "x"}])
        self.assertTrue(any("evidence" in p for p in E.validate_envelope(e)))
        e = env("watch"); e["ended"] = "2026-12-01T09:00:00Z"
        self.assertIn("ended is before started", E.validate_envelope(e))
        e = env("watch"); e["started"] = "yesterday"
        self.assertIn("started and ended are ISO times", E.validate_envelope(e))

    def test_junk_is_reported_not_crashed_on(self):
        for junk in (None, [], "x", {}):
            self.assertTrue(E.validate_envelope(junk))

    def test_a_model_step_names_its_model_and_only_it_does(self):
        crit = next(s for s in STEPS if s["id"] == "critic")
        self.assertIn("a model step's envelope names its model and prompt", E.validate_envelope(env("critic"), crit))
        good = env("critic", model={"id": "local-4b", "prompt_hash": H, "tokens": 5})
        self.assertEqual(E.validate_envelope(good, crit), [])
        judge = next(s for s in STEPS if s["id"] == "judge")
        self.assertIn("only a model step carries a model block", E.validate_envelope(env("judge", model={"id": "x", "prompt_hash": H, "tokens": 1}), judge))

    def test_a_pinned_model_and_prompt_must_be_the_ones_used(self):
        crit = copy.deepcopy(next(s for s in STEPS if s["id"] == "critic"))
        crit["pins"] = {"model_id": "local-4b", "prompt_hash": H}
        self.assertEqual(E.validate_envelope(env("critic", model={"id": "local-4b", "prompt_hash": H, "tokens": 5}), crit), [])
        self.assertIn("the model is not the one the step pins", E.validate_envelope(env("critic", model={"id": "other", "prompt_hash": H, "tokens": 5}), crit))
        self.assertIn("the prompt is not the one the step pins", E.validate_envelope(env("critic", model={"id": "local-4b", "prompt_hash": "b" * 64, "tokens": 5}), crit))

    def test_the_envelope_must_be_for_the_step(self):
        self.assertTrue(any("not 'judge'" in p for p in E.validate_envelope(env("watch"), STEPS[3])))


class CiteOrItDoesNotCount(unittest.TestCase):
    def test_an_uncited_claim_is_dropped_not_softened(self):
        ev = [{"kind": "query", "id": "q1"}]
        kept, dropped = E.drop_uncited([{"text": "a", "cites": ["q1"]}, {"text": "b", "cites": []}, {"text": "c"}, {"text": "d", "cites": ["q9"]}, {"text": "e", "cites": ["q1", "q9"]}], ev)
        self.assertEqual([c["text"] for c in kept], ["a"])
        self.assertEqual([c["text"] for c in dropped], ["b", "c", "d", "e"])


class FailClosed(unittest.TestCase):
    def test_with_nothing_done_the_first_step_starts(self):
        self.assertEqual(E.next_step({}, STEPS), {"action": "start", "step": "watch"})

    def test_each_ok_step_hands_to_the_next_one_only(self):
        for i in range(len(STEPS)):
            self.assertEqual(E.next_step(all_ok(i), STEPS), {"action": "start", "step": STEPS[i]["id"]})
        self.assertEqual(E.next_step(all_ok(len(STEPS)), STEPS), {"action": "done"})

    def test_blocked_unknown_and_failed_all_hold_and_say_what_the_page_shows(self):
        for status in ("blocked", "unknown", "failed"):
            done = all_ok(3)
            done["judge"] = env("judge", status=status)
            r = E.next_step(done, STEPS)
            self.assertEqual((r["action"], r["step"], r["why"]), ("hold", "judge", f"status is {status}"), status)
            self.assertIn("publish is not allowed", r["shows"])

    def test_an_invalid_envelope_holds(self):
        done = all_ok(4)
        done["judge"]["outputs"]["tampered"] = True
        r = E.next_step(done, STEPS)
        self.assertEqual((r["action"], r["step"]), ("hold", "judge"))
        self.assertIn("digest", r["why"])

    def test_a_model_step_without_its_model_block_holds(self):
        done = all_ok(2)
        done["critic"] = env("critic")
        self.assertEqual(E.next_step(done, STEPS)["action"], "hold")

    def test_a_later_step_answering_early_holds_the_run(self):
        done = all_ok(2)
        done["judge"] = env("judge")
        r = E.next_step(done, STEPS)
        self.assertEqual((r["action"], r["step"]), ("hold", "critic"))


if __name__ == "__main__":
    unittest.main()
