import { describe, expect, test } from 'vitest'
import { buildIndex, type DocketRecord } from '@/lib/model'
import { CARD, DEFAULT_FORCES, exitPoint, HOPS_ALL, hoodKey, layoutBounds, linkPath, neighbourhood, placeCards, spread, wholeLedger, type Forces, type Hood, type Laid } from './layout'

const rec = (id: string, extra: Partial<DocketRecord> = {}): DocketRecord => ({
  id, kind: id.startsWith('c') ? 'claim' : id.startsWith('q') ? 'question' : 'decision', state: 'adopted', text: id, ts: '2026-12-01T00:00:00Z', ...extra,
})

// d1 rests on c1, c2 and answers q1; d2 depends on d1; d3 replaces d2; c1 rests on c3; c9 is unlinked.
const small = () => buildIndex([
  rec('c1', { supports: [['c3']] }), rec('c2'), rec('c3'), rec('c9'), rec('q1'),
  rec('d1', { supports: [['c1', 'c2']], answers: ['q1'] }),
  rec('d2', { depends_on: ['d1'] }),
  rec('d3', { supersedes: ['d2'] }),
])
const all = () => true

// 60 records around d0: 6 grounds with 4 grounds each, 4 questions it answers, 5 dependents with 4 dependents each.
function wide(): Hood {
  const records: DocketRecord[] = []
  const grounds = [1, 2, 3, 4, 5, 6].map(i => `c${i}`)
  for (const g of grounds) {
    const sub = [1, 2, 3, 4].map(j => `${g}x${j}`)
    sub.forEach(s => records.push(rec(s)))
    records.push(rec(g, { supports: [sub] }))
  }
  const questions = ['q1', 'q2', 'q3', 'q4']
  questions.forEach(q => records.push(rec(q)))
  records.push(rec('d0', { supports: [grounds], answers: questions }))
  for (let j = 1; j <= 5; j++) {
    records.push(rec(`d${j}`, { depends_on: ['d0'] }))
    for (let k = 1; k <= 4; k++) records.push(rec(`d${j}x${k}`, { depends_on: [`d${j}`] }))
  }
  return neighbourhood(buildIndex(records), 'd0', 2, all)
}

const overlaps = (laid: Laid) => {
  const cs = [...laid.centers.values()]
  let n = 0
  for (let i = 0; i < cs.length; i++) for (let j = i + 1; j < cs.length; j++) {
    if (Math.abs(cs[i].x - cs[j].x) < CARD.w && Math.abs(cs[i].y - cs[j].y) < CARD.h) n++
  }
  return n
}

describe('neighbourhood', () => {
  test('takes every record within the hop count, root first', () => {
    const h = neighbourhood(small(), 'd1', 1, all)
    expect(h.ids[0]).toBe('d1')
    expect(new Set(h.ids)).toEqual(new Set(['d1', 'c1', 'c2', 'q1', 'd2']))
    expect(h.dist.get('c1')).toBe(1)
  })

  test('a second hop adds the records one link further', () => {
    const h = neighbourhood(small(), 'd1', 2, all)
    expect(new Set(h.ids)).toEqual(new Set(['d1', 'c1', 'c2', 'q1', 'd2', 'c3', 'd3']))
    expect(h.dist.get('d3')).toBe(2)
  })

  test('keeps only links between drawn records', () => {
    const h = neighbourhood(small(), 'd1', 1, all)
    expect(h.links.every(l => h.dist.has(l.from) && h.dist.has(l.to))).toBe(true)
    expect(h.links.some(l => l.to === 'c3')).toBe(false)
  })

  test('a hidden record is not drawn and not walked through', () => {
    const h = neighbourhood(small(), 'd1', 2, id => id !== 'c1')
    expect(h.ids).not.toContain('c1')
    expect(h.ids).not.toContain('c3')
  })

  test('the root is drawn even when the filter hides it', () => {
    expect(neighbourhood(small(), 'd1', 1, id => id !== 'd1').ids[0]).toBe('d1')
  })

  test('the key ignores a rebuilt index with the same records and links', () => {
    const a = neighbourhood(small(), 'd1', 2, all)
    const b = neighbourhood(small(), 'd1', 2, all)
    expect(hoodKey(a)).toBe(hoodKey(b))
    expect(hoodKey(a)).not.toBe(hoodKey(neighbourhood(small(), 'd1', 1, all)))
  })
})

