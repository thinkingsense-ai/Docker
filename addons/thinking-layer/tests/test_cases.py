"""python3 -m unittest discover -s addons/thinking-layer/tests   The case read model (cases.py) and its two routes. The shapes are the ones a v0.10.27 Server returned for a real run;
a fake Server stands in. Nothing here measures a model."""
import http.client, json, os, sys, threading, unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, os.path.dirname(HERE)); sys.path.insert(0, HERE)
import cases as C

W, I, K, A = "agent-w", "agent-i", "agent-k", "agent-a"
SWARM = {"id": "swarm-1", "name": "IT risk: outages to problem records", "status": "active", "limits": {"maxHandOffsPerRun": 3}, "today": {"handOffs": 1, "runs": 2, "tokens": 2548},
         "members": [{"agentId": W, "role": "watcher", "handsTo": ["investigator"], "agentName": "IT risk watcher", "owner": "alice"},
                     {"agentId": I, "role": "investigator", "handsTo": ["critic"], "agentName": "IT risk investigator", "owner": "alice"},
                     {"agentId": K, "role": "critic", "handsTo": ["actor"], "agentName": "IT risk critic", "owner": "alice"},
                     {"agentId": A, "role": "actor", "handsTo": [], "agentName": "IT risk actor", "owner": "alice"}]}


def entry(seq, agent_id, name, kind, summary, outside=True, run="run-1"):
    return {"seq": seq, "at": 1796144900000 + seq * 1000, "agentId": agent_id, "agentName": name, "runId": run, "kind": kind, "summary": summary, "ref": "r%d" % seq, "fromOutside": outside}


def view(timeline, proposals=()):
    return {"case": {"id": "case-1", "owner": "alice", "title": "Six outages, said to be AI hacking", "status": "open", "keys": ["id:nov-2026-cluster"], "openedAt": 1796144903013, "updatedAt": 1796145033475},
            "timeline": timeline, "agents": [], "claims": [], "proposals": list(proposals)}


WATCHED = [entry(1, W, "IT risk watcher", "event", "IT risk watcher woke on row from rows:x: A new event under review."),
           entry(2, W, "IT risk watcher", "finding", "IT risk watcher (report): [handed on to IT risk investigator] The candidate_id is 100, the case_id is nov-2026-cluster."),
           entry(3, I, "IT risk investigator", "event", "IT risk investigator was handed a task by IT risk watcher: The candidate_id is 100.")]


def steps(c):
    return {s["id"]: s for s in c["steps"]}


class Parse(unittest.TestCase):
    def test_a_finding_is_split_into_outcome_handoff_and_text(self):
        f = C.parse_finding(WATCHED[1])
        self.assertEqual((f["agent"], f["outcome"], f["handed_to"]), ("IT risk watcher", "report", "IT risk investigator"))
        self.assertTrue(f["text"].startswith("The candidate_id is 100"))

    def test_a_failure_and_an_unusual_summary(self):
        f = C.parse_finding(entry(4, I, "IT risk investigator", "finding", "IT risk investigator (failed): unexpected error: ModelUnavailable: the model call failed: null"))
        self.assertEqual((f["outcome"], f["handed_to"]), ("failed", None))
        g = C.parse_finding({"agentName": "x", "summary": "something else entirely"})
        self.assertEqual((g["outcome"], g["text"]), ("unknown", "something else entirely"))


