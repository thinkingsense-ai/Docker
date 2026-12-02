import { readFileSync } from 'node:fs'
import { describe, expect, it } from 'vitest'
import { compose, hasServices, recoveryLine, summaryLine, SERVICE_QUESTIONS } from './servicesModel'
import type { Table } from './rcaBrief'

const T = (columns: string[], rows: string[][]): Table => ({ columns, rows })
const recovery = T(['system', 'tier', 'dependents', 'tested_on', 'result', 'rto_target_minutes', 'rto_actual_minutes', 'days_since_test'], [
  ['Payment gateway (production)', '1', '2', '2026-04-22', 'passed over target', '30', '41', '212'], ['Branch voice and ATM link', '2', '1', '', 'never tested', '', '', '']])
const deps = T(['system', 'tier', 'dependent', 'dependent_tier', 'how'], [
  ['Payment gateway (production)', '1', 'Customer web portal', '1', 'Card payments on the customer portal'], ['Payment gateway (production)', '1', 'Core banking database', '1', 'Settlement posting']])
const comps = T(['system', 'component', 'kind', 'seen_in', 'last_seen', 'in_records', 'proposed_record'], [
  ['Payment gateway (production)', 'Payment gateway software 7.4.2', 'software', 'discovery', '2026-11-20', 'yes', ''],
  ['Payment gateway (production)', 'libsettle 3.2', 'vendor package', 'traffic log', '2026-11-19', 'no', 'Add libsettle 3.2']])

describe('services lens', () => {
  it('asks questions that are in the approved bank, with the same text', () => {
    const bank = (JSON.parse(readFileSync(new URL('../../../demos/it-risk-estate/demo-questions-estate.json', import.meta.url), 'utf8')) as { question: string }[]).map((b) => b.question)
    for (const q of SERVICE_QUESTIONS) expect(bank).toContain(q.text)
  })
  it('asks the exposure recovery question word for word, then two new ones', () => {
    expect(SERVICE_QUESTIONS.map((q) => q.key)).toEqual(['recovery', 'dependents', 'components'])
    expect(SERVICE_QUESTIONS[0].text).toBe('What depends on those systems, and when was each last tested for recovery?')
  })
  it('puts a service with dependants, components and recovery together, most critical first', () => {
    const m = compose({ recovery, dependents: deps, components: comps })
    expect(m.services.map((s) => s.name)).toEqual(['Payment gateway (production)', 'Branch voice and ATM link'])
    const g = m.services[0]
    expect(g.dependents.map((d) => d.name)).toEqual(['Customer web portal', 'Core banking database'])
    expect(g.gaps).toBe(1)
    expect(m.missing).toEqual([])
  })
  it('makes a component seen but not in the records a finding with the proposed record', () => {
    const m = compose({ recovery, dependents: deps, components: comps })
    expect(m.findings).toHaveLength(1)
    expect(m.findings[0]).toMatchObject({ component: 'libsettle 3.2', proposed: 'Add libsettle 3.2' })
    expect(m.findings[0].text).toMatch(/not in our records/)
  })
  it('names an answer that did not come back and never reads it as nothing', () => {
    const m = compose({ recovery })
    expect(m.missing).toEqual(['dependents', 'components'])
  })
  it('says never tested plainly and does not call a missing answer tested', () => {
    const m = compose({ recovery, dependents: deps, components: comps })
    expect(recoveryLine(m.services[1].recovery)).toBe('Recovery test: never tested.')
    expect(recoveryLine(null)).toBe('Recovery test: not asked.')
    expect(recoveryLine(m.services[0].recovery)).toMatch(/212 days ago.*41 minutes against a 30-minute target/)
  })
  it('summarises counts', () => {
    expect(summaryLine(compose({ recovery, dependents: deps, components: comps }))).toBe('2 systems in scope, 2 services depending on them, 1 component seen but not in the records.')
    expect(summaryLine(compose({}))).toMatch(/No system/)
  })
  it('maps only the November case', () => {
    expect(hasServices(['nov-2026-cluster'])).toBe(true)
    expect(hasServices(['jul-2026-breakout'])).toBe(false)
    expect(hasServices(undefined)).toBe(false)
  })
})
