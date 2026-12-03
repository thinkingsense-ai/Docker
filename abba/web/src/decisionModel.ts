// The decision on a case's proposal, in words a person reads. Pure; no fetch. The Server decides who may do what (the grant, who made the proposal, the hash, the rating's approvals,
// a rules-check veto); this module only turns what it said into labels and a list of the buttons it allows.
export type DecisionAction = 'approve' | 'reject' | 'hold' | 'release' | 'send-back' | 'require-approvals'

export interface RulesCheck { check?: string; verdict?: string; reasons?: string; rating?: string; requiredApprovals?: string; when?: string; at?: number }
export interface DecisionProposal {
  id: string; agentName?: string; tool?: string; actionLabel?: string; actionClass?: string; status?: string; payload?: unknown; payloadHash?: string; revision?: number
  dryRun?: boolean | string; reason?: string; requiredApprovals?: number; approvers?: string[]; approvedBy?: string[]; checks?: RulesCheck[]; result?: string | null
  canApprove?: boolean; approvalBlock?: string; canReject?: boolean; canHold?: boolean; canRelease?: boolean; canSendBack?: boolean; canRaiseApprovals?: boolean
  escalated?: boolean; escalatedTo?: string[]; expiresAt?: number | null
}

const BLOCK_WORDS: Record<string, string> = {
  missing_grant: 'You do not have the approve grant.',
  owner_cannot_approve: 'You made, or helped make, this proposal, so someone else has to approve it.',
  initiator_cannot_approve: 'You started this, so someone else has to approve it.',
  already_approved: 'You have already approved this revision.',
  not_an_approver: 'You are not one of the people named to approve this kind of action.',
  non_human_identity: 'An agent or a service account cannot approve.',
  on_hold: 'It is on hold. Release it first.',
  sent_back: 'It was sent back to its owner, who has to change it.',
  blocked: 'A rules check vetoed it. No approval can carry it out.',
  expired: 'It expired before it was approved.',
  payload_hash_mismatch: 'It changed after you opened it. Reload and read it again.',
  not_awaiting_approval: 'It is not waiting for approval any more.',
  stale_revision: 'It was edited after you opened it. Reload and read it again.',
}
export const blockWords = (code?: string | null): string => (code ? BLOCK_WORDS[code] ?? code.replace(/_/g, ' ') + '.' : '')

const STATUS_WORDS: Record<string, string> = {
  pending: 'Waiting for approval', approved: 'Approved', executing: 'Carrying out', executed: 'Done', failed: 'Failed', rejected: 'Rejected', expired: 'Expired',
  held: 'On hold', sent_back: 'Sent back', blocked: 'Blocked by a rules check',
}
export const statusWord = (s?: string): string => (s ? STATUS_WORDS[s.toLowerCase()] ?? s.replace(/_/g, ' ') : '')
export const isOpen = (p: DecisionProposal): boolean => ['pending', 'held', 'sent_back'].includes((p.status ?? '').toLowerCase())

/** "1 of 2 approvals so far: bob." */
export function approvalsLine(p: DecisionProposal): string {
  const need = Math.max(1, p.requiredApprovals ?? 1), by = p.approvedBy ?? []
  const word = need === 1 ? 'approval' : 'approvals'
  return by.length ? `${by.length} of ${need} ${word} so far: ${by.join(', ')}.` : `${need} ${word} needed; none yet.`
}

/** What the rules check said, one line. A veto is never softened; an unreadable verdict reads as not passed. */
export function checkLine(c: RulesCheck): { text: string; ok: boolean } {
  const ok = (c.verdict ?? '').toLowerCase() === 'pass'
  const who = c.check || 'A rules check'
  const bits: string[] = []
  if (c.rating) bits.push(`rating ${c.rating}`)
  if (c.requiredApprovals && c.requiredApprovals !== 'null') bits.push(`asks for ${c.requiredApprovals} approval${c.requiredApprovals === '1' ? '' : 's'}`)
  if (!ok && c.reasons) bits.push(c.reasons)
  return { ok, text: `${who}: ${ok ? 'passed' : (c.verdict ?? 'no verdict') === 'block' ? 'blocked it' : 'did not pass'}${bits.length ? ' (' + bits.join('; ') + ')' : ''}.` }
}

