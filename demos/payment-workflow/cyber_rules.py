"""The rules gate for the cyber breach exposure workflow ("Cyber exposure: measures decision"). Pure functions, no I/O: a risk partner can read and test them.

The question: another firm reports that stolen credentials were used to reach customer data on a cloud data platform. We run platforms on a vendor; do our accounts
on them have the gap the attack went around? `gate(facts, initiator)` checks the conditions and says which actions are allowed and how many people must approve.

Actions: "contain_now" (require a second factor, add a network allow-list, rotate the old and exposed credentials, review sign-in logs, and mark the vendor assessment
review required), "review" (no containment condition holds, but evidence is missing or a check failed: bring the vendor assessment forward), "escalate" (a person
investigates; nothing is written). The AI only ever chooses among the allowed actions.
The numbers below are DEMO POLICY CONSTANTS: a real deployment takes them from its own policy."""
from datetime import date

CONTAIN, REVIEW, ESCALATE = "contain_now", "review", "escalate"
AGENT_ACTORS = {"treasury-agent", "policy-auto", "ai", "claude"}        # the AI and automation never approve
MAX_SERVICE_CREDENTIAL_DAYS = 90        # a service account's password or key must have been rotated within this many days
ACTION_HELP = {CONTAIN: "require a second factor, add a network allow-list, rotate the old and exposed credentials, review sign-in logs, and mark the vendor assessment review required",
               REVIEW: "no containment condition holds; bring the vendor assessment forward and collect the missing evidence",
               ESCALATE: "a person investigates; nothing is written"}


def to_date(x):
    if x in (None, ""): return None
    if isinstance(x, date): return x
    return date.fromisoformat(str(x)[:10])


def truthy(x):
    return x is True or str(x).strip().lower() in ("1", "true", "t", "yes")


def _names(rows, key="account_name"):
    return ", ".join(r[key] for r in rows)


def checks(facts, today=None):
    """The six rules, in the order a person reads them. Each is {"rule", "passed", "detail", "advisory"}. An advisory rule informs but never blocks."""
    today = to_date(today) or date.today()
    platforms = [p for p in facts.get("platforms", []) if p.get("config_extract") != "not a third-party cloud platform"]
    out = []
    if not platforms:
        out.append({"rule": "We run a data platform on this vendor", "passed": False, "advisory": False, "detail": "no data platform of ours runs on %s: not applicable" % (facts.get("vendor") or {}).get("name", "this vendor")})
        return out
    out.append({"rule": "We run a data platform on this vendor", "passed": True, "advisory": False,
                "detail": "; ".join("Platform %s: %s" % (p["platform_id"], p["name"]) for p in platforms)})
    unknown = [p for p in platforms if p.get("config_extract") != "configuration extract imported"]
    if unknown:
        out.append({"rule": "We hold a configuration extract for every platform", "passed": False, "advisory": True,
                    "detail": "no extract, so its accounts cannot be checked: %s" % "; ".join(p["name"] for p in unknown)})
    if len(unknown) == len(platforms):
        return out                      # nothing was read: the account rules are not run, so an unread platform never reads as a clean one
    accts = facts.get("accounts", [])
    no_mfa = [a for a in accts if a["account_type"] == "interactive" and not truthy(a.get("mfa_required"))]
    out.append({"rule": "Every interactive account requires a second factor", "passed": not no_mfa, "advisory": False,
                "detail": "%d interactive account%s without MFA: %s" % (len(no_mfa), "" if len(no_mfa) == 1 else "s", _names(no_mfa)) if no_mfa else "all interactive accounts require MFA"})
    open_svc = [a for a in accts if a["account_type"] == "service" and a.get("auth_method") == "password" and not a.get("network_policy")]
    out.append({"rule": "Every password-based service account is limited to allow-listed addresses", "passed": not open_svc, "advisory": False,
                "detail": "%d service account%s can sign in from any address; the first is %s" % (len(open_svc), "" if len(open_svc) == 1 else "s", open_svc[0]["account_name"]) if open_svc else "every password-based service account has an allow-list"})
    old = sorted([(a, (today - to_date(a["credential_last_rotated"])).days) for a in accts if a["account_type"] == "service" and to_date(a.get("credential_last_rotated"))], key=lambda x: -x[1])
    old = [(a, d) for a, d in old if d > MAX_SERVICE_CREDENTIAL_DAYS]
    out.append({"rule": "No service credential is older than %d days" % MAX_SERVICE_CREDENTIAL_DAYS, "passed": not old, "advisory": False,
                "detail": "%d older than %d days; the oldest is %s, %d days" % (len(old), MAX_SERVICE_CREDENTIAL_DAYS, old[0][0]["account_name"], old[0][1]) if old else "all service credentials are within %d days" % MAX_SERVICE_CREDENTIAL_DAYS})
    exp = [e for e in facts.get("exposures", []) if e.get("status") == "unresolved"]
    out.append({"rule": "No credential for the platform is in an exposure feed", "passed": not exp, "advisory": False,
                "detail": "%d credential%s seen in a feed: %s, first seen %s" % (len(exp), "" if len(exp) == 1 else "s", exp[0]["account_name"], str(exp[0]["first_seen"])[:10]) if exp else "no unresolved exposure"})
    failed = [c for c in facts.get("access_checks", []) if c.get("outcome") == "fail"]
    out.append({"rule": "The access checks passed", "passed": not failed, "advisory": True,
                "detail": "%d access check%s failed" % (len(failed), "" if len(failed) == 1 else "s") if failed else "every recorded access check passed"})
    return out


