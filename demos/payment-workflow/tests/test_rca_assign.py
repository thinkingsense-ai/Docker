"""The incident workflow's action and approval chain: publishing a brief that names a control also assigns the fix to the control's owner role, with a due date set by the exposure rating,
and the approvals form an ordered chain (reviewer, control owner, and a head of risk at Critical). Pure rules and mapping, no Temporal needed."""
import copy, datetime, json, os, sys, unittest
HERE = os.path.dirname(__file__)
sys.path.insert(0, os.path.join(HERE, ".."))
import rca_rules as R, gateway_map as M
from rca_rules import chain_text, summarize
try:
    import activities as A
except ImportError:          # temporalio is not installed here: the write-back calls are tested where it is
    A = None
from test_rca import july
GOLD = json.load(open(os.path.join(HERE, "..", "..", "it-risk-estate", "exposure_gold.json")))["cases"]
TODAY = datetime.date(2026, 11, 29)
CONTROL = {"owning_control": "Change management and pre-production testing", "owner_role": "Head of technology risk", "framework": "NIST CSF 2.0", "category": "PR.PS", "root_condition": "Change and test capacity"}

def publishable(level_answers=None):
    f = july(); f["controls"] = [dict(CONTROL)]
    if level_answers: f["exposure"] = {"assessed": True, "case_id": "jul-2026-breakout", "answers": copy.deepcopy(level_answers)}
    return f

class Assignment(unittest.TestCase):
    def test_a_hold_shows_no_assignment_and_a_single_step_chain(self):
        f = publishable(); f["incidents"][0]["sources"] = 0          # a confirmed cause with no source: the rules allow only a hold
        g = R.gate(f, "alice", TODAY); self.assertEqual(g["allowed_actions"], [R.HOLD])
        s = summarize(f, g, R.HOLD)
        self.assertNotIn("assignment", s); self.assertEqual(s["approval_chain"], "1 Reviewer")
    def test_a_publish_shows_the_assignment_and_the_full_chain(self):
        f = publishable(); g = R.gate(f, "alice", TODAY)
        s = summarize(f, g, R.PUBLISH)
        self.assertIn("Head of technology risk, due 2026-12-29", s["assignment"]); self.assertEqual(s["approval_chain"], "1 Reviewer then 2 Control owner")
        self.assertEqual(summarize(f, g)["approval_chain"], "1 Reviewer then 2 Control owner (if published)")
    def test_the_chain_reads_as_a_sentence(self):
        self.assertEqual(chain_text(R.gate(publishable(GOLD[0]["answers"]), "a", TODAY)["chains"][R.PUBLISH]), "1 Reviewer then 2 Control owner then 3 Head of risk")
    def test_a_brief_without_a_control_assigns_nothing_and_needs_one_approval(self):
        g = R.gate(july(), "alice", TODAY)
        self.assertEqual(g["assignments"], []); self.assertEqual([x["role"] for x in g["chains"][R.PUBLISH]], ["Reviewer"]); self.assertEqual(g["approvals_required"], 1)
    def test_a_control_is_assigned_to_its_owner_role_with_a_due_date(self):
        g = R.gate(publishable(), "alice", TODAY)
        a = g["assignments"][0]
        self.assertEqual((a["assign_to"], a["control"], a["due_date"], a["due_in_days"]), ("Head of technology risk", CONTROL["owning_control"], "2026-12-29", 30))
        self.assertIn("no exposure rating", a["because"])
    def test_the_due_date_follows_the_exposure_rating(self):
        crit = R.gate(publishable(GOLD[0]["answers"]), "alice", TODAY)
        self.assertEqual(crit["exposure"]["level"], "Critical"); self.assertEqual(crit["assignments"][0]["due_in_days"], 14); self.assertEqual(crit["assignments"][0]["due_date"], "2026-12-13")
        for level, days in R.DUE_DAYS.items(): self.assertEqual(R.assignments(publishable(), level, TODAY)[0]["due_in_days"], days)
    def test_the_chain_is_reviewer_then_control_owner(self):
        g = R.gate(publishable(), "alice", TODAY)
        self.assertEqual([(x["step"], x["role"]) for x in g["chains"][R.PUBLISH]], [(1, "Reviewer"), (2, "Control owner")]); self.assertEqual(g["approvals_required"], 2)
    def test_a_critical_exposure_adds_a_head_of_risk_sign_off(self):
        g = R.gate(publishable(GOLD[0]["answers"]), "alice", TODAY)
        self.assertEqual([x["role"] for x in g["chains"][R.PUBLISH]], ["Reviewer", "Control owner", "Head of risk"]); self.assertEqual(g["approvals_required"], 3)
    def test_a_critical_brief_with_no_control_still_needs_the_head_of_risk(self):
        f = july(); f["exposure"] = {"assessed": True, "case_id": "x", "answers": copy.deepcopy(GOLD[0]["answers"])}
        self.assertEqual([x["role"] for x in R.gate(f, "alice", TODAY)["chains"][R.PUBLISH]], ["Reviewer", "Head of risk"])
    def test_hold_needs_only_the_reviewer_and_assigns_nothing(self):
        f = publishable(); f["claim"] = None
        g = R.gate(f, "alice", TODAY)
        self.assertEqual(g["allowed_actions"], [R.HOLD]); self.assertEqual([x["role"] for x in g["chains"][R.HOLD]], ["Reviewer"]); self.assertEqual(g["approvals_required"], 1)
    def test_the_same_person_never_counts_twice_and_the_starter_never_approves(self):
        g = R.gate(publishable(), "alice", TODAY)
        self.assertFalse(R.may_approve("alice", [], g)); self.assertTrue(R.may_approve("bob", [], g)); self.assertFalse(R.may_approve("bob", ["bob"], g)); self.assertTrue(R.may_approve("carol", ["bob"], g))

