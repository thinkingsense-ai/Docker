"""The cyber breach exposure workflow ("Cyber exposure: measures decision", Temporal). Same shape as the vulnerability exception:
facts (read where they live, through thinking sense) -> rules gate -> AI recommendation clamped to the allowed actions -> named approvers, bound to the exact payload ->
dry-run write-back -> decision record. The workflow only decides and waits; all I/O is in activities.py. Workflow id: cyber-<vendor_id>."""
import hashlib, json, os
from datetime import timedelta
from temporalio import workflow
with workflow.unsafe.imports_passed_through():
    import activities as A, cyber_rules as rules
    from cyber_rules import ESCALATE

APPROVAL_TIMEOUT = timedelta(minutes=int(os.environ.get("APPROVAL_TIMEOUT_MINUTES", "2880")))      # 48 h
RETRY = {"start_to_close_timeout": timedelta(seconds=120)}


def summarize(facts):
    """The few facts a person needs on the approval card."""
    v = facts["vendor"]; p = (facts.get("platforms") or [{}])[0]
    accts = facts.get("accounts", [])
    no_mfa = [a["account_name"] for a in accts if a["account_type"] == "interactive" and not rules.truthy(a.get("mfa_required"))]
    open_svc = [a["account_name"] for a in accts if a["account_type"] == "service" and a.get("auth_method") == "password" and not a.get("network_policy")]
    exp = [e["account_name"] for e in facts.get("exposures", []) if e.get("status") == "unresolved"]
    return {"vendor": v["name"], "vendor_tier": v["tier"], "vendor_last_assessed": v["last_assessed"], "platform": p.get("name"), "holds_customer_data": p.get("holds_customer_data"),
            "config_extract_at": p.get("config_extract_at"), "interactive_without_mfa": ", ".join(no_mfa) or "none", "service_accounts_open_to_any_address": ", ".join(open_svc) or "none",
            "exposed_credentials": ", ".join(exp) or "none", "failed_access_checks": sum(1 for c in facts.get("access_checks", []) if c.get("outcome") == "fail")}


def payload_hash(action):
    body = {k: action[k] for k in sorted(action) if k not in ("payload_hash", "approvers")}
    return hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()


@workflow.defn
class CyberMeasuresDecision:
    def __init__(self):
        self.state = {"stage": "starting"}; self.approvals = []; self.rejection = None; self.ignored = []; self.meta = {}

    def _st(self, **kw):
        self.state = dict(self.meta, **kw)

    @workflow.query
    def status(self) -> dict:
        return dict(self.state, approvals=list(self.approvals), rejection=self.rejection, ignored=list(self.ignored))

    @workflow.signal
    def approve(self, approver: str, payload_hash: str):
        if self.state.get("stage") != "awaiting_approval": return
        if payload_hash != self.state["payload_hash"]: self.ignored.append({"approver": approver, "why": "the hash does not match the current payload"}); return
        if not rules.may_approve(approver, [a["approver"] for a in self.approvals], self.state["gate"]):
            self.ignored.append({"approver": approver, "why": "not allowed to approve this item, or already counted"}); return
        self.approvals.append({"approver": approver, "at": workflow.now().isoformat()})

    @workflow.signal
    def reject(self, approver: str, reason: str):
        if self.state.get("stage") == "awaiting_approval" and approver and approver.lower() not in {x.lower() for x in self.state["gate"]["excluded_approvers"]}:
            self.rejection = {"approver": approver, "reason": reason, "at": workflow.now().isoformat()}

    @workflow.run
    async def run(self, vendor_id: int, meta: dict | None = None) -> dict:
        wid = workflow.info().workflow_id
        self.meta = {k: v for k, v in (meta or {}).items() if k in ("initiator", "queryId") and isinstance(v, str)}
        initiator = self.meta.get("initiator", "")
        self._st(stage="facts")
        facts = await workflow.execute_activity(A.cyber_gather_facts, vendor_id, **RETRY)
        self._st(stage="rules", facts_summary=summarize(facts))
        gate = await workflow.execute_activity(A.cyber_rules_gate, args=[facts, initiator], **RETRY)
        self._st(stage="recommendation", facts_summary=summarize(facts), gate=gate)
        rec = await workflow.execute_activity(A.cyber_recommend, args=[facts, gate], **RETRY)
        record = {"decision_id": wid, "vendor_id": vendor_id, "definition": "cyber-measures-decision", "facts": facts, "rules": gate, "recommendation": rec, "started_at": workflow.now().isoformat()}
        if rec["recommendation"] == ESCALATE:
            self._st(stage="escalated", recommendation=rec, gate=gate, facts_summary=summarize(facts))
            record.update(outcome="escalated to a person", action=None, approvals=[])
            await workflow.execute_activity(A.record_decision, record, **RETRY); return {"outcome": record["outcome"]}
        p = (facts.get("platforms") or [{}])[0]
        action = {"type": rec["recommendation"], "system": "grc", "vendor_id": vendor_id, "platform_id": int(p.get("platform_id") or 0), "platform": p.get("name"),
                  "rationale": rec.get("rationale") or rules.rationale(facts, gate), "idempotency_key": wid}
        action["payload_hash"] = payload_hash(action)
        self._st(stage="awaiting_approval", payload_hash=action["payload_hash"], action=action, recommendation=rec, gate=gate, approvals_required=gate["approvals_required"], facts_summary=summarize(facts))
        try:
            await workflow.wait_condition(lambda: self.rejection is not None or len(self.approvals) >= gate["approvals_required"], timeout=APPROVAL_TIMEOUT)
        except TimeoutError:
            self.state["stage"] = "expired"; record.update(outcome="no decision before the deadline: escalated", action=action, approvals=self.approvals)
            await workflow.execute_activity(A.record_decision, record, **RETRY); return {"outcome": record["outcome"]}
        if self.rejection:
            self.state["stage"] = "rejected"; record.update(outcome="rejected by %s" % self.rejection["approver"], action=action, approvals=self.approvals, rejection=self.rejection)
            await workflow.execute_activity(A.record_decision, record, **RETRY); return {"outcome": record["outcome"]}
        self.state["stage"] = "writing_back"
        action["approvers"] = [a["approver"] for a in self.approvals]
        result = await workflow.execute_activity(A.cyber_write_back, action, **RETRY)
        self.state["stage"] = "done"; self.state["write_back"] = result
        record.update(outcome="%s approved by %s: %s" % (action["type"], ", ".join(action["approvers"]), result["mode"]), action=action, approvals=self.approvals, write_back=result, ignored_signals=self.ignored)
        await workflow.execute_activity(A.record_decision, record, **RETRY)
        return {"outcome": record["outcome"], "write_back": result}
