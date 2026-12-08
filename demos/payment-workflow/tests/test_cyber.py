"""The cyber breach exposure workflow's rules gate, recommendation fallback, write-back call and gateway mapping, on facts shaped like the sample data in demos/cyber-exposure.
No Temporal or Server needed."""
import json, os, sys, unittest
from datetime import date, timedelta
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.join(HERE, ".."))
os.environ.pop("OMNIGATE_LLM_API_KEY", None); os.environ.pop("ANTHROPIC_API_KEY", None)
import cyber_rules as R, recommend, gateway_map as M

TODAY = date(2026, 12, 8)
def ago(n): return (TODAY - timedelta(days=n)).isoformat()


def sample():
    """The Snowflake vendor (9) as the sample seed has it."""
    acct = lambda i, n, t, owner, auth, mfa, pol, rot, app=17: {"account_id": i, "platform_id": 1, "account_name": n, "account_type": t, "owner": owner, "app_id": app, "auth_method": auth,
                                                                 "mfa_required": mfa, "network_policy": pol, "credential_last_rotated": ago(rot), "last_login": ago(1)}
    return {"vendor": {"vendor_id": 9, "name": "Snowflake", "tier": 1, "country": "USA", "last_assessed": ago(273), "assessment_rating": "Medium"},
            "platforms": [{"platform_id": 1, "name": "Customer Analytics Warehouse (Snowflake)", "app_id": 17, "holds_customer_data": "true", "config_extract": "configuration extract imported", "config_extract_at": ago(1)}],
            "accounts": [acct(1, "analyst.chen", "interactive", "Customer analytics", "single sign-on with MFA", "true", None, 60),
                         acct(3, "contractor.patel", "interactive", "Data engineering", "single sign-on, password only", "false", None, 510),
                         acct(4, "svc-etl-nightly", "service", "Data engineering", "password", "false", None, 1386),
                         acct(5, "svc-marketing-export", "service", "Marketing", "password", "false", None, 230, app=None),
                         acct(6, "svc-bi-reader", "service", "Customer analytics", "key pair", "false", "corp-egress", 40)],
            "exposures": [{"exposure_id": 1, "account_name": "svc-etl-nightly", "source_feed": "infostealer log feed (sample)", "first_seen": ago(42), "status": "unresolved"},
                          {"exposure_id": 2, "account_name": "analyst.chen", "source_feed": "infostealer log feed (sample)", "first_seen": ago(300), "status": "resolved"}],
            "reach": [{"account_name": "contractor.patel", "data_asset": "customer_contacts"}, {"account_name": "svc-etl-nightly", "data_asset": "customer_contacts"}],
            "access_checks": [{"check_id": i, "outcome": o} for i, o in enumerate(["fail", "fail", "pass", "fail", "fail", "pass", "fail", "pass"], 1)]}


