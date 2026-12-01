"""python3 -m unittest discover -s demos/swarm-contract/tests     The step contract and its validator. No model, no Server."""
import copy, json, os, sys, unittest
HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
import contract as C

DEF = json.load(open(os.path.join(HERE, "..", "definitions", "external-signal-review.json")))


def d():
    return copy.deepcopy(DEF)


def rules(defn):
    return sorted(v.rule for v in C.validate_definition(defn))


def step(defn, sid):
    return next(s for s in defn["steps"] if s["id"] == sid)


class Shipped(unittest.TestCase):
    def test_the_external_signal_review_loads_as_a_draft(self):
        self.assertEqual(C.validate_definition(d()), [])
        self.assertEqual([s["id"] for s in d()["steps"]], ["watch", "investigate", "critic", "judge", "draft", "approve", "dry_run", "record"])
        self.assertEqual([s["type"] for s in d()["steps"]], ["rules", "model", "model", "rules", "model", "person", "rules", "rules"])

    def test_it_is_not_ready_until_its_models_and_rules_are_pinned(self):
        x = d(); x["status"] = "ready"
        r = rules(x)
        self.assertEqual(r.count("model_unpinned"), 3)
        self.assertEqual(r.count("prompt_unpinned"), 3)
        self.assertEqual(r.count("rules_unpinned"), 4)
        for s in x["steps"]:
            if s["type"] == "model": s["pins"] = {"model_id": "local-4b", "prompt_hash": "a" * 64}
            if s["type"] == "rules": s["pins"] = {"rules_version": "1"}
        self.assertEqual(C.validate_definition(x), [])


class EveryFieldIsRequired(unittest.TestCase):
    def test_a_step_missing_any_field_is_refused_and_named(self):
        for f in C.REQUIRED:
            x = d(); del step(x, "critic")[f]
            self.assertIn("missing_" + f, rules(x), f)

    def test_a_definition_missing_any_field_is_refused(self):
        for f in ("id", "name", "version", "status", "steps"):
            x = d(); del x[f]
            self.assertIn("missing_" + f, rules(x), f)

    def test_the_violation_says_which_step(self):
        x = d(); del step(x, "judge")["test"]
        self.assertEqual(str(C.validate_definition(x)[0]), "judge: the step does not declare test [missing_test]")


class Rule1_NextStepOnly(unittest.TestCase):
    def test_a_step_that_skips_one_is_refused(self):
        x = d(); step(x, "draft")["receives"]["from"] = "critic"
        self.assertIn("skips_a_step", rules(x))

    def test_a_schema_the_previous_step_did_not_produce_is_refused(self):
        x = d(); step(x, "draft")["receives"]["schema"] = "findings"
        self.assertIn("schema_mismatch", rules(x))

    def test_the_first_step_receives_from_the_trigger(self):
        x = d(); step(x, "watch")["receives"]["from"] = "judge"
        self.assertIn("skips_a_step", rules(x))

    def test_a_repeated_id_is_refused(self):
        x = d(); step(x, "draft")["id"] = "judge"
        self.assertIn("duplicate_step", rules(x))


class Rule2_ReadAsTheOwner(unittest.TestCase):
    def test_a_step_with_tools_cannot_act_as_a_service(self):
        x = d(); step(x, "investigate")["identity"] = {"kind": "service", "name": "abba-reader"}
        self.assertIn("reads_as_owner", rules(x))

    def test_an_admin_identity_is_not_an_identity(self):
        x = d(); step(x, "investigate")["identity"] = {"kind": "admin"}
        self.assertIn("bad_identity", rules(x))

    def test_a_service_identity_needs_a_name(self):
        x = d(); step(x, "record")["identity"] = {"kind": "service"}
        self.assertIn("service_unnamed", rules(x))

    def test_a_rules_step_calls_no_tools(self):
        x = d(); step(x, "judge")["tools"] = ["ask_data"]
        self.assertIn("rules_with_tools", rules(x))

    def test_a_tool_outside_the_closed_list_is_refused(self):
        v = C.validate_definition(d(), known_tools={"ask_data", "search_knowledge", "case_page"})
        self.assertEqual([x.rule for x in v], ["unknown_tool"])
        self.assertEqual(v[0].where, "critic")


class Rule3_CiteOrItDoesNotCount(unittest.TestCase):
    def test_a_model_step_must_require_evidence(self):
        for sid in ("investigate", "critic", "draft"):
            x = d(); step(x, sid)["produces"]["requires_evidence"] = False
            self.assertIn("model_without_evidence", rules(x), sid)


