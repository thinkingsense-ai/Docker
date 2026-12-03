// Oversight (spec UC7). The CIO view ranks what to fix first with owners and recovery work. "Review required" marks a register entry that new evidence contradicts.
// Pure: it reads the Priorities answer (one approved question over the simulated estate) and reaches nothing itself. It never changes a register entry and never computes residual risk:
// a person in the second line decides what a flagged entry should say.
import type { Priorities, Priority } from './priorityModel'
import { RATINGS, ratingRank, type Rating } from './rating'
import { boundaryWords, type Assessment } from './controlsModel'

export interface Review { system: string; registered: string; current: Rating | null; direction: 'higher' | 'lower' | 'unreadable' | 'contradicted'; why: string; source: 'rating' | 'control' }
export interface ReviewBy { date: string | null; overdue: boolean; text: string }
export interface CioRow { rank: number; system: string; tier: number | null; owner: string; rating: Rating; triggers: string[]; dependents: number; recovery: string; registered: string | null; review: Review | null; reviewBy: ReviewBy; next: string; reason: string }

const asRating = (s: string): Rating | null => (RATINGS as readonly string[]).find((r) => r.toLowerCase() === s.trim().toLowerCase()) as Rating | undefined ?? null

/** One entry, or null when the register agrees with the evidence or has no entry. A rating the register holds that is not one of the four values is flagged, never read as agreement. */
export function reviewOf(p: Priority): Review | null {
  if (!p.registered) return null
  const reg = asRating(p.registered.rating)
  if (!reg) return { system: p.system, registered: p.registered.rating, current: p.rating, direction: 'unreadable', source: 'rating', why: `The register holds "${p.registered.rating}", which is not one of Low, Medium, High or Critical.` }
  const a = ratingRank(reg)!, b = ratingRank(p.rating)!
  if (a === b) return null
  const dir = b > a ? 'higher' : 'lower'
  const by = p.registered.by ? ` by ${p.registered.by}` : ''
  return { system: p.system, registered: reg, current: p.rating, direction: dir, source: 'rating', why: `The register says ${reg}${by}. The evidence now ranks it ${p.rating}: ${p.reason}` }
}

export function reviewRequired(p: Priorities): Review[] { return p.rows.map(reviewOf).filter((x): x is Review => x !== null) }

/** A register entry a control test contradicts: the register records the control as effective and the latest standard test at that boundary failed. A control with no test is not flagged here (it is "not known", never a pass). */
export function controlReviews(a: Assessment | null | undefined): Review[] {
  return (a?.boundaries ?? []).filter((b) => b.contradiction).map((b) => ({
    system: a!.service, registered: b.recorded, current: null, direction: 'contradicted' as const, source: 'control' as const,
    why: `The register records the ${boundaryWords(b.boundary).toLowerCase()} control as ${b.recorded}. Its latest test failed: ${b.test?.evidence || 'the test saw the opposite of the requirement'}`,
  }))
}

function nextStep(p: Priority, review: Review | null): string {
  if (review) return `A second-line person reviews the register entry (${review.registered}) against the evidence.`
  if (!p.registered) return ratingRank(p.rating)! >= 2 ? `${p.rating} and not in the register: send it for assessment from Priorities.` : 'Not in the register. No action proposed at this rating.'
  return 'The register agrees with the evidence.'
}


/** How long a register entry stands before a second-line person looks at it again, by the rating it holds. DEMO CONSTANTS, ours: the head of technology risk has not given a policy. */
export const REVIEW_DAYS: Record<Rating, number> = { Critical: 30, High: 90, Medium: 180, Low: 365 }
const DAY = 86_400_000

/**
 * The date a register entry is next reviewed: when it was assessed plus the interval for its rating. An entry the evidence contradicts is due now. A system with no entry has no date to count from,
 * so it says so rather than inventing one. Pure: `now` is passed in.
 */
export function reviewBy(p: Priority, now: number): ReviewBy {
  if (!p.registered) return { date: null, overdue: false, text: 'No review date: not in the register yet.' }
  const reg = asRating(p.registered.rating)
  if (!reg) return { date: null, overdue: false, text: 'No review date: the register holds a rating that is not one of the four values.' }
  if (reviewOf(p)) return { date: null, overdue: true, text: 'Review now: the evidence no longer matches the entry.' }
  const raw = p.registered.at.trim().replace(' ', 'T')
  const at = Date.parse(/[zZ]$|[+-]\d\d:?\d\d$/.test(raw) ? raw : raw + 'Z')   // the Server sends a time with no zone (Server#142); read as UTC
  if (Number.isNaN(at)) return { date: null, overdue: false, text: 'No review date: the date of the entry could not be read.' }
  const due = new Date(at + REVIEW_DAYS[reg] * DAY)
  const iso = due.toISOString().slice(0, 10)
  const overdue = due.getTime() < now
  return { date: iso, overdue, text: overdue ? `Review was due ${iso} (${REVIEW_DAYS[reg]} days after the ${reg} entry).` : `Review by ${iso} (${REVIEW_DAYS[reg]} days after the ${reg} entry).` }
}

