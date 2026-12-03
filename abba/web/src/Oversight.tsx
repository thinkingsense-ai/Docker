import { useCallback, useRef, useState } from 'react'
import { Working, useBusySince } from './Elapsed'
import { ask, ApiError } from './api'
import { BRIEF_PACK, type Table } from './rcaBrief'
import { PRIORITY_QUESTION, prioritise } from './priorityModel'
import { cioText, cioView, controlReviews, croText, croView } from './oversightModel'
import { compose as composeControls } from './controlsModel'
import type { ControlAnswers } from './Controls'
import { ratingRank, type Rating } from './rating'

/** Oversight: the CIO view (what to fix first, with owners and recovery) and the register entries that new evidence contradicts. Reads the Priorities answer; changes nothing. */
export default function Oversight({ answer, controls, exposureLevel, onAnswer, onSignedOut }: { answer: Table | null; controls: ControlAnswers | null; exposureLevel: Rating | null; onAnswer: (t: Table) => void; onSignedOut: () => void }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [all, setAll] = useState(false)
  const [copied, setCopied] = useState(false)
  const [who, setWho] = useState<'cio' | 'cro'>('cio')
  const abort = useRef<AbortController | null>(null)
  const since = useBusySince(busy)

  const run = useCallback(async () => {
    setErr(''); setBusy(true); abort.current = new AbortController()
    try { const a = await ask(PRIORITY_QUESTION, BRIEF_PACK, null, () => {}, abort.current.signal); onAnswer({ columns: a.columns ?? [], rows: a.rows ?? [] }) }
    catch (e) {
      if (e instanceof ApiError && e.status === 401) return onSignedOut()
      if (!(e instanceof DOMException && e.name === 'AbortError')) setErr(e instanceof Error ? e.message : 'The view could not be built.')
    } finally { setBusy(false) }
  }, [onAnswer, onSignedOut])

  const p = answer ? prioritise(answer, { exposureLevel }) : null
  const v = p?.ok ? cioView(p, all ? 1000 : 10) : null
  const review = v ? v.rows.filter((r) => r.review) : []
  const ctl = controls ? composeControls(controls.latest, controls.history) : null
  const cro = p?.ok ? croView(p, exposureLevel, ctl) : null
  const ctlReviews = controlReviews(ctl)
  const copy = async () => { if (!v || !cro) return; try { await navigator.clipboard.writeText(who === 'cio' ? cioText(v) : croText(cro)); setCopied(true); window.setTimeout(() => setCopied(false), 2000) } catch { setErr('Copy is blocked in this browser. Select the page text instead.') } }

  return (
    <section className="oversight" aria-label="Oversight">
      <header className="brief-head">
        <h2>Oversight</h2>
        <p className="notbuilt" role="note"><strong>Simulated estate.</strong> Invented data for an invented firm. This view reads the Priorities ranking and the risk register. It changes nothing and does not compute residual risk: a second-line person decides what a flagged entry should say.</p>
        <div className="brief-actions" role="group" aria-label="View">
          <button className={who === 'cio' ? 'primary' : ''} aria-pressed={who === 'cio'} onClick={() => setWho('cio')}>CIO view</button>
          <button className={who === 'cro' ? 'primary' : ''} aria-pressed={who === 'cro'} onClick={() => setWho('cro')} data-tour="oversight-cro">CRO view</button>
          <button data-tour="oversight-run" onClick={run} disabled={busy}>{busy ? 'Asking…' : p ? 'Read again' : 'Build the view'}</button>
          {busy && <button onClick={() => abort.current?.abort()}>Cancel</button>}
          {v && <button onClick={copy}>{copied ? 'Copied' : 'Copy as text'}</button>}
        </div>
        {busy && <Working what="Asking the approved question as you" since={since} />}
        {err && <p role="alert" className="error">{err}</p>}
      </header>
      {!p && !busy && <p className="muted">{PRIORITY_QUESTION}</p>}
      {p && !p.ok && <p role="alert" className="error">{p.sentence}</p>}
      {v && who === 'cio' && (
        <>
          <p role="status"><strong>{v.sentence}</strong></p>
          {(review.length > 0 || ctlReviews.length > 0) && (
            <div className="reviewbox" role="region" aria-label="Review required">
              <h3><span className="grade tone-warn">Review required</span> New evidence contradicts the register</h3>
              <ul>{review.map((r) => <li key={r.system}><strong>{r.system}</strong>: {r.review!.why}</li>)}{ctlReviews.map((r) => <li key={r.system + r.why}><strong>{r.system} (control)</strong>: {r.why}</li>)}</ul>
              <p className="muted small">Nothing is changed. A second-line person records a new assessment or confirms the old one.</p>
            </div>
          )}
          {!ctl && <p className="muted small" role="note">Control tests have not been read, so register entries for controls were not checked against them. Open Controls and run it, then come back. That is not a clean result.</p>}
          <ol className="qcards prio" data-tour="oversight-list">
            {v.rows.map((r) => {
              const k = ratingRank(r.rating) ?? 0
              return (
                <li key={r.system} className={'qcard' + (r.review ? ' needs-review' : '')}>
                  <h3><span className="muted">{r.rank}.</span> {r.system} {r.review && <span className="grade tone-warn">Review required</span>}</h3>
                  <p className={'prio-rating l' + k}><strong>{r.rating}</strong> <span className="muted small">{r.tier ? `tier ${r.tier}` : 'tier unknown'} · {r.dependents} dependant{r.dependents === 1 ? '' : 's'} · owner: {r.owner}</span></p>
                  <p className="small">{r.recovery} {r.registered ? <>Register: <strong>{r.registered}</strong>.</> : 'Not in the register.'}</p>
                  <p className={'small' + (r.reviewBy.overdue ? ' tone-warn' : '')}><strong>Review:</strong> {r.reviewBy.text} Owner: {r.owner}.</p>
                  <p className="small"><strong>Next:</strong> {r.next}</p>
                </li>
              )
            })}
          </ol>
          {v.total > 10 && <button onClick={() => setAll((x) => !x)}>{all ? 'Show the top 10' : `Show all ${v.total}`}</button>}
        </>
      )}
      {cro && who === 'cro' && (
        <div data-tour="oversight-cro-body">
          <p role="status"><strong>{cro.sentence}</strong></p>
          <h3>Scenarios</h3>
          <p className="muted small">Systems rated High or Critical, with what would happen if each failed. &quot;Material&quot; is not defined yet, so this is not a materiality list.</p>
          {cro.scenarios.length === 0 ? <p className="muted">No system is rated High or Critical.</p> : (
            <ul className="plain">{cro.scenarios.map((s) => <li key={s.system}><strong>{s.system}</strong> <span className="grade">{s.rating}</span> {s.dependents} dependant{s.dependents === 1 ? '' : 's'}<br /><span className="muted small">{s.lossEvent}</span></li>)}</ul>
          )}
          <h3>Concentration</h3>
          <p className="muted small">Who owns the High and Critical systems. An owner with at least two, and at least half of them, is flagged (a demo constant).</p>
          <ul className="plain">{cro.concentration.map((c) => <li key={c.owner}><strong>{c.owner}</strong>: {c.count} system{c.count === 1 ? '' : 's'}, {c.dependents} dependant{c.dependents === 1 ? '' : 's'} {c.concentrated && <span className="grade tone-warn">Concentrated</span>}<br /><span className="muted small">{c.systems.join(', ')}</span></li>)}</ul>
          <h3>What is not known</h3>
          {cro.unknowns.length === 0 ? <p className="muted">Nothing the rules can see is missing.</p> : <ul className="plain">{cro.unknowns.map((u) => <li key={u.label}>{u.label}{u.systems.length ? <>: <span className="muted small">{u.systems.join(', ')}</span></> : null}</li>)}</ul>}
          <h3>Residual exposure</h3>
          <p className="small">{cro.residual}</p>
          {cro.reviews > 0 && <p className="judgeline tone-warn">{cro.reviews} register entr{cro.reviews === 1 ? 'y needs' : 'ies need'} review. See the CIO view.</p>}
        </div>
      )}
    </section>
  )
}
