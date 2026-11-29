import { useEffect, useRef, useState } from 'react'
import { Working, useBusySince } from './Elapsed'
import { ask, ApiError } from './api'
import { BRIEF_PACK, type Table } from './rcaBrief'
import { CLAIM_TYPES, WATCH_QUESTION, actionFor, claimLabel, composeWatch, stageDots, statusText, watchSummary } from './watchModel'
import { verdictLabel } from './rcaBrief'
import { SOURCES_QUESTION, composeSources, summaryLine } from './sourcesModel'

/** Watch: the incident stories being followed. The list is one approved question asked as the signed-in person; nothing is traced or published without a button press. */
export default function Watch({ table, sources, onLoaded, onSources, onBrief, onAsk, onSignedOut }: {
  table: Table | null; sources: Table | null; onLoaded: (t: Table) => void; onSources: (t: Table) => void; onBrief: () => void; onAsk: (q: string) => void; onSignedOut: () => void
}) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const abort = useRef<AbortController | null>(null)
  const since = useBusySince(busy)

  async function load() {
    setBusy(true); setErr(''); abort.current = new AbortController()
    try { const a = await ask(WATCH_QUESTION, BRIEF_PACK, null, () => {}, abort.current.signal); onLoaded({ columns: a.columns ?? [], rows: a.rows ?? [] }) }
    catch (e) {
      if (e instanceof ApiError && e.status === 401) return onSignedOut()
      if (!(e instanceof DOMException && e.name === 'AbortError')) setErr(e instanceof Error ? e.message : 'The list could not be loaded.')
    } finally { setBusy(false) }
    if (!abort.current?.signal.aborted) {      // the feed's health line: a second approved question, and a failure here never hides the list
      try { const h = await ask(SOURCES_QUESTION, BRIEF_PACK, null, () => {}, abort.current?.signal); onSources({ columns: h.columns ?? [], rows: h.rows ?? [] }) } catch { /* the line is simply absent */ }
    }
  }
  useEffect(() => { if (table === null) void load(); return () => abort.current?.abort() }, [])   // eslint-disable-line react-hooks/exhaustive-deps

  const list = table ? composeWatch(table) : []
  const sum = watchSummary(list)
  const health = sources ? summaryLine(composeSources(sources), new Date()) : null
  return (
    <section className="watch" aria-labelledby="watch-h">
      <header className="watch-head">
        <h2 id="watch-h">Watch</h2>
        <button onClick={load} disabled={busy}>{busy ? 'Loading…' : 'Refresh'}</button>
      </header>
      <p className="muted small">Incident stories being followed. Nothing is traced or published without a person pressing a button. Events under review marked &ldquo;claim not yet tested&rdquo; come from the feed and are leads to read, not findings; the traced ones are the seeded cases.</p>
      {health && <p className={health.ok ? 'srcline ok' : 'srcline warn'} role="status">Feed: {health.text}</p>}
      {err && <p role="alert" className="error">{err}</p>}
      {table && list.length > 0 && (
        <ul className="tiles" aria-label="Summary">
          <li><strong>{sum.total}</strong><span>events under review</span></li>
          <li><strong>{sum.traced}</strong><span>traced to a root cause</span></li>
          <li><strong>{sum.untested}</strong><span>claims not yet tested</span></li>
          <li><strong>{sum.openIncidents}</strong><span>incidents still open</span></li>
        </ul>
      )}
      {busy && <Working what={table ? 'Refreshing events under review' : 'Loading events under review'} since={since} />}
      {table && list.length === 0 && <p className="empty">The Server returned no events under review. This stack may not carry the incident data.</p>}
      <ul className="candidates">
        {list.map((c) => {
          const act = actionFor(c)
          return (
            <li key={c.id} className="candidate" data-tour="watch-card">
              <h3>{c.title}</h3>
              <p className="cmeta">
                <span className="grade" title={CLAIM_TYPES[c.claimType]?.meaning}>{claimLabel(c.claimType)}</span>
                <span className={'status ' + c.status}>{statusText(c)}</span>
                <span className="muted small">First seen {c.firstSeen}</span>
              </p>
              <ol className="dots" aria-label="From detection to action">{stageDots(c).map((d) => <li key={d.label} className={d.done ? 'done' : ''}><span aria-hidden>{d.done ? '●' : '○'}</span> {d.label}</li>)}</ol>
              <p>{c.summary}</p>
              {c.leadUrl && <p className="small">Lead: <a href={c.leadUrl} target="_blank" rel="noopener noreferrer">{c.leadSource || 'open the headline'}</a> <span className="muted">(opens the publisher's page)</span></p>}
              {c.status === 'traced' && c.verdict && <p className="verdict small">Verdict on the claim: <strong>{verdictLabel(c.verdict)}</strong>{c.openIncidents ? `; ${c.openIncidents} incident${c.openIncidents === 1 ? '' : 's'} still open` : ''}.</p>}
              <p>
                {act.kind === 'brief' && <button className="primary" onClick={onBrief}>Open the problem record</button>}
                {act.kind === 'ask' && <button className="primary" onClick={() => onAsk(act.question)}>{act.label}</button>}
                {act.kind === 'wait' && <span className="muted small">{act.why}</span>}
              </p>
            </li>
          )
        })}
      </ul>
    </section>
  )
}
