import { describe, expect, it } from 'vitest'
import { asText, digestOf, draft, summary, withReviews, type Review } from './threatDraft'
import type { Assessment, Boundary } from './controlsModel'
import type { Service } from './servicesModel'

const svc = (o: Partial<Service> = {}): Service => ({ name: 'Gateway', tier: 1, dependents: [{ name: 'Checkout', tier: 1, how: 'calls it' }], components: [{ name: 'libfoo', kind: 'library', seenIn: 'estate scan', lastSeen: '2026-11-10', inRecords: false, proposed: '' }], recovery: { daysSince: null, result: 'never tested', testedOn: '', targetMin: null, actualMin: null }, gaps: 1, ...o })
const bnd = (result: 'held' | 'failed' | 'untested', boundary: 'application' | 'database' = 'application'): Boundary => ({ controlId: 'C1', boundary, requirement: 'Callers must authenticate.', recorded: 'Effective', guidance: 'g', proposedFix: '', result, contradiction: false, history: [], fixed: false, test: result === 'untested' ? null : { runNo: 3, testedOn: 'd', path: 'p', expected: 'refused', observed: result === 'held' ? 'refused' : 'allowed', evidence: 'ev', source: 'harness run', enforcementPoint: 'the auth check', variation: '' } })
const ctl = (...b: Boundary[]): Assessment => ({ service: 'Query service', boundaries: b, state: 'review_required', line: '', reasons: [] })

describe('threat model draft', () => {
  it('keeps requirements, claims and hypotheses apart and never calls a gap a fact', () => {
    const { items } = draft({ services: [svc()] }, ctl(bnd('failed'), bnd('untested', 'database')))
    const kinds = items.map((i) => i.kind)
    expect(kinds.slice(0, 2)).toEqual(['requirement', 'requirement'])
    expect(items.find((i) => i.id.includes('undeclared'))!.kind).toBe('hypothesis')
    expect(items.find((i) => i.id.includes('recovery|never'))!.kind).toBe('hypothesis')
    expect(items.find((i) => i.id.endsWith('database|untested'))!.kind).toBe('hypothesis')
    expect(items.find((i) => i.id.endsWith('application|failed'))!.kind).toBe('claim')
    expect(items.find((i) => i.id.includes('depends-on'))!.entities.map((e) => e.type)).toEqual(['service', 'system'])
  })
  it('says a held test covers the tested request only', () => {
    const { items } = draft(null, ctl(bnd('held')))
    expect(items.find((i) => i.id.endsWith('held'))!.text).toContain('tested request only')
  })
  it('names a lens that is missing and still drafts from the other', () => {
    const d = draft(null, ctl(bnd('held'))); expect(d.missing).toEqual(['services']); expect(d.items.length).toBe(2)
    expect(draft(null, null)).toEqual({ items: [], missing: ['services', 'controls'] })
  })
  it('a control-less service becomes a hypothesis, never a pass', () => {
    const { items } = draft(null, ctl())
    expect(items).toHaveLength(1); expect(items[0].kind).toBe('hypothesis')
  })
  it('a review of changed text counts as not reviewed', () => {
    const { items } = draft({ services: [svc()] }, null)
    const a = items[0]
    const r: Review = { id: a.id, decision: 'accepted', digest: a.digest, by: 'bob', at: 1, reason: '', reviews: 1 }
    expect(withReviews(items, { [a.id]: r })[0].state).toBe('accepted')
    expect(withReviews(items, { [a.id]: { ...r, digest: digestOf('older wording') } })[0].state).toBe('changed')
    expect(withReviews(items, {})[0].state).toBe('proposed')
  })
  it('summary and text export label an unfinished draft as a draft', () => {
    const { items } = draft({ services: [svc()] }, ctl(bnd('held')))
    const r = withReviews(items, { [items[0].id]: { id: items[0].id, decision: 'rejected', digest: items[0].digest, by: 'bob', at: 1, reason: 'Not ours.', reviews: 1 } })
    expect(summary(r)).toMatch(/1 reviewed, \d+ still to review/)
    expect(asText(r).split('\n')[0]).toMatch(/^DRAFT threat model/)
    expect(asText(r)).toContain('Rejected by bob: Not ours.')
  })
})
