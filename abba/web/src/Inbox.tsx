import { useCallback, useEffect, useState } from 'react'
import { api, ApiError } from './api'
import { Working, useBusySince } from './Elapsed'
import { CasePage } from './Cases'
import type { CaseItem } from './caseModel'
import { when } from './caseModel'
import { composeWatch } from './watchModel'
import type { Table } from './rcaBrief'
import { COLUMNS, FILTERS, TAG_WORDS, compose, emptyWords, inColumn, visible, waitingCount, type Filter, type InboxCard } from './inboxModel'

/** The inbox: every case in the stage it has reached. It reads the Server's cases and the Watch list already loaded; it asks nothing new. A card opens its case. */
export default function Inbox({ me, canApprove, watch, onWatch, onSignedOut }: { me: string; canApprove: boolean; watch: Table | null; onWatch: () => void; onSignedOut: () => void }) {
  const [cases, setCases] = useState<CaseItem[] | null>(null)
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const [filter, setFilter] = useState<Filter>('all')
  const [open, setOpen] = useState<string | null>(null)
  const since = useBusySince(busy)

  const load = useCallback(async () => {
    setBusy(true); setErr('')
    try { setCases((await api.cases()).cases) }
    catch (e) {
      if (e instanceof ApiError && e.status === 401) return onSignedOut()
      setErr(e instanceof Error ? e.message : 'The cases could not be loaded.')
    } finally { setBusy(false) }
  }, [onSignedOut])
  useEffect(() => { void load() }, [load])

  if (open) return <CasePage id={open} onBack={() => { setOpen(null); void load() }} onSignedOut={onSignedOut} />
  const cards = compose(cases ?? [], watch ? composeWatch(watch) : null, me, canApprove)
  const shown = visible(cards, filter)
  const wait = waitingCount(cards)
  const card = (c: InboxCard) => (
    <li key={c.key}>
      <button className={'icard tag-' + c.tag + (c.waitingForMe ? ' wait' : '')} onClick={() => (c.caseId ? setOpen(c.caseId) : onWatch())} data-tour="inbox-card">
        <span className="t">{c.title}</span>
        <span className="muted small">{c.sub}{c.updated ? ' · ' + when(c.updated) : ''}</span>
        <span className="itags"><span className="grade">{TAG_WORDS[c.tag]}</span>{c.mine && <span className="grade">yours</span>}{c.waitingForMe && <span className="grade tone-now">waiting for you</span>}</span>
      </button>
    </li>
  )
  return (
    <section className="inbox" aria-labelledby="inbox-h">
      <header className="watch-head">
        <h2 id="inbox-h">Inbox</h2>
        <button onClick={() => void load()} disabled={busy}>{busy ? 'Loading…' : 'Refresh'}</button>
      </header>
      <p className="muted small">Every case sits in the stage it has reached. The tag says what runs that stage: rules, a model, or a person. Open a card to see the case.</p>
      <div className="ifilters" role="group" aria-label="Filter cases">
        {FILTERS.map((f) => (
          <button key={f.id} className={'chip' + (filter === f.id ? ' on' : '')} aria-pressed={filter === f.id} onClick={() => setFilter(f.id)}>
            {f.label}{f.id === 'waiting' && wait ? <span className="count" aria-label={`${wait} waiting for you`}>{wait}</span> : null}
          </button>
        ))}
      </div>
      {err && <p role="alert" className="error">{err}</p>}
      {busy && !cases && <Working what="Loading the inbox" since={since} />}
      {cases && (
        <div className="icols">
          {COLUMNS.map((col) => {
            const list = inColumn(shown, col.id)
            return (
              <section key={col.id} className="icol" aria-label={col.title}>
                <h3>{col.title} <span className="muted small">{list.length}</span></h3>
                <p className="muted small">{col.hint}</p>
                {list.length === 0 ? <p className="muted small">{emptyWords(col.id, filter, watch !== null)}</p> : <ul>{list.map(card)}</ul>}
              </section>
            )
          })}
        </div>
      )}
      {filter === 'waiting' && !canApprove && <p className="muted small">You do not hold the approve grant, so nothing waits for you. The Server checks the grant again on every decision.</p>}
    </section>
  )
}
