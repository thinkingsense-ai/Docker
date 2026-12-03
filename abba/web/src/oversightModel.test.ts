import { describe, expect, it } from 'vitest'
import { cioText, cioView, reviewBy, reviewOf, reviewRequired, REVIEW_DAYS } from './oversightModel'
import { prioritise } from './priorityModel'

const COLS = ['system_id', 'system', 'tier', 'owner', 'environment', 'data_class', 'internet_facing', 'dependents', 'end_of_support', 'open_patches', 'known_exploited_open', 'max_epss_open', 'untested_changes', 'days_since_test', 'recovery_result', 'credentials_wide', 'in_scenario', 'loss_event', 'registered_rating', 'registered_by', 'registered_at']
const row = (o: Record<string, string>) => COLS.map((c) => o[c] ?? '')
const base = { tier: '2', owner: 'Platform', environment: 'production', data_class: 'internal', internet_facing: 'false', dependents: '0', open_patches: '0', known_exploited_open: '0', untested_changes: '0', days_since_test: '30', recovery_result: 'passed', credentials_wide: '0', in_scenario: '0' }
const table = (...rs: Record<string, string>[]) => ({ columns: COLS, rows: rs.map(row) })

describe('oversight', () => {
  const hot = { ...base, system_id: 'S1', system: 'Gateway', tier: '1', internet_facing: 'true', known_exploited_open: '1', open_patches: '2', owner: 'Edge team', registered_rating: 'Medium', registered_by: 'bob' }
  const calm = { ...base, system_id: 'S2', system: 'Wiki', tier: '3', registered_rating: 'Low' }
  const loose = { ...base, system_id: 'S3', system: 'Portal', tier: '1', known_exploited_open: '1', open_patches: '1', internet_facing: 'true' }
  const odd = { ...base, system_id: 'S4', system: 'Ledger', registered_rating: 'Severe' }
  it('flags a register entry the evidence now contradicts, in either direction, and says why', () => {
    const p = prioritise(table(hot, calm))
    const r = reviewRequired(p)
    expect(r.map((x) => x.system)).toEqual(['Gateway']); expect(r[0].direction).toBe('higher'); expect(r[0].why).toContain('The register says Medium by bob')
    const lower = prioritise(table({ ...calm, registered_rating: 'High' }))
    expect(reviewOf(lower.rows[0])!.direction).toBe('lower')
  })
  it('never reads an unknown register value as agreement, and a system with no entry is not flagged', () => {
    expect(reviewOf(prioritise(table(odd)).rows[0])!.direction).toBe('unreadable')
    expect(reviewOf(prioritise(table({ ...calm, registered_rating: '' })).rows[0])).toBeNull()
  })
  it('the CIO view keeps the Priorities order, shows owner and recovery, and names the next step', () => {
    const v = cioView(prioritise(table(calm, loose, hot)))
    expect(v.rows[0].system).toBe('Gateway'); expect(v.rows.find((r) => r.system === 'Gateway')!.owner).toBe('Edge team')
    expect(v.rows.find((r) => r.system === 'Portal')!.next).toContain('send it for assessment')
    expect(v.rows.find((r) => r.system === 'Gateway')!.next).toContain('second-line')
    expect(v.rows.find((r) => r.system === 'Wiki')!.next).toBe('The register agrees with the evidence.')
    expect(v.rows[0].recovery).toBe('Recovery last tested 30 days ago.')
    expect(v.unregisteredHigh).toBe(1); expect(v.sentence).toContain('1 register entry needs review')
  })
  it('limits the list and says how many more there are; a missing owner says so', () => {
    const v = cioView(prioritise(table({ ...calm, owner: '' }, hot, loose)), 1)
    expect(v.rows).toHaveLength(1); expect(v.total).toBe(3)
    expect(cioView(prioritise(table({ ...calm, owner: '' }))).rows[0].owner).toBe('owner not recorded')
    expect(cioText(v)).toContain('2 more systems are in Priorities.')
  })
  it('an unanswered question gives no list rather than an empty pass', () => {
    const v = cioView(prioritise(undefined)); expect(v.rows).toEqual([]); expect(v.sentence).toBe('No system was ranked.')
  })
})

import { croText, croView, RESIDUAL_NOTE } from './oversightModel'
describe('cro view', () => {
  const mk = (id: string, name: string, o: Record<string, string> = {}) => ({ ...base, system_id: id, system: name, tier: '1', internet_facing: 'true', known_exploited_open: '1', open_patches: '1', loss_event: `${name} fails`, ...o })
  it('lists High and Critical scenarios, flags a concentrated owner and lists what is not known', () => {
    const p = prioritise(table(mk('1', 'A', { owner: 'Edge' }), mk('2', 'B', { owner: 'Edge' }), mk('3', 'C', { owner: 'Core' }), { ...base, system_id: '4', system: 'D', owner: '', days_since_test: '', recovery_result: 'never tested' }))
    const v = croView(p, null)
    expect(v.scenarios.map((s) => s.system).sort()).toEqual(['A', 'B', 'C'])
    expect(v.concentration[0]).toMatchObject({ owner: 'Edge', count: 2, concentrated: true }); expect(v.concentration[1].concentrated).toBe(false)
    const labels = v.unknowns.map((u) => u.label)
    expect(labels).toContain('High or Critical systems not in the register'); expect(labels).toContain('Systems never tested for recovery'); expect(labels).toContain('Systems with no owner recorded')
    expect(labels.some((l) => l.startsWith('The exposure rating has not been run'))).toBe(true)
    expect(croView(p, 'Critical').unknowns.some((u) => u.label.startsWith('The exposure rating'))).toBe(false)
  })
  it('never computes residual exposure and says "material" is not defined', () => {
    const v = croView(prioritise(table(mk('1', 'A'))), 'High'); expect(v.residual).toBe(RESIDUAL_NOTE); expect(croText(v)).toContain('"material" is not defined yet')
  })
  it('an unanswered question gives no scenarios, not a clean bill', () => {
    const v = croView(prioritise(undefined), null); expect(v.scenarios).toEqual([]); expect(v.sentence).toBe('No system was ranked.')
  })
})

