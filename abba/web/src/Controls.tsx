import { useCallback, useRef, useState } from 'react'
import { Working, useBusySince } from './Elapsed'
import { ask, ApiError } from './api'
import { BRIEF_PACK, type Table } from './rcaBrief'
import { asText, boundaryWords, compose, CONTROL_QUESTION, excerptText, excerpts, gateWords, gates, HISTORY_QUESTION, fromHarness, resultWords, sourceWords, type Boundary } from './controlsModel'

export interface ControlAnswers { latest: Table; history: Table }

function Card({ b }: { b: Boundary }) {
  return (
    <li className={'ctlcard res-' + b.result}>
      <header>
        <h3>{boundaryWords(b.boundary)}</h3>
        <span className="grade">Recorded: {b.recorded}</span>
        <span className={'grade tone-' + (b.result === 'held' ? 'ok' : 'bad')}>{resultWords(b.result)}</span>
      </header>
      <p>{b.requirement}</p>
      {b.test ? (
        <p className="small"><strong>Test {b.test.runNo}, {b.test.testedOn}.</strong> <span className="grade">{sourceWords(b.test.source)}</span>{b.test.enforcementPoint && <span className="muted small"> Stops at: {b.test.enforcementPoint}.</span>} {b.test.path}. Expected <em>{b.test.expected}</em>, observed <em>{b.test.observed}</em>.<br /><span className="muted">{b.test.evidence}</span></p>
      ) : <p className="small muted">No test result for this boundary.</p>}
      {b.contradiction && <p className="judgeline tone-bad">The register records this control as {b.recorded}. The test shows otherwise.</p>}
      {b.result !== 'held' && b.proposedFix && <p className="small"><strong>Proposed fix, for the owner to confirm:</strong> {b.proposedFix} Nothing is changed by this page.</p>}
      {(b.history.length > 1 || b.history.some((h) => h.variation)) && (
        <details open={b.fixed}><summary>Every run ({b.history.length}){b.fixed ? ': failed, then fixed' : ''}</summary>
          <ol className="ctlruns">{b.history.map((h) => <li key={h.runNo}><strong>Run {h.runNo}, {h.testedOn} ({sourceWords(h.source)}{h.variation ? `, variation: ${h.variation}` : ''}):</strong> expected {h.expected}, observed {h.observed}. <span className="muted">{h.evidence}</span></li>)}</ol>
        </details>)}
      <p className="muted small">Source: {b.guidance}. Guidance, not evidence of a flaw.</p>
    </li>
  )
}

/** The control challenge: the register's recorded assessment set against the latest test at each of two boundaries. One approved question asked as you; the test rows are simulated imports. */
export default function Controls({ answer, onAnswer, onSignedOut, standalone }: { answer?: ControlAnswers | null; onAnswer?: (t: ControlAnswers) => void; onSignedOut: () => void; standalone?: boolean }) {
  const [own, setOwn] = useState<ControlAnswers | null>(null)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [copied, setCopied] = useState(false)
  const abort = useRef<AbortController | null>(null)
  const since = useBusySince(busy)
  const t = answer ?? own
  const a = t ? compose(t.latest, t.history) : null

  const run = useCallback(async () => {
    setErr(''); setBusy(true); abort.current = new AbortController()
    try {
      // A new conversation for each question: a follow-up can be answered from the previous rows without a query.
      const r = await ask(CONTROL_QUESTION, BRIEF_PACK, null, () => {}, abort.current.signal)
      const h = await ask(HISTORY_QUESTION, BRIEF_PACK, null, () => {}, abort.current.signal)
      const got: ControlAnswers = { latest: { columns: r.columns ?? [], rows: r.rows ?? [] }, history: { columns: h.columns ?? [], rows: h.rows ?? [] } }
      setOwn(got); onAnswer?.(got)
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) return onSignedOut()
      if (!(e instanceof DOMException && e.name === 'AbortError')) setErr(e instanceof Error ? e.message : 'The controls could not be read.')
    } finally { setBusy(false) }
  }, [onAnswer, onSignedOut])

  const [copiedWho, setCopiedWho] = useState('')
  const copyEx = async (who: string, text: string) => { try { await navigator.clipboard.writeText(text); setCopiedWho(who); window.setTimeout(() => setCopiedWho(''), 2000) } catch { /* the page still shows it */ } }
  const copy = async () => { if (!a) return; try { await navigator.clipboard.writeText(asText(a)); setCopied(true); window.setTimeout(() => setCopied(false), 2000) } catch { /* the page still shows it */ } }
  return (
    <section className="controls" aria-label="Controls">
      {standalone && <h2>Controls</h2>}
      {a && fromHarness(a)
        ? <p className="notbuilt" role="note"><strong>Run by the harness.</strong> The latest results come from a harmless write really attempted at each boundary against a dummy-data scratch table. Rows marked imported sample are invented. The two boundaries are separate requirements and are read separately.</p>
        : <p className="notbuilt" role="note"><strong>Simulated.</strong> The test results are imported sample rows for a dummy-data service. This product ran no test. The two boundaries are separate requirements and are read separately.</p>}
      <p className="muted small">Two approved questions are asked as you: what the register records for each control and what the latest test showed at the application path and at the database identity, and every run of each test, so a fix and its retest show together.</p>
      <div className="brief-actions">
        <button className="primary" data-tour="controls-run" onClick={run} disabled={busy}>{busy ? 'Reading the controls…' : a ? 'Read it again' : 'Challenge the controls'}</button>
        {busy && <button onClick={() => abort.current?.abort()}>Cancel</button>}
        {a && a.boundaries.length > 0 && <button onClick={copy}>{copied ? 'Copied' : 'Copy as text'}</button>}
      </div>
      {busy && <Working what="Asking the approved question as you" since={since} />}
      {err && <p role="alert" className="error">{err}</p>}
      {!a && !busy && <p className="muted">{CONTROL_QUESTION}</p>}
      {a && (
        <>
          <p className={'judgeline tone-' + (a.state === 'supported' ? 'ok' : 'bad')} role="status"><strong>{a.service ? a.service + ': ' : ''}</strong>{a.line}</p>
          {a.reasons.length > 0 && <ul className="ctlreasons">{a.reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
          <ul className="ctllist">{a.boundaries.map((b) => <Card key={b.controlId} b={b} />)}</ul>
          {excerpts(a).length > 0 && (
            <div className="excerpts" aria-label="Excerpts for the CIO and the CRO">
              {excerpts(a).map((e) => (
                <section key={e.who} className="excerpt">
                  <h3>{e.title}</h3>
                  <ul>{e.lines.map((l) => <li key={l}>{l}</li>)}</ul>
                  <button onClick={() => copyEx(e.who, excerptText(e))}>{copiedWho === e.who ? 'Copied' : `Copy the ${e.who} excerpt`}</button>
                </section>))}
            </div>)}
          <div className="gates" aria-label="Release gates">
            <h3>Release gates</h3>
            <ul>{gates(a).map((g) => <li key={g.id} className={'gate ' + g.state}><span className={'badge ' + (g.state === 'met' ? 'ok' : g.state === 'open' ? 'warn' : '')}>{gateWords(g.state)}</span> <strong>{g.text}</strong><br /><span className="muted small">{g.detail}</span></li>)}</ul>
          </div>
          <p className="muted small">After a fix, both checks are run again and the new result is read the same way. Until a retest holds at both boundaries the assessment stays review required.</p>
        </>
      )}
    </section>
  )
}
