import { neighbours, otherEnd, outLinks, type LedgerIndex, type Link } from '@/lib/model'

export const CARD = { w: 260, h: 88 }

/** Hop-slider stops past 5: every record linked to the root, and every visible record. */
export const HOPS_ALL = 6
export const HOPS_LEDGER = 7

export type Pt = { x: number; y: number }
export type LayoutName = 'rings' | 'organic'
export type Route = 'curved' | 'straight'

/**
 * Organic's two settings, each a step from -3 to 3. Every step doubles or halves its force: spacing
 * scales repulsion (so distances by about √2 a step), gravity the pull toward the centre.
 */
export interface Forces { spacing: number; gravity: number }
export const DEFAULT_FORCES: Forces = { spacing: 0, gravity: 0 }
export const FORCE_STEP_MAX = 3

export interface Hood {
  root: string
  hops: number
  /** The root first, then breadth-first. */
  ids: string[]
  /** Only links whose two ends are both drawn. */
  links: Link[]
  /** Hops from the root, or in the whole ledger from the root of each record's own cluster. */
  dist: Map<string, number>
  /** Whole ledger only: one hood per connected cluster, the root's first. */
  parts?: Hood[]
  /** Whole ledger only: visible records with no visible link, left out of the drawing. */
  unlinked?: number
}

export interface Laid { centers: Map<string, Pt>; rings: number[] }
export interface Bounds { x: number; y: number; width: number; height: number }

export function neighbourhood(ix: LedgerIndex, root: string, hops: number, visible: (id: string) => boolean): Hood {
  const limit = hops >= HOPS_ALL ? Infinity : hops
  const dist = new Map([[root, 0]])
  const queue = [root]
  for (let i = 0; i < queue.length; i++) {
    const id = queue[i]
    const d = dist.get(id)!
    if (d >= limit) continue
    for (const l of neighbours(ix, id)) {
      const next = otherEnd(l, id)
      if (dist.has(next) || !visible(next)) continue
      dist.set(next, d + 1)
      queue.push(next)
    }
  }
  const links = queue.flatMap(id => outLinks(ix, id).filter(l => dist.has(l.to)))
  return { root, hops, ids: queue, links, dist }
}

/**
 * Every visible linked record: the root's cluster, then one cluster per record not yet drawn, taken
 * in the order of `ids` (newest first), so each cluster is rooted at its newest record. Records with
 * no link are only counted: drawn, half the ledger was a grid of lone cards that buried the clusters.
 */
export function wholeLedger(ix: LedgerIndex, root: string, ids: string[], visible: (id: string) => boolean): Hood {
  const parts = [neighbourhood(ix, root, HOPS_ALL, visible)]
  const drawn = new Set(parts[0].ids)
  let unlinked = 0
  for (const id of ids) {
    if (drawn.has(id) || !visible(id)) continue
    const part = neighbourhood(ix, id, HOPS_ALL, visible)
    if (part.ids.length === 1) {
      unlinked++
      continue
    }
    part.ids.forEach(x => drawn.add(x))
    parts.push(part)
  }
  return {
    root, hops: HOPS_LEDGER, parts, unlinked,
    ids: parts.flatMap(p => p.ids),
    links: parts.flatMap(p => p.links),
    dist: new Map(parts.flatMap(p => [...p.dist])),
  }
}

export const linkId = (l: Link) => `${l.from}-${l.kind}-${l.to}`

export const hoodKey = (h: Hood) => `${h.root}|${h.hops}|${h.ids.join(',')}|${h.links.map(linkId).join(',')}`

// Arc length each card claims on a ring; generous because cards are much wider than tall.
const ARC = CARD.w + 40
const TAU = Math.PI * 2

/** Angles as close to `targets` (sorted) as a minimum `gap` allows, in the same order. */
export function spread(targets: number[], gap: number): number[] {
  const placed: number[] = []
  targets.forEach((t, i) => placed.push(i ? Math.max(t, placed[i - 1] + gap) : t))
  const shift = targets.reduce((s, t, i) => s + t - placed[i], 0) / (targets.length || 1)
  return placed.map(p => p + shift)
}

