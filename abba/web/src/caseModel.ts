// The case page's model: what the layer's case read model (addons/thinking-layer/cases.py) says, in words a person reads. Pure; no fetch.
export type StepState = 'waiting' | 'working' | 'handed_over' | 'done' | 'stopped' | 'failed' | 'blocked' | 'held' | 'sent_back' | 'proposed' | 'needs_person' | 'decided' | 'passed' | 'unavailable' | 'ready' | 'recording' | 'missing'
export type RunState = 'working' | 'waiting' | 'waiting_for_person' | 'on_hold' | 'stopped' | 'done'
export interface CaseStep { id: string; name: string; type: 'model' | 'rules' | 'person'; role: string | null; state: StepState; detail: string; agent?: string; advisory?: boolean }
export interface CaseFinding { seq: number; at: number | null; agent: string; outcome: string; handed_to: string | null; refused?: string | null; text: string; run_id: string | null; from_outside: boolean }
export interface JudgeCheck { rule: string; ok: boolean; detail: string }
export interface JudgeLink { link_id: number; layer: string; who: string | null; claimed: string; judged: string; kind: string; ok: boolean; why: string }
export interface Judge {
  available: boolean; why?: string; known?: boolean; verdict?: 'pass' | 'block' | 'unknown'; reasons?: string[]; notes?: string[]; allowed_actions?: string[]
  checks?: JudgeCheck[]; links?: JudgeLink[]; audited?: number; overstated?: number; claim?: string | null; case_id?: string
}
export interface Proposal { id?: string; status?: string; tool?: string; reason?: string; dryRun?: string; payloadHash?: string; tier?: string; [k: string]: unknown }
export interface RecordEntry { seq: number; at: number | null; agent: string; kind: string; summary: string; run_id: string | null; from_outside: boolean }
export interface CaseView {
  id: string; title: string; status: string; owner: string; keys: string[]; case_ids: string[]; opened_at: number | null; updated_at: number | null; from_outside: boolean
  run_state: RunState; held_at: string | null
  swarm: { id: string; name: string; status: string; limits?: Record<string, number>; today?: Record<string, number> } | null
  steps: CaseStep[]; findings: CaseFinding[]; checks: { judge: Judge | null }; decision: { proposals: Proposal[]; awaiting: Proposal[] }; record: RecordEntry[]
}
export interface CaseItem { id: string; title: string; owner?: string | null; status: string; updated_at: number | null; opened_at: number | null; agents: string[]; entries: number; waiting: number; stage: 'working' | 'needs_person' | 'closed' }

export type Tone = 'quiet' | 'now' | 'ok' | 'warn' | 'bad'
export const STATE_WORDS: Record<StepState, string> = {
  waiting: 'not yet', working: 'working', handed_over: 'handed over', done: 'done', stopped: 'stopped', failed: 'on hold', blocked: 'blocked', held: 'held', sent_back: 'sent back', proposed: 'proposed',
  needs_person: 'needs a person', decided: 'decided', passed: 'passed', unavailable: 'not available', ready: 'recorded', recording: 'recording', missing: 'no agent',
}
export const stateWord = (s: StepState) => STATE_WORDS[s] ?? s
export function tone(s: StepState): Tone {
  if (s === 'working' || s === 'needs_person') return 'now'
  if (s === 'handed_over' || s === 'done' || s === 'passed' || s === 'decided' || s === 'ready' || s === 'recording' || s === 'proposed') return 'ok'
  if (s === 'failed') return 'bad'
  if (s === 'blocked' || s === 'held' || s === 'sent_back' || s === 'stopped' || s === 'unavailable' || s === 'missing') return 'warn'
  return 'quiet'
}
/** Outcomes that hold the case. The Server words some with spaces; none is ever read as a pass. */
export const HOLD_OUTCOMES = ['failed', 'budget_exceeded', 'needs_escalation', 'stopped', 'blocked']
export const isHold = (o: string) => HOLD_OUTCOMES.includes(o.trim().replace(/ /g, '_'))

