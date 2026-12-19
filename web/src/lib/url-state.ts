import { FORCE_STEP_MAX, HOPS_ALL, HOPS_LEDGER, type LayoutName, type Route } from '@/graph/layout'
import type { Hidden, Kind, LedgerIndex } from './model'

const HOPS_NAMES: Record<string, number> = { all: HOPS_ALL, ledger: HOPS_LEDGER }

function parseHops(raw: string | null): number {
  if (raw && Object.hasOwn(HOPS_NAMES, raw)) return HOPS_NAMES[raw]
  const n = Number(raw)
  return Number.isInteger(n) && n >= 1 && n <= 5 ? n : DEFAULT_STATE.hops
}

function parseStep(raw: string | null): number {
  const n = Number(raw)
  return raw && Number.isInteger(n) && Math.abs(n) <= FORCE_STEP_MAX ? n : 0
}

const writeHops = (hops: number) => Object.keys(HOPS_NAMES).find(k => HOPS_NAMES[k] === hops) ?? String(hops)

export interface ViewState {
  view: 'graph' | 'timeline'
  /** The drawer's record, and the graph's centre. */
  selected: string | null
  /** How many links out from the centre the graph draws: 1 to 5, HOPS_ALL or HOPS_LEDGER. */
  hops: number
  layout: LayoutName
  links: Route
  /** Organic's force steps, see Forces. */
  spacing: number
  gravity: number
  hidden: Hidden
  /** Only records that need attention. */
  attn: boolean
}

const HIDEABLE = ['claim', 'decision', 'question', 'retired'] as const
export const DEFAULT_STATE: ViewState = { view: 'graph', selected: null, hops: 2, layout: 'rings', links: 'curved', spacing: 0, gravity: 0, hidden: new Set(['retired']), attn: false }

const sameSet = (a: Set<string>, b: Set<string>) => a.size === b.size && [...a].every(x => b.has(x))

export const filtersNarrowed = (s: ViewState) => s.attn || !sameSet(s.hidden, DEFAULT_STATE.hidden)

// Links written before the graph canvas carry lineage, dir and arr. lineage named a record the
// graph was drawn around, so it becomes the selection; dir and arr have no meaning now.
export function parseState(search: string): ViewState {
  const p = new URLSearchParams(search)
  const hide = p.get('hide')
  return {
    view: p.get('view') === 'timeline' ? 'timeline' : 'graph',
    selected: p.get('selected') || p.get('lineage') || null,
    hops: parseHops(p.get('hops')),
    layout: p.get('layout') === 'organic' ? 'organic' : 'rings',
    links: p.get('links') === 'straight' ? 'straight' : 'curved',
    spacing: parseStep(p.get('spacing')),
    gravity: parseStep(p.get('gravity')),
    attn: p.get('attn') === '1',
    hidden: hide === null
      ? new Set(DEFAULT_STATE.hidden)
      : new Set(hide.split(',').filter((k): k is Kind | 'retired' => (HIDEABLE as readonly string[]).includes(k))),
  }
}

export function writeState(s: ViewState): string {
  const p = new URLSearchParams()
  if (s.view !== 'graph') p.set('view', s.view)
  if (s.selected) p.set('selected', s.selected)
  if (s.hops !== DEFAULT_STATE.hops) p.set('hops', writeHops(s.hops))
  if (s.layout !== DEFAULT_STATE.layout) p.set('layout', s.layout)
  if (s.links !== DEFAULT_STATE.links) p.set('links', s.links)
  if (s.spacing) p.set('spacing', String(s.spacing))
  if (s.gravity) p.set('gravity', String(s.gravity))
  if (s.attn) p.set('attn', '1')
  if (!sameSet(s.hidden, DEFAULT_STATE.hidden)) p.set('hide', s.hidden.size ? HIDEABLE.filter(k => s.hidden.has(k)).join(',') : 'none')
  const q = p.toString()
  return q ? `?${q}` : ''
}

// A shared link can name a record that a later migration or prune removed.
// Returns s itself when nothing is missing, so callers can skip a re-render.
export function dropMissing(s: ViewState, ix: LedgerIndex): ViewState {
  return !s.selected || ix.byId.has(s.selected) ? s : { ...s, selected: null }
}
