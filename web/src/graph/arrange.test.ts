import { expect, test } from 'vitest'
import { buildIndex, type DocketRecord } from '@/lib/model'
import { CARD, graphInput, signature } from './elk-input'
import { areaGroups, areaOf } from './areas'
import { chronoLayout, clipToCards, componentOf, drawnInput, radialRoot, removeOverlaps, spanningTree, dayAxis, DAY_PX, GAP_CAP_DAYS } from './arrange'

const rec = (id: string, ts: string, extra: Partial<DocketRecord> = {}): DocketRecord => ({ id, kind: 'decision', state: 'adopted', text: id, ts, ...extra })
const inputOf = (records: DocketRecord[]) => graphInput(buildIndex(records), records, null)

const overlap = (a: { x: number; y: number }, b: { x: number; y: number }) =>
  Math.abs(a.x - b.x) < CARD.w && Math.abs(a.y - b.y) < CARD.h

test('the chronological layout puts time on x and keeps cards apart', () => {
  const records = [
    rec('d1', '2026-09-06T08:00:00Z'), rec('d2', '2026-09-06T09:00:00Z', { supports: [['d1']] }),
    rec('d3', '2026-09-06T10:00:00Z', { supports: [['d1']] }), rec('d4', '2026-09-07T10:00:00Z', { supports: [['d2']] }),
    rec('d5', '2026-09-06T11:00:00Z'), rec('d6', '2026-09-06T12:00:00Z', { supports: [['d5']] }),
  ]
  const { pos } = chronoLayout(inputOf(records))
  const ids = [...pos.keys()]
  expect(ids).toHaveLength(6)
  for (const a of ids) for (const b of ids) if (a < b) expect(overlap(pos.get(a)!, pos.get(b)!), `${a} ${b}`).toBe(false)
  expect(pos.get('d1')!.x).toBeLessThan(pos.get('d2')!.x)
  expect(pos.get('d2')!.x).toBeLessThan(pos.get('d4')!.x)
})

test('bands that share dates stack, newest on top; a band outside them shares a row', () => {
  const { pos } = chronoLayout(inputOf([
    rec('d1', '2026-09-06T08:00:00Z'), rec('d2', '2026-09-06T09:00:00Z', { supports: [['d1']] }),
    rec('d3', '2026-09-08T08:00:00Z'), rec('d4', '2026-09-08T09:00:00Z', { supports: [['d3']] }),
  ]))
  expect(Math.max(pos.get('d3')!.y, pos.get('d4')!.y)).toBeLessThan(Math.min(pos.get('d1')!.y, pos.get('d2')!.y))
  const far = chronoLayout(inputOf([
    rec('d1', '2026-09-06T08:00:00Z'), rec('d2', '2026-09-06T09:00:00Z', { supports: [['d1']] }),
    rec('d3', '2026-12-08T08:00:00Z'), rec('d4', '2026-12-08T09:00:00Z', { supports: [['d3']] }),
  ])).pos
  expect(far.get('d3')!.y).toBe(far.get('d1')!.y)
})

test('long empty stretches shrink to a capped gap and leave a break mark', () => {
  const day = (n: number) => Date.UTC(2026, 8, n) / 86_400_000
  const { x, axis } = dayAxis(new Map([[day(6), DAY_PX], [day(7), DAY_PX], [day(20), DAY_PX]]))
  expect(x.get(day(7))! - x.get(day(6))!).toBe(DAY_PX)
  expect(x.get(day(20))! - x.get(day(7))!).toBe(GAP_CAP_DAYS * DAY_PX)
  expect(dayAxis(new Map([[day(6), 300], [day(7), DAY_PX]])).x.get(day(7))).toBe(300)
  expect(axis.ticks.map(t => t.label)).toEqual(['6 Sep', '7 Sep', '20 Sep'])
  expect(axis.breaks).toEqual([{ x: x.get(day(7))! + DAY_PX + ((GAP_CAP_DAYS - 1) * DAY_PX) / 2, days: 12 }])
})

test('three months of records stay within a few screens of width', () => {
  const records = [rec('d1', '2026-09-06T08:00:00Z'), rec('d2', '2026-12-05T08:00:00Z', { supports: [['d1']] })]
  expect(chronoLayout(inputOf(records)).width).toBeLessThan(CARD.w * 2 + GAP_CAP_DAYS * DAY_PX)
})

test('a citing card too close to its cited one is joined top to bottom', () => {
  const { points, curves } = chronoLayout(inputOf([
    rec('d1', '2026-09-06T08:00:00Z'), rec('d2', '2026-09-06T09:00:00Z', { supports: [['d1']] }),
    rec('d3', '2026-09-20T09:00:00Z', { supports: [['d1']] }),
  ]))
  expect(curves!.get('d1>d2>supp')).toBe('v')
  expect(curves!.get('d1>d3>supp')).toBe('h')
  expect(points.get('d1>d3>supp')![0].x).toBeLessThan(points.get('d1>d3>supp')![1].x)
})