class Rules(unittest.TestCase):
    def test_sample_needs_containment_and_two_people(self):
        g = R.gate(sample(), "dana.whitfield", TODAY)
        self.assertEqual(g["allowed_actions"], [R.CONTAIN, R.ESCALATE])
        self.assertEqual(g["approvals_required"], 2)
        self.assertIn("dana.whitfield", g["excluded_approvers"]); self.assertIn("claude", g["excluded_approvers"])
        res = [(c["rule"], c["passed"]) for c in g["checks"]]
        self.assertEqual([p for _, p in res], [True, False, False, False, False, False])     # the six rules the click-through shows, in its order

    def test_details_name_the_accounts(self):
        d = {c["rule"]: c["detail"] for c in R.checks(sample(), TODAY)}
        self.assertEqual(d["Every interactive account requires a second factor"], "1 interactive account without MFA: contractor.patel")
        self.assertEqual(d["Every password-based service account is limited to allow-listed addresses"], "2 service accounts can sign in from any address; the first is svc-etl-nightly")
        self.assertEqual(d["No service credential is older than 90 days"], "2 older than 90 days; the oldest is svc-etl-nightly, 1386 days")
        self.assertTrue(d["No credential for the platform is in an exposure feed"].startswith("1 credential seen in a feed: svc-etl-nightly"))
        self.assertEqual(d["The access checks passed"], "5 access checks failed")

    def test_access_checks_alone_do_not_force_containment(self):
        f = sample()
        f["accounts"] = [a for a in f["accounts"] if a["account_name"] in ("analyst.chen", "svc-bi-reader")]; f["exposures"] = []
        g = R.gate(f, "dana", TODAY)
        self.assertEqual(g["allowed_actions"], [R.REVIEW, R.ESCALATE])        # the failed checks are advisory: evidence for a review, not a containment
        self.assertTrue(any("access checks" in b for b in g["blocks"]))

    def test_no_platform_on_vendor_is_not_applicable(self):
        f = sample(); f["platforms"] = []; f["accounts"] = []
        g = R.gate(f, "dana", TODAY)
        self.assertEqual(g["allowed_actions"], [R.ESCALATE]); self.assertIn("not applicable", g["blocks"][0])

    def test_missing_extract_is_said_not_hidden(self):
        f = sample(); f["platforms"].append({"platform_id": 2, "name": "Cash Forecasting Store (Google Cloud)", "holds_customer_data": "false", "config_extract": "no configuration extract available"})
        d = {c["rule"]: c for c in R.checks(f, TODAY)}
        self.assertFalse(d["We hold a configuration extract for every platform"]["passed"]); self.assertTrue(d["We hold a configuration extract for every platform"]["advisory"])

    def test_unread_platform_never_reads_as_clean(self):
        f = sample(); f["platforms"] = [{"platform_id": 2, "name": "Cash Forecasting Store (Google Cloud)", "holds_customer_data": "false", "config_extract": "no configuration extract available"}]
        f["accounts"], f["exposures"], f["reach"], f["access_checks"] = [], [], [], []
        rows = R.checks(f, TODAY)
        self.assertEqual([r["rule"] for r in rows], ["We run a data platform on this vendor", "We hold a configuration extract for every platform"])
        g = R.gate(f, "dana", TODAY)
        self.assertEqual(g["allowed_actions"], [R.REVIEW, R.ESCALATE]); self.assertFalse(any("require MFA" in n for n in g["notes"]))

    def test_one_person_when_no_customer_data(self):
        f = sample(); f["platforms"][0]["holds_customer_data"] = "false"
        self.assertEqual(R.gate(f, "dana", TODAY)["approvals_required"], 1)

    def test_approver_rules(self):
        g = R.gate(sample(), "dana.whitfield", TODAY)
        self.assertFalse(R.may_approve("Dana.Whitfield", [], g)); self.assertFalse(R.may_approve("claude", [], g))
        self.assertTrue(R.may_approve("priya.raman", [], g)); self.assertFalse(R.may_approve("priya.raman", ["priya.raman"], g))

    def test_rationale_matches_the_card(self):
        f = sample()
        self.assertEqual(R.rationale(f, R.gate(f, "dana", TODAY)),
                         "An exposed credential (svc-etl-nightly) is unresolved, and an account (svc-etl-nightly) that can reach customer personal data has neither a second factor nor an allow-list.")


class Recommendation(unittest.TestCase):
    def test_fallback_contains(self):
        g = R.gate(sample(), "dana", TODAY); r = recommend.recommend(sample(), g, "cyber")
        self.assertEqual((r["recommendation"], r["model"]), ("contain_now", "rules-only"))

    def test_fallback_never_leaves_the_allowed_actions(self):
        f = sample(); f["platforms"] = []; f["accounts"] = []
        self.assertEqual(recommend.recommend(f, R.gate(f, "dana", TODAY), "cyber")["recommendation"], "escalate")


class WriteBackAndGateway(unittest.TestCase):
    def test_write_back_is_a_dry_run_with_the_exact_call(self):
        try: import activities as A
        except ImportError: self.skipTest("temporalio is not installed")
        out = A.build_cyber_call({"type": "contain_now", "platform_id": 1, "platform": "Customer Analytics Warehouse (Snowflake)", "rationale": "x", "payload_hash": "h", "idempotency_key": "cyber-9", "approvers": ["priya", "marcus"]})
        self.assertEqual(out["path"], "/grc/assessments/1/review-required"); self.assertEqual(out["body"]["status"], "review required")

    def test_gateway_knows_the_definition(self):
        spec = M.check_start({"definition": "cyber-measures-decision", "key": "9", "initiator": "dana"})
        self.assertEqual(spec["id"], "cyber-9"); self.assertEqual(M.definition_of("cyber-9"), "cyber-measures-decision")
        run = M.to_run("cyber-9", {"stage": "awaiting_approval", "approvals": [], "facts_summary": {"vendor": "Snowflake"}})
        self.assertEqual(run["evidence"]["vendor_id"], "9")
        mf = json.load(open(os.path.join(HERE, "..", "manifest.gateway.json")))["definitions"]
        d = next(x for x in mf if x["id"] == "cyber-measures-decision")
        self.assertEqual((d["keyField"], d["requiredApprovals"]), ("vendor_id", 2))


if __name__ == "__main__":
    unittest.main()
