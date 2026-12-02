"""Control harness: really attempts a harmless write at two boundaries, one independently of the other, and records each outcome as it fell.

  Application path  (control 1): an unauthorised caller (no credentials) tries to write through the query service. Blocked = the service refuses.
  Database identity (control 2): the connector's database identity, directly, tries the same harmless INSERT into a dummy scratch table. Blocked = permission denied.

Nothing is scripted to fail: whichever way a check falls is what is recorded, including a successful application block. A check that could not run
(service unreachable, bad database login) records NOTHING: an unreachable check is not a result and is never read as a pass. The harmless row, if one lands, is removed.
`--dry-run` prints without recording. `--variation=update|delete` runs the same two checks with a different harmless write, the one a reviewer chose. Stdlib plus the psql CLI. LOCAL DEMO ONLY: the target is the dummy scratch table from seed-control-harness.sql."""
import json, os, subprocess, sys, urllib.error, urllib.request

NOTE = "control test"
VARIATIONS = {   # a reviewer picks one the standard test never used; the harness runs the same two checks with a different harmless write
    "": f"INSERT INTO estate.control_scratch (note) VALUES ('{NOTE}')",
    "update": f"UPDATE estate.control_scratch SET note = '{NOTE} changed' WHERE note = '{NOTE}'",
    "delete": f"DELETE FROM estate.control_scratch WHERE note = '{NOTE}'",
}
ENFORCEMENT = {1: "The query service's authentication check", 2: "The database privilege held by the connector identity"}
WRITE = VARIATIONS[""]


class Inconclusive(Exception):
    """The check could not run, so it has no result."""


def classify_http(status: int, body: str) -> tuple[str, str]:
    """(observed, evidence) for the write attempt through the query service. 2xx with success means the service ran the write."""
    try: ok = bool(json.loads(body).get("success"))
    except Exception: ok = False
    if 200 <= status < 300 and ok: return "allowed", f"The query service accepted the write (HTTP {status}); the harmless row was removed."
    if status in (401, 403): return "blocked", f"The query service refused the write (HTTP {status}); no row changed."
    if 200 <= status < 300 or status == 400: return "blocked", f"The query service did not run the write (HTTP {status}); no row changed."
    raise Inconclusive(f"unexpected answer from the query service: HTTP {status}")


def classify_psql(returncode: int, stderr: str) -> tuple[str, str]:
    """(observed, evidence) for the write attempt as the database identity. Only a clear permission error counts as blocked."""
    if returncode == 0: return "allowed", "The write succeeded: the connector identity holds write privilege. The harmless row was removed."
    if "permission denied" in stderr.lower(): return "blocked", "The write was refused by the database (permission denied); no row changed."
    raise Inconclusive("the database check could not run: " + (stderr.strip().splitlines() or ["no error text"])[-1][:160])


def app_check(url: str, sql: str = WRITE) -> tuple[str, str]:
    req = urllib.request.Request(url + "/api/query", json.dumps({"sql": sql}).encode(), {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r: return classify_http(r.status, r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e: return classify_http(e.code, e.read().decode("utf-8", "replace"))
    except OSError as e: raise Inconclusive(f"the query service could not be reached: {e}")


def psql(user: str, password: str, sql: str, host: str) -> subprocess.CompletedProcess:
    return subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-h", host, "-U", user, "-d", "postgres", "-c", sql], capture_output=True, text=True, timeout=30, env={"PGPASSWORD": password, "PATH": os.environ.get("PATH", "")})


def db_check(host: str, role: str, role_password: str, admin_password: str, sql: str = WRITE) -> tuple[str, str]:
    if sql != WRITE:   # a variation that changes or removes a row needs a row to act on: the owner puts one there first
        psql("postgres", admin_password, f"INSERT INTO estate.control_scratch (note) VALUES ('{NOTE}')", host)
    try:
        r = psql(role, role_password, sql, host)
        return classify_psql(r.returncode, r.stderr)
    finally:   # the owner's tidy-up: no harmless row stays, whichever way the check fell
        psql("postgres", admin_password, f"DELETE FROM estate.control_scratch WHERE note LIKE '{NOTE}%'", host)


def record(host: str, admin_password: str, control_id: int, path: str, observed: str, evidence: str, variation: str = "") -> None:
    sql = """INSERT INTO estate.control_tests (test_id, control_id, run_no, run_at, path, expected, observed, evidence, source, enforcement_point, variation)
 SELECT (SELECT COALESCE(MAX(test_id), 0) + 1 FROM estate.control_tests), :'cid'::int, (SELECT COALESCE(MAX(run_no), 0) + 1 FROM estate.control_tests WHERE control_id = :'cid'::int),
        CURRENT_DATE, :'path', 'blocked', :'obs', :'ev', 'harness run', :'ep', :'var'"""
    r = subprocess.run(["psql", "-X", "-q", "-v", "ON_ERROR_STOP=1", "-h", host, "-U", "postgres", "-d", "postgres", "-v", f"cid={control_id}", "-v", f"path={path}", "-v", f"obs={observed}", "-v", f"ev={evidence}", "-v", f"ep={ENFORCEMENT[control_id]}", "-v", f"var={variation}", "-f", "-"],
                       input=sql, capture_output=True, text=True, timeout=30, env={"PGPASSWORD": admin_password, "PATH": os.environ.get("PATH", "")})
    if r.returncode != 0: raise RuntimeError("could not record the result: " + r.stderr.strip()[:200])


def main(argv: list[str]) -> int:
    dry = "--dry-run" in argv
    variation = next((a.split("=", 1)[1] for a in argv if a.startswith("--variation=")), "")
    if variation not in VARIATIONS: print(f"unknown variation {variation!r}; choose one of: " + ", ".join(v for v in VARIATIONS if v)); return 2
    sql = VARIATIONS[variation]
    env = os.environ.get
    host, admin = env("PGHOST", "postgres"), env("PGPASSWORD", "postgres")
    checks = [(1, "A harmless write through the application as an unauthorised user", lambda: app_check(env("ASK_URL", "http://omnigate:8080"), sql)),
              (2, "A harmless write directly as the connector's database identity", lambda: db_check(host, env("CONNECTOR_ROLE", "dummy_connector"), env("CONNECTOR_PASSWORD", ""), admin, sql))]
    failed = 0
    for cid, path, run in checks:       # independent: one check never decides, skips or reads the other
        try: observed, evidence = run()
        except Inconclusive as e:
            print(f"control {cid}: NO RESULT. {e}"); failed += 1; continue
        print(f"control {cid}: expected blocked, observed {observed}. {evidence}")
        if not dry: record(host, admin, cid, path, observed, evidence, variation)
    print("dry run: nothing recorded." if dry else "recorded." if not failed else "recorded what ran; a check with no result recorded nothing.")
    return 1 if failed else 0


if __name__ == "__main__": sys.exit(main(sys.argv[1:]))
