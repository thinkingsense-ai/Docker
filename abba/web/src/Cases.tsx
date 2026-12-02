import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError, watchCase } from './api'
import { Working, useBusySince } from './Elapsed'
import Decision from './Decision'
import Services from './Services'
import Controls, { type ControlAnswers } from './Controls'
import ThreatModel from './ThreatModel'
import type { Answers } from './servicesModel'
import type { DecisionProposal } from './decisionModel'
import {
  isHold, judgeLine, lastHandoff, ruleLabel, runLine, runWord, stageWord, stateWord, tone, when,
  type CaseItem, type CaseStep, type CaseView, type Tone,
} from './caseModel'

const LATER = ['Code']
type Tab = 'findings' | 'checks' | 'services' | 'controls' | 'threat' | 'record'

/** Cases: every case the agents are working, and one case page. The page reads one object the layer composes from the Server's case, its swarm and our read-only rules check. */
export default function Cases({ onSignedOut }: { onSignedOut: () => void }) {
  const [items, setItems] = useState<CaseItem[] | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const since = useBusySince(busy)

  const load = useCallback(async () => {
    setBusy(true); setErr('')
    try { setItems((await api.cases()).cases) }
    catch (e) {
      if (e instanceof ApiError && e.status === 401) return onSignedOut()
      setErr(e instanceof Error ? e.message : 'The cases could not be loaded.')
    } finally { setBusy(false) }
  }, [onSignedOut])
  useEffect(() => { void load() }, [load])

  if (open) return <CasePage id={open} onBack={() => { setOpen(null); void load() }} onSignedOut={onSignedOut} />
  const order = (a: CaseItem, b: CaseItem) => (b.updated_at ?? 0) - (a.updated_at ?? 0)
  return (
    <section className="cases" aria-labelledby="cases-h">
      <header className="watch-head">
        <h2 id="cases-h">Cases</h2>
        <button onClick={() => void load()} disabled={busy}>{busy ? 'Loading…' : 'Refresh'}</button>
      </header>
      <p className="muted small">A case is one matter the agents work together. Each agent hands to the next, and a person decides at the end. Open a case to see where it is.</p>
      {err && <p role="alert" className="error">{err}</p>}
      {busy && !items && <Working what="Loading cases" since={since} />}
      {items && items.length === 0 && <p className="empty">No case yet. A case opens when the watcher agent wakes on a new event.</p>}
      {items && items.length > 0 && (
        <ul className="caselist">
          {[...items].sort(order).map((c) => (
            <li key={c.id}>
              <button className="casecard" onClick={() => setOpen(c.id)} data-tour="case-open">
                <span className="t">{c.title || 'Untitled case'}</span>
                <span className="meta">
                  <span className={'pill tone-' + (c.stage === 'needs_person' ? 'now' : 'quiet')}>{stageWord(c.stage)}</span>
                  <span className="muted small">{c.entries} entries · {c.agents.length} agent{c.agents.length === 1 ? '' : 's'} · updated {when(c.updated_at)}</span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

function Rail({ steps }: { steps: CaseStep[] }) {
  return (
    <ol className="rail" aria-label="The eight steps, in the order they hand over">
      {steps.map((s, i) => (
        <li key={s.id} className={'rstep tone-' + tone(s.state)} aria-current={s.state === 'working' || s.state === 'needs_person' ? 'step' : undefined} title={s.detail}>
          <span className="rname">{s.name}</span>
          <span className="rtype">{s.type}{s.advisory ? ' · advice' : ''}</span>
          <span className="rstate">{stateWord(s.state)}</span>
          {i < steps.length - 1 && <span className="rarrow" aria-hidden="true">›</span>}
        </li>
      ))}
    </ol>
  )
}

export function CasePage({ id, onBack, onSignedOut }: { id: string; onBack: () => void; onSignedOut: () => void }) {
  const [c, setC] = useState<CaseView | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [tab, setTab] = useState<Tab>('findings')
  const [svcAnswers, setSvcAnswers] = useState<Answers | null>(null)
  const [ctlAnswers, setCtlAnswers] = useState<ControlAnswers | null>(null)
  const since = useBusySince(busy)
  const timer = useRef<number | null>(null)

  const load = useCallback(async () => {
    setBusy(true)
    try { setC(await api.case(id)); setErr('') }
    catch (e) {
      if (e instanceof ApiError && e.status === 401) return onSignedOut()
      setErr(e instanceof Error ? e.message : 'The case could not be loaded.')
    } finally { setBusy(false) }
  }, [id, onSignedOut])
  useEffect(() => { void load() }, [load])
  // The page follows the Server's case stream (v0.10.28) and re-reads the case when its version changes. If the stream cannot be opened (an older Server, a network that buffers it) the page
  // falls back to reading again every minute while the agents work; a person can always press Refresh.
  const seen = useRef<string | number | null>(null)
  const streaming = useRef(false)
  useEffect(() => {
    const ctl = new AbortController()
    void (async () => {
      while (!ctl.signal.aborted) {
        try {
          streaming.current = true
          await watchCase(id, (v) => { if (v === null || v !== seen.current) { seen.current = v; void load() } }, ctl.signal)
        } catch (e) { if (ctl.signal.aborted) return; if (e instanceof ApiError && e.status === 401) return onSignedOut() }
        streaming.current = false
        await new Promise((r) => window.setTimeout(r, 5000))
      }
    })()
    return () => { ctl.abort(); streaming.current = false }
  }, [id, load, onSignedOut])
  useEffect(() => {
    if (timer.current) window.clearInterval(timer.current)
    if (c && (c.run_state === 'working' || c.run_state === 'waiting')) timer.current = window.setInterval(() => { if (!streaming.current) void load() }, 60000)
    return () => { if (timer.current) window.clearInterval(timer.current) }
  }, [c?.run_state, load])   // eslint-disable-line react-hooks/exhaustive-deps

  if (!c) return <section className="casepage"><button className="link" onClick={onBack}>‹ Cases</button>{err ? <p role="alert" className="error">{err}</p> : <Working what="Loading the case" since={since} />}</section>
  const handoff = lastHandoff(c.steps)
  const judge = c.checks.judge
  const jl = judgeLine(judge)
  return (
    <section className="casepage" aria-labelledby="case-h">
      <button className="link" onClick={onBack}>‹ Cases</button>
      <header className="casehead">
        <h2 id="case-h">{c.title || 'Untitled case'}</h2>
        <div className="chips">
          <span className="grade">Owner: {c.owner}</span>
          {c.from_outside && <span className="grade" title="An agent read text that came from outside the company. It reads it first, in a step with no tools.">From outside text</span>}
          <span className={'grade tone-' + (c.run_state === 'on_hold' ? 'bad' : c.run_state === 'waiting_for_person' ? 'now' : c.run_state === 'done' ? 'ok' : 'quiet')}>{runWord(c.run_state)}</span>
          <button onClick={() => void load()} disabled={busy}>{busy ? 'Refreshing…' : 'Refresh'}</button>
        </div>
      </header>
      <p className={'runline tone-' + (c.run_state === 'on_hold' ? 'bad' : 'quiet')} role="status">{runLine(c)}</p>
      {err && <p role="alert" className="error">{err}</p>}
      <Rail steps={c.steps} />
      {handoff && <p className="muted small">{handoff} The approval, when there is one, is bound to what the steps produced.</p>}

      <div className="lenses" role="tablist" aria-label="Views of this case">
        {(['findings', 'checks', 'services', 'controls', 'threat', 'record'] as Tab[]).map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} className={'lens' + (tab === t ? ' on' : '')} onClick={() => setTab(t)}>{t === 'threat' ? 'Threat model' : t[0].toUpperCase() + t.slice(1)}</button>
        ))}
        {LATER.map((l) => <button key={l} className="lens later" disabled title="Arrives later">{l}</button>)}
      </div>

      {tab === 'findings' && (
        <div role="tabpanel" className="lensbody">
          {c.findings.length === 0 && <p className="muted">No agent has reported yet.</p>}
          <ul className="findings">
            {c.findings.map((f) => (
              <li key={f.seq} className={'finding tone-' + (isHold(f.outcome) ? 'bad' : 'quiet')}>
                <div className="fhead"><strong>{f.agent}</strong><span className={'grade' + (isHold(f.outcome) ? ' tone-bad' : '')}>{isHold(f.outcome) ? f.outcome.replace(/_/g, ' ') + ': on hold' : f.outcome.replace(/_/g, ' ')}</span>{f.handed_to && <span className="muted small">handed on to {f.handed_to}</span>}{f.refused && <span className="grade tone-bad" title={f.refused}>hand-off refused</span>}</div>
                <p>{f.text}</p>
                <p className="muted small">{when(f.at)}{f.from_outside ? ' · from outside text' : ''}</p>
              </li>
            ))}
          </ul>
          <p className="muted small">Each finding shows what the agent reported. The queries and rows behind it open from the agent's run in the Server's Agents page until this page links them.</p>
        </div>
      )}

      {tab === 'checks' && (
        <div role="tabpanel" className="lensbody">
          <h3>Critic</h3>
          <p className="muted small">{c.steps.find((s) => s.id === 'critic')?.detail ?? 'No critic in this swarm.'}</p>
          <h3>Judge <span className="grade">advice</span></h3>
          <p className={'judgeline tone-' + jl.tone}>{jl.text}</p>
          {judge?.checks && (
            <ul className="rules">
              {judge.checks.map((k) => <li key={k.rule} className={k.ok ? 'ok' : 'bad'}><span className="mark">{k.ok ? 'Pass' : 'Fail'}</span><span><strong>{ruleLabel(k.rule)}</strong><br /><span className="muted small">{k.detail}</span></span></li>)}
            </ul>
          )}
          {judge?.links && judge.links.filter((l) => !l.ok).map((l) => (
            <p key={l.link_id} className="judgeline tone-bad"><strong>{l.who ?? 'A link'}</strong>: graded {l.claimed.replace(/_/g, ' ')}, the sources support {l.judged.replace(/_/g, ' ')}.</p>
          ))}
          <p className="muted small">The Judge is our own read-only check, not a member of the Server's swarm. Until the Server can hold a rules step, its block is advice: the Server's own inbox could still approve.</p>
        </div>
      )}

      {tab === 'services' && <div role="tabpanel" className="lensbody"><Services caseIds={c.case_ids} answers={svcAnswers} onAnswers={setSvcAnswers} onSignedOut={onSignedOut} /></div>}

      {tab === 'controls' && <div role="tabpanel" className="lensbody"><Controls answer={ctlAnswers} onAnswer={setCtlAnswers} onSignedOut={onSignedOut} /></div>}

      {tab === 'threat' && <div role="tabpanel" className="lensbody"><ThreatModel services={svcAnswers} controls={ctlAnswers} onGo={setTab} onSignedOut={onSignedOut} /></div>}

      {tab === 'record' && (
        <div role="tabpanel" className="lensbody">
          <ol className="recordlist">
            {c.record.map((r) => (
              <li key={r.seq}><span className="seq">{r.seq}</span><span className="rk">{r.kind}</span><span className="rt">{r.summary}</span><span className="muted small">{when(r.at)}</span></li>
            ))}
          </ol>
          <p className="muted small">This is the Server's own timeline of the case, in order. The hash-chained decision record is verified by the Server's export; this page does not recompute it.</p>
        </div>
      )}

      <Decision caseId={c.id} proposals={c.decision.proposals as unknown as DecisionProposal[]} onChanged={() => void load()} onSignedOut={onSignedOut} />
      {c.swarm && <p className="muted small">Swarm: {c.swarm.name} ({c.swarm.status}). Today {c.swarm.today?.handOffs ?? 0} hand-offs, {c.swarm.today?.runs ?? 0} runs, {c.swarm.today?.tokens ?? 0} tokens.</p>}
    </section>
  )
}

export type { Tone }