class Refused(unittest.TestCase):
    def test_a_handoff_the_swarm_refused_is_read_as_a_reason_not_as_text(self):
        f = C.parse_finding(entry(5, W, "IT risk watcher", "finding", "IT risk watcher (report): [not handed on: not handed over: the swarm waits 10 minutes before handing the same teammate another] The candidate_id is 103."))
        self.assertEqual((f["handed_to"], f["refused"], f["text"]), (None, "the swarm waits 10 minutes before handing the same teammate another", "The candidate_id is 103."))

    def test_a_later_refused_handoff_does_not_undo_the_one_that_went(self):
        e = WATCHED[:2] + [entry(4, W, "IT risk watcher", "event", "woke"), entry(5, W, "IT risk watcher", "finding", "IT risk watcher (report): [not handed on: not handed over: cooldown] again")]
        s = C.member_state(e)
        self.assertEqual((s["state"], s["handed_to"]), ("handed_over", "IT risk investigator"))

    def test_a_failure_after_a_hand_off_still_holds(self):
        e = WATCHED[:2] + [entry(4, W, "IT risk watcher", "event", "woke"), entry(5, W, "IT risk watcher", "finding", "IT risk watcher (failed): the model could not be reached")]
        self.assertEqual(C.member_state(e)["state"], "failed")


class States(unittest.TestCase):
    def test_no_entry_is_waiting_and_an_event_after_the_last_finding_is_working(self):
        self.assertEqual(C.member_state([])["state"], "waiting")
        self.assertEqual(C.member_state([WATCHED[2]])["state"], "working")

    def test_a_report_that_names_who_it_handed_on_to_is_handed_over(self):
        s = C.member_state(WATCHED[:2])
        self.assertEqual((s["state"], s["handed_to"]), ("handed_over", "IT risk investigator"))

    def test_failed_and_no_action(self):
        e = [entry(5, K, "IT risk critic", "event", "was handed"), entry(6, K, "IT risk critic", "finding", "IT risk critic (failed): the model could not be reached")]
        self.assertEqual(C.member_state(e)["state"], "failed")
        e[1] = entry(6, K, "IT risk critic", "finding", "IT risk critic (no_action): a claim does not hold")
        self.assertEqual(C.member_state(e)["state"], "stopped")

    def test_a_run_that_ran_out_of_budget_or_needs_escalation_holds_the_case_like_a_failure(self):
        for word in ("budget_exceeded", "needs_escalation"):
            e = [entry(5, K, "IT risk critic", "event", "was handed"), entry(6, K, "IT risk critic", "finding", "IT risk critic (%s): reached the limit of 240 seconds" % word)]
            s = C.member_state(e)
            self.assertEqual((s["state"], s["outcome"]), ("failed", word), word)
            c = C.compose(view(WATCHED[:2] + e), SWARM)
            self.assertEqual((c["run_state"], c["held_at"]), ("on_hold", "critic"), word)

    def test_a_report_with_no_handoff_is_done(self):
        self.assertEqual(C.member_state([entry(1, A, "a", "event", "x"), entry(2, A, "a", "finding", "a (report): nothing more")])["state"], "done")


