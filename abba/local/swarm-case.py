#!/usr/bin/env python3
"""Sets up the external-signal review on the v0.10.27 swarm, and raises one event. Local sandbox only; standard library only.

  python3 abba/local/swarm-case.py setup            make alice's IT-risk swarm from the template, give it our goals and a rows trigger, move it to shadow
  python3 abba/local/swarm-case.py raise [N]        add a new row to rca.candidates (the event under review); the watcher wakes on it
  python3 abba/local/swarm-case.py watch            print the runs, cases and proposals as they stand
  python3 abba/local/swarm-case.py close            close alice's open cases, so the next event opens a new one (a case joins a matching event for 72 hours)

Needs the Server's admin API token in abba/local/.runtime/swarm-admin-token (or ABBA_ADMIN_API_TOKEN) and, for `raise`, the stack's Postgres container.
Nothing is sent to any system: the write target is a simulated ITSM, and a proposal only ever renders its request.
"""
import http.cookiejar, json, os, subprocess, sys, time, urllib.error, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
BASE = os.environ.get("ABBA_SERVER", "http://localhost:8080").rstrip("/")
PROJECT = os.environ.get("ABBA_PROJECT", "abba-swarm")
TOKEN = os.environ.get("ABBA_ADMIN_API_TOKEN") or open(os.path.join(HERE, ".runtime", "swarm-admin-token")).read().strip()
PASSWORDS = {"alice": "demo", "bob": "demo", "carol": "demo"}
TEMPLATE = "it-risk"
WORKSPACE = "it-risk"

# What each agent is told. The template's goals are about vendor outages; ours are about an event under review in rca.candidates.
GOALS = {
    "watcher": "A new row in the candidates table is an event under review: a story or claim about an IT or cyber incident. Hand the investigator a task naming the "
               "candidate_id, the case_id, the title and the claim_type from the row, and say only what the row says.",
    "investigator": "When handed an event under review, read its case_id and ask our data the approved questions for that case, word for word, and no others. "
                    "For nov-2026-cluster ask: 'For each November 2026 incident, what is the cause and how well is it supported?' and then 'Which causes rest on a news page "
                    "that quotes a source rather than on a statement we can name?'. For jul-2026-breakout ask: 'How does the July 2026 breakout read, layer by layer?'. "
                    "For agency-breach-nov-2026 ask: 'How does the Agency A breach of November 2026 read, layer by layer?'. Report each figure with the question that gave it. "
                    "Do not state a cause as settled unless its grade says confirmed. Then hand the critic your findings to check.",
    "critic": "When handed findings, run your claim check ONCE on a single short sentence: that no cause is confirmed unless its grade says confirmed. Do not ask other questions. A cause graded stated, disputed, not named or inferred is not confirmed. If the "
              "claims hold, hand the actor a task, in two short sentences at most, to propose a problem record that says what is confirmed and what is not. If a claim the matter rests on does not hold, "
              "finish with no_action and say which.",
    "actor": "When handed checked facts about an event under review, propose a problem record that states what is confirmed, what is only stated or disputed, and which "
             "claim could not be checked. Say nothing the facts do not say.",
}


def admin(method, path, body=None):
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Authorization": "Bearer " + TOKEN, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raw = e.read()
        return e.code, (json.loads(raw) if raw[:1] in (b"{", b"[") else {"error": raw[:200].decode("utf-8", "replace")})