class Rule4_RulesGateModelsPropose(unittest.TestCase):
    def test_the_workflow_needs_a_gate_the_person_re_runs_or_that_sits_before_them(self):
        x = d(); del step(x, "approve")["rechecks_gate"]
        self.assertIn("no_gate", rules(x))  # the judge sits before the draft, not after it
        step(x, "approve")["rechecks_gate"] = "watch"  # a rules step, but not a gate
        self.assertIn("no_gate", rules(x))
        step(x, "approve")["rechecks_gate"] = "judge"
        self.assertEqual(C.validate_definition(x), [])

    def test_a_gate_after_the_last_model_step_is_enough(self):
        x = d(); del step(x, "approve")["rechecks_gate"]
        j = step(x, "judge"); x["steps"].remove(j)
        i = x["steps"].index(step(x, "draft")) + 1
        x["steps"].insert(i, j)
        step(x, "judge")["receives"] = {"from": "draft", "schema": "proposal"}
        step(x, "approve")["receives"] = {"from": "judge", "schema": "gate_result"}
        step(x, "draft")["receives"] = {"from": "critic", "schema": "checked_findings"}
        self.assertEqual(C.validate_definition(x), [])

    def test_only_a_rules_step_can_be_a_gate(self):
        x = d(); step(x, "critic")["gate"] = True
        self.assertIn("gate_not_rules", rules(x))

    def test_a_workflow_ends_in_a_decision_by_a_person(self):
        x = d(); step(x, "approve")["type"] = "rules"
        self.assertIn("no_person", rules(x))

    def test_a_model_step_after_the_decision_is_refused(self):
        x = d(); step(x, "dry_run")["type"] = "model"
        self.assertIn("model_after_decision", rules(x))


class Rule5_FailClosed(unittest.TestCase):
    def test_a_failure_that_does_not_hold_is_refused(self):
        for action in ("pass", "skip", "retry", None):
            x = d(); step(x, "judge")["on_failure"]["action"] = action
            self.assertIn("fail_open", rules(x), action)

    def test_a_failure_must_say_what_the_case_page_shows(self):
        x = d(); step(x, "judge")["on_failure"]["shows"] = " "
        self.assertIn("failure_silent", rules(x))

    def test_exceeding_a_limit_is_a_failure_not_a_truncation(self):
        x = d(); step(x, "investigate")["limits"]["on_exceed"] = "truncate"
        self.assertIn("limit_truncates", rules(x))

    def test_every_limit_is_a_whole_number(self):
        for f in C.LIMIT_FIELDS:
            x = d(); step(x, "investigate")["limits"][f] = -1
            self.assertIn("bad_limit_" + f, rules(x), f)
            x = d(); step(x, "investigate")["limits"][f] = "many"
            self.assertIn("bad_limit_" + f, rules(x), f)

    def test_a_model_step_is_bounded_and_only_a_model_step_spends_tokens(self):
        x = d(); step(x, "critic")["limits"]["tokens"] = 0
        self.assertIn("model_unbounded", rules(x))
        x = d(); step(x, "judge")["limits"]["tokens"] = 100
        self.assertIn("tokens_without_model", rules(x))


class Rule6_NothingLeaves(unittest.TestCase):
    def test_a_live_effect_is_refused_in_this_release(self):
        x = d(); step(x, "dry_run")["effect"] = "live"
        self.assertIn("live_effect", rules(x))

    def test_an_effect_before_the_decision_is_refused(self):
        x = d(); step(x, "judge")["effect"] = "dry_run"
        self.assertIn("effect_before_decision", rules(x))


class ThePersonStep(unittest.TestCase):
    def test_an_ai_or_service_identity_is_refused(self):
        for ident in ({"kind": "run_owner"}, {"kind": "service", "name": "bot"}):
            x = d(); step(x, "approve")["identity"] = ident
            self.assertIn("person_identity", rules(x))

    def test_only_a_person_step_acts_as_a_person(self):
        x = d(); step(x, "record")["identity"] = {"kind": "person"}
        self.assertIn("not_a_person_step", rules(x))

    def test_every_refusal_is_declared(self):
        for r in C.REFUSALS:
            x = d(); step(x, "approve")["refuses"].remove(r)
            self.assertIn("refusals_missing", rules(x), r)

    def test_a_rating_may_raise_the_approvals_needed_never_lower_them(self):
        x = d(); step(x, "approve")["approvals"] = {"default": 2, "when_critical": 1}
        self.assertIn("approvals_lowered", rules(x))
        x = d(); step(x, "approve")["approvals"] = {"when_critical": 2}
        self.assertIn("approvals_missing", rules(x))

    def test_a_person_step_has_no_pins(self):
        x = d(); step(x, "approve")["pins"] = {"model_id": "x"}
        self.assertIn("person_pins", rules(x))


class Shape(unittest.TestCase):
    def test_a_workflow_has_two_to_twelve_steps(self):
        x = d(); x["steps"] = x["steps"][:1]
        self.assertEqual(rules(x), ["step_count"])
        x = d(); x["steps"] = x["steps"] * 2
        self.assertEqual(rules(x), ["step_count"])

    def test_junk_is_refused_not_crashed_on(self):
        for junk in (None, [], "x", 3, {}):
            self.assertTrue(C.validate_definition(junk))
        x = d(); x["steps"][2] = "not a step"
        self.assertIn("not_an_object", rules(x))
        x = d(); x["status"] = "live"
        self.assertIn("bad_status", rules(x))

    def test_summary_is_what_the_loader_logs(self):
        self.assertEqual(C.summary(d()), {"loadable": True, "violations": []})
        x = d(); step(x, "judge")["on_failure"]["action"] = "pass"
        s = C.summary(x)
        self.assertFalse(s["loadable"])
        self.assertEqual(s["violations"], ["judge: on_failure is hold: a failure never passes [fail_open]"])


if __name__ == "__main__":
    unittest.main()
