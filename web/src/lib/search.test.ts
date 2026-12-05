import { describe, expect, test } from 'vitest'
import type { DocketRecord } from './model'
import { MAX_RESULTS, matchRanges, rankRecords } from './search'

const rec = (id: string, text: string, day: number, extra: Partial<DocketRecord> = {}): DocketRecord => ({
  id, kind: 'decision', state: 'adopted', text, ts: `2026-09-${String(day).padStart(2, '0')}T10:00:00+00:00`, ...extra,
})
const ids = (rs: DocketRecord[], q: string) => rankRecords(rs, q).map(r => r.id)

describe('rankRecords', () => {
  const rs = [
    rec('d15', 'the exact one', 1),
    rec('d150', 'prefix match, older', 2),
    rec('d157', 'prefix match, newer', 9),
    rec('d3', 'mentions d15 in passing', 5),
    rec('d4', 'unrelated', 6),
  ]
  test('exact id, then id prefix, then text, newest first inside each tier', () => {
    expect(ids(rs, 'd15')).toEqual(['d15', 'd157', 'd150', 'd3'])
  })
  test('id match ignores case and surrounding space', () => {
    expect(ids(rs, '  D15 ')[0]).toBe('d15')
  })
  test('every word must appear in the text, in any order', () => {
    const t = [rec('d1', 'The web view lays out graphs', 1), rec('d2', 'web only', 2), rec('d3', 'graphs by hand', 3)]
    expect(ids(t, 'graphs WEB')).toEqual(['d1'])
  })
  test('no subsequence matches', () => {
    expect(ids([rec('d1', 'installers commute state', 1)], 'web')).toEqual([])
  })
  test('caps the list', () => {
    const many = Array.from({ length: 80 }, (_, i) => rec(`d${i + 1}`, 'shared words', 1 + (i % 28)))
    expect(rankRecords(many, 'shared')).toHaveLength(MAX_RESULTS)
  })
  test('an empty query ranks nothing', () => {
    expect(ids(rs, '  ')).toEqual([])
  })
})

describe('matchRanges', () => {
  test('marks every occurrence of each query word, sorted', () => {
    expect(matchRanges('Web view of the web', 'web view')).toEqual([[0, 3], [4, 8], [16, 19]])
  })
  test('is empty without a query', () => {
    expect(matchRanges('anything', '')).toEqual([])
  })
})
