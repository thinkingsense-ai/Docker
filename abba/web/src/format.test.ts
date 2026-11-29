import { describe, expect, it } from 'vitest'
import { loadedText } from './PackCards'
import { badges, formatCell, isNumeric, scopeLine } from './format'

describe('formatCell', () => {
  it('groups thousands and keeps decimals', () => {
    expect(formatCell('484614.90')).toBe('484,614.90')
    expect(formatCell('-1234567')).toBe('-1,234,567')
  })
  it('leaves codes and long ids alone', () => {
    expect(formatCell('007')).toBe('007')
    expect(formatCell('1234567890123456789')).toBe('1234567890123456789')
  })
  it('shows empty values as a dash', () => { expect(formatCell(null)).toBe('—'); expect(formatCell('')).toBe('—') })
  it('formats ISO dates', () => { expect(formatCell('2026-11-17')).toBe('17 Nov 2026') })
  it('passes text through', () => { expect(formatCell('Acme Ltd')).toBe('Acme Ltd') })
  it('knows what is numeric', () => { expect(isNumeric('12.5')).toBe(true); expect(isNumeric('007')).toBe(false); expect(isNumeric('x')).toBe(false) })
})

describe('badges and scope', () => {
  it('badges non-commercial data and the embedding model', () => {
    const b = badges({ editions: ['free', 'commercial'], licence: { nonCommercial: true }, needsEmbeddingModel: true, capabilities: ['workflow:x'] })
    expect(b).toEqual(['free + commercial', 'non-commercial data', 'needs embedding model', 'workflow:x'])
  })
  it('labels a Docker-only pack and does not flag synthetic data', () => {
    expect(badges({ editions: ['docker'], licence: { nonCommercial: false }, needsEmbeddingModel: false, capabilities: [] })).toEqual(['Docker only'])
  })
  it('says who enforced the scope', () => {
    expect(scopeLine('abba-hint')).toContain('not enforced')
    expect(scopeLine('server-backends')).toContain('enforced by the Server')
    expect(scopeLine('none')).toContain('All data')
  })
})

describe('loadedText', () => {
  it('words the layer\'s three states', () => {
    expect(loadedText('workspace')).toContain('own Workspace')
    expect(loadedText('category')).toContain('no Workspace')
    expect(loadedText(null)).toContain('unknown')
  })
})

import { currencySymbol, humanName } from './format'
describe('column names for people', () => {
  it('reads underscored names', () => {
    expect(humanName('usd_amount')).toBe('USD amount'); expect(humanName('share_pct')).toBe('Share (%)'); expect(humanName('avg_error_pct')).toBe('Average error (%)'); expect(humanName('total_usd')).toBe('Total USD')
  })
  it('leaves ordinary words and mixed names alone', () => { expect(humanName('Supplier')).toBe('Supplier'); expect(humanName('total amount')).toBe('total amount') })
  it('finds a currency in a name', () => { expect(currencySymbol('total_usd')).toBe('$'); expect(currencySymbol('usd_amount')).toBe('$'); expect(currencySymbol('eur_total')).toBe('€'); expect(currencySymbol('accounts')).toBe(''); expect(currencySymbol('usdx')).toBe('') })
})

import { declineExample } from './format'
describe('declineExample', () => {
  it('finds the example in a Server decline', () => {
    expect(declineExample("I don't have data about will, weather in this workspace, so I won't guess. If it lives in a source that isn't connected yet, an admin can add it. For example: “How many agent actions are there?”.")).toBe('How many agent actions are there?')
  })
  it('ignores ordinary answers', () => { expect(declineExample('For example: “Total is 5”')).toBeNull(); expect(declineExample("I won't guess.")).toBeNull() })
})

import { emptyNote } from './format'
describe('emptyNote', () => {
  it('says so when a query matched nothing', () => { expect(emptyNote(['a', 'b'], [], 'The query returned no rows.')).toMatch(/No rows matched/) })
  it('says so when nothing at all came back', () => { expect(emptyNote([], [], '  ')).toMatch(/returned nothing/) })
  it('leaves text-only answers and real results alone', () => { expect(emptyNote([], [], 'I do not have data about that.')).toBeNull(); expect(emptyNote(['a'], [['1']], '')).toBeNull() })
})

import { elapsedText, slowHint } from './format'
describe('elapsed time and the slow hint', () => {
  it('shows no clock for a quick answer, then seconds, then minutes', () => {
    expect(elapsedText(0)).toBe(''); expect(elapsedText(4)).toBe(''); expect(elapsedText(5)).toBe('5 s'); expect(elapsedText(59)).toBe('59 s'); expect(elapsedText(60)).toBe('1 min 0 s'); expect(elapsedText(125)).toBe('2 min 5 s')
  })
  it('stays quiet for 20 seconds, then says a slow load is not stuck, then offers to cancel', () => {
    expect(slowHint(19)).toBe(''); expect(slowHint(20)).toMatch(/not stuck/); expect(slowHint(89)).toMatch(/not stuck/); expect(slowHint(90)).toMatch(/cancel or refresh/)
  })
})

import { generalQuestion } from './format'
describe('a general question that is not about data', () => {
  it('is recognised from the Server\'s wording and keeps what the model said', () => {
    const msg = 'the model did not return a SQL query for this question -- it said: "I cannot answer this from the given schema: the question asks about the system\'s capabilities."'
    expect(generalQuestion(msg)).toEqual({ said: 'I cannot answer this from the given schema: the question asks about the system\'s capabilities.' })
  })
  it('leaves every other error alone', () => {
    expect(generalQuestion('NL2SQL local LLM call failed: null')).toBeNull(); expect(generalQuestion('')).toBeNull()
  })
})
