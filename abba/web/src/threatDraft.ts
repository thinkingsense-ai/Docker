// The draft threat model (spec UC3, last piece of slice 4). Rules propose; a person reviews each assertion. Pure: it reads what the Services and Controls lenses already composed.
// Three kinds of assertion are kept apart: a REQUIREMENT (what must hold), a CLAIM (something the estate records or a test run says) and a HYPOTHESIS (something that may be true and has no
// evidence yet). A review never turns a hypothesis into a claim, and a missing result is a hypothesis, never a pass. Nothing here uses a model.
import type { Assessment } from './controlsModel'
import { boundaryWords } from './controlsModel'
import type { Service } from './servicesModel'

export type Kind = 'requirement' | 'claim' | 'hypothesis'
export type EntityType = 'system' | 'service' | 'component' | 'control'
export type Decision = 'accepted' | 'rejected' | 'needs_evidence'
export interface Entity { type: EntityType; name: string }
export interface Assertion { id: string; kind: Kind; entities: Entity[]; text: string; basis: string; digest: string }
export interface Review { id: string; decision: Decision; digest: string; by: string; at: number; reason: string; reviews: number }
export type ReviewState = 'proposed' | Decision | 'changed'
export interface Reviewed extends Assertion { state: ReviewState; review: Review | null }

/** FNV-1a, 32 bits, as 8 hex characters: enough to tell that the text of an assertion changed after it was reviewed. */
export function digestOf(text: string): string {
  let h = 0x811c9dc5
  for (let i = 0; i < text.length; i++) { h ^= text.charCodeAt(i); h = Math.imul(h, 0x01000193) >>> 0 }
  return h.toString(16).padStart(8, '0')
}
const make = (kind: Kind, key: string, entities: Entity[], text: string, basis: string): Assertion => ({ id: `${kind}:${key}`, kind, entities, text, basis, digest: digestOf(text) })

/** The draft: what the two lenses give, as assertions. Either lens may be missing; the draft then says so and holds only what it has. */
export function draft(services: { services: Service[] } | null, controls: Assessment | null): { items: Assertion[]; missing: string[] } {
  const items: Assertion[] = []
  const missing: string[] = []
  if (!services) missing.push('services'); if (!controls) missing.push('controls')
  for (const s of services?.services ?? []) {
    const sys: Entity = { type: 'system', name: s.name }
    for (const d of s.dependents) items.push(make('claim', `${d.name}|depends-on|${s.name}`, [{ type: 'service', name: d.name }, sys], `${d.name} depends on ${s.name}${d.how ? ': ' + d.how : ''}.`, 'estate records'))
    for (const c of s.components.filter((x) => !x.inRecords)) items.push(make('hypothesis', `${s.name}|undeclared|${c.name}`, [sys, { type: 'component', name: c.name }], `${s.name} may run ${c.name} (${c.kind}) that nobody declared. It was seen in the ${c.seenIn} on ${c.lastSeen}. It could be harmless or forgotten.`, 'seen running, not in records'))
    const r = s.recovery
    if (r && r.daysSince === null && r.result.toLowerCase().includes('never')) items.push(make('hypothesis', `${s.name}|recovery|never`, [sys], `${s.name} may not recover within its target, because it has never been tested for recovery.`, 'no recovery test on record'))
    else if (r && r.targetMin !== null && r.actualMin !== null && r.actualMin > r.targetMin) items.push(make('claim', `${s.name}|recovery|missed`, [sys], `${s.name} missed its recovery target: it took ${r.actualMin} minutes against ${r.targetMin}.`, 'recovery test record'))
  }
  if (controls) {
    for (const b of controls.boundaries) {
      const ctl: Entity = { type: 'control', name: `${controls.service}: ${boundaryWords(b.boundary).toLowerCase()}` }
      const key = `${controls.service}|${b.boundary}`
      items.push(make('requirement', `${key}|requirement`, [ctl], b.requirement, `register control ${b.controlId}`))
      if (b.result === 'failed') items.push(make('claim', `${key}|failed`, [ctl], `The ${boundaryWords(b.boundary).toLowerCase()} did not hold its latest test: ${b.test!.evidence || 'the test saw the opposite of the requirement'}`, `test run ${b.test!.runNo}${b.test!.enforcementPoint ? ', stops at ' + b.test!.enforcementPoint : ''}`))
      else if (b.result === 'untested') items.push(make('hypothesis', `${key}|untested`, [ctl], `The ${boundaryWords(b.boundary).toLowerCase()} may not hold: no test result exists for it.`, 'no test result'))
      else items.push(make('claim', `${key}|held`, [ctl], `The ${boundaryWords(b.boundary).toLowerCase()} held its latest test. That covers the tested request only, not the whole service.`, `test run ${b.test!.runNo}`))
    }
    if (!controls.boundaries.length) items.push(make('hypothesis', `${controls.service || 'service'}|no-controls`, [{ type: 'control', name: controls.service || 'the service' }], 'No control is recorded for this service, so none could be tested. A control may be missing.', 'no register entry'))
  }
  const order: Kind[] = ['requirement', 'claim', 'hypothesis']
  items.sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind))
  return { items, missing }
}