/** The CIO view: the ranked systems, top `limit`, each with its owner, recovery state and what happens next. Order is the Priorities order. */
export function cioView(p: Priorities, limit = 10, now: number = Date.now()): { rows: CioRow[]; total: number; unregisteredHigh: number; sentence: string } {
  const all = p.rows.map((r, i): CioRow => {
    const review = reviewOf(r)
    const rb = reviewBy(r, now)
    return { rank: i + 1, system: r.system, tier: r.tier, owner: r.owner || 'owner not recorded', rating: r.rating, triggers: r.triggers.map(String), dependents: r.dependents, recovery: r.recovery, registered: r.registered?.rating ?? null, review, reviewBy: rb, next: nextStep(r, review), reason: r.reason }
  })
  const reviews = all.filter((r) => r.review).length
  const unregisteredHigh = all.filter((r) => !r.registered && ratingRank(r.rating)! >= 2).length
  const sentence = !all.length ? 'No system was ranked.' : `${all.length} systems ranked. ${reviews} register entr${reviews === 1 ? 'y needs' : 'ies need'} review, ${unregisteredHigh} High or Critical system${unregisteredHigh === 1 ? ' is' : 's are'} not in the register.`
  return { rows: all.slice(0, limit), total: all.length, unregisteredHigh, sentence }
}

export function cioText(v: ReturnType<typeof cioView>): string {
  const L = ['CIO view: what to fix first (simulated estate, invented data)', v.sentence, '']
  for (const r of v.rows) L.push(`${r.rank}. ${r.system} [${r.rating}] owner: ${r.owner}. ${r.reviewBy.text} ${r.recovery} ${r.review ? 'REVIEW REQUIRED: ' + r.review.why : r.next}`)
  if (v.total > v.rows.length) L.push('', `${v.total - v.rows.length} more systems are in Priorities.`)
  return L.join('\n')
}

// ---- CRO view ------------------------------------------------------------------------------------------------------------------------------------------------
// The CRO reads the same ranking for scenarios that could hurt, where the risk is concentrated, and what is not known. "Material" is not defined yet (the head of technology risk
// has not given a test), so scenarios are those rated High or Critical, and the view says so. Residual exposure is not computed: the second line judges it.
export const CONCENTRATION = { minSystems: 2, share: 0.5 } as const   // demo constants: an owner holding at least two High or Critical systems and at least half of them
export interface Scenario { system: string; rating: Rating; lossEvent: string; triggers: string[]; dependents: number }
export interface Concentration { owner: string; count: number; systems: string[]; dependents: number; concentrated: boolean }
export interface Unknown { label: string; count: number; systems: string[] }
export interface CroView { scenarios: Scenario[]; concentration: Concentration[]; unknowns: Unknown[]; reviews: number; sentence: string; residual: string }

export const RESIDUAL_NOTE = 'Residual exposure is not computed here. It depends on how well each control works, and the second line judges that. The register keeps the inherent rating and the control evidence side by side.'

export function croView(p: Priorities, exposureLevel: Rating | null, controls: Assessment | null = null): CroView {
  const high = p.rows.filter((r) => ratingRank(r.rating)! >= 2)
  const scenarios = high.map((r): Scenario => ({ system: r.system, rating: r.rating, lossEvent: r.lossEvent || 'No loss event recorded for this system.', triggers: r.triggers.map(String), dependents: r.dependents }))
  const by = new Map<string, Priority[]>()
  for (const r of high) { const k = r.owner || 'owner not recorded'; by.set(k, [...(by.get(k) ?? []), r]) }
  const concentration = [...by.entries()].map(([owner, rs]): Concentration => ({ owner, count: rs.length, systems: rs.map((r) => r.system), dependents: rs.reduce((n, r) => n + r.dependents, 0), concentrated: rs.length >= CONCENTRATION.minSystems && rs.length / high.length >= CONCENTRATION.share }))
    .sort((a, b) => b.count - a.count || b.dependents - a.dependents || a.owner.localeCompare(b.owner))
  const un = (label: string, f: (r: Priority) => boolean): Unknown => { const rs = p.rows.filter(f); return { label, count: rs.length, systems: rs.map((r) => r.system) } }
  const unknowns = [
    un('High or Critical systems not in the register', (r) => ratingRank(r.rating)! >= 2 && !r.registered),
    un('Systems never tested for recovery', (r) => r.recovery.includes('never')),
    un('Systems with no recovery test on record', (r) => r.recovery.startsWith('No recovery test')),
    un('Systems with no owner recorded', (r) => !r.owner),
  ].filter((u) => u.count > 0)
  if (exposureLevel === null) unknowns.push({ label: 'The exposure rating has not been run, so one trigger could not apply', count: 1, systems: [] })
  if (controls === null) unknowns.push({ label: 'Control tests have not been read, so control entries could not be checked against them', count: 1, systems: [] })
  const reviews = reviewRequired(p).length + controlReviews(controls).length
  const sentence = !p.rows.length ? 'No system was ranked.' : `${scenarios.length} of ${p.rows.length} systems are rated High or Critical. ${concentration.filter((c) => c.concentrated).length} owner${concentration.filter((c) => c.concentrated).length === 1 ? ' holds' : 's hold'} a concentration. ${reviews} register entr${reviews === 1 ? 'y needs' : 'ies need'} review.`
  return { scenarios, concentration, unknowns, reviews, sentence, residual: RESIDUAL_NOTE }
}

export function croText(v: CroView): string {
  const L = ['CRO view (simulated estate, invented data)', v.sentence, '', 'Scenarios (High or Critical; "material" is not defined yet):']
  for (const s of v.scenarios) L.push(`- ${s.system} [${s.rating}]: ${s.lossEvent}`)
  L.push('', 'Concentration by owner:')
  for (const c of v.concentration) L.push(`- ${c.owner}: ${c.count} system${c.count === 1 ? '' : 's'}${c.concentrated ? ' (concentrated)' : ''} (${c.systems.join(', ')})`)
  L.push('', 'What is not known:')
  for (const u of v.unknowns) L.push(`- ${u.label}${u.systems.length ? ': ' + u.systems.join(', ') : ''}`)
  L.push('', v.residual)
  return L.join('\n')
}
