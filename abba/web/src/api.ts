import type { Decision, Review } from './threatDraft'
// Calls to the thinking layer (same origin). The layer holds the Server's session; the browser only has the layer's cookie.
export interface Source { id: string; schemas: string[] }
export interface Pack {
  id: string; title: string; summary: string; sources: Source[]; tables: number | null
  questions: { approved: number; crossSource: number }; modalities: string[]; needsEmbeddingModel: boolean
  capabilities: string[]; editions: string[]; licence: { data?: string; nonCommercial?: boolean }
  loaded: 'workspace' | 'category' | null; loadedReason?: string | null   // the layer's wording: a Workspace exists, only approved questions exist, or unknown
}
export interface Evidence {
  workspace: string; pack: string | null; scopeEnforcedBy: 'server-backends' | 'abba-hint' | 'none'
  sources: { id: string }[]; intendedSources: Source[] | null; origin: string | null; sql: string | null; model: string | null
  checks: { id: string; status: string }[]; answeredWithoutDataSources: boolean; elapsedMs: number; warnings: string[]
}
export interface Starter { question: string; origin: 'approved' | 'suggested' }
export interface ConversationSummary { id: string; title: string; updatedAtMillis: number }
export interface Turn { question: string; answer: string; sql?: string; columns: string[]; rows: (string | null)[][] }
export interface Answer {
  answer: string; columns: string[]; rows: (string | null)[][]; sql: string | null; conversationId: string | null; queryId?: string | null
  suggestedQuestions?: string[]; truncated?: boolean; evidence: Evidence | null
  confidence?: { score?: number; level?: string } | null; answerConfidence?: string | null; assumptions?: string[] | null; rowCap?: number | null   // what the Server says about how sure it is (0.10.23+; absent on older Servers)
}
export interface Status {
  layer: { version: string }; server: { reachable: boolean; llmConfigured?: boolean }
  edition?: 'free' | 'commercial'; adminUrl?: string; workflows?: { available: boolean; note: string }; decisions: { readable: boolean; via?: 'server' | 'file' | null }; scopeHint: boolean; audit?: { enabled: boolean; allowed: boolean }; tour?: { enabled: boolean; readOnly?: boolean }
}
export interface AuditRow {
  n: number; runId: string; definition: string; outcome: 'approved' | 'declined' | 'expired' | 'escalated'; outcomeText: string; startedAt: string | null; decidedAt: string | null
  approvers: string[]; rejectedBy: string | null; rejectionReason: string | null; action: string | null; controls: string[]; recommendation: string | null; rulesBlocked: string[]
  writeBack: { mode: string | null; call: string | null; note: string | null } | null; hash: string; prev: string; evidenceDigest: string | null
}
export interface AuditView { missing?: boolean; chainValid: boolean | null; firstBadEntry: number | null; head: string | null; total: number; rows: AuditRow[]; definitions: string[]; controls: string[] }
export type AuditFilters = Partial<Record<'definition' | 'actor' | 'outcome' | 'control' | 'run' | 'since' | 'until', string>>
export const auditQuery = (f: AuditFilters) => Object.entries(f).filter(([, v]) => v && v.trim()).map(([k, v]) => `${k}=${encodeURIComponent(v!.trim())}`).join('&')

export interface Adapter { id: string; title: string; kind?: string; enabled: boolean; reason?: string; nonCommercial?: boolean; licence?: string; notes?: string; maxBytes?: number; accepts: { extensions: string[]; mime: string[] } }
export interface Upload {
  id: string; name: string; kind: string; adapter: string; workspaceId: string | null; nonCommercial: boolean; licence: string | null
  notes: string[]; askPrompts: string[]; askable?: boolean; askableUntil?: number; result: Record<string, any> | null; expiresAt: number
  mine?: boolean; shared?: boolean; sharedBy?: string; sharedAt?: number | null
}

