// The Services lens (spec UC1): for the systems an incident like this would hit, what depends on them, what is seen running on them, and where the records and the systems differ.
// Pure: it reads three answers the Server gave the signed-in person (approved questions over the simulated estate) and reaches nothing itself.
import { records, type Table } from './rcaBrief'
import { QUESTIONS as EXPOSURE_QUESTIONS } from './exposureModel'

export const SERVICES_CASE = 'nov-2026-cluster'
export type SKey = 'recovery' | 'dependents' | 'components'
export const SERVICE_QUESTIONS: { key: SKey; text: string; short: string }[] = [
  { key: 'recovery', text: EXPOSURE_QUESTIONS.find((q) => q.key === 'recovery')!.text, short: 'Recovery' },
  { key: 'dependents', text: 'Which services depend on the systems that run the affected technology, and how?', short: 'Dependants' },
  { key: 'components', text: 'What do we see running on those systems, and which of it is missing from our records?', short: 'What is running' },
]
/** The case ids the estate has a mapping for. A case outside this list has no Services lens yet, and says so. */
export const MAPPED_CASES = [SERVICES_CASE]
export const hasServices = (caseIds: string[] | undefined) => (caseIds ?? []).some((c) => MAPPED_CASES.includes(c))

export interface Dependent { name: string; tier: number | null; how: string }
export interface Component { name: string; kind: string; seenIn: string; lastSeen: string; inRecords: boolean; proposed: string }
export interface Recovery { daysSince: number | null; result: string; testedOn: string; targetMin: number | null; actualMin: number | null }
export interface Service { name: string; tier: number | null; dependents: Dependent[]; components: Component[]; recovery: Recovery | null; gaps: number }
export interface Finding { system: string; component: string; text: string; proposed: string }
export type Answers = Partial<Record<SKey, Table>>

const num = (s: string | undefined | null) => { if (s === undefined || s === null || s === '') return null; const v = Number(s); return Number.isFinite(v) ? v : null }

/** What the lens shows: one service per affected system, ordered most critical first (tier 1, then the name). A missing answer leaves that part empty and `missing` names it, so the page never shows "nothing depends on it" when it did not ask. */
export function compose(a: Answers): { services: Service[]; findings: Finding[]; missing: SKey[] } {
  const missing = SERVICE_QUESTIONS.map((q) => q.key).filter((k) => !a[k] || !a[k]!.columns.length)
  const by = new Map<string, Service>()
  const svc = (name: string, tier: number | null): Service => {
    let s = by.get(name)
    if (!s) { s = { name, tier, dependents: [], components: [], recovery: null, gaps: 0 }; by.set(name, s) }
    if (s.tier === null && tier !== null) s.tier = tier
    return s
  }
  for (const r of records(a.recovery)) {
    const s = svc(r.system, num(r.tier))
    const never = (r.result ?? '').toLowerCase().includes('never')
    s.recovery = { daysSince: never ? null : num(r.days_since_test), result: r.result ?? '', testedOn: r.tested_on ?? '', targetMin: num(r.rto_target_minutes), actualMin: num(r.rto_actual_minutes) }
  }
  for (const r of records(a.dependents)) svc(r.system, num(r.tier)).dependents.push({ name: r.dependent, tier: num(r.dependent_tier), how: r.how ?? '' })
  const findings: Finding[] = []
  for (const r of records(a.components)) {
    const s = svc(r.system, null)
    const c: Component = { name: r.component, kind: r.kind ?? '', seenIn: r.seen_in ?? '', lastSeen: r.last_seen ?? '', inRecords: (r.in_records ?? '').toLowerCase() === 'yes', proposed: r.proposed_record ?? '' }
    s.components.push(c)
    if (!c.inRecords) { s.gaps++; findings.push({ system: s.name, component: c.name, text: `${c.name} (${c.kind}) was seen in the ${c.seenIn} on ${c.lastSeen} and is not in our records.`, proposed: c.proposed }) }
  }
  const services = [...by.values()].sort((x, y) => (x.tier ?? 9) - (y.tier ?? 9) || x.name.localeCompare(y.name))
  return { services, findings, missing }
}

/** One line on recovery: never tested is said plainly, and a missing answer is not read as "tested". */
export function recoveryLine(r: Recovery | null): string {
  if (!r) return 'Recovery test: not asked.'
  if (r.daysSince === null) return r.result.toLowerCase().includes('never') ? 'Recovery test: never tested.' : 'Recovery test: no date recorded.'
  const over = r.targetMin !== null && r.actualMin !== null && r.actualMin > r.targetMin ? ` It took ${r.actualMin} minutes against a ${r.targetMin}-minute target.` : ''
  return `Recovery tested ${r.daysSince} days ago (${r.result}).${over}`
}

/** The strip above the services: how many are in scope, how many dependants hang on them, and how many gaps the records have. */
export function summaryLine(m: ReturnType<typeof compose>): string {
  if (!m.services.length) return 'No system in the estate runs the technology this case names.'
  const deps = new Set(m.services.flatMap((s) => s.dependents.map((d) => d.name))).size
  const gaps = m.findings.length
  return `${m.services.length} system${m.services.length === 1 ? '' : 's'} in scope, ${deps} service${deps === 1 ? '' : 's'} depending on them, ${gaps} component${gaps === 1 ? '' : 's'} seen but not in the records.`
}

/** The stage a services answer is missing for, in words (shown instead of an empty section). */
export const missingWords = (k: SKey) => ({ recovery: 'recovery tests', dependents: 'dependants', components: 'what is running' }[k])
