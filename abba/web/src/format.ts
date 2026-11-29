// Cell formatting: thousands separators for numbers, a readable date for ISO dates, everything else untouched.
const NUM = /^-?\d+(\.\d+)?$/
const ISO = /^\d{4}-\d{2}-\d{2}(T[\d:.]+Z?)?$/

export function formatCell(v: string | null): string {
  if (v === null || v === '') return '—'
  if (NUM.test(v)) {
    if (/^-?0\d/.test(v)) return v                                  // a code such as 007, not a number
    const [i, f] = v.split('.')
    if (i.replace('-', '').length >= 16) return v                  // beyond safe integer precision: show as is
    return Number(i).toLocaleString('en-US') + (f ? '.' + f : '')
  }
  if (ISO.test(v)) {
    const d = new Date(v.length === 10 ? v + 'T00:00:00Z' : v)
    if (!isNaN(d.getTime())) return v.length === 10 ? d.toLocaleDateString('en-GB', { timeZone: 'UTC', day: 'numeric', month: 'short', year: 'numeric' }) : d.toLocaleString('en-GB')
  }
  return v
}

export function isNumeric(v: string | null): boolean { return v !== null && NUM.test(v) && !/^-?0\d/.test(v) }

export function badges(p: { editions: string[]; licence: { nonCommercial?: boolean; data?: string }; needsEmbeddingModel: boolean; capabilities: string[] }): string[] {
  const out: string[] = [p.editions.includes('free') ? 'free + commercial' : p.editions.includes('commercial') ? 'commercial only' : 'Docker only']
  if (p.licence.nonCommercial) out.push('non-commercial data')
  if (p.needsEmbeddingModel) out.push('needs embedding model')
  for (const c of p.capabilities) out.push(c)
  return out
}

export function scopeLine(s: 'server-backends' | 'abba-hint' | 'none'): string {
  if (s === 'server-backends') return 'Scope enforced by the Server (limits data sources, not schemas)'
  if (s === 'abba-hint') return 'Scope applied by ABBA, not enforced by the Server'
  return 'No scope: asked in All data'
}

const WORDS: Record<string, string> = { usd: 'USD', eur: 'EUR', gbp: 'GBP', id: 'ID', avg: 'average', amt: 'amount', qty: 'quantity', num: 'number', pct: '%', ytd: 'YTD' }
const SYMBOL: Record<string, string> = { usd: '$', eur: '€', gbp: '£' }

/** A column name as a person would say it: usd_amount -> "USD amount", avg_error_pct -> "Average error %". Only names that look like column names (underscores) are touched. */
export function humanName(name: string): string {
  if (!/^[a-z0-9]+(_[a-z0-9]+)+$/i.test(name)) return name.replace(/_/g, ' ')
  const out = name.toLowerCase().split('_').map((w) => WORDS[w] ?? w)
  const pct = out[out.length - 1] === '%'
  const text = out.filter((w) => w !== '%').join(' ')
  return (text.charAt(0).toUpperCase() + text.slice(1)) + (pct ? ' (%)' : '')
}

/** The currency symbol a measure's name announces (total_usd, usd_amount), or ''. */
export function currencySymbol(name: string): string {
  const m = /(?:^|_)(usd|eur|gbp)(?:$|_)/i.exec(name)
  return m ? SYMBOL[m[1].toLowerCase()] : ''
}

/** The Server's "no data for that" reply ends with an example question in curly quotes ("For example: “How many agent actions are there?”."): returns it so it can be asked in one click. */
export function declineExample(answer: string): string | null {
  if (!/won't guess/i.test(answer)) return null
  const m = /For example: “([^”]{5,300})”/.exec(answer)
  return m ? m[1] : null
}

/** What to say when an answer has nothing to show. Text-only answers (a decline, a file summary) have no columns and are left alone. */
export function emptyNote(columns: string[], rows: unknown[], answer: string): string | null {
  if (columns.length > 0 && rows.length === 0) return 'No rows matched this question. Try loosening a filter (dates, amounts, names), or ask an admin for help.'
  if (columns.length === 0 && rows.length === 0 && !answer.trim()) return 'The Server returned nothing for this question. Try asking it another way, or ask an admin for help.'
  return null
}

/** "7 s" or "2 min 5 s"; nothing for the first 5 seconds, so a quick answer shows no clock. */
export function elapsedText(s: number): string {
  if (s < 5) return ''
  return s >= 60 ? `${Math.floor(s / 60)} min ${s % 60} s` : `${s} s`
}

/** After 20 seconds, say so: approved answers are written by a model and the first load after a deploy can take a minute. Silent before that. */
export function slowHint(s: number): string {
  if (s < 20) return ''
  return s < 90 ? 'Still working: the first load after a deploy can take a minute. This is not stuck.' : 'Still working, longer than usual. You can cancel or refresh and try again.'
}

/** The Server answers a question that is not about data (an open-ended or general one) with "the model did not return a SQL query for this question -- it said: "...". That is not a failure of
 * the system but a question of the wrong kind, so the screen says so and offers real questions instead of a bare error. Returns what the model said, or null for any other error. */
export function generalQuestion(message: string): { said: string } | null {
  const m = /did not return a SQL query[^"]*(?:--|-)\s*it said:?\s*"?([\s\S]*?)"?\s*$/i.exec(message ?? '')
  return m ? { said: m[1].trim() } : null
}
