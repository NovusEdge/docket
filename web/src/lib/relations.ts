import { inLinks, isRetired, outLinks, type DocketRecord, type LedgerIndex, type Link, type LinkKind } from './model'

export interface LostGround { ground: string; because?: string }

/** Fields the API sends that `DocketRecord` does not declare yet. */
export type DetailRecord = DocketRecord & {
  alternatives?: string[] | null
  evidence?: { ref?: string }[] | null
  revisit?: string | null
  blocked_by?: string[] | null
  lost_grounds?: LostGround[] | null
}

export interface RelationEntry { record: DocketRecord; note?: string }
export interface RelationSection { label: string; suffix: string; entries: RelationEntry[] }

const newestFirst = (a: RelationEntry, b: RelationEntry) => b.record.ts.localeCompare(a.record.ts) || b.record.id.localeCompare(a.record.id)

function suffixOf(entries: RelationEntry[]): string {
  const retired = entries.filter(e => isRetired(e.record)).length
  if (retired === entries.length) return `${retired} retired`
  return retired ? `${entries.length} · ${retired} retired` : String(entries.length)
}

export function relationSections(ix: LedgerIndex, id: string): RelationSection[] {
  const r = ix.byId.get(id) as DetailRecord | undefined
  if (!r) return []
  const out = outLinks(ix, id)
  const inc = inLinks(ix, id)
  const linked = (links: Link[], kind: LinkKind, end: 'to' | 'from') =>
    links.filter(l => l.kind === kind).flatMap(l => ix.byId.get(l[end]) ?? []).map((record): RelationEntry => ({ record }))
  const blocked = (r.blocked_by ?? []).filter(b => b !== id).flatMap(b => ix.byId.get(b) ?? []).map((record): RelationEntry => ({ record }))
  const lost = (r.lost_grounds ?? []).flatMap(g => {
    const record = ix.byId.get(g.ground)
    return record ? [{ record, note: g.because }] : []
  })
  const all: [string, RelationEntry[]][] = [
    ['Replaces', linked(out, 'sup', 'to')],
    ['Replaced by', linked(inc, 'sup', 'from')],
    ['Answers', linked(out, 'ans', 'to')],
    ['Answered by', linked(inc, 'ans', 'from')],
    ['Cites', linked(out, 'supp', 'to')],
    ['Cited by', linked(inc, 'supp', 'from')],
    ['Depends on', linked(out, 'dep', 'to')],
    ['Needed by', linked(inc, 'dep', 'from')],
    ['Blocked by', blocked],
    ['Lost grounds', lost],
  ]
  return all
    .filter(([, entries]) => entries.length)
    .map(([label, entries]) => ({ label, suffix: suffixOf(entries), entries: entries.sort(newestFirst) }))
}

export function evidenceRefs(evidence: DetailRecord['evidence']): { ref: string; isUrl: boolean }[] {
  return (evidence ?? []).flatMap(e => (e.ref ? [{ ref: e.ref, isUrl: /^https?:\/\//.test(e.ref) }] : []))
}

const plural = (n: number, unit: string) => `${n} ${unit}${n === 1 ? '' : 's'} ago`

export function relativeAge(ts: string, now = Date.now()): string {
  const minutes = (now - Date.parse(ts)) / 60_000
  if (minutes < 0.75) return 'just now'
  if (minutes < 60) return plural(Math.max(1, Math.round(minutes)), 'minute')
  const hours = minutes / 60
  if (hours < 24) return plural(Math.round(hours), 'hour')
  const days = Math.round(hours / 24)
  if (days === 1) return 'yesterday'
  if (days < 14) return plural(days, 'day')
  if (days < 60) return plural(Math.round(days / 7), 'week')
  if (days < 365) return plural(Math.round(days / 30.4), 'month')
  return plural(Math.round(days / 365), 'year')
}

/** "3 Oct" in the viewer's time zone. */
export const shortDate = (ts: string) => new Date(ts).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })

/** "16 Oct 2026, 07:37 GMT+2" in the viewer's time zone. */
export const localTime = (ts: string) =>
  new Date(ts).toLocaleString('en-GB', { day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit', timeZoneName: 'short' })