function adjacency(h: Hood): Map<string, string[]> {
  const adj = new Map<string, string[]>(h.ids.map(id => [id, []]))
  for (const l of h.links) {
    adj.get(l.from)!.push(l.to)
    adj.get(l.to)!.push(l.from)
  }
  return adj
}

// One ring per hop around the root. The root's grounds take the left half of ring 1 and its
// dependents the right; each outer record sits at the circular mean angle of the records that
// brought it into view, spread so cards keep an arc of ARC between them.
function ringLayout(h: Hood): Laid {
  const adj = adjacency(h)
  const angle = new Map<string, number>([[h.root, 0]])
  const centers = new Map<string, Pt>([[h.root, { x: 0, y: 0 }]])
  const maxHop = Math.max(0, ...h.dist.values())
  const rings: number[] = []
  let r = 0
  for (let k = 1; k <= maxHop; k++) {
    const ring = h.ids.filter(id => h.dist.get(id) === k)
    if (k === 1) {
      const grounds = new Set(h.links.filter(l => l.from === h.root).map(l => l.to))
      const left = ring.filter(id => grounds.has(id))
      const right = ring.filter(id => !grounds.has(id))
      r = Math.max(340, (Math.max(left.length, right.length) * ARC) / Math.PI)
      const half = (ids: string[], from: number) => ids.forEach((id, i) => angle.set(id, from + (Math.PI * (i + 1)) / (ids.length + 1)))
      half(left, Math.PI / 2)
      half(right, -Math.PI / 2)
    } else {
      r = Math.max(r + 300, (ring.length * ARC) / TAU)
      const target = (id: string) => {
        const parents = adj.get(id)!.filter(p => h.dist.get(p) === k - 1)
        const sy = parents.reduce((s, p) => s + Math.sin(angle.get(p)!), 0)
        const sx = parents.reduce((s, p) => s + Math.cos(angle.get(p)!), 0)
        return Math.atan2(sy, sx)
      }
      const order = ring.map(id => ({ id, t: target(id) })).sort((a, b) => a.t - b.t)
      // Unroll the circle at its widest empty arc: cut at ±π instead and two crowded cards either
      // side of the cut would never be spaced against each other.
      let cut = 0, widest = -1
      order.forEach((o, i) => {
        const next = i + 1 < order.length ? order[i + 1].t : order[0].t + TAU
        if (next - o.t > widest) { widest = next - o.t; cut = (i + 1) % order.length }
      })
      const unrolled = [...order.slice(cut), ...order.slice(0, cut).map(o => ({ ...o, t: o.t + TAU }))]
      const gap = ARC / r
      let angles = spread(unrolled.map(o => o.t), gap)
      // A ring this full would lap its last card onto its first. Even spacing in the same order fits,
      // because r was sized to hold every card at ARC.
      if (angles[angles.length - 1] - angles[0] > TAU - gap) angles = unrolled.map((_, i) => angles[0] + (i * TAU) / unrolled.length)
      angles.forEach((a, i) => angle.set(unrolled[i].id, a))
    }
    rings.push(r)
    for (const id of ring) centers.set(id, { x: r * Math.cos(angle.get(id)!), y: r * Math.sin(angle.get(id)!) })
  }
  return { centers, rings }
}

const STEPS = 500
const KR = 2500
// Gephi's "stronger gravity": the pull grows with distance from the centre, so a cluster's area grows
// with its total degree. A constant pull let 1/d repulsion summed over a hundred cards stretch chains
// for thousands of pixels.
const KG = 0.2
// Cards count as this much larger on each axis, so the hard push keeps a clear gap around each one.
const PAD = 80
const HARD = 200

