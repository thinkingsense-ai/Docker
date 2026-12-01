"""The step contract for an ABBA workflow (the product specification: "The step contract", "Principles" and "Gates, approvals and the record").

Pure functions, no I/O, no model, no Server. `validate_definition(defn)` returns a list of `Violation`s; an empty list means the workflow may load.

A definition is {id, name, version, status: draft|ready, shipped, steps:[step]}. A step is
  id, name, type            type is model | rules | person
  identity                  {kind: run_owner | service | person, name?}  never an admin token for facts
  receives                  {from: <previous step id> | "trigger", schema}  what it accepts, and nothing else
  produces                  {schema, carries?, requires_evidence?}          its output schema; a model step must require evidence
  tools                     the closed list it may call (a model step with no tools says so with [])
  limits                    {tokens, queries, seconds, retries, on_exceed: "fail"}  exceeding one is a failure, never a truncation
  on_failure                {action: "hold", shows}                       always hold, never pass
  pins                      model: {model_id, prompt_hash}; rules: {rules_version}; person: {}
  test                      {gold_set, bar}
Optional: gate (a rules step that can block), effect (none | dry_run); on a person step refuses, approvals, rechecks_gate (the gate the workflow re-runs when the person acts).

The six rules the validator enforces (specification, "Principles"):
  1 hand off to the next step only      receives.from is the previous step and receives.schema is what it produced
  2 read as the owner                   a step that has tools acts as the run owner; no admin identity anywhere
  3 cite or it does not count           a model step's output requires evidence
  4 rules gate, models propose          a rules step with gate=true sits after the last model step, or the person step re-runs that gate (rechecks_gate)
  5 fail closed                         on_failure is hold, with words for what the case page shows
  6 nothing leaves the system           effect is none or dry_run; a live effect is refused in this release
"""
import re

TYPES = ("model", "rules", "person")
IDENTITIES = ("run_owner", "service", "person")
EFFECTS = ("none", "dry_run")
STATUSES = ("draft", "ready")
LIMIT_FIELDS = ("tokens", "queries", "seconds", "retries")
REFUSALS = ("initiator", "ai", "service", "stale_digest", "repeat")
REQUIRED = ("id", "name", "type", "identity", "receives", "produces", "tools", "limits", "on_failure", "pins", "test")
MAX_STEPS = 12
SLUG = re.compile(r"^[a-z][a-z0-9_-]{1,40}$")
SHA256 = re.compile(r"^[0-9a-f]{64}$")


class Violation:
    """One reason a definition or a step may not load. `where` is a step id or "definition"; `rule` is a short stable code."""

    def __init__(self, where, rule, message):
        self.where, self.rule, self.message = where, rule, message

    def __repr__(self):
        return f"Violation({self.where!r}, {self.rule!r}, {self.message!r})"

    def __str__(self):
        return f"{self.where}: {self.message} [{self.rule}]"

    def __eq__(self, other):
        return isinstance(other, Violation) and (self.where, self.rule) == (other.where, other.rule)

    def __hash__(self):
        return hash((self.where, self.rule))


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool)