class Person:
    def __init__(self, name):
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        if self.call("POST", "/app/login", {"username": name, "password": PASSWORDS[name]})[0] != 200:
            sys.exit("could not sign in as " + name)

    def call(self, method, path, body=None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(BASE + path, data=data, method=method, headers={"Content-Type": "application/json", "X-Requested-With": "swarm-case"})
        try:
            with self.opener.open(req, timeout=60) as r:
                return r.status, json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raw = e.read()
            return e.code, (json.loads(raw) if raw[:1] in (b"{", b"[") else {"error": raw[:200].decode("utf-8", "replace")})


def judge_token():
    """The Judge's bearer token: from up.sh's tokens.env, or (the lean scratch stack) a swarm-judge-token file."""
    env = os.environ.get("JUDGE_TOKEN")
    if env:
        return env
    for name in ("swarm-judge-token", "tokens.env"):      # the lean launcher's file first: it is the token its Judge container was started with
        path = os.path.join(HERE, ".runtime", name)
        if os.path.exists(path):
            text = open(path).read()
            return next((l.split("=", 1)[1].strip() for l in text.splitlines() if l.startswith("JUDGE_TOKEN=")), text.strip()) if name == "tokens.env" else text.strip()
    sys.exit("no JUDGE_TOKEN: run abba/local/up.sh")


def psql(sql):
    out = subprocess.run(["docker", "exec", f"{PROJECT}-postgres-1", "psql", "-U", "postgres", "-v", "ON_ERROR_STOP=1", "-c", sql], capture_output=True, text=True)
    if out.returncode:
        sys.exit(out.stderr.strip())
    return out.stdout.strip()


def swarm_agents():
    """{role: agent} for the template swarm, newest first."""
    swarms = [s for s in admin("GET", "/api/agents/swarms")[1].get("swarms", []) if s["name"].startswith("IT risk")]
    if not swarms:
        return None, {}
    sw = swarms[-1]
    agents = {a["id"]: a for a in admin("GET", "/api/agents")[1].get("agents", [])}
    return sw, {m["role"]: agents[m["agentId"]] for m in sw["members"] if m["agentId"] in agents}


def setup():
    admin("POST", "/api/destinations/hosts", {"hosts": ["127.0.0.1"]})
    s, b = admin("POST", "/api/agents/write-targets/save", {"name": "Simulated ITSM", "system": "servicenow", "baseUrl": "http://127.0.0.1:9", "allowedOwners": ["alice"]})
    print("write target:", "ok" if s == 200 else f"FAILED {s} {b}")
    s, b = admin("POST", "/api/agents/policy", {"actionClass": "write_record", "rule": {"approvers": ["bob", "carol"], "requiredApprovals": 1}})
    print("approval rule for write_record:", "ok" if s == 200 else f"FAILED {s} {b}")
    # The Judge is a registered rules check (Server 0.10.28): it can veto a proposal, and it asks for the approvals the rating needs. Plain http is allowed only to this machine,
    # so the judge container shares the Server's network (abba/local/docker-compose.judge.yml).
    # The Server keeps one entry per save, and runs every one of them on each proposal, so a repeated setup would add a copy (and a stale token) each time: drop the old Judge entries first.
    for old in admin("GET", "/api/agents/rules-checks")[1].get("checks", []):
        if old.get("name") == "Judge":
            admin("POST", "/api/agents/rules-checks/remove", {"id": old["id"]})
    s, b = admin("POST", "/api/agents/rules-checks/save", {"name": "Judge", "url": "http://127.0.0.1:8096/check", "actionClasses": ["write_record"], "timeoutSeconds": 60,
                                                          "token": judge_token()})
    print("rules check (the Judge):", "ok" if s == 200 else f"FAILED {s} {b}")
    sw, agents = swarm_agents()
    if sw is None:
        s, b = admin("POST", "/api/agents/swarms/templates/use", {"template": TEMPLATE, "workspaceId": WORKSPACE, "owner": "alice"})
        print("template:", "made" if s == 200 else f"FAILED {s} {b}")
        sw, agents = swarm_agents()
    for role, a in agents.items():
        spec = {k: a[k] for k in ("id", "name", "owner", "workspaceId", "tools", "destinations", "tiers", "outcomes", "budget") if k in a}
        spec["goal"] = GOALS[role]
        # The template's budget (120 s a run, 240 s is the Server's ceiling) is sized for a hosted model. On the local 4B model on a laptop CPU one data question takes a minute or more, so give each run room;
        # the swarm's own limits (hand-offs, runs and tokens a day) are unchanged. The watcher only reads its row and hands on, so it has no data tool.
        spec["budget"] = {"maxStepsPerRun": 12, "maxTokensPerRun": 80000, "maxWallMillisPerRun": 240000, "maxRunsPerDay": 50}
        if role == "watcher":                          # the watcher only reads its row
            spec["tools"] = [t for t in spec["tools"] if t != "ask_data"]
        spec["triggers"] = [{"type": "rows", "config": {
            "sql": "SELECT candidate_id, case_id, title, claim_type FROM pg.rca.candidates", "key": "candidate_id", "everyMinutes": "1",
            "label": "events under review"}}] if role == "watcher" else []
        s, b = admin("POST", "/api/agents/save", spec)
        print(f"  {role:12} saved:", "ok" if s == 200 and not b.get("problems") else f"{s} {b.get('problems') or b}")
        s, b = admin("POST", "/api/agents/status", {"id": a["id"], "status": "shadow"})
        print(f"  {role:12} shadow:", "ok" if s == 200 else f"FAILED {s} {b}")


def raise_event(n):
    n = int(n or 100)
    print(psql(f"INSERT INTO rca.candidates (candidate_id, case_id, claim_id, title, claim_type, status, first_seen, summary) VALUES ({n}, 'nov-2026-cluster', 1, "
               f"'Six outages in six days, said to be AI hacking (replay {n})', 'ai-attack-claimed', 'not_yet_traced', CURRENT_DATE, "
               f"'Replay of the November cluster for the swarm.')"))


def watch():
    sw, agents = swarm_agents()
    if sw is None:
        sys.exit("no swarm yet: run setup")
    print("swarm:", sw["name"], sw["status"], "today:", sw.get("today"))
    for role, a in agents.items():
        runs = admin("GET", "/api/agents/runs?id=" + a["id"])[1].get("runs", [])
        print(f"  {role:12} {a['status']:8} runs: " + ", ".join(f"{r.get('status')}/{r.get('outcome')}" for r in runs[:6]))
    alice = Person("alice")
    cases = alice.call("GET", "/app/agents/cases")[1].get("cases", [])
    print("cases:", [(c.get("id"), c.get("title") or c.get("summary"), c.get("status")) for c in cases])


def close():
    alice = Person("alice")
    for c in alice.call("GET", "/app/agents/cases")[1].get("cases", []):
        if c.get("status") == "open":
            s, b = alice.call("POST", "/app/agents/cases/close", {"id": c["id"]})
            print("closed", c["id"], "ok" if s == 200 else f"FAILED {s} {b}")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "watch"
    {"setup": setup, "raise": lambda: raise_event(sys.argv[2] if len(sys.argv) > 2 else None), "watch": watch, "close": close}[cmd]()
