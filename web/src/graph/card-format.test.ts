import { expect, test } from 'vitest'
import { detailLevel, shortDate } from './card-format'

test('dates read as day and short month', () => {
  expect(shortDate('2026-09-06T07:23:00Z')).toBe('6 Sept')
  expect(shortDate('2026-12-25T23:59:00-08:00')).toBe('25 Dec')
})

test('detail drops at 0.6 and again at 0.3', () => {
  expect([1, 0.6, 0.59, 0.3, 0.29, 0.15].map(detailLevel)).toEqual(['full', 'full', 'line', 'line', 'tile', 'tile'])
})
