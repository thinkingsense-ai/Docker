import { useState } from 'react'
import { api, ApiError } from './api'
import { actionsFor, actionTitle, approvalsLine, blockWords, bodyFor, checkLine, isOpen, payloadRows, raisedTo, statusWord, type ActionChoice, type DecisionAction, type DecisionProposal } from './decisionModel'

const ASKS: Partial<Record<DecisionAction, string>> = {
  approve: 'A note (optional)', release: 'A note (optional)', hold: 'Why are you holding it?', 'send-back': 'What does the owner need to change?', reject: 'Why are you rejecting it?', 'require-approvals': 'Why one more? (optional)',
}

/** The decision on a case's proposals: what would happen, what each check said, who has approved, and the buttons the Server allows. Nothing here decides; every refusal is the Server's. */
export default function Decision({ caseId, proposals, onChanged, onSignedOut }: { caseId: string; proposals: DecisionProposal[]; onChanged: () => void; onSignedOut: () => void }) {
  const [saving, setSaving] = useState(false)
  const [note, setNote] = useState('')
  const [err, setErr] = useState('')

  async function exportRecord() {
    setSaving(true); setErr('')
    try {
      const r = await api.caseExport(caseId)
      const url = URL.createObjectURL(new Blob([JSON.stringify(r, null, 2)], { type: 'application/json' }))
      const a = document.createElement('a'); a.href = url; a.download = `decision-record-${caseId}.json`; a.click(); URL.revokeObjectURL(url)
    } catch (e) { fail(e) } finally { setSaving(false) }
  }
  function fail(e: unknown) {
    if (e instanceof ApiError && e.status === 401) return onSignedOut()
    setErr(e instanceof Error ? e.message : 'The Server refused it.')
  }

  return (
    <section className="decisionbar" aria-label="Decision">
      <h3>Decision</h3>
      {proposals.length === 0 && <p className="muted">No proposal yet. When the last agent drafts one, it appears here for a person to decide.</p>}
      {proposals.map((p) => <ProposalCard key={p.id} p={p} onDone={onChanged} fail={fail} setErr={setErr} note={note} setNote={setNote} />)}
      {err && <p role="alert" className="error">{err}</p>}
      <p className="muted small">
        <button className="link" onClick={() => void exportRecord()} disabled={saving} data-tour="case-export">{saving ? 'Preparing…' : 'Download the signed decision record'}</button>
        {' '}A file signed by this Server's own key: every proposal, check and decision in order, and whether the whole chain checks. The Server keeps a note that you exported it.
      </p>
    </section>
  )
}

function ProposalCard({ p, onDone, fail, setErr, note, setNote }: { p: DecisionProposal; onDone: () => void; fail: (e: unknown) => void; setErr: (s: string) => void; note: string; setNote: (s: string) => void }) {
  const [open, setOpen] = useState<ActionChoice | null>(null)
  const [busy, setBusy] = useState(false)
  const actions = actionsFor(p)
  const dry = p.dryRun === true || p.dryRun === 'true'

  async function send(a: DecisionAction) {
    setBusy(true); setErr('')
    try { await api.proposalAction(p.id, a, bodyFor(p, a, note)); setOpen(null); setNote(''); onDone() }
    catch (e) { fail(e); onDone() }                                   // reload either way: a refusal usually means it changed under the person
    finally { setBusy(false) }
  }
  const choose = (a: ActionChoice) => { setErr(''); setNote(''); if (a.reason === 'none') void send(a.action); else setOpen(a) }

  return (
    <article className={'proposal st-' + (p.status ?? '').toLowerCase()} aria-label={actionTitle(p)}>
      <header className="phead">
        <strong>{actionTitle(p)}</strong>
        <span className={'grade tone-' + (['blocked', 'rejected', 'failed', 'expired'].includes((p.status ?? '').toLowerCase()) ? 'bad' : isOpen(p) ? 'now' : 'ok')}>{statusWord(p.status)}</span>
        {p.agentName && <span className="muted small">drafted by {p.agentName}</span>}
      </header>
      {p.reason && <p>{p.reason}</p>}
      {payloadRows(p.payload).length > 0 && (
        <dl className="payload">
          {payloadRows(p.payload).map(([k, v]) => <div key={k}><dt>{k}</dt><dd>{v}</dd></div>)}
        </dl>
      )}
      {dry && <p className="muted small">This is a dry run. Approving records the decision and shows the request that would be sent; nothing is sent to any system.</p>}
      {(p.checks ?? []).length > 0 && (
        <ul className="rules" aria-label="What the rules checks said">
          {(p.checks ?? []).map((c, i) => { const l = checkLine(c); return <li key={i} className={l.ok ? 'ok' : 'bad'}><span className="mark">{l.ok ? 'Pass' : 'Veto'}</span><span>{l.text}</span></li> })}
        </ul>
      )}
      <p className="small"><strong>{approvalsLine(p)}</strong>{(p.approvers ?? []).length > 0 && <span className="muted"> Who may approve: {(p.approvers ?? []).join(', ')}.</span>}</p>
      {p.escalated && <p className="muted small">More approvers were added because of the rating{p.escalatedTo?.length ? ': ' + p.escalatedTo.join(', ') : ''}.</p>}
      {p.result && <p className="muted small">Result: {p.result}</p>}
      {actions.length > 0 && (
        <div className="decide" role="group" aria-label="Decide">
          {actions.map((a) => (
            <button key={a.action} className={a.tone === 'primary' ? 'primary' : a.tone === 'danger' ? 'danger' : ''} disabled={!a.enabled || busy} aria-describedby={a.enabled ? undefined : `why-${p.id}-${a.action}`}
              onClick={() => choose(a)} data-tour={'decide-' + a.action}>{a.action === 'require-approvals' ? `Ask for ${raisedTo(p)} approvals` : a.label}</button>
          ))}
        </div>
      )}
      {actions.filter((a) => !a.enabled && a.why).map((a) => <p key={a.action} id={`why-${p.id}-${a.action}`} className="muted small">{a.label}: {a.why}</p>)}
      {open && (
        <form className="decideform" onSubmit={(e) => { e.preventDefault(); if (open.reason === 'required' && !note.trim()) return; void send(open.action) }}>
          <label>{ASKS[open.action]}
            <textarea value={note} onChange={(e) => setNote(e.target.value)} rows={2} maxLength={1000} autoFocus />
          </label>
          <div className="row">
            <button type="submit" className={open.tone === 'primary' ? 'primary' : ''} disabled={busy || (open.reason === 'required' && !note.trim())}>{busy ? 'Sending…' : 'Confirm: ' + open.label.toLowerCase()}</button>
            <button type="button" onClick={() => setOpen(null)} disabled={busy}>Cancel</button>
          </div>
        </form>
      )}
      {!isOpen(p) && ['blocked', 'held', 'sent_back'].includes((p.status ?? '').toLowerCase()) && <p className="muted small">{blockWords((p.status ?? '').toLowerCase())}</p>}
    </article>
  )
}
