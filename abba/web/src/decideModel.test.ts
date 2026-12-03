import { describe, expect, it } from 'vitest'
import { compact, openProposals, position, waitingCases, WHY_LIMIT } from './decideModel'
import type { CaseItem } from './caseModel'
import { checkLines, type DecisionProposal } from './decisionModel'

const item = (id: string, stage: CaseItem['stage'], at: number): CaseItem => ({ id, title: id, status: 'open', updated_at: at, opened_at: 1, agents: [], entries: 1, waiting: 0, stage })
const prop = (o: Partial<DecisionProposal> = {}): DecisionProposal => ({ id: 'p1', status: 'pending', tool: 'write_record', reason: 'Open a problem record.', payload: { a: '1', b: '2', c: '3', d: '4' }, requiredApprovals: 2, approvedBy: ['bob'], canApprove: true, canHold: true, canSendBack: true, canReject: true, canRaiseApprovals: true, checks: [{ check: 'Judge', verdict: 'pass' }], ...o })

describe('phone decision', () => {
  it('lists only cases waiting for a person, newest first', () => {
    expect(waitingCases([item('a', 'working', 5), item('b', 'needs_person', 1), item('c', 'needs_person', 9), item('d', 'closed', 3)]).map((c) => c.id)).toEqual(['c', 'b'])
    expect(waitingCases([])).toEqual([])
  })
  it('shortens a proposal: three facts, the rest counted, the reason cut', () => {
    const c = compact(prop({ reason: 'x'.repeat(500) }))
    expect(c.facts).toHaveLength(3); expect(c.moreFacts).toBe(1); expect(c.why.length).toBeLessThanOrEqual(WHY_LIMIT); expect(c.approvals).toBe('1 of 2 approvals so far: bob.')
  })
  it('splits the buttons into the three usual ones and the rest, and never hides a veto', () => {
    const c = compact(prop()); expect(c.primary.map((a) => a.action)).toEqual(['approve', 'hold', 'send-back']); expect(c.more.map((a) => a.action)).toEqual(['reject', 'require-approvals'])
    const v = compact(prop({ status: 'blocked', checks: [{ check: 'Judge', verdict: 'block', reasons: 'A cause is not named.' }], canApprove: false, approvalBlock: 'blocked' }))
    expect(v.vetoed).toBe(true); expect(v.checks[0].ok).toBe(false)
  })
  it('says why approve is not allowed, in the Server\'s words', () => {
    expect(compact(prop({ canApprove: false, approvalBlock: 'initiator_cannot_approve' })).blocked).toContain('You started this')
    expect(compact(prop()).blocked).toBe('')
  })
  it('only open proposals are offered, and a held one offers release not hold', () => {
    expect(openProposals([prop(), prop({ id: 'p2', status: 'executed' })]).map((p) => p.id)).toEqual(['p1'])
    expect(compact(prop({ status: 'held', canRelease: true })).primary.map((a) => a.action)).toEqual(['approve', 'release', 'send-back'])
  })
  it('the position reads one-based and never past the end', () => { expect(position(0, 3)).toBe('1 of 3'); expect(position(5, 3)).toBe('3 of 3') })
})

describe('checkLines', () => {
  it('collapses identical checks and counts them', () => {
    const v = { check: 'Judge', verdict: 'block', reasons: 'NSANet' }
    const out = checkLines([v, v, v, { check: 'Judge', verdict: 'pass' }] as never)
    expect(out).toHaveLength(2)
    expect(out[0].text).toContain('Reported 3 times.')
    expect(out[0].ok).toBe(false)
  })
})
