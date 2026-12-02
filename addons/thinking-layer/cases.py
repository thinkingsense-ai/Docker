"""The case read model: one object the case page reads (specification, "The case page" and slice 1).

The v0.10.27 Server keeps a case (`/app/agents/cases/view`: its timeline, claims and proposals) and the swarm (`/app/agents/swarms`: its members, their roles and who each may hand to).
This module turns them into the eight steps of the external-signal review, the findings each agent reported, the checks, the decision and the record. Pure functions; the layer fetches.

What is derived, and how, so nobody has to trust it more than it deserves:
  * a step's state comes from the case timeline, never from a clock: an agent with no entry is waiting; with an `event` newer than its last `finding` it is working; a finding
    whose outcome is `report` that names who it handed on to is handed over; `no_action` stops the matter; `failed` holds the run (fail closed)
  * the Judge is not a swarm member in v0.10.27. It is our read-only check (judge_service.py), shown as advice until the Server can hold a rules step (ask 1)
  * the record here is the Server's own timeline, in order; the chain of decisions is verified by the Server's export, which this module does not recompute
"""
import json, os, re, urllib.error, urllib.request

# Our eight steps, and which part of the Server's case each reads from. `role` is the swarm role that does it, or None when something else does.
STEPS = [
    {"id": "watch", "name": "Watch", "type": "model", "role": "watcher"},
    {"id": "investigate", "name": "Investigate", "type": "model", "role": "investigator"},
    {"id": "critic", "name": "Critic", "type": "model", "role": "critic"},
    {"id": "judge", "name": "Judge", "type": "rules", "role": None},
    {"id": "draft", "name": "Draft", "type": "model", "role": "actor"},
    {"id": "approve", "name": "Approve", "type": "person", "role": None},
    {"id": "dry_run", "name": "Dry run", "type": "rules", "role": None},
    {"id": "record", "name": "Record", "type": "rules", "role": None},
]
OUTCOME = re.compile(r"^(?P<agent>.+?) \((?P<outcome>[a-z_ ]+)\): (?P<rest>.*)$", re.S)
# A run that did not finish what it was handed holds the case (fail closed): it is never read as done. The Server writes these as budget_exceeded and needs_escalation.
HOLD_OUTCOMES = ("failed", "budget_exceeded", "needs_escalation", "stopped", "blocked")
HANDED = re.compile(r"^\[handed on to (?P<to>[^\]]+)\]\s*")
NOT_HANDED = re.compile(r"^\[not handed on: (?P<why>[^\]]*)\]\s*")
CASE_KEY = re.compile(r"^id:([a-z0-9-]{1,40})$")


def parse_finding(entry):
    """{agent, outcome, handed_to, text} from a `finding` timeline entry, or the entry's own words when it is not in the usual shape."""
    m = OUTCOME.match(entry.get("summary") or "")
    if not m:
        return {"agent": entry.get("agentName"), "outcome": "unknown", "handed_to": None, "text": entry.get("summary") or ""}
    rest, h, refused = m.group("rest"), None, None
    hm, nm = HANDED.match(rest), NOT_HANDED.match(rest)
    if hm:
        h, rest = hm.group("to"), rest[hm.end():]
    elif nm:
        refused, rest = nm.group("why").replace("not handed over: ", "").strip(), rest[nm.end():]
    return {"agent": m.group("agent"), "outcome": m.group("outcome").strip().replace(" ", "_"), "handed_to": h, "refused": refused, "text": rest.strip()}


def member_state(entries):
    """What one agent is doing, from its own timeline entries (in order)."""
    if not entries:
        return {"state": "waiting", "detail": "Not handed anything yet."}
    last_finding = max((e["seq"] for e in entries if e.get("kind") == "finding"), default=0)
    last_event = max((e["seq"] for e in entries if e.get("kind") == "event"), default=0)
    if last_event > last_finding:
        return {"state": "working", "detail": "Working on what it was handed."}
    f = parse_finding(next(e for e in entries if e.get("seq") == last_finding))
    f["outcome"] = f["outcome"].strip().replace(" ", "_")                                  # budget_exceeded, however it is spaced
    handed = [parse_finding(e)["handed_to"] for e in entries if e.get("kind") == "finding" and parse_finding(e)["handed_to"]]
    if f["outcome"] not in HOLD_OUTCOMES + ("no_action",) and not f["handed_to"] and handed:       # a later hand-off the swarm refused (its cooldown) does not undo the one that went
        return {"state": "handed_over", "detail": "Handed on to %s." % handed[-1], "outcome": f["outcome"], "handed_to": handed[-1]}
    if f["outcome"] in HOLD_OUTCOMES:
        return {"state": "failed", "detail": ("%s: %s" % (f["outcome"].replace("_", " ").capitalize(), f["text"])) if f["text"] else f["outcome"].replace("_", " ").capitalize() + ".", "outcome": f["outcome"]}
    if f["outcome"] == "no_action":
        return {"state": "stopped", "detail": f["text"] or "Stopped: no action.", "outcome": "no_action"}
    if f["handed_to"]:
        return {"state": "handed_over", "detail": "Handed on to %s." % f["handed_to"], "outcome": f["outcome"], "handed_to": f["handed_to"]}
    return {"state": "done", "detail": f["text"], "outcome": f["outcome"]}