describe('rings', () => {
  test('the root sits at the origin and each hop on its own ring', () => {
    const h = neighbourhood(small(), 'd1', 2, all)
    const laid = placeCards(h, 'rings')
    expect(laid.centers.get('d1')).toEqual({ x: 0, y: 0 })
    expect(laid.rings).toHaveLength(2)
    for (const id of h.ids.slice(1)) {
      const c = laid.centers.get(id)!
      expect(Math.hypot(c.x, c.y)).toBeCloseTo(laid.rings[h.dist.get(id)! - 1], 6)
    }
  })

  test('grounds go left and dependents right', () => {
    const laid = placeCards(neighbourhood(small(), 'd1', 1, all), 'rings')
    for (const id of ['c1', 'c2', 'q1']) expect(laid.centers.get(id)!.x).toBeLessThan(0)
    expect(laid.centers.get('d2')!.x).toBeGreaterThan(0)
  })

  test('an outer record sits on the side of the record that pulled it in', () => {
    const laid = placeCards(neighbourhood(small(), 'd1', 2, all), 'rings')
    expect(laid.centers.get('c3')!.x).toBeLessThan(0)
    expect(laid.centers.get('d3')!.x).toBeGreaterThan(0)
  })

  test('a root with nothing in view is one card and no rings', () => {
    const laid = placeCards(neighbourhood(small(), 'c9', 3, all), 'rings')
    expect(laid).toEqual({ centers: new Map([['c9', { x: 0, y: 0 }]]), rings: [] })
  })

  test('cards on a ring never overlap', () => {
    expect(overlaps(placeCards(wide(), 'rings'))).toBe(0)
  })
})

describe('organic', () => {
  test('keeps the root at the origin and leaves no two cards overlapping', () => {
    const laid = placeCards(wide(), 'organic')
    expect(laid.centers.get('d0')).toEqual({ x: 0, y: 0 })
    expect(overlaps(laid)).toBe(0)
  })

  test('leaves a clear gap between every two cards', () => {
    const cs = [...placeCards(wide(), 'organic').centers.values()]
    let tightest = Infinity
    for (let i = 0; i < cs.length; i++) for (let j = i + 1; j < cs.length; j++) {
      const gx = Math.abs(cs[i].x - cs[j].x) - CARD.w, gy = Math.abs(cs[i].y - cs[j].y) - CARD.h
      tightest = Math.min(tightest, Math.max(gx, gy))
    }
    expect(tightest).toBeGreaterThanOrEqual(60)
  })

  test('more spacing spreads the cards wider and more gravity pulls them in', () => {
    const area = (forces: Forces) => {
      const b = layoutBounds(placeCards(wide(), 'organic', forces))
      return b.width * b.height
    }
    const base = area(DEFAULT_FORCES)
    expect(area({ ...DEFAULT_FORCES, spacing: 3 })).toBeGreaterThan(base * 1.5)
    expect(area({ ...DEFAULT_FORCES, gravity: 3 })).toBeLessThan(base)
    expect(overlaps(placeCards(wide(), 'organic', { spacing: -3, gravity: 3 }))).toBe(0)
  })

  test('gives the same answer every time', () => {
    expect(placeCards(wide(), 'organic')).toEqual(placeCards(wide(), 'organic'))
  })

  test('a single card stays a single card', () => {
    expect(placeCards(neighbourhood(small(), 'c9', 3, all), 'organic').centers.size).toBe(1)
  })

  test('lays out 300 records in well under a second', () => {
    const records: DocketRecord[] = [rec('d0')]
    for (let i = 1; i < 300; i++) records.push(rec(`d${i}`, { depends_on: [`d${Math.floor((i - 1) / 4)}`] }))
    const hood = neighbourhood(buildIndex(records), 'd0', 5, all)
    // The fastest of three runs: vitest runs test files in parallel, and a single run times the neighbours too.
    const runs = [0, 1, 2].map(() => {
      const start = performance.now()
      placeCards(hood, 'organic')
      return performance.now() - start
    })
    expect(Math.min(...runs)).toBeLessThan(1000)
  })
})

