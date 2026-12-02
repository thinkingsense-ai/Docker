import { useCallback, useEffect, useMemo, useState } from 'react'
import { api, ApiError } from './api'
import { compose as composeControls } from './controlsModel'
import { compose as composeServices, type Answers } from './servicesModel'
import type { ControlAnswers } from './Controls'
import { acceptWords, asText, draft, kindHint, kindWords, needsReason, stateWords, summary, withReviews, type Decision, type Review, type Reviewed } from './threatDraft'
import { when } from './caseModel'

function Item({ a, onReview }: { a: Reviewed; onReview: (a: Reviewed, d: Decision, reason: string) => Promise<void> }) {
  const [ask, setAsk] = useState<Decision | null>(null)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const go = async (d: Decision) => {
    if (needsReason(d) && !reason.trim()) return setErr('A reason is required.')
    setBusy(true); setErr('')
    try { await onReview(a, d, reason.trim()); setAsk(null); setReason('') } catch (e) { setErr(e instanceof Error ? e.message : 'The review could not be saved.') } finally { setBusy(false) }
  }
  return (
    <li className={'tmitem k-' + a.kind + ' st-' + a.state}>
      <div className="tmhead"><span className="grade" title={kindHint[a.kind]}>{kindWords[a.kind]}</span><span className={'grade' + (a.state === 'accepted' ? ' tone-ok' : a.state === 'rejected' || a.state === 'changed' ? ' tone-warn' : '')}>{stateWords(a.state)}</span></div>
      <p>{a.text}</p>
      <p className="muted small">Basis: {a.basis}. {a.entities.map((e) => `${e.type}: ${e.name}`).join(' · ')}</p>
      {a.review && <p className="muted small">{a.state === 'changed' ? 'The wording changed after ' : ''}{stateWords(a.review.decision)} by {a.review.by}, {when(a.review.at)}{a.review.reason ? `: ${a.review.reason}` : ''}{a.review.reviews > 1 ? ` (${a.review.reviews} reviews)` : ''}</p>}
      {ask === null ? (
        <div className="tmactions">
          <button disabled={busy} onClick={() => void go('accepted')}>{acceptWords(a.kind)}</button>
          <button onClick={() => setAsk('rejected')}>Reject…</button>
          <button onClick={() => setAsk('needs_evidence')}>Needs evidence…</button>
        </div>
      ) : (
        <div className="tmreason">
          <label>{ask === 'rejected' ? 'Why is this wrong or out of scope?' : 'What evidence would settle it?'}<input value={reason} maxLength={500} onChange={(e) => setReason(e.target.value)} /></label>
          <button className="primary" disabled={busy} onClick={() => void go(ask)}>{busy ? 'Saving…' : ask === 'rejected' ? 'Reject' : 'Ask for evidence'}</button>
          <button onClick={() => { setAsk(null); setErr('') }}>Cancel</button>
        </div>
      )}
      {err && <p role="alert" className="error small">{err}</p>}
    </li>
  )
}

/** The draft threat model: rules turn what the Services and Controls lenses found into assertions; a person reviews each one. Nothing here is written by a model, and a review never turns a hypothesis into a fact. */
export default function ThreatModel({ services, controls, onGo, onSignedOut }: { services: Answers | null; controls: ControlAnswers | null; onGo: (t: 'services' | 'controls') => void; onSignedOut: () => void }) {
  const [reviews, setReviews] = useState<Record<string, Review> | null>(null)
  const [err, setErr] = useState('')
  const [copied, setCopied] = useState(false)
  const load = useCallback(async () => {
    try { setReviews((await api.threatReviews()).reviews) } catch (e) { if (e instanceof ApiError && e.status === 401) return onSignedOut(); setErr(e instanceof Error ? e.message : 'The reviews could not be loaded.') }
  }, [onSignedOut])
  useEffect(() => { void load() }, [load])

  const d = useMemo(() => draft(services ? composeServices(services) : null, controls ? composeControls(controls.latest, controls.history) : null), [services, controls])
  const items = useMemo(() => withReviews(d.items, reviews), [d.items, reviews])
  const review = async (a: Reviewed, decision: Decision, reason: string) => {
    try { const r = (await api.reviewThreat({ id: a.id, decision, digest: a.digest, reason })).review; setReviews((x) => ({ ...(x ?? {}), [a.id]: { ...r, reviews: (x?.[a.id]?.reviews ?? 0) + 1 } })) }
    catch (e) { if (e instanceof ApiError && e.status === 401) return onSignedOut(); throw e }
  }
  const copy = async () => { try { await navigator.clipboard.writeText(asText(items)); setCopied(true); window.setTimeout(() => setCopied(false), 2000) } catch { /* clipboard may be blocked */ } }

  return (
    <section className="threat" aria-label="Threat model">
      <p className="notbuilt" role="note"><strong>Draft, proposed by rules.</strong> Each assertion comes from the Services and Controls lenses. No model wrote any of it. A person reviews each one; a hypothesis stays a hypothesis whatever the review says.</p>
      {d.missing.length > 0 && (
        <p className="judgeline tone-warn">Not drafted yet from {d.missing.join(' and ')}. {d.missing.includes('services') && <button className="link" onClick={() => onGo('services')}>Open Services</button>} {d.missing.includes('controls') && <button className="link" onClick={() => onGo('controls')}>Open Controls</button>} and run it, then come back. A part that was not read is not a part with nothing wrong.</p>
      )}
      {err && <p role="alert" className="error">{err}</p>}
      {items.length > 0 && (
        <>
          <p className="svcsummary" role="status">{summary(items)}</p>
          <div className="brief-actions"><button onClick={() => void copy()}>{copied ? 'Copied' : 'Copy as text'}</button><button onClick={() => void load()}>Refresh reviews</button></div>
          <ul className="tmlist">{items.map((a) => <Item key={a.id} a={a} onReview={review} />)}</ul>
          <p className="muted small">Reviews are kept by the layer, append-only, with who and when. Review state is not yet in the Server's decision record, and nothing here approves or changes anything.</p>
        </>
      )}
    </section>
  )
}
