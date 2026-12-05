import ELK, { type ElkNode } from 'elkjs/lib/elk-api'
import workerUrl from 'elkjs/lib/elk-worker.min.js?url'
import type { Arrangement } from '@/lib/url-state'
import { boundsOf, chronoLayout, removeOverlaps, straightPoints, type Axis } from './arrange'
import { toElkOrganic } from './elk-arrange'
import { toElk, type GraphInput } from './elk-input'

export interface Point { x: number; y: number }
export interface Layout {
  pos: Map<string, Point>
  points: Map<string, Point[]>
  width: number
  height: number
  /** Chronological only: the date ticks along x. */
  axis?: Axis
  /** Chronological only: edges drawn as curves leaving cards sideways ('h') or top and bottom ('v'). */
  curves?: Map<string, 'h' | 'v'>
}

export interface LayoutRequest { arr: Arrangement; dir: 'RIGHT' | 'DOWN'; aspect: number }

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
  if (req.arr === 'organic') return organicLayout(input, await elk.layout(toElkOrganic(input, req.aspect)))
  const g = await elk.layout(toElk(input, req.dir, req.aspect))
  const pos = new Map((g.children ?? []).map(n => [n.id, { x: n.x ?? 0, y: n.y ?? 0 }]))
  return { pos, points: edgePoints(g), width: g.width ?? 0, height: g.height ?? 0 }
}

/** Positions only from ELK, with every link drawn straight. Stress ignores node size, so cards it leaves overlapping are pushed apart. */
function organicLayout(input: GraphInput, g: ElkNode): Layout {
  const placed = new Map((g.children ?? []).map(n => [n.id, { x: n.x ?? 0, y: n.y ?? 0 }]))
  const raw = removeOverlaps(placed)
  const { width, height, shift } = boundsOf(raw)
  const pos = new Map([...raw].map(([id, p]) => [id, { x: p.x + shift.x, y: p.y + shift.y }]))
  return { pos, points: straightPoints(pos, input.links), width, height }
}
