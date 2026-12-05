import { describe, expect, test } from 'vitest'
import { explainEmpty } from './empty-state'

const base = { total: 10, hidden: new Set<'claim' | 'retired'>(), attn: false, filter: '', listedBeforeFilter: 5 }

describe('explainEmpty', () => {
  test('an empty ledger names the command that records the first one', () => {
    const e = explainEmpty({ ...base, total: 0 })
    expect(e.title).toBe('No records yet.')
    expect(e.command).toContain('docket')
  })
  test('a text filter is cleared first', () => {
    expect(explainEmpty({ ...base, filter: 'zzz', hidden: new Set(['retired']) }).action?.does).toBe('clear-filter')
  })
  test('a text filter over an already empty list falls through to the toggles', () => {
    expect(explainEmpty({ ...base, filter: 'zzz', listedBeforeFilter: 0, hidden: new Set(['claim', 'retired']) }).action?.does).toBe('show-all-kinds')
  })
  test('names every hidden kind', () => {
    expect(explainEmpty({ ...base, hidden: new Set(['claim', 'retired']) }).body).toBe('Claims, Retired records are switched off.')
  })
  test('needs-attention comes before hidden kinds', () => {
    expect(explainEmpty({ ...base, attn: true, hidden: new Set(['claim']) }).action?.does).toBe('show-attention-off')
  })
  test('no filter at all offers no button', () => {
    expect(explainEmpty(base).action).toBeUndefined()
  })
})