test('an area is the first path segment of the first scope entry', () => {
  expect(areaOf(rec('d1', '', { scope: ['docket/cli/web.py', 'web/**'] }))).toBe('docket/')
  expect(areaOf(rec('d1', '', { scope: ['web/**'] }))).toBe('web/')
  expect(areaOf(rec('d1', '', { scope: ['installer'] }))).toBe('installer/')
  expect(areaOf(rec('d1', '', { scope: ['.'] }))).toBe('Whole repository')
  expect(areaOf(rec('d1', '', { scope: [] }))).toBe('Whole repository')
  expect(areaOf(rec('d1', '', { scope: null }))).toBe('Whole repository')
  expect(areaOf(rec('d1', '', { scope: ['README.md'] }))).toBe('Whole repository')
})

test('the signature changes with the arrangement, and ignores direction where it means nothing', () => {
  const g = inputOf([rec('d1', 'a'), rec('d2', 'b', { supports: [['d1']] })])
  expect(signature(g, 'RIGHT', 1, 'flow')).not.toBe(signature(g, 'RIGHT', 1, 'chrono'))
  expect(signature(g, 'RIGHT', 1, 'chrono')).toBe(signature(g, 'DOWN', 1.6, 'chrono'))
  expect(signature(g, 'RIGHT', 1, 'flow')).not.toBe(signature(g, 'DOWN', 1, 'flow'))
  expect(signature(g, 'RIGHT', 1, 'radial', 'd1')).not.toBe(signature(g, 'RIGHT', 1, 'radial', 'd2'))
})

test('areas group the drawn records, the area with the newest record first', () => {
  const g = inputOf([
    rec('d1', '2026-09-06T08:00:00Z', { scope: ['docket/a.py'] }), rec('d2', '2026-09-07T08:00:00Z', { scope: ['web/**'], supports: [['d1']] }),
    rec('d3', '2026-09-08T08:00:00Z', { scope: ['docket/b.py'], supports: [['d2']] }), rec('d4', '2026-09-09T08:00:00Z', { supports: [['d3']] }),
  ])
  expect(areaGroups(g)).toEqual([
    { label: 'Whole repository', ids: ['d4'] }, { label: 'docket/', ids: ['d1', 'd3'] }, { label: 'web/', ids: ['d2'] },
  ])
  expect(signature(g, 'RIGHT', 1, 'areas')).not.toBe(signature(inputOf([{ ...rec('d1', '2026-09-06T08:00:00Z', { scope: ['web/x'] }) }, ...g.nodes.slice(1)]), 'RIGHT', 1, 'areas'))
})

const twoComponents = () => inputOf([
  rec('d1', '2026-09-06T08:00:00Z'), rec('d2', '2026-09-07T08:00:00Z', { supports: [['d1']] }), rec('d3', '2026-09-08T08:00:00Z', { supports: [['d2']] }),
  rec('d4', '2026-10-01T08:00:00Z'), rec('d5', '2026-10-02T08:00:00Z', { supports: [['d4']] }),
])

test('radial draws only the component of the root', () => {
  const g = twoComponents()
  expect([...componentOf(g, 'd2')].sort()).toEqual(['d1', 'd2', 'd3'])
  const drawn = drawnInput(g, 'radial', 'd2')
  expect(drawn.root).toBe('d2')
  expect(drawn.input.nodes.map(r => r.id)).toEqual(['d1', 'd2', 'd3'])
  expect(drawn.input.links).toHaveLength(2)
})

test('without a usable selection the root is the newest record of the largest component', () => {
  const g = twoComponents()
  expect(radialRoot(g, null)).toBe('d3')
  expect(radialRoot(g, 'd99')).toBe('d3')
  expect(drawnInput(g, 'flow', 'd2')).toEqual({ input: g, root: null })
})

test('the spanning tree reaches every node once, pointing away from the root', () => {
  const g = inputOf([
    rec('d1', 'a'), rec('d2', 'b', { supports: [['d1']] }), rec('d3', 'c', { supports: [['d1', 'd2']] }),
  ])
  const tree = spanningTree(g, 'd2')
  expect(tree).toHaveLength(2)
  expect(tree.map(e => e.source)).toContain('d2')
  expect(new Set(tree.map(e => e.target))).toEqual(new Set(['d1', 'd3']))
})

test('a straight edge starts and ends on the card borders', () => {
  const [a, b] = clipToCards({ x: 0, y: 0 }, { x: 1000, y: 0 })
  expect(a).toEqual({ x: CARD.w / 2, y: 0 })
  expect(b).toEqual({ x: 1000 - CARD.w / 2, y: 0 })
  const [c] = clipToCards({ x: 0, y: 0 }, { x: 0, y: 500 })
  expect(c).toEqual({ x: 0, y: CARD.h / 2 })
})

test('overlapping cards are pushed apart and the rest stay put', () => {
  const pos = new Map([['a', { x: 0, y: 0 }], ['b', { x: 10, y: 5 }], ['c', { x: 2000, y: 2000 }]])
  const out = removeOverlaps(pos)
  expect(overlap(out.get('a')!, out.get('b')!)).toBe(false)
  expect(out.get('c')).toEqual({ x: 2000, y: 2000 })
  expect(pos.get('a')).toEqual({ x: 0, y: 0 })
})