class Compose(unittest.TestCase):
    def test_the_eight_steps_are_in_order_with_the_kind_of_thing_that_does_each(self):
        c = C.compose(view(WATCHED), SWARM)
        self.assertEqual([s["id"] for s in c["steps"]], ["watch", "investigate", "critic", "judge", "draft", "approve", "dry_run", "record"])
        self.assertEqual([s["type"] for s in c["steps"]], ["model", "model", "model", "rules", "model", "person", "rules", "rules"])

    def test_the_hand_off_shows_as_one_step_handed_over_and_the_next_working(self):
        s = steps(C.compose(view(WATCHED), SWARM))
        self.assertEqual((s["watch"]["state"], s["investigate"]["state"], s["critic"]["state"], s["draft"]["state"]), ("handed_over", "working", "waiting", "waiting"))
        self.assertEqual(C.compose(view(WATCHED), SWARM)["run_state"], "working")

    def test_a_failed_step_puts_the_run_on_hold_and_says_where(self):
        t = WATCHED + [entry(4, I, "IT risk investigator", "finding", "IT risk investigator (failed): the model call failed")]
        c = C.compose(view(t), SWARM)
        self.assertEqual((c["run_state"], c["held_at"]), ("on_hold", "investigate"))

    def test_no_action_stops_the_matter(self):
        t = WATCHED + [entry(4, I, "IT risk investigator", "finding", "IT risk investigator (no_action): nothing depends on it")]
        self.assertEqual(C.compose(view(t), SWARM)["run_state"], "stopped")

    def test_a_swarm_with_no_critic_says_so_rather_than_inventing_one(self):
        sw = dict(SWARM, members=[m for m in SWARM["members"] if m["role"] != "critic"])
        self.assertEqual(steps(C.compose(view(WATCHED), sw))["critic"]["state"], "missing")

    def test_the_case_ids_come_from_the_case_keys(self):
        self.assertEqual(C.compose(view(WATCHED), SWARM)["case_ids"], ["nov-2026-cluster"])
        v = view(WATCHED); v["case"]["keys"] = ["id:INV-1007", "name:Atlas"]
        self.assertEqual(C.compose(v, SWARM)["case_ids"], [])

    def test_findings_are_each_agents_report_without_the_handoff_tag(self):
        c = C.compose(view(WATCHED), SWARM)
        self.assertEqual(len(c["findings"]), 1)
        self.assertEqual((c["findings"][0]["agent"], c["findings"][0]["handed_to"]), ("IT risk watcher", "IT risk investigator"))
        self.assertNotIn("[handed on", c["findings"][0]["text"])

    def test_the_record_is_the_timeline_in_order_and_marks_outside_text(self):
        c = C.compose(view(list(reversed(WATCHED))), SWARM)
        self.assertEqual([r["seq"] for r in c["record"]], [1, 2, 3])
        self.assertTrue(c["from_outside"])
        self.assertEqual(steps(c)["record"]["state"], "recording")

    def test_the_judge_waits_for_the_critic_and_is_never_a_pass_when_it_cannot_be_reached(self):
        self.assertEqual(steps(C.compose(view(WATCHED), SWARM, {"available": True, "verdict": "block", "reasons": ["x"]}))["judge"]["state"], "waiting")
        done = WATCHED + [entry(4, I, "i", "finding", "IT risk investigator (report): [handed on to IT risk critic] found"), entry(5, K, "IT risk critic", "event", "was handed"),
                          entry(6, K, "IT risk critic", "finding", "IT risk critic (report): [handed on to IT risk actor] checked")]
        for j in (None, {"available": False}, {"available": True, "known": False}):
            self.assertEqual(steps(C.compose(view(done), SWARM, j))["judge"]["state"], "unavailable", j)
        b = steps(C.compose(view(done), SWARM, {"available": True, "verdict": "block", "reasons": ["a", "b"]}))["judge"]
        self.assertEqual((b["state"], b["detail"], b["advisory"]), ("blocked", "2 rules failed. Publish is not allowed.", True))
        self.assertEqual(steps(C.compose(view(done), SWARM, {"available": True, "verdict": "pass", "reasons": []}))["judge"]["state"], "passed")

    def test_a_proposal_marks_the_draft_and_a_waiting_one_needs_a_person(self):
        t = WATCHED + [entry(4, A, "IT risk actor", "event", "was handed"), entry(5, A, "IT risk actor", "finding", "IT risk actor (proposed): a problem record")]
        c = C.compose(view(t, [{"id": "p1", "status": "awaiting", "dryRun": "POST /api/now/table/problem"}]), SWARM)
        s = steps(c)
        self.assertEqual((s["draft"]["state"], s["approve"]["state"], s["dry_run"]["state"]), ("proposed", "needs_person", "ready"))
        self.assertEqual(c["run_state"], "waiting_for_person")
        self.assertEqual(len(c["decision"]["awaiting"]), 1)
        c = C.compose(view(t, [{"id": "p1", "status": "approved", "dryRun": "x"}]), SWARM)
        self.assertEqual((steps(c)["approve"]["state"], c["run_state"]), ("decided", "done"))

    def test_swarm_of_finds_the_swarm_that_worked_the_case(self):
        self.assertEqual(C.swarm_of(view(WATCHED), [{"id": "other", "members": [{"agentId": "z"}]}, SWARM])["id"], "swarm-1")
        self.assertIsNone(C.swarm_of(view(WATCHED), []))


