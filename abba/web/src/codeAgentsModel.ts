// Code and agentic behaviour (UC6): where in the code and configuration engineering noticed something, and what each AI agent is permitted to do. Pure, rule-based, no model.
// Both are READINGS of records (a file and line, a permission row). Nothing was executed, so nothing here says what the code or an agent actually did.
import { records, type Table } from './rcaBrief'

// The wording must match demos/it-risk-estate/demo-questions-estate.json exactly (a test checks): the approved question bank matches on it.
export const CODE_QUESTION = 'Where in the code and configuration are the open findings, and who owns each file?'
export const AGENT_QUESTION = 'What can each AI agent do, and which of its actions need no approval?'
export const CODE_NEEDS = ['system', 'tier', 'repo', 'path', 'kind', 'finding', 'owner_team']
export const AGENT_NEEDS = ['agent', 'system', 'tier', 'tool', 'access', 'approval_required', 'days_since_review', 'reads_outside_text']
/** Demo constant, same as Priorities and Concentration: a permission review older than this is stale. */
export const REVIEW_STALE_DAYS = 180

const num = (s: string | undefined) => { if (s === undefined || s === '') return null; const v = Number(s); return Number.isFinite(v) ? v : null }
const yes = (s: string | undefined) => ['true', 't', 'yes', '1'].includes((s ?? '').trim().toLowerCase())
const hasCols = (t: Table | null | undefined, need: string[]) => need.filter((c) => !(t?.columns ?? []).map((x) => x.toLowerCase()).includes(c))

export interface Located { path: string; kind: string; where: string; finding: string; findingKind: string; owner: string; changedDays: number | null }
export interface CodeSystem { system: string; tier: number | null; repos: string[]; files: number; findings: Located[]; clean: string[] }
export interface CodeView { ok: boolean; sentence: string; systems: CodeSystem[]; findingCount: number; fileCount: number; missing: string[] }

export function readCode(t: Table | null | undefined): CodeView {
  const missing = hasCols(t, CODE_NEEDS)
  if (!t || missing.length) return { ok: false, sentence: t ? `The answer is missing columns: ${missing.join(', ')}. Nothing was read.` : 'Nothing has been read yet.', systems: [], findingCount: 0, fileCount: 0, missing }
  const by = new Map<string, CodeSystem>()
  for (const r of records(t)) {
    const s = by.get(r.system) ?? { system: r.system, tier: num(r.tier), repos: [], files: 0, findings: [], clean: [] }
    if (!s.repos.includes(r.repo)) s.repos.push(r.repo)
    s.files++
    const line = num(r.line_no)
    if ((r.finding ?? '').trim()) s.findings.push({ path: r.path, kind: r.kind, where: line !== null ? `${r.path}, line ${line}` : r.path, finding: r.finding.trim(), findingKind: r.finding_kind ?? '', owner: r.owner_team, changedDays: num(r.last_change_days) })
    else s.clean.push(r.path)
    by.set(r.system, s)
  }
  const systems = [...by.values()].sort((a, b) => b.findings.length - a.findings.length || (a.tier ?? 9) - (b.tier ?? 9) || a.system.localeCompare(b.system))
  const findingCount = systems.reduce((n, s) => n + s.findings.length, 0), fileCount = systems.reduce((n, s) => n + s.files, 0)
  const withF = systems.filter((s) => s.findings.length).length
  return { ok: true, sentence: `${findingCount} finding${findingCount === 1 ? '' : 's'} in ${fileCount} mapped file${fileCount === 1 ? '' : 's'}, across ${withF} of ${systems.length} system${systems.length === 1 ? '' : 's'}. These are readings, not test results.`, systems, findingCount, fileCount, missing: [] }
}

export interface Power { tool: string; system: string; tier: number | null; access: string; approval: boolean; flags: string[] }
export interface AgentRow { agent: string; owner: string; powers: Power[]; flags: string[]; level: 'attention' | 'watch' | 'ok'; reviewDays: number | null }
export interface AgentView { ok: boolean; sentence: string; agents: AgentRow[]; flagged: number; missing: string[] }

export function readAgents(t: Table | null | undefined): AgentView {
  const missing = hasCols(t, AGENT_NEEDS)
  if (!t || missing.length) return { ok: false, sentence: t ? `The answer is missing columns: ${missing.join(', ')}. Nothing was read.` : 'Nothing has been read yet.', agents: [], flagged: 0, missing }
  const by = new Map<string, AgentRow>()
  const outside = new Set<string>()
  for (const r of records(t)) {
    const a = by.get(r.agent) ?? { agent: r.agent, owner: r.owner_team ?? '', powers: [], flags: [], level: 'ok' as const, reviewDays: null }
    const write = r.access.trim().toLowerCase() === 'write', approval = yes(r.approval_required), days = num(r.days_since_review), tier = num(r.tier)
    const flags: string[] = []
    if (write && !approval) flags.push(tier === 1 ? 'Changes a top-tier system with no approval.' : 'Changes a system with no approval.')
    a.powers.push({ tool: r.tool, system: r.system, tier, access: write ? 'write' : 'read', approval, flags })
    if (yes(r.reads_outside_text)) outside.add(r.agent)
    if (days !== null) a.reviewDays = Math.max(a.reviewDays ?? 0, days)
    by.set(r.agent, a)
  }
  for (const a of by.values()) {
    const writes = a.powers.filter((p) => p.access === 'write'), unapproved = writes.filter((p) => !p.approval)
    if (unapproved.length) a.flags.push((writes.length === 1 ? 'Its one write action needs no approval.' : `${unapproved.length} of its ${writes.length} write actions need no approval.`))
    if (outside.has(a.agent) && writes.length) a.flags.push('It reads text from outside the company and can also change things. Text it reads could steer what it does.')
    if (a.reviewDays !== null && a.reviewDays > REVIEW_STALE_DAYS) a.flags.push(`Its permissions were last reviewed ${a.reviewDays} days ago (over ${REVIEW_STALE_DAYS}).`)
    a.level = unapproved.length || (outside.has(a.agent) && writes.length) ? 'attention' : a.flags.length ? 'watch' : 'ok'
  }
  const agents = [...by.values()].sort((x, y) => ({ attention: 0, watch: 1, ok: 2 }[x.level] - { attention: 0, watch: 1, ok: 2 }[y.level]) || x.agent.localeCompare(y.agent))
  const flagged = agents.filter((a) => a.level !== 'ok').length
  return { ok: true, sentence: `${agents.length} agent${agents.length === 1 ? '' : 's'} read; ${flagged} need${flagged === 1 ? 's' : ''} a look. These are the permissions on record, not what the agents did.`, agents, flagged, missing: [] }
}

export function codeAgentsText(c: CodeView | null, a: AgentView | null): string {
  const out: string[] = ['Code and agentic behaviour (simulated estate; readings, nothing executed)']
  if (c?.ok) { out.push('', c.sentence); for (const s of c.systems) for (const f of s.findings) out.push(`- ${s.system}: ${f.where}: ${f.finding} (owner: ${f.owner})`) }
  if (a?.ok) { out.push('', a.sentence); for (const g of a.agents) { out.push(`- ${g.agent} (${g.owner})`); for (const f of g.flags) out.push(`  ${f}`) } }
  return out.join('\n')
}
