import { describe, expect, test } from 'vitest'
import { MAX_EXPORT_PIXELS, exportPixelRatio } from './export'

describe('exportPixelRatio', () => {
  test('a neighbourhood-sized drawing exports at twice the resolution', () => {
    expect(exportPixelRatio(1600, 900)).toBe(2)
  })
  test('the whole ledger is scaled down to fit the smallest browser canvas limit', () => {
    const r = exportPixelRatio(10720, 8372)
    expect(r).toBeLessThan(1)
    expect(10720 * r * 8372 * r).toBeLessThanOrEqual(MAX_EXPORT_PIXELS)
  })
})