// Gephi's ForceAtlas2 forces (Jacomy et al. 2014): every pair repels with KR·(deg+1)(deg+1)/d, links
// pull linearly with distance, and gravity holds the cluster together. Repulsion falls off
// as 1/d rather than 1/d², and grows with degree, so hubs push their neighbourhoods apart instead of
// packing them into one ball. d is the gap between padded card borders, as in Gephi's "prevent
// overlap"; padded cards that touch get a fixed hard push. It starts from the rings and uses no
// randomness, so the same input always gives the same picture. The root is moved back to the origin.
// ponytail: O(n²) repulsion per step, fine to a few hundred cards; Barnes-Hut if hops ever draw thousands.
function organicLayout(h: Hood, forces: Forces): Laid {
  const kr = KR * 2 ** forces.spacing
  const kg = KG * 2 ** forces.gravity
  const { centers } = ringLayout(h)
  const n = h.ids.length
  const index = new Map(h.ids.map((id, i) => [id, i]))
  const x = Float64Array.from(h.ids, id => centers.get(id)!.x)
  const y = Float64Array.from(h.ids, id => centers.get(id)!.y)
  const links = h.links.map(l => [index.get(l.from)!, index.get(l.to)!] as const)
  const mass = new Float64Array(n).fill(1)
  for (const [a, b] of links) { mass[a]++; mass[b]++ }
  const mx = new Float64Array(n)
  const my = new Float64Array(n)
  const gap = (dx: number, dy: number) => Math.max(Math.abs(dx) - CARD.w - PAD, Math.abs(dy) - CARD.h - PAD)
  for (let s = 0; s < STEPS; s++) {
    mx.fill(0)
    my.fill(0)
    for (const [a, b] of links) {
      const dx = x[b] - x[a], dy = y[b] - y[a], d = Math.sqrt(dx * dx + dy * dy) || 1
      const f = Math.max(gap(dx, dy), 0) / d
      mx[a] += dx * f; my[a] += dy * f
      mx[b] -= dx * f; my[b] -= dy * f
    }
    // Math.sqrt, not Math.hypot: hypot is several times slower in V8 and this loop runs n² times a step.
    for (let i = 0; i < n; i++) {
      const xi = x[i], yi = y[i], mi = mass[i]
      let fxi = 0, fyi = 0
      for (let j = i + 1; j < n; j++) {
        const dx = x[j] - xi, dy = y[j] - yi, d = Math.sqrt(dx * dx + dy * dy) || 1
        const g = gap(dx, dy)
        const f = (g > 1 ? (kr * mi * mass[j]) / g : HARD * mi * mass[j]) / d
        fxi -= dx * f; fyi -= dy * f
        mx[j] += dx * f; my[j] += dy * f
      }
      mx[i] += fxi; my[i] += fyi
    }
    const cap = 60 * (1 - s / STEPS) + 1
    for (let i = 0; i < n; i++) {
      mx[i] -= x[i] * kg * mass[i]
      my[i] -= y[i] * kg * mass[i]
      const len = Math.sqrt(mx[i] * mx[i] + my[i] * my[i]) || 1
      const k = Math.min(0.1, cap / len)
      x[i] += mx[i] * k
      y[i] += my[i] * k
    }
  }
  separate(x, y)
  return { centers: new Map(h.ids.map((id, i) => [id, { x: x[i] - x[0], y: y[i] - y[0] }])), rings: [] }
}

const MIN_GAP = 24

// Strong gravity with little spacing can beat the hard push and leave cards on top of each other.
// Moves each overlapping pair apart along the axis where they overlap least, until none overlap.
function separate(x: Float64Array, y: Float64Array) {
  const n = x.length
  for (let pass = 0; pass < 100; pass++) {
    let moved = false
    for (let i = 0; i < n; i++) for (let j = i + 1; j < n; j++) {
      const dx = x[j] - x[i], dy = y[j] - y[i]
      const ox = CARD.w + MIN_GAP - Math.abs(dx), oy = CARD.h + MIN_GAP - Math.abs(dy)
      if (ox <= 0 || oy <= 0) continue
      moved = true
      // Cards at the same point have no direction between them, so the later one goes right or down.
      if (ox / CARD.w < oy / CARD.h) {
        const s = (dx >= 0 ? 1 : -1) * (ox / 2 + 0.5)
        x[i] -= s; x[j] += s
      } else {
        const s = (dy >= 0 ? 1 : -1) * (oy / 2 + 0.5)
        y[i] -= s; y[j] += s
      }
    }
    if (!moved) return
  }
}

