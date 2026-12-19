import { ReactFlowProvider } from '@xyflow/react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { FloatingToolbar } from '@/components/floating-toolbar'
import { RecordDrawer } from '@/components/record-drawer'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { TooltipProvider } from '@/components/ui/tooltip'
import { GraphCanvas } from '@/graph/graph-canvas'
import { buildCommands } from '@/lib/commands'
import { explainEmpty, type EmptyState } from '@/lib/empty-state'
import { attentionCount, buildIndex, kindCounts, matchesFilter, needsAttention, defaultCentre, scopedRecords, visibleRecords, type DocketRecord, type LedgerIndex } from '@/lib/model'
import { useTheme } from '@/lib/theme'
import { dropMissing, parseState, writeState, type ViewState } from '@/lib/url-state'
import { useLedger } from '@/lib/use-ledger'
import { TimelineView } from '@/timeline/timeline-view'

export interface ViewProps {
  ix: LedgerIndex
  rows: DocketRecord[]
  state: ViewState
  fresh: Set<string>
  filter: string
  onSelect(id: string): void
}

export type ExportFn = (format: 'png' | 'svg') => void

export default function App() {
  const { data, live, failed, updatedAt } = useLedger()
  const [raw, setState] = useState<ViewState>(() => parseState(location.search))
  const [filter, setFilter] = useState('')
  const [help, setHelp] = useState(false)
  const [drawerOpen, setDrawerOpen] = useState(true)
  const pendingG = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  // Set by actions that change what is selected; the URL effect then pushes an entry instead of replacing.
  const pushNext = useRef(false)
  const [theme, setTheme] = useTheme()
  const [fresh, setFresh] = useState<Set<string>>(new Set())
  const seen = useRef<Set<string> | null>(null)
  const freshTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const exportRef = useRef<ExportFn | null>(null)

  const ix = useMemo(() => buildIndex(data?.records ?? []), [data])
  // Derived during render: a stale ?selected= must never reach a view.
  const state = data ? dropMissing(raw, ix) : raw
  const rows = useMemo(() => (data ? visibleRecords(data, state.hidden, state.attn) : []), [data, state.hidden, state.attn])
  // The search box filters the timeline's rows as you type; in the graph it only finds a record to centre on.
  const needle = filter.trim().toLowerCase()
  const filtering = !!needle && state.view === 'timeline'
  const listed = useMemo(() => (filtering ? rows.filter(r => matchesFilter(r, needle)) : rows), [rows, needle, filtering])
  const graphMatches = useMemo(
    () => (needle && state.view === 'graph' ? new Set(rows.filter(r => matchesFilter(r, needle)).map(r => r.id)) : null),
    [rows, needle, state.view],
  )
  const scoped = useMemo(() => (data ? scopedRecords(data) : []), [data])
  const counts = useMemo(() => kindCounts(scoped), [scoped])
  const attention = useMemo(() => attentionCount(scoped), [scoped])
  // The graph needs a centre; without a selection it takes the newest record that has a link.
  const autoCentre = useRef<string | null>(null)
  autoCentre.current = defaultCentre(autoCentre.current, ix, rows)
  const root = state.selected ?? autoCentre.current
  const drawerId = state.view === 'graph' ? root : state.selected

  const patch = useCallback((p: Partial<ViewState>) => setState(s => ({ ...s, ...p })), [])
  const query = writeState(state)
  // No dependency list: an action that leaves the URL unchanged must still clear the push flag.
  useEffect(() => {
    const url = location.pathname + query
    if (url !== location.pathname + location.search) history[pushNext.current ? 'pushState' : 'replaceState'](null, '', url)
    pushNext.current = false
  })
  useEffect(() => {
    const onPop = () => setState(parseState(location.search))
    addEventListener('popstate', onPop)
    return () => removeEventListener('popstate', onPop)
  }, [])

  // A record that appears after the first load gets a short highlight. The
  // timer lives in a ref so a second poll inside 2.5 s cannot cancel the reset.
  useEffect(() => {
    if (!data) return
    const ids = new Set(data.records.map(r => r.id))
    const before = seen.current
    seen.current = ids
    if (!before) return
    const added = [...ids].filter(id => !before.has(id))
    if (!added.length) return
    setFresh(new Set(added))
    clearTimeout(freshTimer.current)
    freshTimer.current = setTimeout(() => setFresh(new Set()), 2500)
  }, [data])
  useEffect(() => () => clearTimeout(freshTimer.current), [])

  // push=false replaces the history entry: stepping through rows with the keyboard must not fill Back.
  const select = useCallback((id: string, push = true) => {
    const r = ix.byId.get(id)
    if (!r) return
    pushNext.current = push
    setDrawerOpen(true)
    setState(s => {
      // Jumping to a record a filter hides turns that filter off.
      const hidden = new Set(s.hidden)
      hidden.delete(r.kind)
      if (r.retired_by) hidden.delete('retired')
      return { ...s, selected: id, hidden, attn: s.attn && needsAttention(r) }
    })
  }, [ix])
  const showInGraph = useCallback((id: string) => {
    pushNext.current = true
    setState(s => ({ ...s, view: 'graph', selected: id }))
  }, [])

  useEffect(() => {
    const focusedRowId = () => (document.activeElement as HTMLElement | null)?.closest('[data-row]')?.getAttribute('data-row')
    const currentId = () => state.selected ?? focusedRowId()
    const step = (dir: 1 | -1) => {
      if (!listed.length) return
      const at = listed.findIndex(r => r.id === currentId())
      const next = listed[at < 0 ? 0 : Math.min(listed.length - 1, Math.max(0, at + dir))].id
      document.querySelector<HTMLElement>(`[data-row="${next}"]`)?.focus()
      if (state.selected) select(next, false)
    }
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault()
        focusSearch()
        return
      }
      // Radix consumes the Escape that closes its dialog, but React re-registers this listener before the event reaches window.
      if (e.defaultPrevented || help) return
      if (e.key === 'Escape') {
        setDrawerOpen(false)
        return
      }
      const t = e.target
      const key = e.key.length === 1 ? e.key.toLowerCase() : e.key
      const typing = t instanceof HTMLElement && (t.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName))
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return
      if (pendingG.current) {
        clearTimeout(pendingG.current)
        pendingG.current = undefined
        if (key === 't' || key === 'g') patch({ view: key === 't' ? 'timeline' : 'graph' })
        return
      }
      const inTimeline = state.view === 'timeline'
      const inRow = t instanceof HTMLElement && !!t.closest('[data-row]')
      if (key === '/') {
        e.preventDefault()
        focusSearch()
      } else if (key === '?') setHelp(true)
      else if (key === 'g') pendingG.current = setTimeout(() => { pendingG.current = undefined }, 1000)
      else if (inTimeline && (key === 'j' || (key === 'ArrowDown' && inRow))) {
        e.preventDefault()
        step(1)
      } else if (inTimeline && (key === 'k' || (key === 'ArrowUp' && inRow))) {
        e.preventDefault()
        step(-1)
      }
    }
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [state.selected, state.view, help, listed, patch, select])

  const onEmptyAction = (does: NonNullable<EmptyState['action']>['does']) => {
    if (does === 'clear-filter') setFilter('')
    else if (does === 'show-attention-off') patch({ attn: false })
    else if (does === 'open-timeline') patch({ view: 'timeline' })
    else patch({ hidden: new Set() })
  }

  const props: ViewProps = { ix, rows: listed, state, fresh, filter, onSelect: select }
  const empty = (s: EmptyState) => <div className="absolute inset-0 pt-16"><Empty state={s} onAction={onEmptyAction} /></div>
  const emptyList = explainEmpty({ total: scoped.length, hidden: state.hidden, attn: state.attn, filter, listedBeforeFilter: rows.length })
  return (
    <TooltipProvider delayDuration={200}>
      <ReactFlowProvider>
        <div className="relative h-full">
          {!data ? <div className="absolute inset-0 pt-16">{failed ? <Empty state={UNREACHABLE} /> : <Skeleton />}</div>
            : state.view === 'graph' ? (
              root ? (
                <GraphCanvas
                  ix={ix} rows={rows} root={root} hops={state.hops} layout={state.layout} forces={{ spacing: state.spacing, gravity: state.gravity }} route={state.links} fresh={fresh}
                  drawerOpen={drawerOpen && !!drawerId} colorMode={theme} exportRef={exportRef} onSelect={select}
                  matches={graphMatches} onShowUnlinked={() => patch({ view: 'timeline', selected: null })}
                />
              ) : empty(rows.length ? NO_LINKS : emptyList)
            )
            : listed.length === 0 ? empty(emptyList)
            : <div className="absolute inset-x-0 bottom-0 top-16"><TimelineView {...props} /></div>}
          <FloatingToolbar
            state={state} patch={patch} query={filter} onQuery={setFilter} records={scoped} onPick={select}
            commands={buildCommands({ state, patch, theme, setTheme, showInGraph, copyLink: () => void navigator.clipboard?.writeText(location.href), exportGraph: state.view === 'graph' ? f => exportRef.current?.(f) : undefined })}
            counts={counts} attention={attention} hasRecord={!!drawerId} drawerOpen={drawerOpen} onDrawer={setDrawerOpen} theme={theme} onTheme={setTheme}
          />
          {!live && updatedAt && (
            <div role="status" className="fixed left-1/2 top-16 z-20 -translate-x-1/2 rounded-md bg-attn-bg px-3 py-1 text-attn">
              Server not responding since {updatedAt}. Showing the last copy. Restart with <code className="font-mono">docket graph --web</code>.
            </div>
          )}
          {drawerId && (
            <RecordDrawer ix={ix} id={drawerId} open={drawerOpen} onOpenChange={setDrawerOpen} onJump={select} onShowInGraph={state.view === 'timeline' ? showInGraph : undefined} />
          )}
          <KeyHelp open={help} onOpenChange={setHelp} />
        </div>
      </ReactFlowProvider>
    </TooltipProvider>
  )
}

