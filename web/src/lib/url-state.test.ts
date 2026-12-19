import { expect, test } from 'vitest'
import { HOPS_ALL, HOPS_LEDGER } from '@/graph/layout'
import { buildIndex } from './model'
import { DEFAULT_STATE, dropMissing, filtersNarrowed, parseState, writeState, type ViewState } from './url-state'

test('the default state writes an empty query and opens the graph', () => {
  expect(writeState(DEFAULT_STATE)).toBe('')
  expect(parseState('')).toEqual(DEFAULT_STATE)
  expect(DEFAULT_STATE.view).toBe('graph')
})

test('a state round-trips through the query string', () => {
  const s: ViewState = { view: 'timeline', selected: 'd9', hops: 4, layout: 'organic', links: 'straight', spacing: 2, gravity: -1, hidden: new Set(['claim']), attn: true }
  expect(parseState(writeState(s))).toEqual(s)
})

test('spacing and gravity outside -3 to 3 fall back to 0', () => {
  for (const v of ['4', '-4', '1.5', 'x', '']) expect(parseState(`?spacing=${v}&gravity=${v}`)).toMatchObject({ spacing: 0, gravity: 0 })
  expect(parseState('?spacing=-3&gravity=3')).toMatchObject({ spacing: -3, gravity: 3 })
})

test('showing everything writes hide=none', () => {
  expect(writeState({ ...DEFAULT_STATE, hidden: new Set() })).toBe('?hide=none')
  expect(parseState('?hide=none').hidden).toEqual(new Set())
})

test('unknown values fall back to defaults', () => {
  expect(parseState('?view=radial&layout=spiral&links=wavy&hide=bogus,claim')).toEqual({ ...DEFAULT_STATE, hidden: new Set(['claim']) })
})

test('hops outside 1 to 5, all and ledger fall back to 2', () => {
  for (const h of ['0', '6', '7', '2.5', 'x', '', 'toString']) expect(parseState(`?hops=${h}`).hops).toBe(2)
  expect(parseState('?hops=5').hops).toBe(5)
})

test('the All and Ledger stops are written by name', () => {
  expect(writeState({ ...DEFAULT_STATE, hops: HOPS_ALL })).toBe('?hops=all')
  expect(writeState({ ...DEFAULT_STATE, hops: HOPS_LEDGER })).toBe('?hops=ledger')
  expect(parseState('?hops=all').hops).toBe(HOPS_ALL)
  expect(parseState('?hops=ledger').hops).toBe(HOPS_LEDGER)
})

const ix = buildIndex([{ id: 'd1', kind: 'decision', state: 'adopted', text: '', ts: '' }])

test('a selected id missing from the ledger is dropped', () => {
  expect(dropMissing({ ...DEFAULT_STATE, selected: 'd98' }, ix)).toEqual(DEFAULT_STATE)
})

test('a state with nothing missing comes back unchanged', () => {
  const s = { ...DEFAULT_STATE, selected: 'd1' }
  expect(dropMissing(s, ix)).toBe(s)
})

test('links from before the graph canvas still open', () => {
  expect(parseState('?view=graph&selected=d1&lineage=d1&hide=claim,retired&dir=DOWN&arr=chrono')).toEqual({ ...DEFAULT_STATE, selected: 'd1', hidden: new Set(['claim', 'retired']) })
  // A lineage link centres the graph on the record it named.
  expect(parseState('?view=graph&lineage=d4&dir=DOWN&arr=chrono').selected).toBe('d4')
  expect(parseState('?view=timeline&selected=d2').view).toBe('timeline')
})

test('needs-attention is written only when on', () => {
  expect(writeState({ ...DEFAULT_STATE, attn: true })).toBe('?attn=1')
  expect(parseState('?attn=1').attn).toBe(true)
  expect(parseState('?attn=0').attn).toBe(false)
})

test('the filter button shows a mark only when the filters differ from the default', () => {
  expect(filtersNarrowed(DEFAULT_STATE)).toBe(false)
  expect(filtersNarrowed({ ...DEFAULT_STATE, attn: true })).toBe(true)
  expect(filtersNarrowed({ ...DEFAULT_STATE, hidden: new Set() })).toBe(true)
})
