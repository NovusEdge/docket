import type { Hidden, Kind, LedgerIndex } from './model'

export const ARRANGEMENTS = ['flow', 'chrono', 'areas', 'radial', 'organic'] as const
export type Arrangement = (typeof ARRANGEMENTS)[number]

export interface ViewState {
  view: 'timeline' | 'graph'
  lineage: string | null
  dir: 'RIGHT' | 'DOWN'
  arr: Arrangement
  selected: string | null
  hidden: Hidden
  /** Only records that need attention. */
  attn: boolean
}

const HIDEABLE = ['claim', 'decision', 'question', 'retired'] as const
export const DEFAULT_STATE: ViewState = { view: 'timeline', lineage: null, dir: 'RIGHT', arr: 'flow', selected: null, hidden: new Set(['retired']), attn: false }

const sameSet = (a: Set<string>, b: Set<string>) => a.size === b.size && [...a].every(x => b.has(x))

export function parseState(search: string): ViewState {
  const p = new URLSearchParams(search)
  const hide = p.get('hide')
  return {
    view: p.get('view') === 'graph' ? 'graph' : 'timeline',
    lineage: p.get('lineage') || null,
    dir: p.get('dir') === 'DOWN' ? 'DOWN' : 'RIGHT',
    arr: ARRANGEMENTS.find(a => a === p.get('arr')) ?? 'flow',
    selected: p.get('selected') || null,
    attn: p.get('attn') === '1',
    hidden: hide === null
      ? new Set(DEFAULT_STATE.hidden)
      : new Set(hide.split(',').filter((k): k is Kind | 'retired' => (HIDEABLE as readonly string[]).includes(k))),
  }
}

export function writeState(s: ViewState): string {
  const p = new URLSearchParams()
  if (s.view !== 'timeline') p.set('view', s.view)
  if (s.lineage) p.set('lineage', s.lineage)
  if (s.dir !== 'RIGHT') p.set('dir', s.dir)
  if (s.arr !== 'flow') p.set('arr', s.arr)
  if (s.selected) p.set('selected', s.selected)
  if (s.attn) p.set('attn', '1')
  if (!sameSet(s.hidden, DEFAULT_STATE.hidden)) p.set('hide', s.hidden.size ? HIDEABLE.filter(k => s.hidden.has(k)).join(',') : 'none')
  const q = p.toString()
  return q ? `?${q}` : ''
}

// A shared link can name a record that a later migration or prune removed.
// Returns s itself when nothing is missing, so callers can skip a re-render.
export function dropMissing(s: ViewState, ix: LedgerIndex): ViewState {
  const lineage = s.lineage && ix.byId.has(s.lineage) ? s.lineage : null
  const selected = s.selected && ix.byId.has(s.selected) ? s.selected : null
  return lineage === s.lineage && selected === s.selected ? s : { ...s, lineage, selected }
}
