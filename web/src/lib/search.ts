import { isRetired, type DocketRecord } from './model'

export const MAX_RESULTS = 50

const words = (query: string) => query.toLowerCase().split(/\s+/).filter(Boolean)
const newestFirst = (a: DocketRecord, b: DocketRecord) => b.ts.localeCompare(a.ts) || b.id.localeCompare(a.id)

// Exact id, then id prefix, then every word present in the text. Substrings
// only: a subsequence scorer matched "web" against records that never say it.
export function rankRecords(records: DocketRecord[], query: string): DocketRecord[] {
  const ws = words(query)
  if (!ws.length) return []
  const q = ws.join(' ')
  const tiers: DocketRecord[][] = [[], [], []]
  for (const r of records) {
    const id = r.id.toLowerCase()
    const text = r.text.toLowerCase()
    if (id === q) tiers[0].push(r)
    else if (ws.length === 1 && id.startsWith(q)) tiers[1].push(r)
    else if (ws.every(w => text.includes(w))) tiers[2].push(r)
  }
  return tiers.flatMap(t => t.sort(newestFirst)).slice(0, MAX_RESULTS)
}

/** Half-open [start, end) ranges of every query word in `text`, overlapping ranges merged. */
export function matchRanges(text: string, query: string): [number, number][] {
  const lower = text.toLowerCase()
  const found: [number, number][] = []
  for (const w of words(query)) {
    for (let i = lower.indexOf(w); i >= 0; i = lower.indexOf(w, i + w.length)) found.push([i, i + w.length])
  }
  found.sort((a, b) => a[0] - b[0])
  const merged: [number, number][] = []
  for (const r of found) {
    const last = merged[merged.length - 1]
    if (last && r[0] <= last[1]) last[1] = Math.max(last[1], r[1])
    else merged.push([r[0], r[1]])
  }
  return merged
}

export const stateLabel = (r: DocketRecord) => (isRetired(r) ? 'retired' : r.state)