/** Joins reviews to the draft. A review of different text (the digest differs) is shown as `changed` and counts as not yet reviewed. */
export function withReviews(items: Assertion[], reviews: Record<string, Review> | null | undefined): Reviewed[] {
  return items.map((a) => {
    const r = reviews?.[a.id] ?? null
    if (!r) return { ...a, state: 'proposed' as const, review: null }
    return { ...a, state: r.digest === a.digest ? r.decision : ('changed' as const), review: r }
  })
}

export const kindWords: Record<Kind, string> = { requirement: 'Requirement', claim: 'Claim', hypothesis: 'Hypothesis' }
export const kindHint: Record<Kind, string> = { requirement: 'What must hold.', claim: 'Something a record or a test run says.', hypothesis: 'May be true. No evidence yet.' }
export const stateWords = (s: ReviewState) => ({ proposed: 'Proposed', accepted: 'Accepted', rejected: 'Rejected', needs_evidence: 'Needs evidence', changed: 'Changed since reviewed' }[s])
/** What "accepted" means for each kind, so a hypothesis is never read as confirmed. */
export const acceptWords = (k: Kind) => (k === 'hypothesis' ? 'Keep as a hypothesis' : k === 'requirement' ? 'Accept requirement' : 'Accept claim')
export const needsReason = (d: Decision) => d !== 'accepted'

export function summary(r: Reviewed[]): string {
  if (!r.length) return 'Nothing to draft yet.'
  const n = (k: Kind) => r.filter((x) => x.kind === k).length
  const done = r.filter((x) => x.state === 'accepted' || x.state === 'rejected' || x.state === 'needs_evidence').length
  const open = r.filter((x) => x.state === 'proposed' || x.state === 'changed').length
  return `${r.length} assertions drafted by rules: ${n('requirement')} requirement${n('requirement') === 1 ? '' : 's'}, ${n('claim')} claim${n('claim') === 1 ? '' : 's'}, ${n('hypothesis')} hypothes${n('hypothesis') === 1 ? 'is' : 'es'}. ${done} reviewed, ${open} still to review.`
}

/** Copy as text: every assertion with its kind, evidence and review state. A draft is labelled as one until every assertion has a review. */
export function asText(r: Reviewed[]): string {
  const open = r.filter((x) => x.state === 'proposed' || x.state === 'changed').length
  const out = [open ? `DRAFT threat model: ${open} assertion${open === 1 ? '' : 's'} not yet reviewed.` : 'Threat model: every assertion reviewed.', summary(r), '']
  for (const x of r) {
    out.push(`[${kindWords[x.kind]}] ${x.text}`, `  Basis: ${x.basis}. Entities: ${x.entities.map((e) => `${e.type} ${e.name}`).join('; ')}.`)
    out.push(x.review && x.state !== 'changed' ? `  ${stateWords(x.state)} by ${x.review.by}${x.review.reason ? ': ' + x.review.reason : ''}` : `  ${stateWords(x.state)}`)
  }
  return out.join('\n')
}
