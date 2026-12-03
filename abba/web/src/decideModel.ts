// The phone decision (spec UC7, section 6): a short list of what waits for a person, then one decision screen. Pure; no fetch.
// It only chooses and shortens what the Server already said: the Server decides who may do what, and every refusal is its own. Full evidence and the record stay on the case page.
import type { CaseItem } from './caseModel'
import { actionsFor, approvalsLine, blockWords, checkLine, isOpen, payloadRows, statusWord, actionTitle, type ActionChoice, type DecisionAction, type DecisionProposal } from './decisionModel'

export const FACT_LIMIT = 3
export const WHY_LIMIT = 220
const cut = (s: string, n: number) => (s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s)

/** The cases that wait for a person, newest first. */
export function waitingCases(cases: CaseItem[]): CaseItem[] {
  return cases.filter((c) => c.stage === 'needs_person').sort((a, b) => (b.updated_at ?? 0) - (a.updated_at ?? 0))
}

export interface Compact { id: string; title: string; status: string; why: string; facts: Array<[string, string]>; moreFacts: number; checks: Array<{ ok: boolean; text: string }>; vetoed: boolean; approvals: string; dryRun: boolean; blocked: string; primary: ActionChoice[]; more: ActionChoice[] }

const PRIMARY: DecisionAction[] = ['approve', 'hold', 'release', 'send-back']

/** One proposal as the phone shows it: the first few facts, every check (a veto is never hidden), the approvals so far, and the buttons split into the three a person usually needs and the rest. */
export function compact(p: DecisionProposal): Compact {
  const rows = payloadRows(p.payload)
  const checks = (p.checks ?? []).map(checkLine)
  const acts = actionsFor(p)
  const approve = acts.find((a) => a.action === 'approve')
  return {
    id: p.id, title: actionTitle(p), status: statusWord(p.status), why: cut(p.reason ?? '', WHY_LIMIT),
    facts: rows.slice(0, FACT_LIMIT).map(([k, v]) => [k, cut(v, 120)] as [string, string]), moreFacts: Math.max(0, rows.length - FACT_LIMIT),
    checks, vetoed: checks.some((c) => !c.ok), approvals: approvalsLine(p), dryRun: p.dryRun === true || p.dryRun === 'true',
    blocked: approve && !approve.enabled ? approve.why || blockWords(p.approvalBlock) : '',
    primary: acts.filter((a) => PRIMARY.includes(a.action)), more: acts.filter((a) => !PRIMARY.includes(a.action)),
  }
}

/** The proposals of a case a person can still act on. */
export const openProposals = (ps: DecisionProposal[]): DecisionProposal[] => ps.filter(isOpen)

/** "2 of 3", for the one decision screen. */
export const position = (i: number, n: number) => `${Math.min(i + 1, n)} of ${n}`