export const TYPE_WORDS = { model: 'model', rules: 'rules', person: 'person' } as const

/** One or two words for the chip beside the title. */
export function runWord(r: RunState): string {
  return r === 'on_hold' ? 'On hold' : r === 'waiting_for_person' ? 'Waiting for a person' : r === 'stopped' ? 'Stopped' : r === 'done' ? 'Decided' : r === 'working' ? 'Working' : 'Not started'
}

/** The sentence under the title: where the run is, and when it is on hold, which step held it (fail closed: a failure is never read as a pass). */
export function runLine(c: Pick<CaseView, 'run_state' | 'held_at' | 'steps'>): string {
  const held = c.steps.find((s) => s.id === c.held_at)
  switch (c.run_state) {
    case 'on_hold':
      if (held?.state === 'blocked') return 'Blocked: a rules check vetoed the proposal. No approval can carry it out.'
      if (held?.state === 'held') return 'Held: an approver put the proposal aside. It cannot be approved until it is released.'
      if (held?.state === 'sent_back') return 'Sent back: the owner has to change the proposal and it needs its approvals again.'
      return `On hold: ${held?.name ?? 'a step'} did not finish. Nothing proceeds until a person looks.`
    case 'waiting_for_person': return 'Waiting for a person to decide.'
    case 'stopped': return 'Stopped: an agent finished with no action.'
    case 'done': return 'Decided.'
    case 'working': return 'The agents are working. Each hands to the next when it finishes.'
    default: return 'Not started: no agent has been handed anything yet.'
  }
}

/** "Last hand-off: Watch to Investigate", from the steps' own states, or null before anything was handed on. */
export function lastHandoff(steps: CaseStep[]): string | null {
  const handed = steps.filter((s) => s.state === 'handed_over')
  const last = handed[handed.length - 1]
  if (!last) return null
  const next = steps[steps.indexOf(last) + 1]
  return `Last hand-off: ${last.name} to ${next ? next.name : 'the next step'}.`
}

const RULES: Record<string, string> = {
  no_cause_without_evidence: 'Every cause has a source',
  confirmed_means_an_operator_or_regulator_said_it: 'Confirmed means an operator or regulator said it',
  no_flat_no_attack_while_a_cause_is_open: 'No flat "no attack" while a cause is open',
  grades_match_the_evidence: 'Grades match the evidence',
  exposure_is_rated: 'Exposure is rated',
  the_claim_has_a_verdict: 'The claim has a verdict',
}
export const ruleLabel = (r: string) => RULES[r] ?? r.replace(/_/g, ' ').replace(/^./, (c) => c.toUpperCase())

/** The Judge as a person reads it: a one-line verdict, never a pass when the check could not run. */
export function judgeLine(j: Judge | null | undefined): { tone: Tone; text: string } {
  if (!j || j.available === false) return { tone: 'warn', text: `The rules check did not run${j?.why ? ': ' + j.why : ''}. This is not a pass.` }
  if (j.known === false) return { tone: 'warn', text: 'No claim in the register matches this case, so the rules cannot judge it. This is not a pass.' }
  if (j.verdict === 'block') return { tone: 'bad', text: `Blocked by ${j.reasons?.length ?? 0} rule${(j.reasons?.length ?? 0) === 1 ? '' : 's'}: publish is not allowed.` }
  if (j.verdict === 'pass') return { tone: 'ok', text: 'Every rule passed.' }
  return { tone: 'warn', text: 'The rules check gave no verdict.' }
}

export function stageWord(s: CaseItem['stage']): string {
  return s === 'needs_person' ? 'Waiting for a person' : s === 'closed' ? 'Closed' : 'Agents working'
}

export function when(ms: number | null | undefined): string {
  if (!ms) return ''
  const d = new Date(ms)
  return d.toLocaleString(undefined, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
}
