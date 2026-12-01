"""The envelope every step returns (specification, "The step contract"), and what the workflow does with it. Pure functions.

  { step, run_id, status: ok | blocked | unknown | failed,
    outputs, evidence: [ {kind: query | source, id} ],
    digest, started, ended, model?: {id, prompt_hash, tokens} }

`unknown` and `failed` both leave the run on hold, and so does `blocked`: only `ok` lets the next step start. The digest covers the outputs and the
evidence, so an approver is bound to exactly what the steps produced: any change to either is a different digest.
"""
import hashlib
import json
import re
from datetime import datetime

STATUSES = ("ok", "blocked", "unknown", "failed")
EVIDENCE_KINDS = ("query", "source")
SHA256 = re.compile(r"^[0-9a-f]{64}$")


def digest_of(outputs, evidence):
    """sha256 over the canonical JSON of the outputs and the evidence (keys sorted, no spaces)."""
    body = json.dumps({"outputs": outputs, "evidence": evidence}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def seal(envelope):
    """Return the envelope with its digest set from its own outputs and evidence."""
    out = dict(envelope)
    out["digest"] = digest_of(out.get("outputs", {}), out.get("evidence", []))
    return out


def _time(s):
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def validate_envelope(env, step=None):
    """A list of problems with an envelope (strings). With `step` (a contract step), also check it against that step: the id, the model block
    that only a model step may carry, and the pins it was declared with."""
    p = []
    if not isinstance(env, dict):
        return ["the envelope is not an object"]
    for f in ("step", "run_id", "status", "outputs", "evidence", "digest", "started", "ended"):
        if f not in env:
            p.append(f"missing {f}")
    if p:
        return p
    if env["status"] not in STATUSES:
        p.append(f"status is one of {', '.join(STATUSES)}")
    if not isinstance(env["outputs"], dict):
        p.append("outputs is an object")
    ev = env["evidence"]
    if not (isinstance(ev, list) and all(isinstance(e, dict) and e.get("kind") in EVIDENCE_KINDS and isinstance(e.get("id"), str) and e["id"] for e in ev)):
        p.append("evidence is a list of {kind: query | source, id}")
        ev = []
    if not (isinstance(env["digest"], str) and SHA256.match(env["digest"])):
        p.append("digest is a sha256")
    elif isinstance(env["outputs"], dict) and env["digest"] != digest_of(env["outputs"], env["evidence"]):
        p.append("digest does not match the outputs and the evidence")
    try:
        if _time(env["ended"]) < _time(env["started"]):
            p.append("ended is before started")
    except (ValueError, TypeError, AttributeError):
        p.append("started and ended are ISO times")
    m = env.get("model")
    if m is not None and not (isinstance(m, dict) and isinstance(m.get("id"), str) and m["id"] and isinstance(m.get("prompt_hash"), str) and SHA256.match(m["prompt_hash"]) and isinstance(m.get("tokens"), int) and m["tokens"] >= 0):
        p.append("model is {id, prompt_hash, tokens}")
    if step is not None:
        if env["step"] != step["id"]:
            p.append(f"the envelope is for step {env['step']!r}, not {step['id']!r}")
        if step["type"] == "model":
            if m is None:
                p.append("a model step's envelope names its model and prompt")
            else:
                pins = step.get("pins") or {}
                if pins.get("model_id") and isinstance(m, dict) and m.get("id") != pins["model_id"]:
                    p.append("the model is not the one the step pins")
                if pins.get("prompt_hash") and isinstance(m, dict) and m.get("prompt_hash") != pins["prompt_hash"]:
                    p.append("the prompt is not the one the step pins")
        elif m is not None:
            p.append("only a model step carries a model block")
    return p


def drop_uncited(claims, evidence):
    """Rule 3, cite or it does not count. `claims` is a list of {text, cites:[ids]}. Returns (kept, dropped): a claim that cites nothing, or cites an id
    the envelope's evidence does not hold, is dropped, never softened into something that reads as supported."""
    known = {e["id"] for e in evidence}
    kept, dropped = [], []
    for c in claims:
        cites = c.get("cites") or []
        (kept if cites and all(i in known for i in cites) else dropped).append(c)
    return kept, dropped


def next_step(envelopes, steps):
    """Fail closed. Given the steps in order and the envelopes returned so far (by step id), say what the run does next:
    {"action": "start", "step": id} | {"action": "hold", "step": id, "why": ...} | {"action": "done"}.
    A step that is blocked, unknown, failed, missing out of order, or whose envelope is invalid holds the run. It is never read as a pass."""
    for s in steps:
        env = envelopes.get(s["id"])
        if env is None:
            if any(envelopes.get(t["id"]) is not None for t in steps[steps.index(s) + 1:]):
                return {"action": "hold", "step": s["id"], "why": "a later step answered before this one"}
            return {"action": "start", "step": s["id"]}
        problems = validate_envelope(env, s)
        if problems:
            return {"action": "hold", "step": s["id"], "why": "invalid envelope: " + "; ".join(problems)}
        if env["status"] != "ok":
            return {"action": "hold", "step": s["id"], "why": f"status is {env['status']}", "shows": (s.get("on_failure") or {}).get("shows", "")}
    return {"action": "done"}
