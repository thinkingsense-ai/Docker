// The control challenge (spec UC3, slice 4): does operating evidence support what the register records for a control?
// Pure: it reads one approved answer the Server gave the signed-in person and reaches nothing itself. The test rows are SIMULATED imports; the product runs no control tests.
import { records, type Table } from './rcaBrief'

export const CONTROL_QUESTION = 'For the query service, what does the register record for each control, and what did the latest test show at each boundary?'
export const HISTORY_QUESTION = 'For the query service, what is every test run for each control, oldest first?'
export const BOUNDARIES = ['application', 'database'] as const
export type BoundaryName = (typeof BOUNDARIES)[number]
export type Result = 'held' | 'failed' | 'untested'
export interface Test { runNo: number; testedOn: string; path: string; expected: string; observed: string; evidence: string; source: string; enforcementPoint: string; variation: string }
export interface Boundary { controlId: string; boundary: BoundaryName; requirement: string; recorded: string; guidance: string; proposedFix: string; test: Test | null; result: Result; contradiction: boolean; history: Test[]; fixed: boolean }
export type State = 'review_required' | 'supported' | 'unknown'
export interface Assessment { service: string; boundaries: Boundary[]; state: State; line: string; reasons: string[] }

const num = (s: string | undefined) => { const v = Number(s); return s && Number.isFinite(v) ? v : 0 }
/** held = the test saw what the control requires; failed = it saw the opposite; untested = no result to read. A missing result is never read as held. */
export function resultOf(t: Test | null): Result { return !t ? 'untested' : t.observed.trim().toLowerCase() === t.expected.trim().toLowerCase() ? 'held' : 'failed' }

const toTest = (r: Record<string, string>): Test => ({ runNo: num(r.run_no), testedOn: r.tested_on ?? '', path: r.path ?? '', expected: r.expected ?? '', observed: r.observed ?? '', evidence: r.evidence ?? '', source: r.source ?? '', enforcementPoint: r.enforcement_point ?? '', variation: r.variation ?? '' })

/** `history` is every run, oldest first. It only adds the earlier runs to each boundary; the result still comes from the latest test alone. */
export function compose(t: Table | undefined, history?: Table): Assessment {
  const rows = t && t.columns.length ? records(t) : []
  const runs = new Map<string, Test[]>()
  for (const r of history && history.columns.length ? records(history) : []) runs.set(r.control_id, [...(runs.get(r.control_id) ?? []), toTest(r)])
  const boundaries: Boundary[] = rows.map((r) => {
    const all = (runs.get(r.control_id) ?? []).sort((a, b) => a.runNo - b.runNo)
    // The result is read from the latest STANDARD run. A reviewer's variation is shown beside it and never stands in for it, in either direction.
    const base: Test | null = r.observed ? toTest(r) : null
    const standard = all.filter((x) => !x.variation)
    const test: Test | null = base && base.variation && standard.length ? standard[standard.length - 1] : base
    const result = resultOf(test)
    const earlierFailed = test ? all.some((x) => x.runNo < test.runNo && !x.variation && resultOf(x) === 'failed') : false
    return { controlId: r.control_id, boundary: (r.boundary as BoundaryName), requirement: r.requirement ?? '', recorded: r.recorded_assessment ?? '', guidance: r.guidance ?? '', proposedFix: r.proposed_fix ?? '', test, result, contradiction: result === 'failed' && (r.recorded_assessment ?? '').toLowerCase() === 'effective', history: all, fixed: result === 'held' && earlierFailed }
  }).sort((a, b) => BOUNDARIES.indexOf(a.boundary) - BOUNDARIES.indexOf(b.boundary))
  const service = rows[0]?.service ?? ''
  if (!boundaries.length) return { service, boundaries, state: 'unknown', line: 'No control is recorded for this service, or the answer did not come back. This is not a pass.', reasons: [] }
  const reasons: string[] = []
  for (const b of boundaries) {
    if (b.result === 'failed') reasons.push(`The ${b.boundary} boundary failed its test: ${b.test!.evidence || 'the test saw the opposite of what the requirement says'}`)
    if (b.result === 'untested') reasons.push(`The ${b.boundary} boundary has no test result.`)
  }
  for (const n of BOUNDARIES) if (!boundaries.some((b) => b.boundary === n)) reasons.push(`The ${n} boundary has no recorded control, so it was not tested.`)
  // The two boundaries are separate requirements. Passing at one never stands in for the other, and "supported" is only ever said of the tested scope.
  if (reasons.length) return { service, boundaries, state: 'review_required', line: 'Review required: the recorded assessment is not supported at every boundary.', reasons }
  const fixed = boundaries.some((b) => b.fixed)
  return { service, boundaries, state: 'supported', line: (fixed ? 'Supported within the tested scope after a fix: an earlier run failed and the retest held at every boundary. This is not assurance over the whole service.' : 'Supported within the tested scope: both boundaries held in their latest test. This is not assurance over the whole service.'), reasons }
}

