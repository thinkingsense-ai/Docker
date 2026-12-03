import { useCallback, useRef, useState } from 'react'
import { Working, useBusySince } from './Elapsed'
import { ask, ApiError } from './api'
import { BRIEF_PACK, type Table } from './rcaBrief'
import { CONCENTRATION_QUESTION, concentrate, concentrationText } from './concentrationModel'

/** Concentration: which shared dependency would take several services with it, and how well its recovery is evidenced. A prediction from the records, never an observed effect. */
export default function Concentration({ answer, onAnswer, onSignedOut }: { answer: Table | null; onAnswer: (t: Table) => void; onSignedOut: () => void }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [copied, setCopied] = useState(false)
  const abort = useRef<AbortController | null>(null)
  const since = useBusySince(busy)
  const run = useCallback(async () => {
    setErr(''); setBusy(true); abort.current = new AbortController()
    try { const a = await ask(CONCENTRATION_QUESTION, BRIEF_PACK, null, () => {}, abort.current.signal); onAnswer({ columns: a.columns ?? [], rows: a.rows ?? [] }) }
    catch (e) {
      if (e instanceof ApiError && e.status === 401) return onSignedOut()
      if (!(e instanceof DOMException && e.name === 'AbortError')) setErr(e instanceof Error ? e.message : 'The dependencies could not be read.')
    } finally { setBusy(false) }
  }, [onAnswer, onSignedOut])
  const v = answer ? concentrate(answer) : null
  const copy = async () => { if (!v) return; try { await navigator.clipboard.writeText(concentrationText(v)); setCopied(true); window.setTimeout(() => setCopied(false), 2000) } catch { setErr('Copy is blocked in this browser. Select the page text instead.') } }
  return (
    <section className="oversight" aria-label="Concentration">
      <header className="brief-head">
        <h2>Concentration</h2>
        <p className="notbuilt" role="note"><strong>Simulated estate.</strong> This is a prediction from the dependency records. No interruption test has been run, so no effect is observed. A diagram is not a resilience test.</p>
        <div className="brief-actions">
          <button data-tour="concentration-run" onClick={run} disabled={busy}>{busy ? 'Asking…' : v ? 'Read again' : 'Map the dependencies'}</button>
          {busy && <button onClick={() => abort.current?.abort()}>Cancel</button>}
          {v?.ok && <button onClick={copy}>{copied ? 'Copied' : 'Copy as text'}</button>}
        </div>
        {busy && <Working what="Asking the approved question as you" since={since} />}
        {err && <p role="alert" className="error">{err}</p>}
      </header>
      {!v && !busy && <p className="muted">{CONCENTRATION_QUESTION}</p>}
      {v && !v.ok && <p role="alert" className="error">{v.sentence}</p>}
      {v?.ok && (
        <>
          <p role="status"><strong>{v.sentence}</strong></p>
          <ol className="qcards prio" data-tour="concentration-list">
            {v.rows.map((r) => (
              <li key={r.dependency} className={'qcard' + (r.concentrated && r.gaps.length ? ' needs-review' : '')}>
                <h3>{r.dependency} {r.concentrated && <span className="grade tone-warn">Concentration</span>} {r.gaps.length > 0 && <span className="grade tone-bad">Recovery gap</span>}</h3>
                <p className="muted small">tier {r.tier ?? 'unknown'} · owner: {r.owner} · would reach {r.affected.length} service{r.affected.length === 1 ? '' : 's'}{r.tierOneAffected ? `, ${r.tierOneAffected} of the top tier` : ''}</p>
                <ul className="plain">{r.affected.map((a) => <li key={a.name}>{a.name} <span className="muted small">tier {a.tier ?? '?'} · {a.owner}{a.direct ? '' : ` · through ${a.via}`}</span></li>)}</ul>
                <p className="small">{r.recovery}</p>
                {r.gaps.map((g) => <p key={g} className="small tone-bad">{g}</p>)}
                <p className="muted small">Observed effect: not tested.</p>
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  )
}
