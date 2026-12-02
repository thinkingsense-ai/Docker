// The inbox (spec wireframe 1): every case in the stage it has reached, in four columns, with "Mine" and "Waiting for me" as filters. Pure: it only sorts what the layer and the Watch list already returned.
import type { CaseItem } from './caseModel'
import type { Candidate } from './watchModel'

export type ColumnId = 'review' | 'working' | 'person' | 'closed'
export type Tag = 'rules' | 'model' | 'person'
export type Filter = 'all' | 'mine' | 'waiting'
export interface InboxCard { key: string; column: ColumnId; kind: 'case' | 'candidate'; title: string; sub: string; tag: Tag; caseId?: string; mine: boolean; waitingForMe: boolean; updated: number }

/** Four stages. "Closed" is the case's own status: a person may have closed it with nothing decided, so it is not called Decided. */
export const COLUMNS: { id: ColumnId; title: string; hint: string }[] = [
  { id: 'review', title: 'Under review', hint: 'Watch, rules only' },
  { id: 'working', title: 'Agents working', hint: 'Investigate, Critic' },
  { id: 'person', title: 'Waiting for a person', hint: 'Judge, Draft, Approve' },
  { id: 'closed', title: 'Closed', hint: 'Decided or set aside' },
]
export const TAG_WORDS: Record<Tag, string> = { rules: 'rules', model: 'model', person: 'person' }
export const FILTERS: { id: Filter; label: string }[] = [{ id: 'all', label: 'All cases' }, { id: 'mine', label: 'Mine' }, { id: 'waiting', label: 'Waiting for me' }]

/**
 * One card per case the Server holds, plus one per event under review that is still only a claim (a traced event already has its case or its problem record).
 * "Waiting for me" is only ever true for a person who may approve: the Server enforces the grant again on every decision.
 */
export function compose(cases: CaseItem[], candidates: Candidate[] | null, me: string, canApprove: boolean): InboxCard[] {
  const out: InboxCard[] = cases.map((c) => {
    const column: ColumnId = c.stage === 'needs_person' ? 'person' : c.stage === 'closed' ? 'closed' : 'working'
    const n = c.agents.length
    return {
      key: 'case:' + c.id, column, kind: 'case', caseId: c.id, title: c.title || 'Untitled case', tag: column === 'person' ? 'person' : 'model',
      sub: `${c.entries} entr${c.entries === 1 ? 'y' : 'ies'} · ${n} agent${n === 1 ? '' : 's'}`,
      mine: !!me && c.owner === me, waitingForMe: column === 'person' && canApprove, updated: c.updated_at ?? 0,
    }
  })
  for (const c of candidates ?? []) {
    if (c.status === 'traced') continue
    out.push({ key: 'cand:' + c.id, column: 'review', kind: 'candidate', title: c.title, sub: 'Claim not yet tested', tag: 'rules', mine: false, waitingForMe: false, updated: Date.parse(c.firstSeen) || 0 })
  }
  return out.sort((a, b) => b.updated - a.updated)
}

export function visible(cards: InboxCard[], f: Filter): InboxCard[] {
  return f === 'mine' ? cards.filter((c) => c.mine) : f === 'waiting' ? cards.filter((c) => c.waitingForMe) : cards
}
export const inColumn = (cards: InboxCard[], id: ColumnId) => cards.filter((c) => c.column === id)
export const waitingCount = (cards: InboxCard[]) => cards.filter((c) => c.waitingForMe).length

/** Why a column is empty, so an empty column never reads as "all clear" when something was not loaded. */
export function emptyWords(id: ColumnId, f: Filter, candidatesLoaded: boolean): string {
  if (f === 'waiting') return 'Nothing waits for you here.'
  if (f === 'mine') return 'None of yours.'
  if (id === 'review') return candidatesLoaded ? 'No claim waits to be tested.' : 'Events under review load in Watch.'
  return 'None.'
}