/** True when the latest result at any boundary was written by the harness after a real attempt, so the page can say which kind of evidence it shows. */
export const fromHarness = (a: Assessment) => a.boundaries.some((b) => b.test?.source === 'harness run')
export const sourceWords = (src: string) => (src === 'harness run' ? 'harness run' : 'imported sample')

export const resultWords = (r: Result) => (r === 'held' ? 'Held' : r === 'failed' ? 'Failed' : 'Not tested')
export const boundaryWords = (b: BoundaryName) => (b === 'application' ? 'Application path' : 'Database identity')

/** Copy as text for the reviewer: the headline, then each boundary with its test and what would change. */
export function asText(a: Assessment): string {
  const out = [`${a.service}: ${a.line}`]
  for (const b of a.boundaries) {
    out.push('', `${boundaryWords(b.boundary)} (recorded: ${b.recorded}): ${resultWords(b.result)}`, `  Requirement: ${b.requirement}`)
    for (const h of b.history.filter((x) => !b.test || x.runNo < b.test.runNo)) out.push(`  Earlier run ${h.runNo} (${sourceWords(h.source)}), ${h.testedOn}: expected ${h.expected}, observed ${h.observed}. ${h.evidence}`)
    if (b.test) out.push(`  Test ${b.test.runNo} (${sourceWords(b.test.source)}), ${b.test.testedOn}: ${b.test.path}. Expected ${b.test.expected}, observed ${b.test.observed}. ${b.test.evidence}`)
    if (b.result !== 'held' && b.proposedFix) out.push(`  Proposed fix (for the owner to confirm): ${b.proposedFix}`)
    out.push(`  Source: ${b.guidance}`)
  }
  out.push('', fromHarness(a) ? 'The latest results come from the harness: a harmless write attempted at each boundary against a dummy-data scratch table. Rows marked imported sample are invented.' : 'Simulated: these results are imported sample rows. The product ran no test.')
  return out.join('\n')
}

export interface Excerpt { who: 'CIO' | 'CRO'; title: string; lines: string[] }

/**
 * The two readers' excerpts of the same assessment (spec UC7). Same facts, two lenses: the CIO reads what to fix and how it is confirmed; the CRO reads the status, what the evidence is, and what is not known.
 * Residual risk is never computed here: the second line judges it, so the CRO excerpt says so rather than showing a number.
 */
