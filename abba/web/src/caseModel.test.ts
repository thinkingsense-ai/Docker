import { describe, expect, it } from 'vitest'
import { isHold, judgeLine, runWord, lastHandoff, ruleLabel, runLine, stageWord, stateWord, tone, type CaseStep } from './caseModel'

const step = (id: string, name: string, state: CaseStep['state']): CaseStep => ({ id, name, state, type: 'model', role: null, detail: '' })

describe('how a step reads', () => {
  it('uses plain words, and a failure is "on hold", never a pass', () => {
    expect(stateWord('failed')).toBe('on hold'); expect(stateWord('waiting')).toBe('not yet'); expect(stateWord('needs_person')).toBe('needs a person')
    expect(tone('failed')).toBe('bad'); expect(tone('working')).toBe('now'); expect(tone('waiting')).toBe('quiet'); expect(tone('blocked')).toBe('warn'); expect(tone('unavailable')).toBe('warn')
  })
  it('says where the run is, and which step held it', () => {
    const steps = [step('watch', 'Watch', 'done'), step('investigate', 'Investigate', 'failed')]
    expect(runLine({ run_state: 'on_hold', held_at: 'investigate', steps })).toBe('On hold: Investigate did not finish. Nothing proceeds until a person looks.')
    expect(runLine({ run_state: 'waiting_for_person', held_at: null, steps })).toBe('Waiting for a person to decide.')
    expect(runLine({ run_state: 'waiting', held_at: null, steps })).toMatch(/^Not started/)
  })
})

describe('the last hand-off', () => {
  it('names the step that handed over and the one after it', () => {
    expect(lastHandoff([step('watch', 'Watch', 'handed_over'), step('investigate', 'Investigate', 'working')])).toBe('Last hand-off: Watch to Investigate.')
    expect(lastHandoff([step('watch', 'Watch', 'handed_over'), step('investigate', 'Investigate', 'handed_over'), step('critic', 'Critic', 'waiting')])).toBe('Last hand-off: Investigate to Critic.')
    expect(lastHandoff([step('watch', 'Watch', 'waiting')])).toBeNull()
  })
})

describe('the Judge as advice', () => {
  it('is never a pass when it did not run', () => {
    expect(judgeLine(null).text).toMatch(/not a pass/)
    expect(judgeLine({ available: false, why: 'The rules check could not be reached.' }).text).toContain('could not be reached')
    expect(judgeLine({ available: true, known: false }).tone).toBe('warn')
  })
  it('says how many rules failed', () => {
    expect(judgeLine({ available: true, verdict: 'block', reasons: ['a'] }).text).toBe('Blocked by 1 rule: publish is not allowed.')
    expect(judgeLine({ available: true, verdict: 'block', reasons: ['a', 'b'] }).text).toBe('Blocked by 2 rules: publish is not allowed.')
    expect(judgeLine({ available: true, verdict: 'pass', reasons: [] })).toEqual({ tone: 'ok', text: 'Every rule passed.' })
  })
  it('words the rule names a person can read, and falls back for one it does not know', () => {
    expect(ruleLabel('grades_match_the_evidence')).toBe('Grades match the evidence')
    expect(ruleLabel('some_new_rule')).toBe('Some new rule')
  })
})

describe('the inbox stage', () => {
  it('has a word for each', () => { expect(stageWord('needs_person')).toBe('Waiting for a person'); expect(stageWord('closed')).toBe('Closed'); expect(stageWord('working')).toBe('Agents working') })
})

describe('what holds a case', () => {
  it('counts a spent budget and an escalation as a hold, like a failure', () => {
    for (const o of ['failed', 'budget_exceeded', 'needs_escalation', 'budget exceeded', 'stopped', 'blocked']) expect(isHold(o)).toBe(true)
    for (const o of ['report', 'no_action', 'proposed']) expect(isHold(o)).toBe(false)
  })
  it('has a short word for each run state', () => {
    expect(runWord('on_hold')).toBe('On hold'); expect(runWord('waiting')).toBe('Not started'); expect(runWord('working')).toBe('Working'); expect(runWord('waiting_for_person')).toBe('Waiting for a person')
  })
})

describe('proposal holds from the Server (0.10.28)', () => {
  const base = { run_state: 'on_hold' as const, held_at: 'approve', steps: [{ id: 'approve', name: 'Approve', state: 'blocked' }] as never }
  it('words a veto, a hold and a send back, never as a failed step', () => {
    expect(runLine(base)).toMatch(/rules check vetoed/)
    expect(runLine({ ...base, steps: [{ id: 'approve', name: 'Approve', state: 'held' }] as never })).toMatch(/put the proposal aside/)
    expect(runLine({ ...base, steps: [{ id: 'approve', name: 'Approve', state: 'sent_back' }] as never })).toMatch(/Sent back/)
  })
})