def validate_step(step, ready=False, known_tools=None):
    """The checks that look at one step on its own. `ready` makes unset pins a violation; `known_tools` (a set) makes an unknown tool one."""
    out = []
    sid = step.get("id") if isinstance(step, dict) and isinstance(step.get("id"), str) else "?"

    def bad(rule, message):
        out.append(Violation(sid, rule, message))

    if not isinstance(step, dict):
        return [Violation("?", "not_an_object", "a step must be an object")]
    for f in REQUIRED:
        if f not in step:
            bad("missing_" + f, f"the step does not declare {f}")
    if out:
        return out  # the rest cannot be judged without every field
    if not SLUG.match(str(step["id"])):
        bad("bad_id", "id is a short lower-case slug")
    if not (isinstance(step["name"], str) and step["name"].strip()):
        bad("bad_name", "name is empty")
    t = step["type"]
    if t not in TYPES:
        bad("bad_type", f"type is one of {', '.join(TYPES)}")
        return out

    # identity (rule 2)
    ident = step["identity"] if isinstance(step["identity"], dict) else {}
    kind = ident.get("kind")
    if kind not in IDENTITIES:
        bad("bad_identity", f"identity.kind is one of {', '.join(IDENTITIES)}; an admin token is never an identity for facts")
    elif kind == "service" and not str(ident.get("name", "")).strip():
        bad("service_unnamed", "a service identity needs a name")
    if t == "person" and kind != "person":
        bad("person_identity", "a person step acts as a person; AI and service identities are refused")
    if t != "person" and kind == "person":
        bad("not_a_person_step", "only a person step may act as a person")
    tools = step["tools"]
    if not (isinstance(tools, list) and all(isinstance(x, str) and x for x in tools)):
        bad("bad_tools", "tools is a list of tool names ([] when it uses none)")
        tools = []
    elif len(set(tools)) != len(tools):
        bad("duplicate_tools", "a tool is listed twice")
    if tools and kind != "run_owner" and t != "person":
        bad("reads_as_owner", "a step that calls tools acts as the run owner, not a service")
    if known_tools is not None:
        for x in tools:
            if x not in known_tools:
                bad("unknown_tool", f"tool {x} is not in the closed list")
    if t == "rules" and tools:
        bad("rules_with_tools", "a rules step runs deterministic code and calls no tools")

    # receives / produces
    rc, pr = step["receives"], step["produces"]
    if not (isinstance(rc, dict) and isinstance(rc.get("from"), str) and rc["from"].strip() and isinstance(rc.get("schema"), str) and rc["schema"].strip()):
        bad("bad_receives", "receives is {from, schema}")
    if not (isinstance(pr, dict) and isinstance(pr.get("schema"), str) and pr["schema"].strip()):
        bad("bad_produces", "produces is {schema}")
    elif t == "model" and pr.get("requires_evidence") is not True:  # rule 3
        bad("model_without_evidence", "a model step's output must require evidence: an uncited claim is dropped")

    # limits
    lim = step["limits"]
    if not isinstance(lim, dict):
        bad("bad_limits", "limits is {tokens, queries, seconds, retries, on_exceed}")
    else:
        for f in LIMIT_FIELDS:
            if not (_is_int(lim.get(f)) and lim[f] >= 0):
                bad("bad_limit_" + f, f"limits.{f} is a whole number, zero or more")
        if lim.get("on_exceed") != "fail":
            bad("limit_truncates", "exceeding a limit is a failure, never a truncation: limits.on_exceed is fail")
        if t == "model" and _is_int(lim.get("tokens")) and _is_int(lim.get("seconds")) and (lim["tokens"] <= 0 or lim["seconds"] <= 0):
            bad("model_unbounded", "a model step has tokens and seconds above zero")
        if t != "model" and _is_int(lim.get("tokens")) and lim["tokens"] != 0:
            bad("tokens_without_model", "only a model step spends tokens")

    # failure (rule 5)
    of = step["on_failure"]
    if not (isinstance(of, dict) and of.get("action") == "hold"):
        bad("fail_open", "on_failure is hold: a failure never passes")
    elif not (isinstance(of.get("shows"), str) and of["shows"].strip()):
        bad("failure_silent", "on_failure says what the case page shows")

    # pins
    pins = step["pins"] if isinstance(step["pins"], dict) else None
    if pins is None:
        bad("bad_pins", "pins is an object")
    elif t == "model":
        if ready:
            if not (isinstance(pins.get("model_id"), str) and pins["model_id"].strip()):
                bad("model_unpinned", "a ready model step pins its model id")
            if not (isinstance(pins.get("prompt_hash"), str) and SHA256.match(pins["prompt_hash"])):
                bad("prompt_unpinned", "a ready model step pins its prompt hash (sha256)")
    elif t == "rules":
        if ready and not (isinstance(pins.get("rules_version"), str) and pins["rules_version"].strip()):
            bad("rules_unpinned", "a ready rules step pins its rules version")
    elif pins:
        bad("person_pins", "a person step has no pins")

    # test
    tst = step["test"]
    if not (isinstance(tst, dict) and isinstance(tst.get("gold_set"), str) and tst["gold_set"].strip() and isinstance(tst.get("bar"), str) and tst["bar"].strip()):
        bad("untested", "test names the gold set and the bar it must clear")

    # effect (rule 6)
    eff = step.get("effect", "none")
    if eff not in EFFECTS:
        bad("live_effect" if eff == "live" else "bad_effect", "nothing leaves the system in this release: effect is none or dry_run")

    # a person step's refusals and approvals
    if t == "person":
        missing = [r for r in REFUSALS if r not in (step.get("refuses") or [])]
        if missing:
            bad("refusals_missing", "a person step refuses " + ", ".join(missing))
        ap = step.get("approvals")
        if not (isinstance(ap, dict) and _is_int(ap.get("default")) and ap["default"] >= 1):
            bad("approvals_missing", "a person step says how many approvals it needs: approvals.default")
        elif ap.get("when_critical") is not None and not (_is_int(ap["when_critical"]) and ap["when_critical"] >= ap["default"]):
            bad("approvals_lowered", "a higher rating may raise the approvals needed, never lower them")
    elif step.get("gate") and t != "rules":
        bad("gate_not_rules", "only a rules step can be a gate")
    return out