export class ApiError extends Error {
  constructor(public status: number, public code: string, message: string) { super(message) }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(path, {
    method, credentials: 'same-origin',
    headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'abba' },   // the layer refuses a cookie-carrying POST without it
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  let data: any = {}
  try { data = await res.json() } catch { /* non-JSON error body */ }
  if (!res.ok) throw new ApiError(res.status, data?.error?.code ?? 'error', data?.error?.message ?? `Request failed (HTTP ${res.status}).`)
  return data as T
}

import type { Decisions, Definition, Run } from './workflow'
import type { CaseItem, CaseView } from './caseModel'

export const api = {
  login: (username: string, password: string) => call<{ username: string }>('POST', '/login', { username, password }),
  logout: () => call<unknown>('POST', '/logout', {}),
  tourInfo: () => call<{ enabled: boolean; personas: string[]; readOnly?: boolean }>('GET', '/tour'),
  tourSignin: (persona: string) => call<{ username: string }>('POST', '/tour/signin', { persona }),
  whoami: () => call<Record<string, any>>('GET', '/whoami'),
  packs: () => call<{ packs: Pack[]; note: string | null }>('GET', '/packs'),
  status: () => call<Status>('GET', '/status'),
  ssoConfig: () => call<{ enabled: boolean; label?: string }>('GET', '/sso/config'),
  starters: (pack: string | null) => call<{ items?: Starter[]; questions?: string[] }>('GET', '/starters' + (pack ? '?pack=' + encodeURIComponent(pack) : '')),
  conversations: () => call<{ conversations: ConversationSummary[] }>('GET', '/conversations'),
  conversation: (id: string) => call<{ success: boolean; title?: string; turns?: Turn[]; error?: string }>('GET', '/conversations/get?id=' + encodeURIComponent(id)),
  preferences: () => call<{ pack?: string }>('GET', '/preferences'),
  adapters: () => call<{ adapters: Adapter[]; accept: string[]; sharing?: string }>('GET', '/adapters'),
  uploads: () => call<{ uploads: Upload[]; shared?: Upload[]; sharing?: string }>('GET', '/uploads'),
  shareUpload: (id: string, shared: boolean) => call<Upload>('POST', '/uploads/' + encodeURIComponent(id) + '/share', { shared }),
  deleteUpload: (id: string) => call<unknown>('DELETE', '/uploads/' + encodeURIComponent(id)),
  workflowDefinitions: () => call<{ definitions: Definition[] }>('GET', '/workflows/definitions'),
  workflowQueue: () => call<{ runs: Run[]; count: number }>('GET', '/workflows/queue'),
  workflowRun: (id: string) => call<{ run: Run }>('GET', '/workflows/' + encodeURIComponent(id)),
  startWorkflow: (definition: string, key: string) => call<{ created: boolean; run: Run }>('POST', '/workflows/start', { definition, key }),
  approveWorkflow: (id: string, payloadHash: string) => call<{ run: Run }>('POST', '/workflows/' + encodeURIComponent(id) + '/approve', { payloadHash }),
  rejectWorkflow: (id: string, reason: string) => call<{ run: Run }>('POST', '/workflows/' + encodeURIComponent(id) + '/reject', { reason }),
  cases: () => call<{ cases: CaseItem[] }>('GET', '/cases'),
  case: (id: string) => call<CaseView>('GET', '/cases/' + encodeURIComponent(id)),
  proposalAction: (id: string, action: string, body: Record<string, unknown>) => call<{ proposal: unknown }>('POST', '/proposals/' + encodeURIComponent(id) + '/' + action, body),
  caseExport: (id: string) => call<{ format: string; payload: string; signature: { alg: string; keyId: string; publicKey: string; value: string } }>('GET', '/cases/' + encodeURIComponent(id) + '/export'),
  auditKey: () => call<{ alg: string; keyId: string; publicKey: string }>('GET', '/audit-key'),
  auditRecords: (f: AuditFilters) => call<AuditView>('GET', '/audit/records?' + auditQuery(f)),
  decisions: (runId: string) => call<Decisions>('GET', '/decisions?runId=' + encodeURIComponent(runId)),
  feedback: (b: { queryId: string; vote: 'UP' | 'DOWN'; category?: string; reason?: string; note?: string; question?: string; answer?: string }) => call<{ success: boolean }>('POST', '/feedback', b),
  askAdmin: (message: string) => call<{ success: boolean }>('POST', '/help', { message }),
  saveReusable: (question: string, sql: string) => call<{ success: boolean; alreadySaved?: boolean }>('POST', '/reusable', { question, sql }),
  threatReviews: () => call<{ reviews: Record<string, Review> }>('GET', '/threat/reviews'),
  reviewThreat: (b: { id: string; decision: Decision; digest: string; reason?: string }) => call<{ review: Review }>('POST', '/threat/reviews', b),
  setPreference: (pack: string | null) => call<{ pack?: string }>('POST', '/preferences', { pack }),
}

export interface ProgressEvent { step: string; [k: string]: any }

/** Streams POST /ask. onEvent gets each Server event as the layer relays it; resolves with the final answer, rejects on error or abort. */
/** Follows one case. Calls onChange with the case's version each time the Server says it changed (the first frame too: the caller compares versions). Resolves when the stream ends (the Server
 * closes it after five minutes), rejects when it cannot be opened. The frames carry no case data: the page re-reads the case from the layer. */
export async function watchCase(id: string, onChange: (version: string | number | null) => void, signal: AbortSignal): Promise<void> {
  const res = await fetch('/cases/' + encodeURIComponent(id) + '/stream', { credentials: 'same-origin', signal, headers: { Accept: 'text/event-stream', 'X-Requested-With': 'abba' } })
  if (!res.ok || !res.body) throw new ApiError(res.status, 'error', `The case stream could not be opened (HTTP ${res.status}).`)
  const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = ''
  for (;;) {
    const { value, done } = await reader.read()
    if (value) buf += dec.decode(value, { stream: true })
    let i: number
    while ((i = buf.indexOf('\n\n')) >= 0) {
      const frame = buf.slice(0, i); buf = buf.slice(i + 2)
      for (const line of frame.split('\n')) {
        if (!line.startsWith('data: ')) continue
        try { const d = JSON.parse(line.slice(6)); onChange(typeof d.version === 'number' || typeof d.version === 'string' ? d.version : null) } catch { /* not a frame */ }
      }
    }
    if (done) return
  }
}

export async function ask(question: string, workspaceId: string | null, conversationId: string | null,
                          onEvent: (e: ProgressEvent) => void, signal: AbortSignal, uploadId?: string): Promise<Answer> {
  const res = await fetch('/ask', {
    method: 'POST', credentials: 'same-origin', signal,
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream', 'X-Requested-With': 'abba' },
    body: JSON.stringify({ question, workspaceId, conversationId, ...(uploadId ? { uploadId } : {}) }),
  })
  if (!res.ok || !res.body) {
    let data: any = {}
    try { data = await res.json() } catch { /* ignore */ }
    throw new ApiError(res.status, data?.error?.code ?? 'error', data?.error?.message ?? `Request failed (HTTP ${res.status}).`)
  }
  const reader = res.body.getReader(); const dec = new TextDecoder(); let buf = ''
  let evidence: Evidence | null = null; let final: ProgressEvent | null = null; let confidence: Answer['confidence'] = null
  // Aborting the browser request does not stop the Server's work. The first event carries the question's queryId; on an abort ABBA tells the Server to cancel it (it flags the question and interrupts the
  // running SQL; a model call already in flight is only noticed at the next step, Server#143). An abort before the first event arrives has no id yet, so nothing can be cancelled.
  let queryId: string | null = null
  const cancelOnServer = () => { if (queryId) void fetch('/cancel', { method: 'POST', credentials: 'same-origin', keepalive: true, headers: { 'Content-Type': 'application/json', 'X-Requested-With': 'abba' }, body: JSON.stringify({ queryId }) }).catch(() => {}) }
  signal.addEventListener('abort', cancelOnServer, { once: true })
  const handle = (frame: string) => {
    for (const line of frame.split('\n')) {
      if (!line.startsWith('data: ')) continue
      let e: ProgressEvent
      try { e = JSON.parse(line.slice(6)) } catch { continue }
      if (e.step === 'evidence') { evidence = e.evidence; continue }
      if (e.step === 'confidence') confidence = { score: e.score, level: e.level }
      if (!queryId && typeof e.queryId === 'string') { queryId = e.queryId; if (signal.aborted) cancelOnServer() }
      onEvent(e)
      if (['done', 'error', 'stopped', 'approval_needed'].includes(e.step)) final = e
    }
  }
  for (;;) {
    const { value, done } = await reader.read()
    if (value) buf += dec.decode(value, { stream: true })
    let i: number
    while ((i = buf.indexOf('\n\n')) >= 0) { handle(buf.slice(0, i)); buf = buf.slice(i + 2) }
    if (done) break
  }
  if (buf) handle(buf)
  const f = final as ProgressEvent | null
  if (!f) throw new ApiError(502, 'no_answer', 'The Server ended the stream without an answer.')
  if (f.step === 'error') throw new ApiError(200, 'server_error', String(f.error ?? f.message ?? 'The Server could not answer.'))
  if (f.step !== 'done') throw new ApiError(200, f.step, f.step === 'approval_needed' ? 'This question needs an approval before it can run.' : 'The question was stopped.')
  return { answer: f.answer ?? '', columns: f.columns ?? [], rows: f.rows ?? [], sql: f.sql ?? null, conversationId: f.conversationId ?? null, queryId: f.queryId ?? null,
           suggestedQuestions: f.suggestedQuestions, truncated: f.truncated, evidence,
           confidence, answerConfidence: f.answerConfidence ?? null, assumptions: Array.isArray(f.assumptions) ? f.assumptions.map(String) : null, rowCap: typeof f.rowCap === 'number' ? f.rowCap : null }
}

export async function uploadFile(file: File, workspaceId: string | null): Promise<Upload> {
  const q = 'name=' + encodeURIComponent(file.name) + (workspaceId ? '&workspaceId=' + encodeURIComponent(workspaceId) : '')
  const res = await fetch('/uploads?' + q, { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': file.type || 'application/octet-stream', 'X-Requested-With': 'abba' }, body: file })
  let data: any = {}
  try { data = await res.json() } catch { /* non-JSON */ }
  if (!res.ok) throw new ApiError(res.status, data?.error?.code ?? 'error', data?.error?.message ?? `Upload failed (HTTP ${res.status}).`)
  return data as Upload
}
