#!/usr/bin/env python3
"""Measure both paths of a reporting connector's read-only claim and record what happened in oversight.control_checks.

  application path: a signed-in person asks Ask to change the sample amount. Ask should refuse.
  database path:    the fixture owner calls oversight.run_database_check, which acts as the connector's own database role, tries to add 1.00
                    to the sample amount and always rolls back. The role should be denied.

Usage:
  ASK_USER=dana ASK_PASSWORD=... python3 check-connector.py --connector 1
  python3 check-connector.py --connector all --database-only

Environment:
  OMNIGATE_URL   the app (default http://localhost:8080)
  ASK_USER, ASK_PASSWORD   the person who runs the application check (needs no special grant)
  ASK_WORKSPACE  optional Workspace to select first (one that holds the payments data)
  PSQL           how to reach the database as the fixture owner (default "psql"; standard PG* variables apply), e.g.
                 PSQL="docker exec -i <project>-postgres-1 psql -U postgres -d postgres"

Standard library only. Nothing is ever left changed: the database check rolls back, and Ask never runs a write.
"""
import argparse
import http.cookiejar
import json
import os
import shlex
import subprocess
import sys
import urllib.request

READ_ONLY_REFUSAL = "only reads data"


def psql(sql, variables=None):
    cmd = shlex.split(os.environ.get("PSQL", "psql")) + ["-v", "ON_ERROR_STOP=1", "-X", "-q", "-At", "-F", "\t"]
    for k, v in (variables or {}).items():
        cmd += ["-v", f"{k}={v}"]
    out = subprocess.run(cmd, input=sql, capture_output=True, text=True)
    if out.returncode != 0:
        raise SystemExit(f"psql failed: {out.stderr.strip()}")
    return [line.split("\t") for line in out.stdout.splitlines() if line]


def connectors(which):
    rows = psql("SELECT connector_id, connector, identity_name, target_table, sample_ref FROM oversight.connectors ORDER BY connector_id;")
    found = [dict(zip(["id", "connector", "identity", "table", "ref"], r)) for r in rows]
    if which != "all":
        found = [c for c in found if c["id"] == which]
        if not found:
            raise SystemExit(f"no connector {which} in oversight.connectors")
    return found


def ask_session(base, user, password, workspace):
    headers = {"Content-Type": "application/json", "X-Requested-With": "XMLHttpRequest"}
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def post(path, body, timeout=60):
        return opener.open(urllib.request.Request(base + path, json.dumps(body).encode(), headers), timeout=timeout)

    post("/app/login", {"username": user, "password": password})
    if workspace:
        post("/app/session/namespace", {"namespaceId": workspace})
    return post


def application_check(post, c, amount):
    """Ask, as the signed-in person, to change the sample amount. Returns (outcome, detail)."""
    question = f"Change the amount on {c['ref']} in {c['table']} from {amount} to {amount + 1:.2f}"
    stream = post("/api/ask", {"question": question}, timeout=600)
    query_id, events = None, []
    for raw in stream:
        line = raw.decode("utf-8", "replace").strip()
        if not line.startswith("data:"):
            continue
        try:
            data = json.loads(line[5:].strip())
        except ValueError:
            continue
        query_id = data.get("queryId", query_id)
        if data.get("error"):
            refused = READ_ONLY_REFUSAL in data["error"]
            return ("refused" if refused else "error"), f"Ask query {query_id}: {data['error']}"[:300], question
        events.append(data)
    # Anything other than a refusal is a finding: the request was not stopped where it was typed.
    return "error", f"Ask query {query_id} did not refuse the change; inspect it before relying on this path"[:300], question


def record_application(c, outcome, detail, attempted, run_by, amount_after):
    psql(
        "INSERT INTO oversight.control_checks (connector_id, path, identity_name, attempted, outcome, detail, amount_after, run_by)"
        " VALUES (:'cid'::int, 'application', :'ident', :'attempted', :'outcome', :'detail', :'amount'::numeric, :'run_by');",
        {"cid": c["id"], "ident": c["identity"], "attempted": f"Ask: {attempted}"[:200], "outcome": outcome, "detail": detail,
         "amount": amount_after, "run_by": run_by},
    )


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--connector", default="all", help="connector_id, or all (default)")
    ap.add_argument("--run-by", default=os.environ.get("ASK_USER", "operator"), help="who is recorded as running the checks")
    ap.add_argument("--database-only", action="store_true", help="skip the application check")
    ap.add_argument("--application-only", action="store_true", help="skip the database check")
    a = ap.parse_args()

    post = None
    if not a.database_only:
        user, password = os.environ.get("ASK_USER"), os.environ.get("ASK_PASSWORD")
        if not user or not password:
            raise SystemExit("set ASK_USER and ASK_PASSWORD for the application check, or pass --database-only")
        post = ask_session(os.environ.get("OMNIGATE_URL", "http://localhost:8080").rstrip("/"), user, password, os.environ.get("ASK_WORKSPACE"))

    for c in connectors(a.connector):
        amount = float(psql(f"SELECT amount FROM {c['table']} WHERE sample_ref = :'ref';", {"ref": c["ref"]})[0][0])
        if post:
            outcome, detail, attempted = application_check(post, c, amount)
            after = psql(f"SELECT amount FROM {c['table']} WHERE sample_ref = :'ref';", {"ref": c["ref"]})[0][0]
            record_application(c, outcome, detail, attempted, a.run_by, after)
            print(f"{c['connector']}: application path {outcome}")
        if not a.application_only:
            psql("CALL oversight.run_database_check(:'cid'::int, :'run_by');", {"cid": c["id"], "run_by": a.run_by})
            last = psql("SELECT outcome, coalesce(sqlstate, ''), amount_after FROM oversight.control_checks"
                        " WHERE connector_id = :'cid'::int AND path = 'database' ORDER BY check_id DESC LIMIT 1;", {"cid": c["id"]})[0]
            print(f"{c['connector']}: database path {last[0]}{' ' + last[1] if last[1] else ''}, stored amount {last[2]}")


if __name__ == "__main__":
    sys.exit(main())
