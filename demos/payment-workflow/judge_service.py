"""The Judge as a small read-only check (specification: "What we still need from Kumar", ask 1). `GET /check?case=<case id>` recomputes, from the sources alone, whether each
claimed grade holds and whether the exposure rating and the other gate rules pass, and answers pass or block with the rules that failed. It reads through the governed
query path (rca_facts) and writes nothing. No model.

Today the case page calls it and shows the verdict as advice. The shape is the one the Server would call if a swarm could hold a registered check: a case in, pass or block and reasons out.

  JUDGE_TOKEN   bearer token every route but /health requires (the service refuses to start without one: it answers about a case's evidence)
  JUDGE_PORT    default 8096
"""
import json, os, re, sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import rca_facts, rca_judge, rca_rules

CASE = re.compile(r"^[a-z0-9-]{1,40}$")


def check(case_id, gather=None, query=None):
    """The verdict for one case. `gather` and `query` are replaceable so the rules can be tested without a Server."""
    if not CASE.match(case_id or ""):
        raise ValueError("case is a short lower-case id")
    q = query or rca_facts.query
    claims = q("SELECT claim_id FROM %s WHERE case_id = '%s' ORDER BY claim_id" % (rca_facts.T("claims"), case_id))
    if not claims:
        return {"case_id": case_id, "known": False, "verdict": "unknown", "reasons": ["no claim is recorded for this case"]}
    facts = (gather or rca_facts.gather)(int(claims[0]["claim_id"]))
    g = rca_rules.gate(facts)
    audit = rca_judge.audit(facts["links"]) if facts.get("links") is not None else None
    s = rca_judge.summary(audit) if audit is not None else None
    return {
        "case_id": case_id, "known": True, "claim_id": int(claims[0]["claim_id"]), "claim": facts["claim"].get("claim"),
        "verdict": "block" if g["blocks"] else "pass",
        "reasons": g["blocks"], "notes": g["notes"], "allowed_actions": g["allowed_actions"],
        "approvals_required": g["approvals_required"],
        "checks": [{"rule": c["rule"], "ok": c["ok"], "detail": c["detail"]} for c in g["checks"]],
        "links": [{"link_id": r["link_id"], "layer": r["layer"], "who": r.get("who"), "claimed": r["claimed"], "judged": r["judged"], "kind": r["kind"], "ok": r["ok"], "why": r["why"]}
                  for r in (audit or [])],
        "audited": s["audited"] if s else 0, "overstated": s["overstated"] if s else 0,
        "exposure": g.get("exposure"),
    }


def case_in(body, query=None):
    """The one case a rules-check request is about: a known case id that appears in the proposal or its case. None when none or several do (the answer is then a block)."""
    q = query or rca_facts.query
    known = [r["case_id"] for r in q("SELECT DISTINCT case_id FROM %s" % rca_facts.T("claims"))]
    text = json.dumps(body)
    found = sorted({c for c in known if CASE.match(c or "") and re.search(r"(?<![a-z0-9-])%s(?![a-z0-9-])" % re.escape(c), text)})
    return found[0] if len(found) == 1 else None


def rules_check(body, gather=None, query=None):
    """The registered rules check (`thinkingsense.rules-check.v1`, Server 0.10.28): the proposal and its case come in, pass or block with reasons, a rating and the approvals it needs go out.
    A request that names no case, or more than one, is a block: the Judge cannot say a proposal holds when it cannot tell what it rests on."""
    if body.get("format") != "thinkingsense.rules-check.v1":
        return {"verdict": "block", "reasons": ["the request is not a thinkingsense.rules-check.v1 request"]}
    case_id = case_in(body, query)
    if not case_id:
        return {"verdict": "block", "reasons": ["the proposal does not name exactly one known case, so its evidence cannot be checked"]}
    r = check(case_id, gather, query)
    if r["verdict"] != "pass":
        return {"verdict": "block", "reasons": r["reasons"] or ["the evidence could not be checked"], "case_id": case_id}
    out = {"verdict": "pass", "reasons": [], "case_id": case_id, "requiredApprovals": max(1, int(r.get("approvals_required") or 1))}
    if r.get("exposure"):
        out["rating"] = r["exposure"]["level"]
    return out


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, obj):
        b = json.dumps(obj).encode()
        self.send_response(code); self.send_header("Content-Type", "application/json"); self.send_header("Content-Length", str(len(b))); self.end_headers(); self.wfile.write(b)

    def do_POST(self):
        u = urlparse(self.path)
        if self.headers.get("Authorization") != "Bearer " + os.environ["JUDGE_TOKEN"]:
            return self.send(401, {"error": "unauthorised"})
        if u.path != "/check":
            return self.send(404, {"error": "not_found"})
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length", "0")), 2_000_000)) or b"{}")
            return self.send(200, rules_check(body))
        except ValueError:
            return self.send(400, {"error": "a JSON body is required"})
        except Exception as e:                       # fail closed: an unreadable case is a block, never a pass
            return self.send(200, {"verdict": "block", "reasons": ["the evidence could not be read: %s" % str(e)[:200]]})

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/health":
            return self.send(200, {"ok": True})
        if self.headers.get("Authorization") != "Bearer " + os.environ["JUDGE_TOKEN"]:
            return self.send(401, {"error": "unauthorised"})
        if u.path != "/check":
            return self.send(404, {"error": "not_found"})
        try:
            return self.send(200, check((parse_qs(u.query).get("case") or [""])[0]))
        except ValueError as e:
            return self.send(400, {"error": str(e)})
        except Exception as e:                       # the Server unreachable or a statement refused: say so, never a pass
            return self.send(502, {"error": "the evidence could not be read: %s" % str(e)[:200]})


def main():
    tok = os.environ.get("JUDGE_TOKEN", "")
    if len(tok) < 16:
        sys.exit("JUDGE_TOKEN is required (16 characters or more)")
    ThreadingHTTPServer(("0.0.0.0", int(os.environ.get("JUDGE_PORT", "8096"))), Handler).serve_forever()


if __name__ == "__main__":
    main()
