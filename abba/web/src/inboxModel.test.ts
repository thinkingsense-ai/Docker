import { describe, expect, it } from 'vitest'
import { COLUMNS, compose, emptyWords, inColumn, visible, waitingCount } from './inboxModel'
import type { CaseItem } from './caseModel'
import type { Candidate } from './watchModel'

const item = (o: Partial<CaseItem>): CaseItem => ({ id: 'c1', title: 'Outage cluster', owner: 'alice', status: 'open', updated_at: 5, opened_at: 1, agents: ['a', 'b'], entries: 3, waiting: 0, stage: 'working', ...o })
const cand = (o: Partial<Candidate>): Candidate => ({ id: '9', caseId: '', title: 'Feed lead', claimType: 'ai-attack-claimed', status: 'not_yet_traced', firstSeen: '2026-11-20', summary: '', verdict: '', openIncidents: 0, incidents: 0, sources: 0, leadSource: '', leadUrl: '', ...o })

describe('inbox', () => {
  it('has four columns in stage order', () => { expect(COLUMNS.map((c) => c.id)).toEqual(['review', 'working', 'person', 'closed']) })
  it('puts each case in the stage it has reached', () => {
    const cards = compose([item({ id: 'a' }), item({ id: 'b', stage: 'needs_person', waiting: 1 }), item({ id: 'c', stage: 'closed', status: 'closed' })], null, 'bob', true)
    expect(inColumn(cards, 'working').map((c) => c.caseId)).toEqual(['a'])
    expect(inColumn(cards, 'person').map((c) => c.caseId)).toEqual(['b'])
    expect(inColumn(cards, 'closed').map((c) => c.caseId)).toEqual(['c'])
  })
  it('shows an untested event under review, and leaves out one that is traced', () => {
    const cards = compose([], [cand({ id: '1' }), cand({ id: '2', status: 'traced' })], 'bob', false)
    expect(cards.map((c) => c.key)).toEqual(['cand:1'])
    expect(cards[0]).toMatchObject({ column: 'review', tag: 'rules', sub: 'Claim not yet tested' })
  })
  it('counts waiting for me only for a person who may approve', () => {
    const wait = [item({ stage: 'needs_person', waiting: 1 })]
    expect(waitingCount(compose(wait, null, 'bob', true))).toBe(1)
    expect(waitingCount(compose(wait, null, 'alice', false))).toBe(0)
  })
  it('filters to mine by owner and never lists an event as mine', () => {
    const cards = compose([item({ id: 'a', owner: 'alice' }), item({ id: 'b', owner: 'bob' })], [cand({})], 'alice', false)
    expect(visible(cards, 'mine').map((c) => c.caseId)).toEqual(['a'])
    expect(visible(cards, 'all')).toHaveLength(3)
  })
  it('orders newest first', () => {
    const cards = compose([item({ id: 'old', updated_at: 1 }), item({ id: 'new', updated_at: 9 })], null, '', false)
    expect(cards.map((c) => c.caseId)).toEqual(['new', 'old'])
  })
  it('does not call an empty review column all clear when the events were not loaded', () => {
    expect(emptyWords('review', 'all', false)).toMatch(/load in Watch/)
    expect(emptyWords('review', 'all', true)).toMatch(/No claim/)
    expect(emptyWords('person', 'waiting', true)).toMatch(/Nothing waits/)
  })
})