def server_member_state(m):
    """One agent's state as the 0.10.28 Server reports it (`members` in the case view: waiting, working, handed_over, or stopped with how, written "outcome words: what happened").
    A stop other than "no action" holds the case (fail closed): a run that failed, ran out of budget, needed a person or was not handed on never reads as done."""
    st, detail = m.get("state") or "waiting", m.get("detail") or ""
    if st != "stopped":
        return {"state": st, "detail": detail}
    word = detail.split(":", 1)[0].strip().lower().replace(" ", "_")
    text = detail.split(":", 1)[1].strip() if ":" in detail else ""
    if word == "no_action":
        return {"state": "stopped", "detail": text or "Stopped: no action.", "outcome": "no_action"}
    return {"state": "failed", "detail": ("%s: %s" % (word.replace("_", " ").capitalize(), text)) if text else word.replace("_", " ").capitalize() + ".", "outcome": word}


def judge_step(judge, upstream_state):
    """The Judge's box: advice from our check. It waits for the Critic, and an unreachable check is shown as unavailable, never as a pass."""
    if upstream_state in ("waiting", "working"):
        return {"state": "waiting", "detail": "Waits for the Critic."}
    if judge is None or judge.get("available") is False:
        return {"state": "unavailable", "detail": "The rules check could not be reached. Nothing here is a pass."}
    if judge.get("known") is False:
        return {"state": "unavailable", "detail": "No claim in the register matches this case, so the rules cannot judge it."}
    if judge.get("verdict") == "block":
        n = len(judge.get("reasons") or [])
        return {"state": "blocked", "detail": "%d rule%s failed. Publish is not allowed." % (n, "" if n == 1 else "s")}
    return {"state": "passed", "detail": "Every rule passed."}


