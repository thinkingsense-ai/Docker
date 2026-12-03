import { useCallback, useEffect, useState } from 'react'
import { api, ApiError } from './api'
import { Working, useBusySince } from './Elapsed'
import { when, type CaseItem, type CaseView } from './caseModel'
import { bodyFor, raisedTo, type ActionChoice, type DecisionAction, type DecisionProposal } from './decisionModel'
import { compact, openProposals, position, waitingCases } from './decideModel'

const ASKS: Partial<Record<DecisionAction, string>> = { hold: 'Why are you holding it?', 'send-back': 'What does the owner need to change?', reject: 'Why are you rejecting it?', approve: 'A note (optional)', release: 'A note (optional)', 'require-approvals': 'Why one more? (optional)' }

/** The phone decision: what waits for you, then one decision at a time with the least a person needs. The Server decides who may do what; full evidence and the record are on the case page. */
export default function Decide({ onOpenCase, onSignedOut }: { onOpenCase?: (id: string) => void; onSignedOut: () => void }) {
  const [list, setList] = useState<CaseItem[] | null>(null)
  const [open, setOpen] = useState<string | null>(null)
  const [c, setC] = useState<CaseView | null>(null)
  const [i, setI] = useState(0)
  const [choice, setChoice] = useState<ActionChoice | null>(null)
  const [note, setNote] = useState('')
  const [more, setMore] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const since = useBusySince(busy)

  const fail = useCallback((e: unknown) => { if (e instanceof ApiError && e.status === 401) return onSignedOut(); setErr(e instanceof Error ? e.message : 'The Server refused it.') }, [onSignedOut])
  const loadList = useCallback(async () => { setBusy(true); setErr(''); try { setList((await api.cases()).cases) } catch (e) { fail(e) } finally { setBusy(false) } }, [fail])
  const loadCase = useCallback(async (id: string) => { setBusy(true); try { setC(await api.case(id)); setErr('') } catch (e) { fail(e) } finally { setBusy(false) } }, [fail])
  useEffect(() => { void loadList() }, [loadList])
  useEffect(() => { if (open) { setC(null); setI(0); void loadCase(open) } }, [open, loadCase])

  const back = () => { setOpen(null); setC(null); setChoice(null); setNote(''); setMore(false); void loadList() }
  const props = c ? openProposals(c.decision.proposals as unknown as DecisionProposal[]) : []
  const p = props[Math.min(i, Math.max(0, props.length - 1))]
  const m = p ? compact(p) : null

  async function send(a: DecisionAction) {
    if (!p) return
    setBusy(true); setErr('')
    try { await api.proposalAction(p.id, a, bodyFor(p, a, note)); setChoice(null); setNote(''); setMore(false); setI(0); await loadCase(open!) }
    catch (e) { fail(e); await loadCase(open!) }               // reload either way: a refusal usually means it changed under the person
    finally { setBusy(false) }
  }
  const pick = (a: ActionChoice) => { setErr(''); setNote(''); if (a.reason === 'none') void send(a.action); else setChoice(a) }
  const btn = (a: ActionChoice) => (
    <button key={a.action} className={a.tone === 'primary' ? 'primary' : a.tone === 'danger' ? 'danger' : ''} disabled={!a.enabled || busy} onClick={() => pick(a)} data-tour={'phone-' + a.action}>
      {a.action === 'require-approvals' ? `Ask for ${raisedTo(p!)} approvals` : a.label}</button>
  )

  if (open) {
    return (
      <section className="decide-phone" aria-label="Decide">
        <button className="link" onClick={back}>‹ Waiting for you</button>
        {busy && !c && <Working what="Loading the case" since={since} />}
        {err && <p role="alert" className="error">{err}</p>}
        {c && <h2 className="small-h">{c.title || 'Untitled case'}</h2>}
        {c && props.length === 0 && <p className="muted" role="status">Nothing is waiting for a decision on this case any more.</p>}
        {m && p && (
          <article className={'dcard' + (m.vetoed ? ' vetoed' : '')} aria-label={m.title}>
            <p className="muted small">{position(i, props.length)}{props.length > 1 && <> <button className="link" disabled={i === 0} onClick={() => setI(i - 1)}>Previous</button> <button className="link" disabled={i >= props.length - 1} onClick={() => setI(i + 1)}>Next</button></>}</p>
            <h3>{m.title} <span className="grade">{m.status}</span></h3>
            {m.why && <p>{m.why}</p>}
            {m.facts.length > 0 && <dl className="payload">{m.facts.map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}</dl>}
            {m.moreFacts > 0 && <p className="muted small">{m.moreFacts} more field{m.moreFacts === 1 ? '' : 's'} on the case page.</p>}
            {m.dryRun && <p className="muted small">Dry run: nothing is sent to any system.</p>}
            {m.checks.length > 0 && <ul className="rules">{m.checks.map((k, j) => <li key={j} className={k.ok ? 'ok' : 'bad'}><span className="mark">{k.ok ? 'Pass' : 'Veto'}</span><span>{k.text}</span></li>)}</ul>}
            <p className="small"><strong>{m.approvals}</strong></p>
            {m.blocked && <p className="judgeline tone-warn" role="note">{m.blocked}</p>}
            {choice ? (
              <form className="decideform" onSubmit={(e) => { e.preventDefault(); if (choice.reason === 'required' && !note.trim()) return; void send(choice.action) }}>
                <label>{ASKS[choice.action]}<textarea value={note} onChange={(e) => setNote(e.target.value)} rows={3} maxLength={1000} autoFocus /></label>
                <div className="row">
                  <button type="submit" className={choice.tone === 'primary' ? 'primary' : ''} disabled={busy || (choice.reason === 'required' && !note.trim())}>{busy ? 'Sending…' : 'Confirm: ' + choice.label.toLowerCase()}</button>
                  <button type="button" onClick={() => setChoice(null)} disabled={busy}>Cancel</button>
                </div>
              </form>
            ) : (
              <div className="decide big" role="group" aria-label="Decide">
                {m.primary.map(btn)}
                {m.more.length > 0 && <button onClick={() => setMore((x) => !x)} aria-expanded={more}>{more ? 'Fewer options' : 'More options'}</button>}
                {more && m.more.map(btn)}
              </div>
            )}
            {!choice && m.primary.concat(m.more).filter((a) => !a.enabled && a.why && a.action !== 'approve').slice(0, 1).map((a) => <p key={a.action} className="muted small">{a.label}: {a.why}</p>)}
            <p className="muted small">Full evidence, the checks in detail and the signed record are on the case page, best read on a larger screen.{onOpenCase && <> <button className="link" onClick={() => onOpenCase(open)}>Open the case page</button></>}</p>
          </article>
        )}
      </section>
    )
  }

  const waiting = list ? waitingCases(list) : []
  return (
    <section className="decide-phone" aria-labelledby="decide-h">
      <header className="watch-head"><h2 id="decide-h">Waiting for you</h2><button onClick={() => void loadList()} disabled={busy}>{busy ? 'Loading…' : 'Refresh'}</button></header>
      {err && <p role="alert" className="error">{err}</p>}
      {busy && !list && <Working what="Loading what waits for you" since={since} />}
      {list && waiting.length === 0 && <p className="empty">Nothing is waiting for a decision. A case appears here when its last agent has drafted a proposal.</p>}
      <ul className="caselist">
        {waiting.map((w) => (
          <li key={w.id}><button className="casecard" onClick={() => setOpen(w.id)} data-tour="phone-open"><span className="t">{w.title || 'Untitled case'}</span><span className="meta"><span className="pill tone-now">Waiting for a person</span><span className="muted small">updated {when(w.updated_at)}</span></span></button></li>
        ))}
      </ul>
      <p className="muted small">Workflow runs that need your approval are under Approvals.</p>
    </section>
  )
}
