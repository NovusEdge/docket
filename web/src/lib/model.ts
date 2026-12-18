export type Kind = 'claim' | 'decision' | 'question'

export interface DocketRecord {
  id: string
  kind: Kind
  state: string
  text: string
  ts: string
  branch?: string | null
  author?: string | null
  choice?: string | null
  rationale?: string | null
  cost_if_wrong?: string | null
  scope?: string[] | null
  pinned?: boolean
  supersedes?: string[] | null
  answers?: string[] | null
  supports?: string[][] | null
  depends_on?: string[] | null
  retired_by?: string | null
  support?: string | null
  review_owed?: unknown[] | null
  built?: boolean
  retired_reason?: string | null
  conflict?: string[] | null
  in_conflict?: boolean
}

export interface Payload { records: DocketRecord[]; shown: string[] | null; title: string }

export type LinkKind = 'sup' | 'ans' | 'supp' | 'dep'
/** `from` cites `to`, so `from` is the newer record. */
export interface Link { from: string; to: string; kind: LinkKind }
export interface LedgerIndex { byId: Map<string, DocketRecord>; out: Map<string, Link[]>; in: Map<string, Link[]> }

export const isRetired = (r: DocketRecord) => !!r.retired_by
// Records written before branch provenance existed carry no branch.
export const branchOf = (r: DocketRecord) => r.branch || 'main'
export const dayOf = (r: DocketRecord) => r.ts.slice(0, 10)

export function buildIndex(records: DocketRecord[]): LedgerIndex {
  const byId = new Map(records.map(r => [r.id, r]))
  const out = new Map<string, Link[]>()
  const inc = new Map<string, Link[]>()
  const add = (from: string, to: string, kind: LinkKind) => {
    // A filtered selection or a pruned ledger can cite ids the payload lacks.
    if (!byId.has(to) || from === to) return
    const list = out.get(from) ?? []
    if (list.some(l => l.to === to && l.kind === kind)) return
    const link = { from, to, kind }
    list.push(link)
    out.set(from, list)
    inc.set(to, [...(inc.get(to) ?? []), link])
  }
  for (const r of records) {
    for (const t of r.supersedes ?? []) add(r.id, t, 'sup')
    for (const t of r.answers ?? []) add(r.id, t, 'ans')
    for (const set of r.supports ?? []) for (const t of set) add(r.id, t, 'supp')
    for (const t of r.depends_on ?? []) add(r.id, t, 'dep')
  }
  return { byId, out, in: inc }
}

export const outLinks = (ix: LedgerIndex, id: string) => ix.out.get(id) ?? []
export const inLinks = (ix: LedgerIndex, id: string) => ix.in.get(id) ?? []
export const neighbours = (ix: LedgerIndex, id: string) => [...outLinks(ix, id), ...inLinks(ix, id)]
export const otherEnd = (l: Link, id: string) => (l.from === id ? l.to : l.from)

/** `needle` is already trimmed and lower-cased. */
export const matchesFilter = (r: DocketRecord, needle: string) => r.id.includes(needle) || r.text.toLowerCase().includes(needle)

export type Hidden = Set<Kind | 'retired'>

/** The records this launch can ever show: the server sends all of them but lists the ids it kept in `shown`. */
export function scopedRecords(p: Payload): DocketRecord[] {
  const shown = p.shown ? new Set(p.shown) : null
  return shown ? p.records.filter(r => shown.has(r.id)) : p.records
}

/** Newest first, the order the timeline lists them in. */
export function visibleRecords(p: Payload, hidden: Hidden, attention = false): DocketRecord[] {
  return scopedRecords(p)
    .filter(r => !hidden.has(r.kind) && !(hidden.has('retired') && isRetired(r)) && (!attention || needsAttention(r)))
    .sort((a, b) => b.ts.localeCompare(a.ts) || b.id.localeCompare(a.id))
}

// The record, its supersession chain in both directions, the record's own
// links, and every non-support link of the chain. Support links of other
// chain members are left out: hubs would pull in half the ledger.
export function lineageOf(ix: LedgerIndex, id: string): Set<string> {
  if (!ix.byId.has(id)) return new Set()
  const set = new Set([id])
  const stack = [id]
  while (stack.length) {
    const x = stack.pop()!
    for (const l of neighbours(ix, x)) {
      const y = otherEnd(l, x)
      if (l.kind === 'sup' && !set.has(y)) {
        set.add(y)
        stack.push(y)
      }
    }
  }
  for (const x of [...set]) for (const l of neighbours(ix, x)) if (x === id || l.kind !== 'supp') set.add(otherEnd(l, x))
  return set
}

export type Chip =
  | { kind: 'sup' | 'ans'; label: string; target: string }
  | { kind: 'count'; label: string; n: number }

export function chipsFor(ix: LedgerIndex, id: string): Chip[] {
  const out = outLinks(ix, id)
  const inc = inLinks(ix, id)
  const chips: Chip[] = []
  for (const l of out) if (l.kind === 'sup') chips.push({ kind: 'sup', label: `replaces ${l.to}`, target: l.to })
  for (const l of inc) if (l.kind === 'sup') chips.push({ kind: 'sup', label: `replaced by ${l.from}`, target: l.from })
  for (const l of out) if (l.kind === 'ans') chips.push({ kind: 'ans', label: `answers ${l.to}`, target: l.to })
  for (const l of inc) if (l.kind === 'ans') chips.push({ kind: 'ans', label: `answered by ${l.from}`, target: l.from })
  const cited: [Link[], string][] = [[out, 'cites'], [inc, 'cited by']]
  for (const [links, label] of cited) {
    const n = links.filter(l => l.kind === 'supp' || l.kind === 'dep').length
    if (n) chips.push({ kind: 'count', label: `${label} ${n}`, n })
  }
  return chips
}

export const linkCount = (chips: Chip[]) => chips.reduce((n, c) => n + (c.kind === 'count' ? c.n : 1), 0)

/** Why a record needs a reader's attention, most urgent first. */
export function problemsOf(r: DocketRecord): string[] {
  const p: string[] = []
  if (r.state === 'open') p.push('open')
  if (r.state === 'disputed') p.push('disputed')
  if (r.state === 'conflicted') p.push('conflicted')
  if (r.state === 'unassessed') p.push('unassessed')
  if (r.kind === 'decision' && r.built === false) p.push('not built')
  if (r.review_owed?.length) p.push('review owed')
  if (r.support === 'unsupported') p.push('unsupported')
  return p
}

/** A retired record is settled history, so it never asks for attention. */
export const attentionMarks = (r: DocketRecord) => (isRetired(r) ? [] : problemsOf(r))
export const needsAttention = (r: DocketRecord) => attentionMarks(r).length > 0
export const attentionCount = (records: DocketRecord[]) => records.filter(needsAttention).length

/** Toggle labels: a retired record counts under Retired only, so the four numbers add up to the ledger. */
export function kindCounts(records: DocketRecord[]): Record<Kind | 'retired', number> {
  const counts = { claim: 0, decision: 0, question: 0, retired: 0 }
  for (const r of records) counts[isRetired(r) ? 'retired' : r.kind]++
  return counts
}
