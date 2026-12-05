import { expect, test } from 'vitest'
import { buildIndex, type DocketRecord } from '@/lib/model'
import { components, edgeId, graphInput, midpoint, newestComponent, roundAspect, roundedPath, signature, toElk } from './elk-input'

const rec = (id: string, extra: Partial<DocketRecord> = {}): DocketRecord => ({ id, kind: 'decision', state: 'adopted', text: id, ts: id, ...extra })
const records = [
  rec('d1', { retired_by: 'd2' }), rec('d2', { supersedes: ['d1'] }), rec('d3', { supports: [['d2']] }),
  rec('d4'), rec('d5'), rec('d6', { supports: [['d5']] }),
]
const ix = buildIndex(records)
const rows = records.filter(r => !r.retired_by)

test('linked records become nodes, retired ones join when linked, the rest are unlinked', () => {
  const g = graphInput(ix, rows, null)
  expect(g.nodes.map(r => r.id)).toEqual(['d1', 'd2', 'd3', 'd5', 'd6'])
  expect(g.unlinked.map(r => r.id)).toEqual(['d4'])
  expect(g.links.map(edgeId)).toEqual(['d1>d2>sup', 'd2>d3>supp', 'd5>d6>supp'])
})

test('a lineage restricts the graph and has no unlinked list', () => {
  const g = graphInput(ix, rows, 'd2')
  expect(g.nodes.map(r => r.id)).toEqual(['d1', 'd2', 'd3'])
  expect(g.unlinked).toEqual([])
})

test('a lineage of an unknown id is empty', () => {
  expect(graphInput(ix, rows, 'd99')).toEqual({ nodes: [], links: [], unlinked: [] })
})

test('ELK edges run from the cited record to the citing one', () => {
  const elk = toElk(graphInput(ix, rows, null), 'DOWN', 1.6)
  expect(elk.layoutOptions!['elk.direction']).toBe('DOWN')
  expect(elk.layoutOptions!['elk.aspectRatio']).toBe('1.6')
  expect(elk.edges![0]).toEqual({ id: 'd1>d2>sup', sources: ['d1'], targets: ['d2'] })
})

test('components run newest first and keep their nodes oldest first', () => {
  const g = graphInput(ix, rows, null)
  expect(components(g).map(c => c.map(r => r.id))).toEqual([['d5', 'd6'], ['d1', 'd2', 'd3']])
  expect(toElk(g, 'RIGHT', 1).children!.map(c => c.id)).toEqual(['d5', 'd6', 'd1', 'd2', 'd3'])
})

test('every card is sent to ELK at the fixed card size', () => {
  expect(toElk(graphInput(ix, rows, null), 'RIGHT', 1).children![0]).toMatchObject({ width: 280, height: 92 })
})

test('the newest component is the one holding the newest record', () => {
  expect([...newestComponent(graphInput(ix, rows, null))].sort()).toEqual(['d5', 'd6'])
})

test('the signature changes with nodes, links, direction and aspect ratio only', () => {
  const a = graphInput(ix, rows, null)
  const edited = buildIndex(records.map(r => ({ ...r, text: 'edited' })))
  expect(signature(a, 'RIGHT', 1.6)).toBe(signature(graphInput(edited, rows, null), 'RIGHT', 1.6))
  expect(signature(a, 'RIGHT', 1.6)).not.toBe(signature(a, 'DOWN', 1.6))
  expect(signature(a, 'RIGHT', 1.6)).not.toBe(signature(a, 'RIGHT', 1.7))
})

test('the aspect ratio rounds to one decimal and survives an empty box', () => {
  expect(roundAspect(1440, 900)).toBe(1.6)
  expect(roundAspect(1100, 777)).toBe(1.4)
  expect(roundAspect(0, 0)).toBe(1)
})

test('rounded paths keep straight segments and round each bend', () => {
  expect(roundedPath([{ x: 0, y: 0 }, { x: 100, y: 0 }])).toBe('M0 0 L100 0')
  expect(roundedPath([{ x: 0, y: 0 }, { x: 50, y: 0 }, { x: 50, y: 40 }])).toBe('M0 0 L42 0 Q50 0 50 8 L50 40')
})

test('the midpoint sits halfway along a bent path', () => {
  expect(midpoint([{ x: 0, y: 0 }, { x: 100, y: 0 }])).toEqual({ x: 50, y: 0 })
  expect(midpoint([{ x: 0, y: 0 }, { x: 30, y: 0 }, { x: 30, y: 70 }])).toEqual({ x: 30, y: 20 })
})

test('an empty graph is empty', () => {
  const g = graphInput(buildIndex([]), [], null)
  expect(g).toEqual({ nodes: [], links: [], unlinked: [] })
  expect(newestComponent(g).size).toBe(0)
})