/** Every check, one line each. The Server repeats a check once per retry, so identical lines collapse into one that says how many times it was reported; a veto is never dropped. */
export function checkLines(cs: RulesCheck[] | undefined): Array<{ text: string; ok: boolean }> {
  const seen = new Map<string, { text: string; ok: boolean; n: number }>()
  for (const c of cs ?? []) { const l = checkLine(c); const k = (l.ok ? 'p|' : 'v|') + l.text; const e = seen.get(k); if (e) e.n++; else seen.set(k, { ...l, n: 1 }) }
  return [...seen.values()].map(({ text, ok, n }) => ({ ok, text: n > 1 ? `${text} Reported ${n} times.` : text }))
}

export interface ActionChoice { action: DecisionAction; label: string; reason: 'required' | 'optional' | 'none'; tone: 'primary' | 'plain' | 'danger'; enabled: boolean; why: string }

/** The buttons for one proposal, in the order a person reads them. Each carries whether the Server allows it now and, when it does not, the Server's own reason in words. */
export function actionsFor(p: DecisionProposal): ActionChoice[] {
  if (!isOpen(p)) return []
  const status = (p.status ?? '').toLowerCase()
  const out: ActionChoice[] = []
  out.push({ action: 'approve', label: 'Approve', reason: 'optional', tone: 'primary', enabled: p.canApprove === true, why: p.canApprove ? '' : blockWords(p.approvalBlock) || 'The Server did not allow it.' })
  if (status === 'held') out.push({ action: 'release', label: 'Release', reason: 'optional', tone: 'plain', enabled: p.canRelease === true, why: p.canRelease ? '' : 'Only a person who may approve this can release it.' })
  else out.push({ action: 'hold', label: 'Hold', reason: 'required', tone: 'plain', enabled: p.canHold === true, why: p.canHold ? '' : 'Only a person who may approve this can hold it, while it waits.' })
  out.push({ action: 'send-back', label: 'Send back', reason: 'required', tone: 'plain', enabled: p.canSendBack === true, why: p.canSendBack ? '' : 'Only a person who may approve this can send it back.' })
  out.push({ action: 'reject', label: 'Reject', reason: 'required', tone: 'danger', enabled: p.canReject === true, why: p.canReject ? '' : 'Only its owner, or a person who may approve it, can reject it.' })
  out.push({ action: 'require-approvals', label: 'Ask for one more approval', reason: 'optional', tone: 'plain', enabled: p.canRaiseApprovals === true, why: p.canRaiseApprovals ? '' : 'It cannot take more approvals, or you may not ask.' })
  return out
}
export const raisedTo = (p: DecisionProposal): number => Math.min(10, Math.max(2, (p.requiredApprovals ?? 1) + 1))

/** The body for one action, exactly as the layer takes it. */
export function bodyFor(p: DecisionProposal, a: DecisionAction, text: string): Record<string, unknown> {
  const t = text.trim()
  switch (a) {
    case 'approve': return { payloadHash: p.payloadHash ?? '', ...(t ? { note: t } : {}) }
    case 'release': return t ? { note: t } : {}
    case 'require-approvals': return { requiredApprovals: raisedTo(p), ...(t ? { reason: t } : {}) }
    default: return { reason: t }
  }
}

/** A short statement of what is being decided, for the card's heading. */
export function actionTitle(p: DecisionProposal): string {
  return p.actionLabel || p.tool || 'Proposed action'
}

/** One line per field of the payload a person would read before approving. Long values are cut; nothing is interpreted. */
export function payloadRows(payload: unknown): Array<[string, string]> {
  if (!payload || typeof payload !== 'object' || Array.isArray(payload)) return payload == null ? [] : [['payload', cut(JSON.stringify(payload))]]
  return Object.entries(payload as Record<string, unknown>).slice(0, 20).map(([k, v]) => [k, typeof v === 'string' ? cut(v) : cut(JSON.stringify(v))])
}
const cut = (s: string | undefined): string => ((s ?? '').length > 400 ? (s ?? '').slice(0, 400) + ' …' : s ?? '')
