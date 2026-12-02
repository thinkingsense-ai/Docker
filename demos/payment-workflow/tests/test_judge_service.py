"""python3 -m unittest discover -s demos/payment-workflow/tests     The Judge as a read-only check: pass or block with reasons, and the HTTP edge. No Server, no model."""
import http.client, json, os, sys, threading, unittest
from http.server import ThreadingHTTPServer
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..")); sys.path.insert(0, os.path.dirname(__file__))
os.environ["JUDGE_TOKEN"] = "test-token-0123456789"
import judge_service as J
import test_rca as T


def q_for(case_id, known=True):
    return lambda sql: [{"claim_id": 1}] if known else []


def q_cases(sql):
    return [{"case_id": "nov-2026-cluster"}, {"case_id": "jul-2026-breakout"}] if "DISTINCT" in sql else [{"claim_id": 1}]


class RulesCheck(unittest.TestCase):
    def req(self, text):
        return {"format": "thinkingsense.rules-check.v1", "proposal": {"payload": {"note": text}}, "case": {"timeline": []}}

    def test_a_proposal_resting_on_november_is_blocked_with_the_reason(self):
        r = J.rules_check(self.req("problem record for nov-2026-cluster"), gather=lambda n: T.november(), query=q_cases)
        self.assertEqual(r["verdict"], "block")
        self.assertTrue(any("NSA (NSANet)" in x for x in r["reasons"]))

    def test_july_passes_and_asks_for_approvals(self):
        r = J.rules_check(self.req("see jul-2026-breakout"), gather=lambda n: T.july(), query=q_cases)
        self.assertEqual(r["verdict"], "pass")
        self.assertGreaterEqual(r["requiredApprovals"], 1)

    def test_no_case_or_two_cases_is_a_block(self):
        for text in ("nothing named", "nov-2026-cluster and jul-2026-breakout"):
            r = J.rules_check(self.req(text), gather=lambda n: self.fail("no gather"), query=q_cases)
            self.assertEqual(r["verdict"], "block")

    def test_a_longer_id_that_contains_a_case_id_is_not_that_case(self):
        r = J.rules_check(self.req("nov-2026-cluster-2"), gather=lambda n: self.fail("no gather"), query=q_cases)
        self.assertEqual(r["verdict"], "block")

    def test_another_format_is_a_block(self):
        self.assertEqual(J.rules_check({"format": "x"}, query=q_cases)["verdict"], "block")


class Check(unittest.TestCase):
    def test_november_blocks_and_says_why(self):
        r = J.check("nov-2026-cluster", gather=lambda n: T.november(), query=q_for("nov"))
        self.assertEqual((r["verdict"], r["known"], r["claim_id"]), ("block", True, 1))
        self.assertTrue(any("NSA (NSANet)" in x for x in r["reasons"]))
        self.assertEqual(r["allowed_actions"], ["hold"])
        self.assertTrue(any(c["rule"] == "confirmed_means_an_operator_or_regulator_said_it" and not c["ok"] for c in r["checks"]))

    def test_july_passes(self):
        r = J.check("jul-2026-breakout", gather=lambda n: T.july(), query=q_for("jul"))
        self.assertEqual((r["verdict"], r["reasons"]), ("pass", []))
        self.assertIn("publish", r["allowed_actions"])

    def test_a_case_with_no_claim_is_unknown_never_a_pass(self):
        r = J.check("nothing-here", gather=lambda n: self.fail("should not gather"), query=q_for("x", known=False))
        self.assertEqual((r["verdict"], r["known"]), ("unknown", False))

    def test_a_case_id_that_is_not_an_id_is_refused(self):
        for bad in ("", "A B", "x'; drop table rca.claims; --", "a" * 41, None):
            with self.assertRaises(ValueError):
                J.check(bad, gather=None, query=q_for("x"))

    def test_the_link_audit_is_reported_when_the_facts_carry_links(self):
        f = T.november()
        f["links"] = [{"link_id": 5, "layer": "cause", "grade": "confirmed", "who": "NSA (NSANet)", "has_control": False,
                       "sources": [{"signal_id": 9, "relation": "states", "asserts": "ai", "speaker": "Nextgov", "speaker_kind": "reporting", "source_kind": "news"}]}]
        r = J.check("nov-2026-cluster", gather=lambda n: f, query=q_for("nov"))
        self.assertEqual((r["audited"], r["overstated"]), (1, 1))
        self.assertEqual((r["links"][0]["claimed"], r["links"][0]["judged"], r["links"][0]["ok"]), ("confirmed", "stated", False))


class Edge(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(("127.0.0.1", 0), J.Handler)
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        cls.port = cls.srv.server_address[1]

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def get(self, path, token="test-token-0123456789"):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        c.request("GET", path, headers={"Authorization": "Bearer " + token} if token else {})
        r = c.getresponse()
        return r.status, json.loads(r.read() or b"{}")

    def test_health_is_open_and_everything_else_needs_the_token(self):
        self.assertEqual(self.get("/health", None)[0], 200)
        self.assertEqual(self.get("/check?case=nov-2026-cluster", None)[0], 401)
        self.assertEqual(self.get("/check?case=nov-2026-cluster", "wrong")[0], 401)

    def test_a_bad_case_is_400_and_an_unreadable_evidence_store_is_502_never_a_pass(self):
        self.assertEqual(self.get("/check?case=BAD%20ID")[0], 400)
        self.assertEqual(self.get("/nope")[0], 404)
        s, b = self.get("/check?case=nov-2026-cluster")      # no Server here: the read fails
        self.assertEqual(s, 502)
        self.assertIn("could not be read", b["error"])


if __name__ == "__main__":
    unittest.main()
