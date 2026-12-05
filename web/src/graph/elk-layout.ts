import ELK, { type ElkNode } from 'elkjs/lib/elk-api'
import workerUrl from 'elkjs/lib/elk-worker.min.js?url'
import type { Arrangement } from '@/lib/url-state'
import { boundsOf, chronoLayout, removeOverlaps, straightPoints, type Axis } from './arrange'
import { AREA_PREFIX, toElkAreas, toElkOrganic, toElkRadial } from './elk-arrange'
import { toElk, type GraphInput } from './elk-input'

export interface Point { x: number; y: number }
export interface Layout {
  pos: Map<string, Point>
  points: Map<string, Point[]>
  width: number
  height: number
  /** Areas only: the labelled boxes around each group of cards, in canvas coordinates. */
  groups?: Group[]
  /** Areas only: the box each card sits in. */
  parentOf?: Map<string, string>
  /** Chronological only: the date ticks along x. */
  axis?: Axis
  /** Chronological only: edges drawn as curves leaving cards sideways ('h') or top and bottom ('v'). */
  curves?: Map<string, 'h' | 'v'>
}

export interface Group { id: string; label: string; count: number; x: number; y: number; width: number; height: number }

export interface LayoutRequest { arr: Arrangement; dir: 'RIGHT' | 'DOWN'; aspect: number; root: string | null }

function edgePoints(g: ElkNode): Map<string, Point[]> {
  const points = new Map<string, Point[]>()
  for (const e of g.edges ?? []) {
    const s = e.sections?.[0]
    if (s) points.set(e.id, [s.startPoint, ...(s.bendPoints ?? []), s.endPoint])
  }
  return points
}

let elk: InstanceType<typeof ELK> | null = null

export async function runLayout(input: GraphInput, req: LayoutRequest): Promise<Layout> {
  if (req.arr === 'chrono') return chronoLayout(input)
  // ELK runs in a worker so a large ledger never blocks scrolling or input.
  elk ??= new ELK({ workerUrl })
  if (req.arr === 'areas') return areasLayout(input, await elk.layout(toElkAreas(input, req.dir, req.aspect)))
  if (req.arr === 'radial' && req.root) return packedLayout(input, await elk.layout(toElkRadial(input, req.root)))
  if (req.arr === 'organic') return packedLayout(input, await elk.layout(toElkOrganic(input, req.aspect)), true)
  const g = await elk.layout(toElk(input, req.dir, req.aspect))
  const pos = new Map((g.children ?? []).map(n => [n.id, { x: n.x ?? 0, y: n.y ?? 0 }]))
  return { pos, points: edgePoints(g), width: g.width ?? 0, height: g.height ?? 0 }
}

function areasLayout(input: GraphInput, g: ElkNode): Layout {
  const pos = new Map<string, Point>()
  const groups: Group[] = []
  const parentOf = new Map<string, string>()
  const inside = new Map<string, Point[]>()
  for (const box of g.children ?? []) {
    const x = box.x ?? 0
    const y = box.y ?? 0
    groups.push({ id: box.id, label: box.id.slice(AREA_PREFIX.length), count: box.children?.length ?? 0, x, y, width: box.width ?? 0, height: box.height ?? 0 })
    // Child coordinates, and the routes of edges inside a box, are relative to the box.
    for (const n of box.children ?? []) {
      pos.set(n.id, { x: x + (n.x ?? 0), y: y + (n.y ?? 0) })
      parentOf.set(n.id, box.id)
    }
    for (const [id, route] of edgePoints(box)) inside.set(id, route.map(p => ({ x: x + p.x, y: y + p.y })))
  }
  // Links between areas, which ELK was not given, are drawn straight.
  const across = straightPoints(pos, input.links.filter(l => parentOf.get(l.from) !== parentOf.get(l.to)))
  const points = new Map([...inside, ...across])
  return { pos, points, width: g.width ?? 0, height: g.height ?? 0, groups, parentOf }
}

/** Positions only from ELK, moved to start at the origin, with every link drawn straight; `separate` pushes overlapping cards apart. */
function packedLayout(input: GraphInput, g: ElkNode, separate = false): Layout {
  // Stress ignores node size, so it can leave cards overlapping.
  const placed = new Map((g.children ?? []).map(n => [n.id, { x: n.x ?? 0, y: n.y ?? 0 }]))
  const raw = separate ? removeOverlaps(placed) : placed
  const { width, height, shift } = boundsOf(raw)
  const pos = new Map([...raw].map(([id, p]) => [id, { x: p.x + shift.x, y: p.y + shift.y }]))
  return { pos, points: straightPoints(pos, input.links), width, height }
}