class ServerRead(unittest.TestCase):
    """0.10.28 reads each member's state itself (`members` in the case view); a stop other than "no action" holds the case, and a vetoed, held or sent-back proposal is shown as such."""

    def with_members(self, members, proposals=()):
        v = view(WATCHED, proposals)
        v["members"] = members
        return C.compose(v, SWARM)

    def test_the_servers_member_states_are_used(self):
        c = self.with_members([{"role": "watcher", "state": "handed_over", "detail": "handed to IT risk investigator"},
                               {"role": "investigator", "state": "working", "detail": "working"}])
        self.assertEqual((steps(c)["watch"]["state"], steps(c)["investigate"]["state"]), ("handed_over", "working"))

    def test_a_stop_that_is_not_no_action_holds_the_case(self):
        for detail in ("budget exceeded: reached the limit of 240 seconds of work for one run", "failed: unexpected error: ModelUnavailable",
                       "report: [not handed on: not handed over: the swarm refused]"):
            c = self.with_members([{"role": "critic", "state": "stopped", "detail": detail}])
            self.assertEqual(steps(c)["critic"]["state"], "failed", detail)
            self.assertEqual(c["run_state"], "on_hold")

    def test_no_action_is_a_stop_not_a_hold(self):
        c = self.with_members([{"role": "critic", "state": "stopped", "detail": "no action: unable to verify the causes"}])
        self.assertEqual(steps(c)["critic"]["state"], "stopped")
        self.assertNotEqual(c["run_state"], "on_hold")

    def test_a_vetoed_held_or_sent_back_proposal_holds_the_case_at_approval(self):
        for status, want in (("BLOCKED", "blocked"), ("HELD", "held"), ("SENT_BACK", "sent_back")):
            c = self.with_members([], [{"id": "p1", "status": status, "dryRun": True}])
            self.assertEqual((steps(c)["approve"]["state"], c["run_state"], c["held_at"]), (want, "on_hold", "approve"), status)


class ListItem(unittest.TestCase):
    def test_the_inbox_row_says_which_stage_the_case_has_reached(self):
        base = {"id": "case-1", "title": "t", "status": "open", "entries": 4, "agents": ["a"], "updatedAt": 1, "openedAt": 0}
        self.assertEqual(C.list_item(base)["stage"], "working")
        self.assertEqual(C.list_item(dict(base, waiting=1))["stage"], "needs_person")
        self.assertEqual(C.list_item(dict(base, status="closed"))["stage"], "closed")


class Judge(unittest.TestCase):
    def test_not_configured_no_case_and_unreachable_are_all_unavailable(self):
        self.assertFalse(C.ask_judge(["x"], base="", token="t")["available"])
        self.assertFalse(C.ask_judge([], base="http://127.0.0.1:9", token="t")["available"])
        self.assertFalse(C.ask_judge(["x"], base="http://127.0.0.1:9", token="t", timeout=2)["available"])

    def test_it_asks_with_the_token_for_the_first_case_id(self):
        seen = []

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a): pass

            def do_GET(self):
                seen.append((self.path, self.headers.get("Authorization")))
                b = json.dumps({"verdict": "block", "reasons": ["NSANet"]}).encode() if "nov-2026" in self.path else b"{}"
                self.send_response(200 if "nov-2026" in self.path else 401); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)
        srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
        try:
            base = "http://127.0.0.1:%d" % srv.server_port
            r = C.ask_judge(["nov-2026-cluster", "other"], base=base, token="tok")
            self.assertEqual((r["available"], r["verdict"]), (True, "block"))
            self.assertEqual(seen[0], ("/check?case=nov-2026-cluster", "Bearer tok"))
            self.assertFalse(C.ask_judge(["unknown-one"], base=base, token="tok")["available"])
        finally:
            srv.shutdown()


if __name__ == "__main__":
    unittest.main()