describe('all and ledger', () => {
  // Two clusters: {d1, c1, c2, q1, d2, c3, d3} around d1, and {c5, d5}; c9 alone.
  const two = () => buildIndex([
    rec('c1', { supports: [['c3']] }), rec('c2'), rec('c3'), rec('c9'), rec('q1'),
    rec('d1', { supports: [['c1', 'c2']], answers: ['q1'] }),
    rec('d2', { depends_on: ['d1'] }),
    rec('d3', { supersedes: ['d2'] }),
    rec('c5'), rec('d5', { supports: [['c5']] }),
  ])
  const newestFirst = ['d5', 'd3', 'd2', 'd1', 'c9', 'c5', 'c3', 'c2', 'c1', 'q1']

  test('All follows every chain of links from the root, however long', () => {
    const chain = buildIndex(Array.from({ length: 10 }, (_, i) => rec(`d${i}`, i ? { depends_on: [`d${i - 1}`] } : {})))
    expect(HOPS_ALL).toBeGreaterThan(5)
    expect(neighbourhood(chain, 'd0', HOPS_ALL, all).ids).toHaveLength(10)
    expect(new Set(neighbourhood(two(), 'c3', HOPS_ALL, all).ids)).toEqual(new Set(['c3', 'c1', 'd1', 'c2', 'q1', 'd2', 'd3']))
  })

  test('the ledger draws every linked record, the root cluster first, and counts the unlinked', () => {
    const h = wholeLedger(two(), 'd1', newestFirst, all)
    expect(h.ids[0]).toBe('d1')
    expect(new Set(h.ids)).toEqual(new Set(newestFirst.filter(id => id !== 'c9')))
    expect(h.parts!.map(p => p.root)).toEqual(['d1', 'd5'])
    expect(h.unlinked).toBe(1)
  })

  test('an unlinked root is still drawn', () => {
    const h = wholeLedger(two(), 'c9', newestFirst, all)
    expect(h.ids[0]).toBe('c9')
    expect(h.unlinked).toBe(0)
  })

  test('the ledger leaves out what the filters hide', () => {
    const h = wholeLedger(two(), 'd1', newestFirst, id => id !== 'd5')
    expect(h.ids).not.toContain('d5')
    // c5 lost its only link to the filter, so it counts as unlinked.
    expect(h.unlinked).toBe(2)
  })

  test('the root cluster keeps the origin and the other clusters sit below it without overlap', () => {
    for (const layout of ['rings', 'organic'] as const) {
      const h = wholeLedger(two(), 'd1', newestFirst, all)
      const laid = placeCards(h, layout)
      expect(laid.centers.get('d1')).toEqual({ x: 0, y: 0 })
      expect(laid.centers.size).toBe(h.ids.length)
      expect(overlaps(laid)).toBe(0)
      const lowest = Math.max(...h.parts![0].ids.map(id => laid.centers.get(id)!.y))
      for (const id of ['d5', 'c5']) expect(laid.centers.get(id)!.y).toBeGreaterThan(lowest)
      // Only the root cluster's rings are drawn.
      expect(laid.rings).toEqual(placeCards(h.parts![0], layout).rings)
    }
  })
})

describe('geometry', () => {
  test('spread keeps order and the minimum gap', () => {
    const out = spread([0, 0.01, 0.02, 3], 0.5)
    for (let i = 1; i < out.length; i++) expect(out[i] - out[i - 1]).toBeGreaterThanOrEqual(0.5 - 1e-9)
  })

  test('spread leaves targets that already have room alone', () => {
    expect(spread([0, 1, 2], 0.5)).toEqual([0, 1, 2])
  })

  test('a link leaves a card through its border', () => {
    expect(exitPoint({ x: 0, y: 0 }, { x: 1000, y: 0 })).toEqual({ x: CARD.w / 2 + 4, y: 0 })
    expect(exitPoint({ x: 0, y: 0 }, { x: 0, y: -1000 })).toEqual({ x: 0, y: -(CARD.h / 2 + 4) })
  })

  test('a straight link is a line and a curved one a quadratic', () => {
    const a = { x: 0, y: 0 }, b = { x: 1000, y: 0 }
    expect(linkPath(a, b, 'straight').d).toMatch(/^M[-\d.]+,[-\d.]+ L/)
    expect(linkPath(a, b, 'curved').d).toMatch(/ Q/)
    expect(linkPath(a, b, 'straight').mid).toEqual({ x: 500, y: 0 })
  })

  test('bounds cover every card and every ring', () => {
    expect(layoutBounds({ centers: new Map([['d1', { x: 0, y: 0 }]]), rings: [] })).toEqual({ x: -CARD.w / 2, y: -CARD.h / 2, width: CARD.w, height: CARD.h })
    expect(layoutBounds({ centers: new Map([['d1', { x: 0, y: 0 }]]), rings: [500] })).toEqual({ x: -500, y: -500, width: 1000, height: 1000 })
  })
})
