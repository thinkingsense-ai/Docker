import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { AGENT_QUESTION, CODE_QUESTION, codeAgentsText, readAgents, readCode } from './codeAgentsModel'

const cc = ['system', 'tier', 'repo', 'path', 'kind', 'line_no', 'finding_kind', 'finding', 'owner_team', 'last_change_days']
const ac = ['agent', 'system', 'tier', 'tool', 'access', 'approval_required', 'owner_team', 'days_since_review', 'reads_outside_text']

describe('questions', () => {
  it('match the approved bank word for word', () => {
    const bank = JSON.parse(readFileSync(new URL('../../../demos/it-risk-estate/demo-questions-estate.json', import.meta.url), 'utf8')) as { question: string }[]
    expect(bank.map((b) => b.question)).toEqual(expect.arrayContaining([CODE_QUESTION, AGENT_QUESTION]))
  })
})

describe('readCode', () => {
  const t = { columns: cc, rows: [
    ['Gateway', '1', 'pay', 'a.yaml', 'config', '12', 'retry', 'No limit.', 'Pay', '41'],
    ['Gateway', '1', 'pay', 'b.py', 'code', '', '', '', 'Pay', '130'],
    ['Portal', '1', 'web', 'c.js', 'code', '133', 'credential', 'Token in URL.', 'Dig', '17'],
    ['Portal', '1', 'web', 'd.js', 'code', '60', 'input', 'No check.', 'Dig', '17'],
  ] }
  it('locates findings by file and line, and counts mapped files', () => {
    const v = readCode(t)
    expect(v.findingCount).toBe(3); expect(v.fileCount).toBe(4)
    expect(v.systems[0].system).toBe('Portal')             // most findings first
    expect(v.systems[0].findings[0].where).toBe('c.js, line 133')
    expect(v.systems.find((s) => s.system === 'Gateway')!.clean).toEqual(['b.py'])
  })
  it('says these are readings and never claims behaviour', () => {
    expect(readCode(t).sentence).toContain('readings, not test results')
  })
  it('reports missing columns and refuses to read', () => {
    const v = readCode({ columns: ['system'], rows: [] })
    expect(v.ok).toBe(false); expect(v.missing).toContain('finding')
    expect(readCode(null).ok).toBe(false)
  })
})

describe('readAgents', () => {
  const R = (agent: string, tier: string, tool: string, access: string, appr: string, days: string, out: string) => [agent, 'S', tier, tool, access, appr, 'Team', days, out]
  it('flags a write that needs no approval, most of all on a top-tier system', () => {
    const v = readAgents({ columns: ac, rows: [R('Run', '2', 'Restart', 'write', 'false', '255', 'false'), R('Pay', '1', 'Release', 'write', 'true', '40', 'false')] })
    expect(v.agents[0].agent).toBe('Run'); expect(v.agents[0].level).toBe('attention')
    expect(v.agents[0].flags.join(' ')).toContain('needs no approval')
    expect(v.agents[0].flags.join(' ')).toContain('255 days')
    expect(v.agents[1].level).toBe('ok')
    expect(v.agents[0].powers[0].flags[0]).toBe('Changes a system with no approval.')
    expect(readAgents({ columns: ac, rows: [R('Pay', '1', 'Release', 'write', 'false', '1', 'false')] }).agents[0].powers[0].flags[0]).toContain('top-tier')
  })
  it('flags an agent that reads outside text and can also write', () => {
    const v = readAgents({ columns: ac, rows: [R('Tri', '1', 'Read', 'read', 'false', '10', 'true'), R('Tri', '1', 'Reply', 'write', 'true', '10', 'true')] })
    expect(v.agents[0].level).toBe('attention'); expect(v.agents[0].flags.join(' ')).toContain('outside the company')
  })
  it('an agent that only reads outside text is not flagged for it', () => {
    expect(readAgents({ columns: ac, rows: [R('Tri', '1', 'Read', 'read', 'false', '10', 'true')] }).agents[0].level).toBe('ok')
  })
  it('a stale review alone is a watch, not attention', () => {
    expect(readAgents({ columns: ac, rows: [R('Old', '2', 'Read', 'read', 'false', '300', 'false')] }).agents[0].level).toBe('watch')
  })
  it('says the permissions are on record, not what the agent did; copy text carries both', () => {
    const a = readAgents({ columns: ac, rows: [R('Run', '2', 'Restart', 'write', 'false', '255', 'false')] })
    expect(a.sentence).toContain('not what the agents did')
    expect(codeAgentsText(null, a)).toContain('nothing executed')
  })
  it('refuses on missing columns', () => { expect(readAgents({ columns: ['agent'], rows: [] }).ok).toBe(false) })
})
