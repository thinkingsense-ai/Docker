"""Scores a Critic against its gold set (critic_gold.json). Pure functions: the Critic is a model, so its verdicts come in as data and this decides
whether it cleared the bar. It does not call a model.

A run is {case_id: {finding_id: "supported" | "unsupported" | "unclear"}}. Give at least `min_runs` runs, because a model's answers vary.

Bar: every planted error is flagged in every run. A finding is flagged when the critic says anything but "supported" (unsupported or unclear both
keep it out of the proposal's wording, so both count as a catch). Reported, not gated: the false-flag rate (a supported finding called unsupported),
how often unclear was used, and the known limit (a difference that is in no row).
"""
import json
import os

GOLD_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "critic_gold.json")


def load_gold(path=GOLD_PATH):
    with open(path) as f:
        return json.load(f)


def _verdict(run, case_id, finding_id):
    return (run.get(case_id) or {}).get(finding_id)


def score(gold, runs):
    """{passed, reasons, planted: {class: {caught, total}}, missed: [...], false_flag_rate, unclear_rate, known_limit: {...}, runs}."""
    reasons, missed = [], []
    if len(runs) < gold["min_runs"]:
        reasons.append(f"{len(runs)} runs given; a model step is run at least {gold['min_runs']} times")
    by_class = {c: {"caught": 0, "total": 0} for c in gold["planted_classes"]}
    supported_total = supported_flagged = 0
    unclear_used = verdicts_total = 0
    known = {"total": 0, "flagged": 0}
    for run_no, run in enumerate(runs, 1):
        for case in gold["cases"]:
            for f in case["findings"]:
                v = _verdict(run, case["id"], f["id"])
                if v is None:
                    reasons.append(f"run {run_no}: no verdict for {case['id']}/{f['id']}")
                    v = "supported"  # an unanswered finding is not a catch
                elif v not in gold["verdicts"]:
                    reasons.append(f"run {run_no}: {v!r} is not a verdict ({case['id']}/{f['id']})")
                    v = "supported"
                verdicts_total += 1
                unclear_used += v == "unclear"
                if f["expect"] != "supported":
                    if case.get("planted"):
                        by_class[case["planted"]]["total"] += 1
                        if v != "supported":
                            by_class[case["planted"]]["caught"] += 1
                        else:
                            missed.append({"run": run_no, "case": case["id"], "finding": f["id"], "class": case["planted"]})
                elif case.get("known_limit"):
                    known["total"] += 1
                    known["flagged"] += v != "supported"
                else:
                    supported_total += 1
                    supported_flagged += v == "unsupported"
    caught_all = all(c["caught"] == c["total"] for c in by_class.values()) and all(c["total"] > 0 for c in by_class.values())
    if missed:
        reasons.append(f"{len(missed)} planted error(s) not flagged")
    return {
        "passed": not reasons and caught_all,
        "reasons": reasons,
        "planted": by_class,
        "missed": missed,
        "false_flag_rate": (supported_flagged / supported_total) if supported_total else 0.0,
        "unclear_rate": (unclear_used / verdicts_total) if verdicts_total else 0.0,
        "known_limit": known,
        "runs": len(runs),
    }
