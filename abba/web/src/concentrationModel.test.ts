import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { CONCENTRATION_QUESTION, concentrate, concentrationText } from './concentrationModel'

const cols = ['dependency', 'dependency_tier', 'dependency_owner', 'dependent', 'dependent_tier', 'dependent_owner', 'recovery_result', 'test_kind', 'rto_target_minutes', 'rto_actual_minutes', 'days_since_test']
const row = (dep: string, dt: string, dow: string, d: string, t: string, ow: string, res = 'passed', kind = 'restore', tg = '120', ac = '95', days = '70') => [dep, dt, dow, d, t, ow, res, kind, tg, ac, days]
const T = (rows: string[][]) => ({ columns: cols, rows })

describe('concentrate', () => {
  it('asks the approved question word for word', () => {
    const bank = JSON.parse(readFileSync(new URL('../../../demos/it-risk-estate/demo-questions-estate.json', import.meta.url), 'utf8')) as { question: string }[]
    expect(bank.map((b) => b.question)).toContain(CONCENTRATION_QUESTION)
  })
  it('counts each affected service once and follows indirect dependents', () => {
    const v = concentrate(T([row('A', '1', 'x', 'B', '1', 'y'), row('A', '1', 'x', 'C', '2', 'z'), row('B', '1', 'y', 'C', '2', 'z', 'never tested', 'none', '', '', '')]))
    const a = v.rows.find((r) => r.dependency === 'A')!
    expect(a.affected.map((x) => x.name).sort()).toEqual(['B', 'C'])
    expect(v.uniqueAffected).toEqual(['B', 'C'])
    expect(a.affected.find((x) => x.name === 'C')!.direct).toBe(true)
  })
  it('reaches a service through another', () => {
    const v = concentrate(T([row('A', '1', 'x', 'B', '1', 'y'), row('B', '1', 'y', 'C', '2', 'z')]))
    const c = v.rows.find((r) => r.dependency === 'A')!.affected.find((x) => x.name === 'C')!
    expect(c.direct).toBe(false); expect(c.via).toBe('B')
  })
  it('survives a cycle', () => {
    const v = concentrate(T([row('A', '1', 'x', 'B', '1', 'y'), row('B', '1', 'y', 'A', '1', 'x')]))
    expect(v.ok).toBe(true); expect(v.rows.find((r) => r.dependency === 'A')!.affected.map((x) => x.name)).toEqual(['B'])
  })
  it('flags recovery gaps and never reads untested as fine', () => {
    const v = concentrate(T([row('A', '1', 'x', 'B', '1', 'y', 'never tested', 'none', '', '', ''), row('C', '1', 'x', 'D', '1', 'y', 'passed over target', 'failover', '30', '41', '210')]))
    expect(v.rows.find((r) => r.dependency === 'A')!.gaps[0]).toMatch(/never been tested/)
    const g = v.rows.find((r) => r.dependency === 'C')!.gaps
    expect(g.length).toBe(3)
  })
  it('never claims an observed effect', () => {
    const v = concentrate(T([row('A', '1', 'x', 'B', '1', 'y')]))
    expect(v.rows[0].observed).toBe('not tested'); expect(concentrationText(v)).toMatch(/Observed effect: not tested/)
  })
  it('says so when columns are missing or nothing is recorded', () => {
    expect(concentrate({ columns: ['dependency'], rows: [] }).ok).toBe(false)
    expect(concentrate(T([])).sentence).toMatch(/not a clean result/)
  })
})