def compose(view, swarm, judge=None, inbox=None):
    """The case, as the page reads it. `view` is /app/agents/cases/view, `swarm` one entry of /app/agents/swarms (or None), `judge` our check's answer (or
    {"available": False}), `inbox` the proposals awaiting a decision that belong to this case."""
    case = view.get("case") or {}
    timeline = sorted(view.get("timeline") or [], key=lambda e: e.get("seq", 0))
    members = (swarm or {}).get("members") or []
    by_role = {m["role"]: m for m in members}
    server_members = {m.get("role"): m for m in (view.get("members") or [])}              # 0.10.28 reads each member's state itself; earlier Servers do not
    steps = []
    state_of = {}
    proposals = [dict(p, case=p.get("caseId") or case.get("id")) for p in (view.get("proposals") or [])]
    for st in STEPS:
        out = {"id": st["id"], "name": st["name"], "type": st["type"], "role": st["role"]}
        if st["role"]:
            m = by_role.get(st["role"])
            if m is None:
                out.update(state="missing", detail="This swarm has no %s." % st["role"])
            else:
                entries = [e for e in timeline if e.get("agentId") == m["agentId"]]
                sm = server_members.get(st["role"])
                out.update(server_member_state(sm) if sm else member_state(entries), agent=m.get("agentName"), agent_id=m["agentId"], hands_to=m.get("handsTo"))
                if st["id"] == "draft" and proposals and out["state"] in ("done", "handed_over", "waiting"):
                    out.update(state="proposed", detail="Proposed %d action%s." % (len(proposals), "" if len(proposals) == 1 else "s"))
        elif st["id"] == "judge":
            out.update(judge_step(judge, state_of.get("critic")), advisory=True)
        elif st["id"] == "approve":
            low = lambda p: str(p.get("status") or "").lower()
            blocked = [p for p in proposals if low(p) == "blocked"]
            held = [p for p in proposals if low(p) == "held"]
            sent_back = [p for p in proposals if low(p) == "sent_back"]
            waiting = [p for p in proposals if low(p) in ("awaiting", "pending")]
            decided = [p for p in proposals if low(p) not in ("", "awaiting", "pending", "blocked", "held", "sent_back")]
            if blocked:                                     # a registered rules check vetoed it (0.10.28): no approval carries it out
                out.update(state="blocked", detail="A rules check blocked this proposal. No approval can carry it out.")
            elif sent_back:
                out.update(state="sent_back", detail="Sent back to its owner with what to change.")
            elif held:
                out.update(state="held", detail="Held by an approver. It cannot be approved until it is released.")
            elif waiting:
                out.update(state="needs_person", detail="Waiting for a person to decide.")
            elif decided:
                out.update(state="decided", detail="Decided: %s." % ", ".join(sorted({str(p.get("status")).lower() for p in decided})))
            else:
                out.update(state="waiting", detail="No proposal yet.")
        elif st["id"] == "dry_run":
            dry = [p for p in proposals if p.get("dryRun")]
            out.update(state="ready" if dry else "waiting", detail="The call it would make is recorded; nothing is sent." if dry else "Nothing to simulate yet.")
        elif st["id"] == "record":
            out.update(state="recording" if timeline else "waiting", detail="%d entries on the case." % len(timeline) if timeline else "Nothing recorded yet.")
        state_of[st["id"]] = out["state"]
        steps.append(out)

    findings = []
    for e in timeline:
        if e.get("kind") != "finding":
            continue
        f = parse_finding(e)
        findings.append({"seq": e["seq"], "at": e.get("at"), "agent": e.get("agentName") or f["agent"], "outcome": f["outcome"], "handed_to": f["handed_to"], "refused": f.get("refused"), "text": f["text"],
                         "run_id": e.get("runId"), "from_outside": bool(e.get("fromOutside"))})
    held = next((s for s in steps if s["state"] in ("failed",)), None)
    run_state = ("on_hold" if held or state_of.get("approve") in ("blocked", "held", "sent_back") else "waiting_for_person" if state_of.get("approve") == "needs_person" else "stopped" if "stopped" in state_of.values()
                 else "done" if state_of.get("approve") == "decided" else "working" if "working" in state_of.values() else "waiting")
    keys = case.get("keys") or []
    case_ids = [m.group(1) for m in (CASE_KEY.match(k) for k in keys) if m]
    return {
        "id": case.get("id"), "title": case.get("title"), "status": case.get("status"), "owner": case.get("owner"), "keys": keys, "case_ids": case_ids,
        "opened_at": case.get("openedAt"), "updated_at": case.get("updatedAt"),
        "from_outside": any(e.get("fromOutside") for e in timeline),
        "run_state": run_state, "held_at": held["id"] if held else ("approve" if state_of.get("approve") in ("blocked", "held", "sent_back") else None),
        "swarm": {"id": (swarm or {}).get("id"), "name": (swarm or {}).get("name"), "status": (swarm or {}).get("status"), "limits": (swarm or {}).get("limits"), "today": (swarm or {}).get("today")} if swarm else None,
        "steps": steps, "findings": findings,
        "checks": {"judge": judge},
        "decision": {"proposals": proposals, "awaiting": [p for p in proposals if p.get("status") in ("awaiting", "pending", "AWAITING", "PENDING")]},
        "record": [{"seq": e.get("seq"), "at": e.get("at"), "agent": e.get("agentName"), "kind": e.get("kind"), "summary": e.get("summary"), "run_id": e.get("runId"),
                    "from_outside": bool(e.get("fromOutside"))} for e in timeline],
    }


def swarm_of(case_view, swarms):
    """The swarm whose members include an agent that worked this case, or None."""
    agents = {e.get("agentId") for e in (case_view.get("timeline") or [])}
    for s in swarms or []:
        if any(m.get("agentId") in agents for m in s.get("members") or []):
            return s
    return None


def list_item(case):
    """One row of the inbox: the case with the one thing a person needs to see, which stage it has reached."""
    stage = ("needs_person" if case.get("waiting") else "closed" if case.get("status") == "closed" else "working")     # closed is not decided: a person may have closed it with nothing decided
    return {"id": case["id"], "title": case.get("title"), "owner": case.get("owner"), "status": case.get("status"), "updated_at": case.get("updatedAt"), "opened_at": case.get("openedAt"),
            "agents": case.get("agents") or [], "entries": case.get("entries", 0), "waiting": case.get("waiting", 0), "stage": stage}


def ask_judge(case_ids, base=None, token=None, timeout=60):
    """Our read-only check for the first case id on the case. {"available": False, ...} when there is none to ask or it cannot be reached; never a pass by default."""
    base = (base if base is not None else os.environ.get("ABBA_JUDGE_URL", "")).rstrip("/")
    token = token if token is not None else os.environ.get("ABBA_JUDGE_TOKEN", "")
    if not base:
        return {"available": False, "why": "No rules check is configured."}
    if not case_ids:
        return {"available": False, "why": "The case names no incident case to check."}
    req = urllib.request.Request("%s/check?case=%s" % (base, case_ids[0]), None, {"Authorization": "Bearer " + token})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            d = json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        e.close()
        return {"available": False, "why": "The rules check answered HTTP %d." % e.code}
    except (OSError, ValueError):
        return {"available": False, "why": "The rules check could not be reached."}
    d["available"] = True
    return d
