import { dayOf, neighbours, otherEnd, type DocketRecord, type LedgerIndex, type LinkKind } from '@/lib/model'

export const ROW_H = 30
export const DAY_H = 28
export const LANE_W = 18
const MAX_PILLS = 4

export interface DaySection { day: string; y: number; height: number; rows: { record: DocketRecord; y: number }[] }

/**
 * Rows arrive in display order (newest first). Each day becomes a section as
 * tall as its header plus its rows, so a section laid out in normal flow
 * lands exactly where `centre` says; the lane gutter relies on that.
 */
export function layoutRows(rows: DocketRecord[]) {
  const days: DaySection[] = []
  const centre = new Map<string, number>()
  let y = 0
  for (const r of rows) {
    let section = days[days.length - 1]
    if (section?.day !== dayOf(r)) {
      section = { day: dayOf(r), y, height: DAY_H, rows: [] }
      days.push(section)
      y += DAY_H
    }
    section.rows.push({ record: r, y })
    section.height += ROW_H
    centre.set(r.id, y + ROW_H / 2)
    y += ROW_H
  }
  return { days, centre, height: y }
}

export interface Pill { id: string; kind: LinkKind; rows: number }

// Linked rows outside [top, bottom], nearest first, for the pills pinned to
// the viewport edges.
export function offscreenPills(ix: LedgerIndex, id: string, centre: Map<string, number>, top: number, bottom: number) {
  const from = centre.get(id)
  const above: Pill[] = []
  const below: Pill[] = []
  const seen = new Set<string>()
  for (const l of neighbours(ix, id)) {
    const other = otherEnd(l, id)
    const y = centre.get(other)
    if (from === undefined || y === undefined || seen.has(other)) continue
    seen.add(other)
    const pill = { id: other, kind: l.kind, rows: Math.round(Math.abs(y - from) / ROW_H) }
    if (y < top) above.push(pill)
    else if (y > bottom) below.push(pill)
  }
  above.sort((a, b) => a.rows - b.rows)
  below.sort((a, b) => a.rows - b.rows)
  return {
    above: above.slice(0, MAX_PILLS),
    below: below.slice(0, MAX_PILLS),
    moreAbove: Math.max(0, above.length - MAX_PILLS),
    moreBelow: Math.max(0, below.length - MAX_PILLS),
  }
}
