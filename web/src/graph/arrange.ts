import type { Arrangement } from '@/lib/url-state'
import { otherEnd, type DocketRecord, type Link } from '@/lib/model'
import { CARD, components, edgeId, type GraphInput } from './elk-input'
import type { Layout, Point } from './elk-layout'

export const WHOLE_REPO = 'Whole repository'

/** The first path segment of the record's first scope entry; a root file, a glob with no directory, an empty scope or `.` is the whole repository. */
export function areaOf(r: DocketRecord): string {
  const first = r.scope?.[0]?.trim().replace(/^\.\//, '')
  if (!first || first === '.') return WHOLE_REPO
  const [segment, ...rest] = first.split('/')
  if (!rest.length && /[.*?[]/.test(segment)) return WHOLE_REPO
  return `${segment}/`
}

/** Areas with their records, the area holding the newest record first. */
export function areaGroups(input: GraphInput): { label: string; ids: string[] }[] {
  const groups = new Map<string, DocketRecord[]>()
  for (const r of input.nodes) groups.set(areaOf(r), [...(groups.get(areaOf(r)) ?? []), r])
  const newest = (g: DocketRecord[]) => g.reduce((a, b) => (a.ts >= b.ts ? a : b)).ts
  return [...groups.entries()]
    .sort(([, a], [, b]) => newest(b).localeCompare(newest(a)))
    .map(([label, rs]) => ({ label, ids: rs.map(r => r.id) }))
}

export const DAY_PX = 60
/** Records of one component within a day sit this far apart, so a busy day widens instead of piling up. */
export const STEP_PX = 64
/** Empty stretches longer than this many days are drawn this long, with a break mark; it spans more than a card so cards across a break sit side by side. */
export const GAP_CAP_DAYS = 5
const LANE_GAP = 18
const BAND_GAP = 40
// Room above the first band for the date strip that DateAxis pins to the top of the canvas.
export const AXIS_CLEARANCE = 40
const DAY_MS = 86_400_000

const dayNumber = (ts: string) => Math.floor(Date.parse(`${ts.slice(0, 10)}T00:00:00Z`) / DAY_MS)

export interface AxisTick { x: number; label: string }
export interface AxisBreak { x: number; days: number }
export interface Axis { ticks: AxisTick[]; breaks: AxisBreak[] }

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']
const dayLabel = (day: number) => {
  const d = new Date(day * DAY_MS)
  return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]}`
}

/** Maps each day that holds a record to the x where it starts, squeezing empty stretches down to GAP_CAP_DAYS. `widths` is each such day's own width. */
export function dayAxis(widths: Map<number, number>): { x: Map<number, number>; axis: Axis } {
  const sorted = [...widths.keys()].sort((a, b) => a - b)
  const x = new Map<number, number>()
  const axis: Axis = { ticks: [], breaks: [] }
  let cursor = 0
  sorted.forEach((day, i) => {
    if (i > 0) {
      const prev = sorted[i - 1]
      const gap = day - prev
      const empty = (Math.min(gap, GAP_CAP_DAYS) - 1) * DAY_PX
      cursor += widths.get(prev)!
      if (gap > GAP_CAP_DAYS) axis.breaks.push({ x: cursor + empty / 2, days: gap - 1 })
      cursor += empty
    }
    x.set(day, cursor)
    axis.ticks.push({ x: cursor, label: dayLabel(day) })
  })
  return { x, axis }
}

/**
 * Cards in time along x, a component's records of one day side by side in time order. Components sit in bands, a
 * band is as tall as its lanes, and bands whose dates do not overlap share a row. Cards never overlap.
 */
export function chronoLayout(input: GraphInput): Layout {
  const bands = components(input)
  const widths = new Map<number, number>()
  const rank = new Map<string, number>()
  for (const band of bands) {
    const seen = new Map<number, number>()
    for (const r of band) {
      const day = dayNumber(r.ts)
      rank.set(r.id, seen.get(day) ?? 0)
      seen.set(day, (seen.get(day) ?? 0) + 1)
    }
    for (const [day, n] of seen) widths.set(day, Math.max(widths.get(day) ?? DAY_PX, n * STEP_PX))
  }
  const { x: dayX, axis } = dayAxis(widths)
  const pos = new Map<string, Point>()
  const placed: { left: number; right: number; top: number; bottom: number }[] = []
  let width = 0
  let height = 0
  for (const band of bands) {
    const laneEnds: number[] = []
    const local = new Map<string, Point>()
    for (const r of band) {
      const x = dayX.get(dayNumber(r.ts))! + rank.get(r.id)! * STEP_PX
      let lane = laneEnds.findIndex(end => end + LANE_GAP <= x)
      if (lane < 0) lane = laneEnds.push(0) - 1
      laneEnds[lane] = x + CARD.w
      local.set(r.id, { x, y: lane * (CARD.h + LANE_GAP) })
    }
    const box = {
      left: Math.min(...[...local.values()].map(p => p.x)),
      right: Math.max(...[...local.values()].map(p => p.x)) + CARD.w,
      top: 0,
      bottom: laneEnds.length * (CARD.h + LANE_GAP) - LANE_GAP,
    }
    // The highest row where this band clears every band it overlaps in time.
    const clash = (top: number) => placed.some(p => p.left < box.right + LANE_GAP && box.left < p.right + LANE_GAP && p.top < top + box.bottom + BAND_GAP && top < p.bottom + BAND_GAP)
    const top = [0, ...placed.map(p => p.bottom + BAND_GAP)].sort((a, b) => a - b).find(t => !clash(t))!
    placed.push({ ...box, top, bottom: top + box.bottom })
    for (const [id, p] of local) pos.set(id, { x: p.x, y: AXIS_CLEARANCE + top + p.y })
    width = Math.max(width, box.right)
    height = Math.max(height, AXIS_CLEARANCE + top + box.bottom)
  }
  const curves = new Map<string, 'h' | 'v'>()
  const points = new Map<string, Point[]>()
  for (const l of input.links) {
    const a = pos.get(l.to)
    const b = pos.get(l.from)
    if (!a || !b) continue
    const sideways = b.x >= a.x + CARD.w + 8
    curves.set(edgeId(l), sideways ? 'h' : 'v')
    points.set(edgeId(l), sideways
      ? [{ x: a.x + CARD.w, y: a.y + CARD.h / 2 }, { x: b.x, y: b.y + CARD.h / 2 }]
      : b.y >= a.y
        ? [{ x: a.x + CARD.w / 2, y: a.y + CARD.h }, { x: b.x + CARD.w / 2, y: b.y }]
        : [{ x: a.x + CARD.w / 2, y: a.y }, { x: b.x + CARD.w / 2, y: b.y + CARD.h }])
  }
  return { pos, points, width, height, axis, curves }
}

/** Where the segment between two card centres leaves the first card and enters the second. */
export function clipToCards(a: Point, b: Point): [Point, Point] {
  const dx = b.x - a.x
  const dy = b.y - a.y
  if (!dx && !dy) return [a, b]
  // Distance along the segment, as a fraction, to a card's border.
  const t = Math.min(dx ? CARD.w / 2 / Math.abs(dx) : Infinity, dy ? CARD.h / 2 / Math.abs(dy) : Infinity)
  return [{ x: a.x + dx * t, y: a.y + dy * t }, { x: b.x - dx * t, y: b.y - dy * t }]
}

/** Straight edges between card borders, for arrangements where ELK gives no routes. */
export function straightPoints(pos: Map<string, Point>, links: Link[]): Map<string, Point[]> {
  const points = new Map<string, Point[]>()
  for (const l of links) {
    const a = pos.get(l.to)
    const b = pos.get(l.from)
    if (!a || !b) continue
    points.set(edgeId(l), clipToCards({ x: a.x + CARD.w / 2, y: a.y + CARD.h / 2 }, { x: b.x + CARD.w / 2, y: b.y + CARD.h / 2 }))
  }
  return points
}

/** The ids reachable from `root` over links in either direction. */
export function componentOf(input: GraphInput, root: string): Set<string> {
  const seen = new Set([root])
  const stack = [root]
  while (stack.length) {
    const x = stack.pop()!
    for (const l of input.links) {
      if (l.from !== x && l.to !== x) continue
      const y = otherEnd(l, x)
      if (!seen.has(y)) {
        seen.add(y)
        stack.push(y)
      }
    }
  }
  return seen
}

/** The selection when it is drawn, otherwise the newest record of the largest component. */
export function radialRoot(input: GraphInput, selected: string | null): string | null {
  if (selected && input.nodes.some(r => r.id === selected)) return selected
  const largest = components(input).reduce<DocketRecord[] | null>((best, g) => (!best || g.length > best.length ? g : best), null)
  return largest ? largest[largest.length - 1].id : null
}

/** The input cut down to the root's component. */
export function restrictTo(input: GraphInput, ids: Set<string>): GraphInput {
  return { nodes: input.nodes.filter(r => ids.has(r.id)), links: input.links.filter(l => ids.has(l.from) && ids.has(l.to)), unlinked: input.unlinked }
}

/** A breadth-first spanning tree from the root, edges pointing away from it: ELK's radial layout needs a tree with one root. */
export function spanningTree(input: GraphInput, root: string): { id: string; source: string; target: string }[] {
  const seen = new Set([root])
  const queue = [root]
  const tree: { id: string; source: string; target: string }[] = []
  for (let i = 0; i < queue.length; i++) {
    const x = queue[i]
    for (const l of input.links) {
      if (l.from !== x && l.to !== x) continue
      const y = otherEnd(l, x)
      if (seen.has(y)) continue
      seen.add(y)
      queue.push(y)
      tree.push({ id: edgeId(l), source: x, target: y })
    }
  }
  return tree
}

/** Pushes cards apart along the axis of least overlap until none touch; force layouts treat nodes as points. */
export function removeOverlaps(pos: Map<string, Point>, gap = 16): Map<string, Point> {
  const out = new Map([...pos].map(([id, p]) => [id, { ...p }]))
  const ids = [...out.keys()]
  for (let pass = 0; pass < 200; pass++) {
    let moved = false
    for (let i = 0; i < ids.length; i++) {
      for (let j = i + 1; j < ids.length; j++) {
        const a = out.get(ids[i])!
        const b = out.get(ids[j])!
        const ox = CARD.w + gap - Math.abs(a.x - b.x)
        const oy = CARD.h + gap - Math.abs(a.y - b.y)
        if (ox <= 0 || oy <= 0) continue
        moved = true
        if (ox < oy) {
          const push = ox / 2 + 0.5
          const s = a.x <= b.x ? -1 : 1
          a.x += s * push
          b.x -= s * push
        } else {
          const push = oy / 2 + 0.5
          const s = a.y <= b.y ? -1 : 1
          a.y += s * push
          b.y -= s * push
        }
      }
    }
    if (!moved) break
  }
  return out
}

export function boundsOf(pos: Map<string, Point>): { width: number; height: number; shift: Point } {
  const xs = [...pos.values()].map(p => p.x)
  const ys = [...pos.values()].map(p => p.y)
  const left = Math.min(...xs)
  const top = Math.min(...ys)
  return { width: Math.max(...xs) + CARD.w - left, height: Math.max(...ys) + CARD.h - top, shift: { x: -left, y: -top } }
}

/** What an arrangement draws: radial shows only the root's component. */
export function drawnInput(input: GraphInput, arr: Arrangement, selected: string | null): { input: GraphInput; root: string | null } {
  if (arr !== 'radial') return { input, root: null }
  const root = radialRoot(input, selected)
  return root ? { input: restrictTo(input, componentOf(input, root)), root } : { input, root }
}
