import { describe, expect, it } from 'vitest'
import { actionsFor, approvalsLine, blockWords, bodyFor, checkLine, isOpen, payloadRows, raisedTo, statusWord, type DecisionProposal } from './decisionModel'

const base: DecisionProposal = { id: 'p-1', status: 'pending', payloadHash: 'ab'.repeat(32), requiredApprovals: 2, approvedBy: ['bob'], canApprove: true, canHold: true, canSendBack: true, canReject: true, canRaiseApprovals: true }

describe('decisionModel', () => {
  it('says what the Server said, in words', () => {
    expect(blockWords('owner_cannot_approve')).toMatch(/someone else/)
    expect(blockWords('blocked')).toMatch(/vetoed/)
    expect(blockWords('something_new')).toBe('something new.')       // an unknown code is shown, never hidden
    expect(blockWords(undefined)).toBe('')
    expect(statusWord('SENT_BACK')).toBe('Sent back'); expect(statusWord('pending')).toBe('Waiting for approval')
  })
  it('counts approvals', () => {
    expect(approvalsLine(base)).toBe('1 of 2 approvals so far: bob.')
    expect(approvalsLine({ ...base, approvedBy: [], requiredApprovals: 1 })).toBe('1 approval needed; none yet.')
  })
  it('reads a rules check: a veto is never softened', () => {
    expect(checkLine({ check: 'Judge', verdict: 'pass', rating: 'Critical', requiredApprovals: '2' })).toEqual({ ok: true, text: 'Judge: passed (rating Critical; asks for 2 approvals).' })
    expect(checkLine({ check: 'Judge', verdict: 'block', reasons: 'one cause graded confirmed, sources support stated' })).toEqual({ ok: false, text: 'Judge: blocked it (one cause graded confirmed, sources support stated).' })
    expect(checkLine({}).ok).toBe(false)                              // no verdict is not a pass
  })
  it('offers each button only as the Server allows it, with the Server\'s reason when it does not', () => {
    const a = actionsFor({ ...base, canApprove: false, approvalBlock: 'owner_cannot_approve', canReject: false })
    const by = Object.fromEntries(a.map((x) => [x.action, x]))
    expect(by.approve.enabled).toBe(false); expect(by.approve.why).toMatch(/someone else/)
    expect(by.reject.enabled).toBe(false); expect(by.hold.enabled).toBe(true)
    expect(a.map((x) => x.action)).toEqual(['approve', 'hold', 'send-back', 'reject', 'require-approvals'])
  })
  it('a held proposal offers Release, not Hold; a decided one offers nothing', () => {
    const held = actionsFor({ ...base, status: 'held', canRelease: true, canApprove: false, approvalBlock: 'on_hold' })
    expect(held.map((x) => x.action)).toContain('release'); expect(held.map((x) => x.action)).not.toContain('hold')
    expect(held.find((x) => x.action === 'approve')?.why).toMatch(/Release it first/)
    expect(actionsFor({ ...base, status: 'executed' })).toEqual([]); expect(isOpen({ ...base, status: 'blocked' })).toBe(false)
  })
  it('builds the body the layer takes', () => {
    expect(bodyFor(base, 'approve', ' fine ')).toEqual({ payloadHash: base.payloadHash, note: 'fine' })
    expect(bodyFor(base, 'approve', '')).toEqual({ payloadHash: base.payloadHash })
    expect(bodyFor(base, 'hold', ' wait ')).toEqual({ reason: 'wait' })
    expect(bodyFor(base, 'require-approvals', '')).toEqual({ requiredApprovals: 3 })
    expect(raisedTo({ ...base, requiredApprovals: 10 })).toBe(10); expect(raisedTo({ id: 'x' })).toBe(2)
  })
  it('shows the payload a person reads before approving', () => {
    expect(payloadRows({ a: 'x', b: { n: 1 } })).toEqual([['a', 'x'], ['b', '{"n":1}']])
    expect(payloadRows(null)).toEqual([]); expect(payloadRows({ t: 'y'.repeat(500) })[0][1].length).toBeLessThan(410)
  })
})
