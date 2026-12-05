import type { ElkNode } from 'elkjs/lib/elk-api'
import type { Arrangement } from '@/lib/url-state'
import type { Point } from './elk-layout'
import { areaOf } from './areas'
import { inLinks, isRetired, lineageOf, otherEnd, outLinks, type DocketRecord, type LedgerIndex, type Link } from '@/lib/model'

export const CARD = { w: 280, h: 92 }
export interface GraphInput { nodes: DocketRecord[]; links: Link[]; unlinked: DocketRecord[] }

const byTime = (a: DocketRecord, b: DocketRecord) => a.ts.localeCompare(b.ts) || a.id.localeCompare(b.id)
export const edgeId = (l: Link) => `${l.to}>${l.from}>${l.kind}`

// Retired records join when something visible links them, so a supersession
// chain reads whole even while the Retired filter hides them elsewhere.
export function graphInput(ix: LedgerIndex, rows: DocketRecord[], lineage: string | null): GraphInput {
  const ids = lineage ? lineageOf(ix, lineage) : new Set(rows.map(r => r.id))
  if (!lineage) {
    for (const r of rows) {
      for (const l of [...outLinks(ix, r.id), ...inLinks(ix, r.id)]) {
        const other = otherEnd(l, r.id)
        if (isRetired(ix.byId.get(other)!)) ids.add(other)
      }
    }
  }
  const links: Link[] = []
  for (const id of ids) for (const l of outLinks(ix, id)) if (ids.has(l.to)) links.push(l)
  links.sort((a, b) => edgeId(a).localeCompare(edgeId(b)))
  const linked = new Set(links.flatMap(l => [l.from, l.to]))
  const records = [...ids].map(id => ix.byId.get(id)!).sort(byTime)
  return {
    nodes: lineage ? records : records.filter(r => linked.has(r.id)),
    links,
    unlinked: lineage ? [] : records.filter(r => !linked.has(r.id) && !isRetired(r)),
  }
}

/** Connected components of the drawn nodes, newest first; each lists its nodes oldest first. */
export function components(input: GraphInput): DocketRecord[][] {
  const parent = new Map(input.nodes.map(r => [r.id, r.id]))
  const find = (x: string): string => {
    const p = parent.get(x)!
    if (p === x) return x
    const root = find(p)
    parent.set(x, root)
    return root
  }
  for (const l of input.links) parent.set(find(l.from), find(l.to))
  const groups = new Map<string, DocketRecord[]>()
  for (const r of input.nodes) groups.set(find(r.id), [...(groups.get(find(r.id)) ?? []), r])
  const newest = (g: DocketRecord[]) => g.reduce((a, b) => (byTime(a, b) >= 0 ? a : b))
  return [...groups.values()].map(g => g.sort(byTime)).sort((a, b) => byTime(newest(b), newest(a)))
}

export const newestComponent = (input: GraphInput): Set<string> => new Set(components(input)[0]?.map(r => r.id))

export function toElk(input: GraphInput, dir: 'RIGHT' | 'DOWN', aspect: number): ElkNode {
  return {
    id: 'root',
    layoutOptions: layered(dir, aspect),
    children: components(input).flat().map(r => ({ id: r.id, width: CARD.w, height: CARD.h })),
    edges: input.links.map(l => ({ id: edgeId(l), sources: [l.to], targets: [l.from] })),
  }
}

export function layered(dir: 'RIGHT' | 'DOWN', aspect: number): Record<string, string> {
  return {
    'elk.algorithm': 'layered',
    'elk.direction': dir,
    'elk.edgeRouting': 'ORTHOGONAL',
    'elk.layered.spacing.nodeNodeBetweenLayers': '56',
    'elk.spacing.nodeNode': '18',
    'elk.spacing.edgeNode': '14',
    'elk.spacing.edgeEdge': '8',
    'elk.separateConnectedComponents': 'true',
    'elk.spacing.componentComponent': '48',
    'elk.aspectRatio': String(aspect),
    // Without this ELK packs components by size and ignores the order of the children.
    'elk.layered.considerModelOrder.components': 'MODEL_ORDER',
    'elk.layered.nodePlacement.strategy': 'BRANDES_KOEPF',
    // Within a component, children arrive oldest first; keeping that order puts earlier records first within a layer.
    'elk.layered.considerModelOrder.strategy': 'NODES_AND_EDGES',
  }
}

export const roundAspect = (width: number, height: number) => Math.round((width / Math.max(height, 1)) * 10) / 10 || 1

/** Direction and aspect ratio only count where the arrangement reads them, so switching them elsewhere does not relayout. */
export const signature = (input: GraphInput, dir: string, aspect: number, arr: Arrangement = 'flow', root: string | null = null) =>
  [
    arr, root ?? '', arr === 'flow' || arr === 'areas' ? dir : '', arr === 'chrono' ? 0 : aspect,
    input.nodes.map(r => (arr === 'areas' ? `${r.id}@${areaOf(r)}` : r.id)).join(','), input.links.map(edgeId).join(','),
  ].join('|')

/** The point halfway along the polyline's length. */
export function midpoint(points: { x: number; y: number }[]): { x: number; y: number } {
  const lengths = points.slice(1).map((p, i) => Math.hypot(p.x - points[i].x, p.y - points[i].y))
  let left = lengths.reduce((a, b) => a + b, 0) / 2
  for (let i = 0; i < lengths.length; i++) {
    if (left <= lengths[i] || i === lengths.length - 1) {
      const t = lengths[i] ? left / lengths[i] : 0
      return { x: points[i].x + (points[i + 1].x - points[i].x) * t, y: points[i].y + (points[i + 1].y - points[i].y) * t }
    }
    left -= lengths[i]
  }
  return points[0]
}

export function roundedPath(points: { x: number; y: number }[], radius = 8): string {
  let d = `M${points[0].x} ${points[0].y}`
  for (let i = 1; i < points.length - 1; i++) {
    const a = points[i - 1]
    const b = points[i]
    const c = points[i + 1]
    const r = Math.min(radius, Math.hypot(b.x - a.x, b.y - a.y) / 2, Math.hypot(c.x - b.x, c.y - b.y) / 2)
    const ux = Math.sign(b.x - a.x), uy = Math.sign(b.y - a.y), vx = Math.sign(c.x - b.x), vy = Math.sign(c.y - b.y)
    d += ` L${b.x - ux * r} ${b.y - uy * r} Q${b.x} ${b.y} ${b.x + vx * r} ${b.y + vy * r}`
  }
  const end = points[points.length - 1]
  return `${d} L${end.x} ${end.y}`
}

/** A cubic curve between two points, leaving the first sideways ('h') or vertically ('v'). */
export function curvePath([a, b]: Point[], leave: 'h' | 'v'): string {
  const pull = leave === 'h' ? Math.max(40, Math.abs(b.x - a.x) / 2) : Math.max(40, Math.abs(b.y - a.y) / 2)
  const sign = leave === 'h' ? 1 : Math.sign(b.y - a.y) || 1
  const [c1, c2] = leave === 'h'
    ? [{ x: a.x + pull, y: a.y }, { x: b.x - pull, y: b.y }]
    : [{ x: a.x, y: a.y + sign * pull }, { x: b.x, y: b.y - sign * pull }]
  return `M${a.x} ${a.y} C${c1.x} ${c1.y} ${c2.x} ${c2.y} ${b.x} ${b.y}`
}
