import { expect, test } from 'vitest'
import { buildIndex } from './model'
import { DEFAULT_STATE, dropMissing, parseState, writeState } from './url-state'

test('the default state writes an empty query', () => {
  expect(writeState(DEFAULT_STATE)).toBe('')
  expect(parseState('')).toEqual(DEFAULT_STATE)
})

test('a state round-trips through the query string', () => {
  const s = { view: 'graph' as const, lineage: 'd8', dir: 'DOWN' as const, arr: 'organic' as const, selected: 'd9', hidden: new Set(['claim' as const]), attn: true }
  expect(parseState(writeState(s))).toEqual(s)
})

test('showing everything writes hide=none', () => {
  expect(writeState({ ...DEFAULT_STATE, hidden: new Set() })).toBe('?hide=none')
  expect(parseState('?hide=none').hidden).toEqual(new Set())
})

test('unknown values fall back to defaults', () => {
  expect(parseState('?view=radial&dir=UP&arr=spiral&hide=bogus,claim')).toEqual({ ...DEFAULT_STATE, hidden: new Set(['claim']) })
})

const ix = buildIndex([{ id: 'd1', kind: 'decision', state: 'adopted', text: '', ts: '' }])

test('ids missing from the ledger are dropped', () => {
  const s = dropMissing({ ...DEFAULT_STATE, view: 'graph', lineage: 'd99', selected: 'd98' }, ix)
  expect(s).toEqual({ ...DEFAULT_STATE, view: 'graph' })
})

test('a state with nothing missing comes back unchanged', () => {
  const s = { ...DEFAULT_STATE, selected: 'd1' }
  expect(dropMissing(s, ix)).toBe(s)
})

test('links written before this pass still open', () => {
  expect(parseState('?view=graph&selected=d1&lineage=d1&hide=claim,retired&dir=DOWN&unknown=1')).toEqual({
    view: 'graph', lineage: 'd1', dir: 'DOWN', arr: 'flow', selected: 'd1', hidden: new Set(['claim', 'retired']), attn: false,
  })
})

test('needs-attention is written only when on', () => {
  expect(writeState({ ...DEFAULT_STATE, attn: true })).toBe('?attn=1')
  expect(parseState('?attn=1').attn).toBe(true)
  expect(parseState('?attn=0').attn).toBe(false)
})

test('the arrangement is written only when it is not flow', () => {
  expect(writeState({ ...DEFAULT_STATE, arr: 'flow' })).toBe('')
  expect(writeState({ ...DEFAULT_STATE, view: 'graph', arr: 'chrono' })).toBe('?view=graph&arr=chrono')
  expect(parseState('?arr=organic').arr).toBe('organic')
  expect(parseState('?arr=').arr).toBe('flow')
})

test('arrangements that were dropped fall back to flow', () => {
  expect(parseState('?arr=radial').arr).toBe('flow')
  expect(parseState('?arr=areas').arr).toBe('flow')
})