@unittest.skipUnless(A, "temporalio is not installed")
class Calls(unittest.TestCase):
    def action(self, with_assignment=True):
        g = R.gate(publishable(), "alice", TODAY)
        a = {"type": R.PUBLISH, "system": "briefing", "claim_id": 2, "case_id": "jul-2026-breakout", "brief_digest": "d" * 64, "idempotency_key": "rca-2", "approvers": ["bob", "carol"]}
        if with_assignment: a["assignments"] = g["assignments"]
        return a
    def test_publishing_records_the_publish_and_one_assignment_per_control(self):
        calls = A.build_assignment_calls(self.action())
        self.assertEqual([c["path"] for c in calls], ["/assignments"]); self.assertEqual(calls[0]["body"]["assign_to"], "Head of technology risk"); self.assertEqual(calls[0]["idempotency_key"], "rca-2-assign-1")
        self.assertEqual(calls[0]["body"]["approvers"], ["bob", "carol"])
    def test_a_hold_assigns_nothing(self):
        a = self.action(); a["type"] = R.HOLD; self.assertEqual(A.build_assignment_calls(a), [])
    def test_the_run_shows_both_calls_and_the_chain(self):
        wb = {"mode": "dry-run", "would_send": A.build_rca_call(self.action()), "also_would_send": A.build_assignment_calls(self.action())}
        g = R.gate(publishable(), "alice", TODAY)
        st = {"stage": "awaiting_approval", "initiator": "alice", "payload_hash": "h", "approvals_required": len(g["chains"][R.PUBLISH]), "gate": g, "approvals": [],
              "facts_summary": summarize(publishable(), g, R.PUBLISH), "write_back": wb}
        run = M.to_run("rca-2", st)
        self.assertEqual(run["requiredApprovals"], 2); self.assertEqual(run["writeBack"]["call"], "POST /briefs/jul-2026-breakout/publish; POST /assignments")
        self.assertIn("Head of technology risk", run["evidence"]["assignment"]); self.assertIn("due 2026-12-29", run["evidence"]["assignment"]); self.assertEqual(run["evidence"]["approval_chain"], "1 Reviewer then 2 Control owner")

if __name__ == "__main__": unittest.main()
