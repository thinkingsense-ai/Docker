import { useCallback, useRef, useState } from 'react'
import { Working, useBusySince } from './Elapsed'
import { ask, ApiError } from './api'
import { BRIEF_PACK, type Table } from './rcaBrief'
import { AGENT_QUESTION, CODE_QUESTION, codeAgentsText, readAgents, readCode } from './codeAgentsModel'

export interface CodeAgentsAnswers { code: Table | null; agents: Table | null }

/** Code and agents: located findings in code and configuration, and the permission model of each AI agent. Readings of records; nothing was executed. */
export default function CodeAgents({ answers, onAnswers, onSignedOut }: { answers: CodeAgentsAnswers; onAnswers: (a: CodeAgentsAnswers) => void; onSignedOut: () => void }) {
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [copied, setCopied] = useState(false)
  const abort = useRef<AbortController | null>(null)
  const since = useBusySince(busy)
  const run = useCallback(async () => {
    setErr(''); setBusy(true); abort.current = new AbortController()
    try {
      const get = async (q: string): Promise<Table> => { const a = await ask(q, BRIEF_PACK, null, () => {}, abort.current!.signal); return { columns: a.columns ?? [], rows: a.rows ?? [] } }
      const code = await get(CODE_QUESTION); onAnswers({ code, agents: answers.agents })
      const agents = await get(AGENT_QUESTION); onAnswers({ code, agents })
    } catch (e) {
      if (e instanceof ApiError && e.status === 401) return onSignedOut()
      if (!(e instanceof DOMException && e.name === 'AbortError')) setErr(e instanceof Error ? e.message : 'The records could not be read.')
    } finally { setBusy(false) }
  }, [answers.agents, onAnswers, onSignedOut])
  const c = answers.code ? readCode(answers.code) : null
  const a = answers.agents ? readAgents(answers.agents) : null
  const copy = async () => { try { await navigator.clipboard.writeText(codeAgentsText(c, a)); setCopied(true); window.setTimeout(() => setCopied(false), 2000) } catch { setErr('Copy is blocked in this browser. Select the page text instead.') } }
  return (
    <section className="oversight" aria-label="Code and agents">
      <header className="brief-head">
        <h2>Code and agents</h2>
        <p className="notbuilt" role="note"><strong>Simulated estate.</strong> Findings are readings of code and configuration, and permissions are what is on record. Nothing was run, so nothing here says what the code or an agent actually did.</p>
        <div className="brief-actions">
          <button data-tour="codeagents-run" onClick={run} disabled={busy}>{busy ? 'Asking…' : c || a ? 'Read again' : 'Read the code and the agents'}</button>
          {busy && <button onClick={() => abort.current?.abort()}>Cancel</button>}
          {(c?.ok || a?.ok) && <button onClick={copy}>{copied ? 'Copied' : 'Copy as text'}</button>}
        </div>
        {busy && <Working what="Asking the approved questions as you" since={since} />}
        {err && <p role="alert" className="error">{err}</p>}
      </header>
      {!c && !a && !busy && <p className="muted">{CODE_QUESTION} {AGENT_QUESTION}</p>}
      {c && !c.ok && <p role="alert" className="error">{c.sentence}</p>}
      {c?.ok && (
        <>
          <h3>Code and configuration</h3>
          <p role="status"><strong>{c.sentence}</strong></p>
          <ol className="qcards prio" data-tour="codeagents-code">
            {c.systems.map((s) => (
              <li key={s.system} className={'qcard' + (s.findings.length ? ' needs-review' : '')}>
                <h3>{s.system} {s.findings.length > 0 && <span className="grade tone-warn">{s.findings.length} finding{s.findings.length === 1 ? '' : 's'}</span>}</h3>
                <p className="muted small">tier {s.tier ?? 'unknown'} · {s.files} file{s.files === 1 ? '' : 's'} mapped · {s.repos.join(', ')}</p>
                <ul className="plain">{s.findings.map((f) => <li key={f.where}><strong>{f.where}</strong> <span className="muted small">({f.kind}, owner {f.owner}{f.changedDays !== null ? `, changed ${f.changedDays} days ago` : ''})</span><br />{f.finding}</li>)}</ul>
                {s.clean.length > 0 && <p className="muted small">Mapped, nothing noted: {s.clean.join(', ')}.</p>}
              </li>
            ))}
          </ol>
        </>
      )}
      {a && !a.ok && <p role="alert" className="error">{a.sentence}</p>}
      {a?.ok && (
        <>
          <h3>AI agents</h3>
          <p role="status"><strong>{a.sentence}</strong></p>
          <ol className="qcards prio" data-tour="codeagents-agents">
            {a.agents.map((g) => (
              <li key={g.agent} className={'qcard' + (g.level === 'attention' ? ' needs-review' : '')}>
                <h3>{g.agent} {g.level === 'attention' && <span className="grade tone-bad">Needs attention</span>} {g.level === 'watch' && <span className="grade tone-warn">Watch</span>}</h3>
                <p className="muted small">owner: {g.owner}</p>
                <ul className="plain">{g.powers.map((p) => <li key={p.tool + p.system}>{p.tool} <span className="muted small">on {p.system} (tier {p.tier ?? '?'}) · {p.access}{p.access === 'write' ? (p.approval ? ' · a person approves' : ' · no approval') : ''}</span></li>)}</ul>
                {g.flags.map((f) => <p key={f} className="small tone-bad">{f}</p>)}
              </li>
            ))}
          </ol>
        </>
      )}
    </section>
  )
}