export function placeCards(h: Hood, layout: LayoutName, forces: Forces = DEFAULT_FORCES): Laid {
  if (h.parts) return packClusters(h.parts, layout, forces)
  return layout === 'rings' ? ringLayout(h) : organicLayout(h, forces)
}

const CLUSTER_GAP = 120

// Lays out each cluster on its own and shelf-packs the others in rows under the root's cluster,
// largest first. Only the root cluster's rings are drawn; the others' would cross each other.
// ponytail: plain shelf packing wastes space beside tall clusters; a skyline packer if ledgers grow wide.
function packClusters(parts: Hood[], layout: LayoutName, forces: Forces): Laid {
  const [main, ...rest] = parts.map(p => placeCards(p, layout, forces))
  const centers = new Map(main.centers)
  const top = layoutBounds(main)
  const boxes = rest
    .sort((a, b) => b.centers.size - a.centers.size)
    .map(laid => ({ laid, b: layoutBounds({ centers: laid.centers, rings: [] }) }))
  const area = boxes.reduce((s, { b }) => s + (b.width + CLUSTER_GAP) * (b.height + CLUSTER_GAP), 0)
  const width = Math.max(top.width, Math.sqrt(area) * 1.5)
  let x = -width / 2, y = top.y + top.height + CLUSTER_GAP, rowHeight = 0
  for (const { laid, b } of boxes) {
    if (x > -width / 2 && x + b.width > width / 2) {
      x = -width / 2
      y += rowHeight + CLUSTER_GAP
      rowHeight = 0
    }
    for (const [id, c] of laid.centers) centers.set(id, { x: c.x - b.x + x, y: c.y - b.y + y })
    x += b.width + CLUSTER_GAP
    rowHeight = Math.max(rowHeight, b.height)
  }
  return { centers, rings: main.rings }
}

/** Where the line from a card's centre toward `to` leaves the card, 4 px outside its border. */
export function exitPoint(c: Pt, to: Pt): Pt {
  const dx = to.x - c.x, dy = to.y - c.y
  const t = Math.min((CARD.w / 2 + 4) / Math.abs(dx || 1e-9), (CARD.h / 2 + 4) / Math.abs(dy || 1e-9))
  return { x: c.x + dx * t, y: c.y + dy * t }
}

/** A link drawn from the ground to the record that rests on it, so the arrow points at the dependent. */
export function linkPath(ground: Pt, dependent: Pt, route: Route): { d: string; mid: Pt } {
  const s = exitPoint(ground, dependent), e = exitPoint(dependent, ground)
  if (route === 'straight') return { d: `M${s.x},${s.y} L${e.x},${e.y}`, mid: { x: (s.x + e.x) / 2, y: (s.y + e.y) / 2 } }
  // A fixed sideways bow, so two links between the same pair of cards do not lie on top of each other.
  const c = { x: (s.x + e.x) / 2 - (e.y - s.y) * 0.15, y: (s.y + e.y) / 2 + (e.x - s.x) * 0.15 }
  return { d: `M${s.x},${s.y} Q${c.x},${c.y} ${e.x},${e.y}`, mid: { x: (s.x + 2 * c.x + e.x) / 4, y: (s.y + 2 * c.y + e.y) / 4 } }
}

export function layoutBounds({ centers, rings }: Laid): Bounds {
  const r = Math.max(0, ...rings)
  let minX = -r, minY = -r, maxX = r, maxY = r
  for (const c of centers.values()) {
    minX = Math.min(minX, c.x - CARD.w / 2)
    minY = Math.min(minY, c.y - CARD.h / 2)
    maxX = Math.max(maxX, c.x + CARD.w / 2)
    maxY = Math.max(maxY, c.y + CARD.h / 2)
  }
  return { x: minX, y: minY, width: maxX - minX, height: maxY - minY }
}
