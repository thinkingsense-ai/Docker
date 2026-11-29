import { useEffect, useState } from 'react'
import { elapsedText, slowHint } from './format'

/** Whole seconds since `since` (a Date.now() value), ticking once a second. */
export function useSeconds(since: number): number {
  const [now, setNow] = useState(Date.now())
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(t) }, [])
  return Math.max(0, Math.round((now - since) / 1000))
}

/** The time a piece of work started, set when `busy` turns on (so a screen can show how long it has been waiting). */
export function useBusySince(busy: boolean): number {
  const [since, setSince] = useState(Date.now())
  useEffect(() => { if (busy) setSince(Date.now()) }, [busy])
  return since
}

/** Seconds since the question was sent, so a long wait is visible without opening the details pane. Shows nothing for the first 5 seconds. */
export function Elapsed({ since }: { since: number }) {
  return <span className="muted">{elapsedText(useSeconds(since))}</span>
}

/** A loading line that says what is being loaded and for how long, and after 20 seconds says that a slow load is normal and not stuck. */
export function Working({ what, since }: { what: string; since: number }) {
  const s = useSeconds(since)
  const hint = slowHint(s)
  return <p role="status" aria-live="polite" className="muted working">{what}… {elapsedText(s)}{hint && <span className="small"> {hint}</span>}</p>
}