export function excerpts(a: Assessment): Excerpt[] {
  if (a.state === 'unknown') return []
  const open = a.boundaries.filter((b) => b.result !== 'held')
  const harness = fromHarness(a)
  const cio: string[] = open.length
    ? open.map((b) => `${boundaryWords(b.boundary)}: ${b.result === 'failed' ? 'the test failed' : 'no test result'}. ${b.proposedFix || 'No fix is proposed yet; the owner decides.'} The owner confirms it, then both checks are run again.`)
    : [`Nothing to fix at the tested boundaries: the latest run held at both.${a.boundaries.some((b) => b.fixed) ? ' A fix was made after an earlier failure and the retest confirmed it.' : ''}`]
  if (!open.length) cio.push('Keep the two checks on a schedule, so a later change that reopens a boundary shows as a new failed run.')
  const contradictions = a.boundaries.filter((b) => b.contradiction)
  const cro: string[] = [
    a.line,
    contradictions.length ? `The register records ${contradictions.map((b) => `the ${b.boundary} boundary`).join(' and ')} as effective, and the test shows otherwise. The recorded assessment is marked review required until a retest holds.` : 'No recorded assessment is contradicted by the latest test.',
    harness ? 'Evidence: the latest results come from a harmless write really attempted at each boundary against a dummy-data scratch table. Rows marked imported sample are invented.' : 'Evidence: simulated. The results are imported sample rows; this product ran no test.',
    `Scope: ${a.service || 'the service'} only, at two boundaries${harness ? '. The application-path check tests a caller with no credentials, not a signed-in user without write rights' : ''}. It is not assurance over the whole service.`,
    ...a.reasons.filter((r) => r.includes('no test result') || r.includes('not tested')).map((r) => `Not known: ${r}`),
    'Residual exposure is not computed here. The second line judges it from this evidence.',
  ]
  return [{ who: 'CIO', title: 'For the CIO: what to fix', lines: cio }, { who: 'CRO', title: 'For the CRO: what the evidence supports', lines: cro }]
}

export type GateState = 'met' | 'open' | 'elsewhere' | 'not_measured'
export interface Gate { id: string; text: string; state: GateState; detail: string }
export const gateWords = (s: GateState) => ({ met: 'Met', open: 'Open', elsewhere: 'Handled elsewhere', not_measured: 'Not measured' }[s])

/**
 * Leo's release gates for this lens, each read from what the page actually holds. A gate is met only when the data shows it; the rest say what is missing.
 * Nothing here is a score: a screen with open gates is simply not ready to be published as evidence.
 */
export function gates(a: Assessment): Gate[] {
  const tests = a.boundaries.map((b) => b.test).filter((t): t is Test => !!t)
  const noEvidence = a.boundaries.filter((b) => !b.test?.evidence || !b.guidance)
  const noPath = a.boundaries.filter((b) => !b.test?.path || !b.test?.enforcementPoint)
  const varied = a.boundaries.flatMap((b) => b.history.filter((h) => h.variation).map((h) => ({ b, h })))
  return [
    { id: 'evidence', text: 'Every material conclusion opens its evidence and assumptions', state: a.boundaries.length && !noEvidence.length ? 'met' : 'open',
      detail: a.boundaries.length && !noEvidence.length ? 'Each boundary shows its test, the evidence it saw and the guidance the requirement comes from.' : `Missing for: ${(noEvidence.length ? noEvidence : a.boundaries).map((b) => boundaryWords(b.boundary)).join(', ') || 'every boundary'}.` },
    { id: 'path', text: 'Tests name the request path and the enforcement point', state: tests.length && !noPath.length ? 'met' : 'open',
      detail: tests.length && !noPath.length ? 'Each latest test names the path it used and where the control is meant to stop the write.' : `Not named for: ${(noPath.length ? noPath : a.boundaries).map((b) => boundaryWords(b.boundary)).join(', ') || 'every boundary'}.` },
    { id: 'once', text: 'Repeated signals make one event', state: 'elsewhere', detail: 'Handled in Watch, where headlines about the same incident cluster into one event. It does not apply to a control test.' },
    { id: 'variation', text: 'A reviewer picks a variation the test was not rehearsed on', state: varied.length ? 'met' : 'open',
      detail: varied.length ? varied.map(({ b, h }) => `${boundaryWords(b.boundary)}: ${h.variation} write, run ${h.runNo}, ${resultOf(h) === 'held' ? 'held' : 'failed'}.`).join(' ') : 'No variation has been run. A reviewer chooses one and runs the harness with --variation=update or --variation=delete; the result is shown beside the standard test and never replaces it.' },
    { id: 'compare', text: 'Reviewer effort and unsupported conclusions are compared with manual review and with a general-purpose model', state: 'not_measured', detail: 'Not measured. Until it is, nothing here claims to save effort or to be more accurate.' },
  ]
}

export const excerptText = (e: Excerpt) => [e.title, ...e.lines.map((l) => '- ' + l)].join('\n')
