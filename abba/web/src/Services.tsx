import { useCallback, useRef, useState } from 'react'
import { Working, useBusySince } from './Elapsed'
import { ask, ApiError } from './api'
import { BRIEF_PACK } from './rcaBrief'
import { SERVICE_QUESTIONS, compose, hasServices, missingWords, recoveryLine, summaryLine, type Answers, type Service } from './servicesModel'

function Card({ s }: { s: Service }) {
  return (
    <li className="svccard">
      <header>
        <h3>{s.name}</h3>
        <span className="grade">{s.tier ? `tier ${s.tier}` : 'tier unknown'}</span>
        {s.gaps > 0 ? <span className="grade tone-warn">{s.gaps} not in records</span> : s.components.length > 0 ? <span className="grade tone-ok">Records agree</span> : null}
      </header>
      <div className="svcgrid">
        <div>
          <h4>Depends on it</h4>
          {s.dependents.length === 0 ? <p className="muted small">Nothing in the estate records depends on it.</p> : (
            <ul className="svcdeps">{s.dependents.map((d) => <li key={d.name}><strong>{d.name}</strong>{d.tier ? <span className="muted small"> tier {d.tier}</span> : null}<br /><span className="muted small">{d.how}</span></li>)}</ul>
          )}
        </div>
        <div>
          <h4>Seen running</h4>
          {s.components.length === 0 ? <p className="muted small">Nothing was reported for this system.</p> : (
            <ul className="svccomps">{s.components.map((c) => (
              <li key={c.name} className={c.inRecords ? 'agree' : 'gap'}>
                <span className={'badge ' + (c.inRecords ? 'ok' : 'warn')}>{c.inRecords ? 'Records agree' : 'Not in records'}</span> <strong>{c.name}</strong>
                <br /><span className="muted small">{c.kind}, seen in the {c.seenIn} on {c.lastSeen}</span>
              </li>))}</ul>
          )}
        </div>
      </div>
      <p className="small">{recoveryLine(s.recovery)}</p>
    </li>
  )
}

/** The Services lens: the systems an incident like this would hit, what depends on them, what is seen running on them, and where the records differ. Three approved questions over the simulated estate, asked as you. */
export default function Services({ caseIds, answers, onAnswers, onSignedOut, standalone }: { caseIds?: string[]; answers?: Answers | null; onAnswers?: (a: Answers) => void; onSignedOut: () => void; standalone?: boolean }) {
  const [own, setOwn] = useState<Answers | null>(null)
  const [step, setStep] = useState<number | null>(null)
  const [err, setErr] = useState('')
  const abort = useRef<AbortController | null>(null)
  const since = useBusySince(step !== null)
  const a = answers ?? own

  const run = useCallback(async () => {
    setErr(''); abort.current = new AbortController()
    const got: Answers = {}
    try {
      for (let i = 0; i < SERVICE_QUESTIONS.length; i++) {
        setStep(i)
        // A new conversation for each question, as Exposure does: a follow-up can be answered from the previous rows without a query.
        const r = await ask(SERVICE_QUESTIONS[i].text, BRIEF_PACK, null, () => {}, abort.current.signal)
        got[SERVICE_QUESTIONS[i].key] = { columns: r.columns ?? [], rows: r.rows ?? [] }
      }
      setOwn(got); onAnswers?.(got)
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) return onSignedOut()
      if (!(e instanceof DOMException && e.name === 'AbortError')) setErr(e instanceof Error ? e.message : 'The services could not be read.')
    } finally { setStep(null) }
  }, [onAnswers, onSignedOut])

  if (caseIds && !hasServices(caseIds)) return <p className="muted">No services are mapped to this case yet. The estate maps the November 2026 incident cluster only.</p>
  const m = a ? compose(a) : null
  return (
    <section className="services" aria-label="Services">
      {standalone && <h2>Services</h2>}
      <p className="notbuilt" role="note"><strong>Simulated estate.</strong> Invented data for an invented firm. A gap between the records and what is seen running is a finding to confirm, not an error.</p>
      <p className="muted small">Case: the November 2026 incident cluster. Three approved questions are asked as you: what depends on the affected systems, what is seen running on them, and when each was last tested for recovery.</p>
      <div className="brief-actions">
        <button className="primary" data-tour="services-run" onClick={run} disabled={step !== null}>{step !== null ? `Question ${step + 1} of 3: ${SERVICE_QUESTIONS[step].short}…` : m ? 'Read it again' : 'Map the services'}</button>
        {step !== null && <button onClick={() => abort.current?.abort()}>Cancel</button>}
      </div>
      {step !== null && <Working what={`Asking the approved questions as you: question ${step + 1} of 3`} since={since} />}
      {err && <p role="alert" className="error">{err}</p>}
      {!m && step === null && <ol className="plain muted">{SERVICE_QUESTIONS.map((q) => <li key={q.key}>{q.text}</li>)}</ol>}
      {m && (
        <>
          <p className="svcsummary" role="status">{summaryLine(m)}</p>
          {m.missing.length > 0 && <p className="judgeline tone-warn">The answer for {m.missing.map(missingWords).join(', ')} did not come back, so that part is empty. It is not a finding that there is nothing.</p>}
          <ul className="svclist">{m.services.map((s) => <Card key={s.name} s={s} />)}</ul>
          {m.findings.length > 0 && (
            <div className="svcfindings">
              <h3>Gaps between the records and the systems</h3>
              <ul>{m.findings.map((f) => <li key={f.system + f.component}><strong>{f.system}</strong>: {f.text}{f.proposed ? <><br /><span className="muted small">Proposed: {f.proposed}</span></> : null}</li>)}</ul>
              <p className="muted small">Nothing is changed in the inventory. The owner confirms each record.</p>
            </div>
          )}
          <p className="muted small">Shared dependencies, where one vendor package serves several services, arrive in a later slice.</p>
        </>
      )}
    </section>
  )
}