const focusSearch = () => document.querySelector<HTMLInputElement>('[data-search]')?.focus()

const UNREACHABLE: EmptyState = {
  title: 'Cannot reach the docket server at this address.',
  body: 'Start it from the project with',
  command: 'docket graph --web',
}

const NO_LINKS: EmptyState = {
  title: 'No record in view has a link.',
  body: 'The Timeline lists every record.',
  action: { label: 'Open the Timeline', does: 'open-timeline' },
}

function Empty({ state, onAction }: { state: EmptyState; onAction?(does: NonNullable<EmptyState['action']>['does']): void }) {
  return (
    <div className="grid h-full place-content-center justify-items-center gap-2 px-6 text-center text-muted-foreground">
      <b className="font-medium text-foreground">{state.title}</b>
      <span>{state.body}</span>
      {state.command && <code className="rounded-md border border-rule bg-surface px-2.5 py-1 font-mono text-ink-2">{state.command}</code>}
      {state.action && onAction && (
        <button className="mt-1 rounded-md border border-rule px-3 py-1 text-foreground hover:bg-surface focus-visible:outline-2" onClick={() => onAction(state.action!.does)}>
          {state.action.label}
        </button>
      )}
    </div>
  )
}

function Skeleton() {
  return (
    <div role="status" aria-label="Connecting to the docket server" className="animate-pulse">
      {Array.from({ length: 12 }, (_, i) => (
        <div key={i} className="grid h-[30px] grid-cols-[44px_6ch_minmax(0,1fr)] items-center gap-x-2.5 px-3">
          <span className="h-2.5 rounded-sm bg-surface" />
          <span className="h-2.5 rounded-sm bg-surface" />
          <span className="h-2.5 rounded-sm bg-surface" style={{ width: `${40 + ((i * 37) % 45)}%` }} />
        </div>
      ))}
    </div>
  )
}

const KEYS: [string, string][] = [
  ['j  k  or  ↓  ↑', 'Move through rows'],
  ['Enter', 'Open the focused row'],
  ['g t  /  g g', 'Switch to Timeline / Graph'],
  ['/  or  ⌘K', 'Search records and commands'],
  ['Esc', 'Close the drawer'],
  ['?', 'This list'],
]

function KeyHelp({ open, onOpenChange }: { open: boolean; onOpenChange(open: boolean): void }) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-sm">
        <DialogHeader>
          <DialogTitle>Keys</DialogTitle>
          <DialogDescription className="sr-only">Keyboard shortcuts</DialogDescription>
        </DialogHeader>
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5">
          {KEYS.map(([k, what]) => (
            <div key={k} className="contents">
              <dt className="font-mono text-ink-2">{k}</dt>
              <dd>{what}</dd>
            </div>
          ))}
        </dl>
      </DialogContent>
    </Dialog>
  )
}