def gate(facts, initiator="", today=None):
    rows = checks(facts, today)
    applicable = rows[0]["passed"]
    blocks = ["%s: %s" % (r["rule"], r["detail"]) for r in rows if not r["passed"] and not r["advisory"] and r is not rows[0]]
    advisories = ["Advisory, does not block on its own: %s: %s" % (r["rule"], r["detail"]) for r in rows if not r["passed"] and r["advisory"]]
    notes = ["%s: %s" % (r["rule"], r["detail"]) for r in rows if r["passed"]]
    customer = any(truthy(p.get("holds_customer_data")) for p in facts.get("platforms", []))
    if not applicable: allowed = [ESCALATE]
    elif blocks: allowed = [CONTAIN, ESCALATE]
    else: allowed = [REVIEW, ESCALATE]
    if customer: notes.append("a platform holds customer data: two different approvers are required")
    return {"checks": rows, "allowed_actions": allowed, "action_help": ACTION_HELP, "approvals_required": 2 if customer else 1,
            "blocks": blocks + advisories if applicable else [rows[0]["detail"]], "notes": notes,
            "excluded_approvers": sorted(({initiator} if initiator else set()) | AGENT_ACTORS)}


def may_approve(approver, already, gate_result):
    a = (approver or "").strip().lower()
    return bool(a) and a not in {x.lower() for x in gate_result["excluded_approvers"]} and a not in {x.lower() for x in already}


def rationale(facts, gate_result, today=None):
    """One plain sentence for the write-back, built from the facts alone (used when no model is configured, and checked against the model's choice)."""
    accts = facts.get("accounts", [])
    exp = [e["account_name"] for e in facts.get("exposures", []) if e.get("status") == "unresolved"]
    reach = {r["account_name"] for r in facts.get("reach", [])}
    weak = [a["account_name"] for a in accts if a["account_name"] in reach and not truthy(a.get("mfa_required")) and not a.get("network_policy")]
    parts = []
    if exp: parts.append("An exposed credential (%s) is unresolved" % ", ".join(exp))
    if weak: parts.append("an account (%s) that can reach customer personal data has neither a second factor nor an allow-list" % ", ".join(sorted(set(weak) & set(exp)) or weak[:1]))
    if parts: return (", and ".join(parts)) + "."
    return gate_result["blocks"][0] if gate_result["blocks"] else "No containment condition holds."