def validate_definition(defn, known_tools=None):
    """Every violation that stops a workflow loading. [] means it may load."""
    out = []
    if not isinstance(defn, dict):
        return [Violation("definition", "not_an_object", "a workflow definition is an object")]
    for f in ("id", "name", "version", "status", "steps"):
        if f not in defn:
            out.append(Violation("definition", "missing_" + f, f"the definition does not declare {f}"))
    if out:
        return out
    if not SLUG.match(str(defn["id"])):
        out.append(Violation("definition", "bad_id", "id is a short lower-case slug"))
    if defn["status"] not in STATUSES:
        out.append(Violation("definition", "bad_status", f"status is one of {', '.join(STATUSES)}"))
    steps = defn["steps"]
    if not (isinstance(steps, list) and 2 <= len(steps) <= MAX_STEPS):
        out.append(Violation("definition", "step_count", f"a workflow has 2 to {MAX_STEPS} steps"))
        return out
    ready = defn["status"] == "ready"
    for s in steps:
        out.extend(validate_step(s, ready=ready, known_tools=known_tools))
    if any(v.rule.startswith("missing_") or v.rule == "not_an_object" for v in out):
        return out  # the chain cannot be read until every step is whole
    ids = [s["id"] for s in steps]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        out.append(Violation(dup, "duplicate_step", "two steps share an id"))

    # rule 1: hand off to the next step only
    prev_id, prev_schema = "trigger", None
    for s in steps:
        rc = s["receives"] if isinstance(s["receives"], dict) else {}
        if rc.get("from") != prev_id:
            out.append(Violation(s["id"], "skips_a_step", f"receives from {rc.get('from')!r}; it hands off to the next step only, so it receives from {prev_id!r}"))
        elif prev_schema is not None and rc.get("schema") != prev_schema:
            out.append(Violation(s["id"], "schema_mismatch", f"accepts {rc.get('schema')!r} but {prev_id!r} produces {prev_schema!r}"))
        prev_id = s["id"]
        pr = s["produces"] if isinstance(s["produces"], dict) else {}
        prev_schema = pr.get("schema")

    # rule 4: rules gate, models propose; and nothing is sent before a person has decided
    person_at = next((i for i, s in enumerate(steps) if s["type"] == "person"), None)
    if person_at is None:
        out.append(Violation("definition", "no_person", "a workflow ends in a decision by a person"))
    last_model = max((i for i, s in enumerate(steps) if s["type"] == "model"), default=None)
    if person_at is not None and last_model is not None:
        gate_ids = {s["id"] for s in steps if s["type"] == "rules" and s.get("gate") is True}
        gated = any(s["id"] in gate_ids for s in steps[last_model + 1:person_at])
        rechecked = steps[person_at].get("rechecks_gate") in gate_ids  # the workflow re-runs that gate itself when the person acts
        if last_model > person_at:
            out.append(Violation(steps[last_model]["id"], "model_after_decision", "a model step comes after the decision; models propose, a person decides"))
        elif not (gated or rechecked):
            out.append(Violation(steps[person_at]["id"], "no_gate", "a rules step with gate=true must sit between the last model step and the person, or the person step must name the gate it re-runs (rechecks_gate)"))
    if person_at is not None:
        for s in steps[:person_at]:
            if s.get("effect", "none") != "none":
                out.append(Violation(s["id"], "effect_before_decision", "a step that has an effect comes after the person's decision"))
    return out


def summary(defn, known_tools=None):
    """A one-line verdict for the case page and the loader's log."""
    v = validate_definition(defn, known_tools)
    return {"loadable": not v, "violations": [str(x) for x in v]}
