import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { asText, compose, gates, excerpts, fromHarness, sourceWords, CONTROL_QUESTION, HISTORY_QUESTION, resultOf } from './controlsModel'
import type { Table } from './rcaBrief'

const COLS = ['control_id', 'service', 'boundary', 'requirement', 'recorded_assessment', 'guidance', 'proposed_fix', 'run_no', 'tested_on', 'path', 'expected', 'observed', 'evidence', 'source', 'enforcement_point', 'variation']
const app = ['1', 'Query service', 'application', 'No unauthorised write', 'effective', 'OWASP', '', '1', '2026-11-20', 'app path', 'blocked', 'blocked', 'Refused (403)', 'imported sample', 'Authentication check', '']
const db = ['2', 'Query service', 'database', 'No write privilege', 'effective', 'OWASP', 'Revoke write', '1', '2026-11-20', 'db identity', 'blocked', 'allowed', 'Write succeeded', 'imported sample', 'Database privilege', '']
const T = (...rows: string[][]): Table => ({ columns: COLS, rows })

describe('control challenge', () => {
  it('asks the approved question word for word', () => {
    const bank = (JSON.parse(readFileSync(new URL('../../../demos/it-risk-estate/demo-questions-estate.json', import.meta.url), 'utf8')) as { question: string }[]).map((b) => b.question)
    expect(bank).toContain(CONTROL_QUESTION)
    expect(bank).toContain(HISTORY_QUESTION)
  })
  it('reports a successful application block and a failed database boundary as they fell: review required', () => {
    const a = compose(T(app, db))
    expect(a.boundaries.map((b) => b.result)).toEqual(['held', 'failed'])
    expect(a.state).toBe('review_required')
    expect(a.boundaries[1].contradiction).toBe(true)
    expect(a.boundaries[0].contradiction).toBe(false)
    expect(a.reasons[0]).toContain('database boundary failed')
  })
  it('passing at one boundary never stands in for the other', () => {
    expect(compose(T(app)).state).toBe('review_required')
    expect(compose(T(app)).reasons.join(' ')).toContain('database boundary has no recorded control')
  })
  it('reads a missing test as not tested, never as held', () => {
    const untested = [...db]; untested[7] = ''; untested[8] = ''; untested[9] = ''; untested[10] = ''; untested[11] = ''; untested[12] = ''
    const a = compose(T(app, untested))
    expect(a.boundaries[1].result).toBe('untested')
    expect(a.state).toBe('review_required')
  })
  it('says supported only when both boundaries held, and only of the tested scope', () => {
    const fixed = [...db]; fixed[7] = '2'; fixed[11] = 'blocked'
    const a = compose(T(app, fixed))
    expect(a.state).toBe('supported')
    expect(a.line).toContain('tested scope')
    expect(a.line).toContain('not assurance')
  })
  it('an empty or missing answer is unknown, not a pass', () => {
    expect(compose(undefined).state).toBe('unknown')
    expect(compose({ columns: [], rows: [] }).state).toBe('unknown')
  })
  it('orders application before database and compares case-insensitively', () => {
    expect(compose(T(db, app)).boundaries.map((b) => b.boundary)).toEqual(['application', 'database'])
    expect(resultOf({ runNo: 1, testedOn: '', path: '', expected: 'Blocked', observed: 'blocked', evidence: '', source: '', enforcementPoint: '', variation: '' })).toBe('held')
  })
  it('the copied text carries the simulated label and the proposed fix only for a failure', () => {
    const t = asText(compose(T(app, db)))
    expect(t).toContain('Simulated')
    expect(t).toContain('Proposed fix (for the owner to confirm): Revoke write')
    expect(t.match(/Proposed fix/g)?.length).toBe(1)
  })
  const HC = ['control_id', 'boundary', 'run_no', 'tested_on', 'path', 'expected', 'observed', 'evidence']
  const H = (...rows: string[][]): Table => ({ columns: HC, rows })
  it('shows a failed run then a held retest as fixed, and says so only of the tested scope', () => {
    const app2 = [...app]; app2[7] = '2'
    const db2 = [...db]; db2[7] = '2'; db2[11] = 'blocked'; db2[12] = 'Refused after the fix'
    const hist = H(['1', 'application', '1', '2026-11-20', 'p', 'blocked', 'blocked', 'ok'], ['1', 'application', '2', '2026-11-21', 'p', 'blocked', 'blocked', 'ok'],
      ['2', 'database', '1', '2026-11-20', 'p', 'blocked', 'allowed', 'Write succeeded'], ['2', 'database', '2', '2026-11-21', 'p', 'blocked', 'blocked', 'Refused after the fix'])
    const a = compose(T(app2, db2), hist)
    expect(a.state).toBe('supported')
    expect(a.boundaries[1].fixed).toBe(true)
    expect(a.boundaries[0].fixed).toBe(false)
    expect(a.boundaries[1].history.map((h) => h.runNo)).toEqual([1, 2])
    expect(a.line).toContain('after a fix')
    expect(a.line).toContain('not assurance')
    expect(asText(a)).toContain('Earlier run 1')
  })
  it('a retest that fails again stays review required and keeps the earlier run', () => {
    const db2 = [...db]; db2[7] = '2'
    const hist = H(['2', 'database', '1', '2026-11-20', 'p', 'blocked', 'allowed', 'a'], ['2', 'database', '2', '2026-11-21', 'p', 'blocked', 'allowed', 'b'])
    const a = compose(T(app, db2), hist)
    expect(a.state).toBe('review_required')
    expect(a.boundaries[1].fixed).toBe(false)
  })
  it('says which kind of evidence it shows: harness runs are named, imported rows stay marked', () => {
    expect(fromHarness(compose(T(app, db)))).toBe(false)
    const h2 = [...db]; h2[7] = '2'; h2[11] = 'blocked'; h2[13] = 'harness run'
    const a = compose(T(app, h2))
    expect(fromHarness(a)).toBe(true)
    expect(sourceWords(a.boundaries[1].test!.source)).toBe('harness run')
    expect(asText(a)).toContain('come from the harness')
    expect(asText(compose(T(app, db)))).toContain('imported sample')
  })
  it('gives the CIO what to fix and the CRO what the evidence supports, from the same facts', () => {
    const ex = excerpts(compose(T(app, db)))
    expect(ex.map((e) => e.who)).toEqual(['CIO', 'CRO'])
    expect(ex[0].lines).toHaveLength(1)
    expect(ex[0].lines[0]).toContain('Database identity: the test failed')
    expect(ex[0].lines[0]).toContain('Revoke write')
    expect(ex[1].lines.join(' ')).toContain('recorded assessment is marked review required')
    expect(ex[1].lines.join(' ')).toContain('Residual exposure is not computed')
    expect(ex[1].lines.join(' ')).toContain('Simulated'.toLowerCase())
  })
  it('after a held retest the CIO has nothing to fix and the CRO says the scope is limited', () => {
    const fixed = [...db]; fixed[7] = '2'; fixed[11] = 'blocked'; fixed[13] = 'harness run'
    const hist = H(['2', 'database', '1', '', 'p', 'blocked', 'allowed', 'a'], ['2', 'database', '2', '', 'p', 'blocked', 'blocked', 'b'])
    const ex = excerpts(compose(T(app, fixed), hist))
    expect(ex[0].lines[0]).toContain('Nothing to fix')
    expect(ex[0].lines[0]).toContain('retest confirmed')
    expect(ex[1].lines.join(' ')).toContain('no credentials')
    expect(ex[1].lines.join(' ')).toContain('not assurance')
  })
  it('an unknown assessment has no excerpt rather than a reassuring one', () => {
    expect(excerpts(compose(undefined))).toEqual([])
  })
  const HV = ['control_id', 'boundary', 'run_no', 'tested_on', 'path', 'expected', 'observed', 'evidence', 'source', 'enforcement_point', 'variation']
  it('reads the gates from the data: evidence and path met, no variation yet, comparison not measured, repeated signals elsewhere', () => {
    const g = Object.fromEntries(gates(compose(T(app, db))).map((x) => [x.id, x.state]))
    expect(g).toEqual({ evidence: 'met', path: 'met', once: 'elsewhere', variation: 'open', compare: 'not_measured' })
  })
  it('a missing enforcement point leaves the path gate open and names the boundary', () => {
    const no = [...db]; no[14] = ''
    const g = gates(compose(T(app, no))).find((x) => x.id === 'path')!
    expect(g.state).toBe('open')
    expect(g.detail).toContain('Database identity')
  })
  it('a reviewer variation meets its gate but never replaces the standard result, in either direction', () => {
    // standard run 1 failed at the database; a delete variation (run 2) was blocked. The headline still reads the standard run.
    const v = [...db]; v[7] = '2'; v[11] = 'blocked'; v[15] = 'delete'
    const hist = new Map<string, string[]>()
    const H2 = { columns: HV, rows: [['2', 'database', '1', '', 'p', 'blocked', 'allowed', 'Write succeeded', 'harness run', 'ep', ''], ['2', 'database', '2', '', 'p', 'blocked', 'blocked', 'denied', 'harness run', 'ep', 'delete']] }
    void hist
    const a = compose(T(app, v), H2)
    expect(a.boundaries[1].result).toBe('failed')
    expect(a.boundaries[1].test!.runNo).toBe(1)
    expect(a.state).toBe('review_required')
    const vg = gates(a).find((x) => x.id === 'variation')!
    expect(vg.state).toBe('met')
    expect(vg.detail).toContain('delete write, run 2, held')
  })
  it('a failing variation after a held standard run does not break the standard result either', () => {
    const v = [...db]; v[7] = '3'; v[11] = 'allowed'; v[15] = 'update'
    const H3 = { columns: HV, rows: [['2', 'database', '1', '', 'p', 'blocked', 'allowed', 'a', 'harness run', 'ep', ''], ['2', 'database', '2', '', 'p', 'blocked', 'blocked', 'b', 'harness run', 'ep', ''], ['2', 'database', '3', '', 'p', 'blocked', 'allowed', 'c', 'harness run', 'ep', 'update']] }
    const a = compose(T(app, v), H3)
    expect(a.boundaries[1].result).toBe('held')
    expect(a.boundaries[1].test!.runNo).toBe(2)
    expect(a.boundaries[1].fixed).toBe(true)
    expect(gates(a).find((x) => x.id === 'variation')!.detail).toContain('update write, run 3, failed')
  })
})