import { controlReviews } from './oversightModel'
import type { Assessment, Boundary } from './controlsModel'
describe('control contradictions', () => {
  const b = (o: Partial<Boundary>): Boundary => ({ controlId: 'C1', boundary: 'database', requirement: 'r', recorded: 'Effective', guidance: '', proposedFix: '', test: { runNo: 2, testedOn: 'd', path: 'p', expected: 'refused', observed: 'allowed', evidence: 'The insert went through.', source: 'harness run', enforcementPoint: '', variation: '' }, result: 'failed', contradiction: true, history: [], fixed: false, ...o })
  const a = (...bs: Boundary[]): Assessment => ({ service: 'Query service', boundaries: bs, state: 'review_required', line: '', reasons: [] })
  it('flags an effective control whose latest test failed, with the evidence', () => {
    const r = controlReviews(a(b({}))); expect(r).toHaveLength(1); expect(r[0]).toMatchObject({ direction: 'contradicted', source: 'control' }); expect(r[0].why).toContain('The insert went through.')
  })
  it('does not flag a held or untested control, and a missing assessment flags nothing', () => {
    expect(controlReviews(a(b({ contradiction: false, result: 'held' }), b({ contradiction: false, result: 'untested', test: null })))).toEqual([])
    expect(controlReviews(null)).toEqual([])
  })
  it('counts control contradictions in the CRO view, and names unread control tests as unknown', () => {
    const p = prioritise(table(base as Record<string, string>))
    expect(croView(p, 'High', a(b({}))).reviews).toBe(1)
    expect(croView(p, 'High', null).unknowns.some((u) => u.label.startsWith('Control tests have not been read'))).toBe(true)
    expect(croView(p, 'High', a(b({ contradiction: false, result: 'held' }))).unknowns.some((u) => u.label.startsWith('Control tests'))).toBe(false)
  })
  describe('review dates', () => {
    const hot = { ...base, system_id: 'S1', system: 'Gateway', tier: '1', internet_facing: 'true', known_exploited_open: '1', open_patches: '2', owner: 'Edge team', registered_rating: 'Medium', registered_by: 'bob' }
    const calm = { ...base, system_id: 'S2', system: 'Wiki', tier: '3', registered_rating: 'Low' }
    const loose = { ...base, system_id: 'S3', system: 'Portal', tier: '1', known_exploited_open: '1', open_patches: '1', internet_facing: 'true' }
    const odd = { ...base, system_id: 'S4', system: 'Ledger', registered_rating: 'Severe' }
    const at = (rating: string, when: string) => prioritise(table({ ...calm, registered_rating: rating, registered_at: when })).rows[0]
    const now = Date.parse('2026-12-01T00:00:00Z')
    it('counts from the entry date by rating, and reads a zone-less Server time as UTC', () => {
      const r = reviewBy(at('Low', '2026-11-21 08:15:00.0'), now)
      expect(r.date).toBe('2027-11-21'); expect(r.overdue).toBe(false); expect(r.text).toContain('Review by 2027-11-21 (365 days')
      expect(REVIEW_DAYS.Critical).toBe(30)
    })
    it('says overdue once the date has passed', () => {
      const r = reviewBy(at('Low', '2025-01-01 00:00:00.0'), now)
      expect(r.overdue).toBe(true); expect(r.text).toContain('Review was due 2026-01-01')
    })
    it('is due now when the evidence contradicts the entry, and gives no date to an unregistered system or an unreadable one', () => {
      const hotRow = prioritise(table(hot)).rows[0]
      expect(reviewBy(hotRow, now)).toMatchObject({ date: null, overdue: true })
      expect(reviewBy(prioritise(table(loose)).rows[0], now).text).toContain('not in the register')
      expect(reviewBy(at('Low', 'garbage'), now).date).toBeNull()
      expect(reviewBy(prioritise(table(odd)).rows[0], now).date).toBeNull()
    })
    it('appears in the CIO view rows and the copied text', () => {
      const v = cioView(prioritise(table({ ...calm, registered_rating: 'Low', registered_at: '2026-11-21 08:15:00.0' })), 10, now)
      expect(v.rows[0].reviewBy.date).toBe('2027-11-21'); expect(cioText(v)).toContain('Review by 2027-11-21')
    })
  })
})
