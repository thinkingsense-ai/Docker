// Concentration and resilience (UC5): where one failure reaches several services, and how well the recovery of the thing that fails is evidenced. Pure, rule-based, no model.
// It PREDICTS from the dependency records. It never reports an observed effect: only an interruption test can, and none has been run here ("a diagram alone is not a resilience test").
import { records, type Table } from './rcaBrief'

// The wording must match demos/it-risk-estate/demo-questions-estate.json exactly (a test checks): the approved question bank matches on it.
export const CONCENTRATION_QUESTION = "Which systems do other systems depend on, and how well is each one's recovery evidenced?"
export const NEEDS = ['dependency', 'dependent', 'dependency_tier', 'dependent_tier', 'dependency_owner', 'dependent_owner']
/** Demo constant, same as Priorities: a recovery test older than this is stale. */
export const RECOVERY_STALE_DAYS = 180

export interface Affected { name: string; tier: number | null; owner: string; via: string; direct: boolean }
export interface Concentration {
  dependency: string; tier: number | null; owner: string
  affected: Affected[]            // unique services reached, direct and indirect
  tierOneAffected: number; owners: string[]
  concentrated: boolean           // reaches two or more services, or services of two or more owners
  gaps: string[]                  // what the recovery evidence does not support
  recovery: string; observed: 'not tested'
}
export interface ConcentrationView { ok: boolean; sentence: string; rows: Concentration[]; uniqueAffected: string[]; gapCount: number; missing: string[] }

const num = (s: string | undefined) => { if (s === undefined || s === '') return null; const v = Number(s); return Number.isFinite(v) ? v : null }

function gapsOf(r: Record<string, string>): { gaps: string[]; recovery: string } {
  const result = (r.recovery_result ?? '').trim().toLowerCase()
  const days = num(r.days_since_test), target = num(r.rto_target_minutes), actual = num(r.rto_actual_minutes)
  const gaps: string[] = []
  if (result === '' || result === 'never tested' || result === 'none') return { gaps: ['Recovery has never been tested.'], recovery: 'Recovery never tested.' }
  if (result !== 'passed') gaps.push(`The last recovery test result was "${r.recovery_result}".`)
  if (target !== null && actual !== null && actual > target) gaps.push(`Recovery took ${actual} minutes against a ${target}-minute target.`)
  if (days !== null && days > RECOVERY_STALE_DAYS) gaps.push(`The last recovery test was ${days} days ago (over ${RECOVERY_STALE_DAYS}).`)
  const recovery = `${r.test_kind || 'Recovery test'}: ${r.recovery_result}${days !== null ? `, ${days} days ago` : ''}${target !== null && actual !== null ? `, ${actual} of ${target} minutes` : ''}.`
  return { gaps, recovery }
}

/** Predicts what each shared dependency would take with it if it failed. */
export function concentrate(t: Table | null | undefined): ConcentrationView {
  const recs = records(t ?? undefined)
  const missing = NEEDS.filter((c) => !(t?.columns ?? []).map((x) => x.toLowerCase()).includes(c))
  if (!t || missing.length) return { ok: false, sentence: t ? `The answer is missing columns: ${missing.join(', ')}. Nothing was predicted.` : 'Nothing has been read yet.', rows: [], uniqueAffected: [], gapCount: 0, missing }
  const edges = new Map<string, string[]>()           // dependency -> direct dependents
  const info = new Map<string, { tier: number | null; owner: string; rec: Record<string, string> }>()
  for (const r of recs) {
    edges.set(r.dependency, [...(edges.get(r.dependency) ?? []), r.dependent])
    if (!info.has(r.dependency)) info.set(r.dependency, { tier: num(r.dependency_tier), owner: r.dependency_owner, rec: r })
    if (!info.has(r.dependent)) info.set(r.dependent, { tier: num(r.dependent_tier), owner: r.dependent_owner, rec: { ...r, recovery_result: '', test_kind: '', rto_target_minutes: '', rto_actual_minutes: '', days_since_test: '' } })
  }
  const rows: Concentration[] = []
  for (const [dep, direct] of edges) {
    const seen = new Map<string, Affected>()
    const queue = direct.map((n) => ({ n, via: dep, direct: true }))
    while (queue.length) {                              // reaches indirect dependents too; the visited set stops a cycle
      const { n, via, direct: d } = queue.shift()!
      if (n === dep || seen.has(n)) continue
      const i = info.get(n)
      seen.set(n, { name: n, tier: i?.tier ?? null, owner: i?.owner ?? '', via, direct: d })
      for (const next of edges.get(n) ?? []) queue.push({ n: next, via: n, direct: false })
    }
    const affected = [...seen.values()]
    const me = info.get(dep)!
    const g = gapsOf(me.rec)
    const owners = [...new Set(affected.map((a) => a.owner).filter(Boolean))]
    rows.push({ dependency: dep, tier: me.tier, owner: me.owner, affected, tierOneAffected: affected.filter((a) => a.tier === 1).length, owners, concentrated: affected.length >= 2 || owners.length >= 2, gaps: g.gaps, recovery: g.recovery, observed: 'not tested' })
  }
  rows.sort((a, b) => b.affected.length - a.affected.length || b.tierOneAffected - a.tierOneAffected || a.dependency.localeCompare(b.dependency))
  const uniqueAffected = [...new Set(rows.flatMap((r) => r.affected.map((a) => a.name)))].sort()
  const hot = rows.filter((r) => r.concentrated)
  const gapCount = hot.filter((r) => r.gaps.length > 0).length
  const sentence = rows.length === 0
    ? 'No dependency is recorded, so nothing could be predicted. That is not a clean result.'
    : `${hot.length} shared dependenc${hot.length === 1 ? 'y' : 'ies'} would reach ${uniqueAffected.length} service${uniqueAffected.length === 1 ? '' : 's'} in all (each counted once). ${gapCount} of them ${gapCount === 1 ? 'has' : 'have'} a recovery gap. Nothing here is observed: no interruption test has been run.`
  return { ok: true, sentence, rows, uniqueAffected, gapCount, missing: [] }
}

export function concentrationText(v: ConcentrationView): string {
  const lines = [v.sentence, '']
  for (const r of v.rows) {
    lines.push(`${r.dependency} (tier ${r.tier ?? '?'}, owner ${r.owner}): would reach ${r.affected.length} service${r.affected.length === 1 ? '' : 's'}${r.concentrated ? ' (concentration)' : ''}.`)
    for (const a of r.affected) lines.push(`  - ${a.name}${a.direct ? '' : ` (through ${a.via})`}, tier ${a.tier ?? '?'}, ${a.owner}`)
    lines.push(`  Recovery: ${r.recovery}${r.gaps.length ? ' Gaps: ' + r.gaps.join(' ') : ''}`, '  Observed effect: not tested.')
  }
  return lines.join('\n')
}
