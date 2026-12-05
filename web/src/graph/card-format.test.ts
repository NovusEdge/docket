import { expect, test } from 'vitest'
import type { DocketRecord } from '@/lib/model'
import { detailLevel, marksOf, shortDate } from './card-format'

const rec = (extra: Partial<DocketRecord>): DocketRecord => ({ id: 'd1', kind: 'decision', state: 'adopted', text: 't', ts: '2026-09-06T07:23:00Z', ...extra })

test('dates read as day and short month', () => {
  expect(shortDate('2026-09-06T07:23:00Z')).toBe('6 Sept')
  expect(shortDate('2026-12-25T23:59:00-08:00')).toBe('25 Dec')
})

test('only records that need attention carry marks, each once', () => {
  expect(marksOf(rec({}))).toEqual([])
  expect(marksOf(rec({ kind: 'question', state: 'open' }))).toEqual(['open'])
  expect(marksOf(rec({ state: 'disputed' }))).toEqual(['disputed'])
  expect(marksOf(rec({ support: 'unsupported', review_owed: [1] }))).toEqual(['unsupported', 'review owed'])
})

test('detail drops at 0.6 and again at 0.3', () => {
  expect([1, 0.6, 0.59, 0.3, 0.29, 0.15].map(detailLevel)).toEqual(['full', 'full', 'line', 'line', 'tile', 'tile'])
})
