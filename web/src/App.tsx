import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { DetailPanel } from '@/components/detail-panel'
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { SearchPalette } from '@/components/search-palette'
import { TopBar } from '@/components/top-bar'
import { GraphView } from '@/graph/graph-view'
import { buildCommands } from '@/lib/commands'
import { attentionCount, buildIndex, kindCounts, lineageOf, matchesFilter, needsAttention, visibleRecords, type DocketRecord, type LedgerIndex } from '@/lib/model'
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
  onLineage(id: string): void
}

export type ExportFn = (format: 'png' | 'svg') => void

export default function App() {
  const { data, live, updatedAt } = useLedger()
  const [raw, setState] = useState<ViewState>(() => parseState(location.search))
  const [from, setFrom] = useState<ViewState['view']>('timeline')
  const [filter, setFilter] = useState('')
  const [palette, setPalette] = useState(false)
  const [help, setHelp] = useState(false)
  const pendingG = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  // Set by actions that change what is selected; the URL effect then pushes an entry instead of replacing.
  const pushNext = useRef(false)
  const [theme, setTheme] = useTheme()
  const [fresh, setFresh] = useState<Set<string>>(new Set())
  const seen = useRef<Set<string> | null>(null)
  const freshTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  const exportRef = useRef<ExportFn | null>(null)

  const ix = useMemo(() => buildIndex(data?.records ?? []), [data])
  // Derived during render: a stale ?lineage= or ?selected= must never reach a view.
  const state = data ? dropMissing(raw, ix) : raw
  const rows = useMemo(() => (data ? visibleRecords(data, state.hidden, state.attn) : []), [data, state.hidden, state.attn])
  // The timeline drops non-matching rows; the graph keeps all of them and dims.
  const needle = filter.trim().toLowerCase()
  const filtering = !!needle && state.view === 'timeline'
  const listed = useMemo(() => (filtering ? rows.filter(r => matchesFilter(r, needle)) : rows), [rows, needle, filtering])
  const counts = useMemo(() => kindCounts(data?.records ?? []), [data])
  const attention = useMemo(() => attentionCount(data?.records ?? []), [data])
  const lineageSize = useMemo(() => (state.lineage ? lineageOf(ix, state.lineage).size : 0), [ix, state.lineage])

  const patch = useCallback((p: Partial<ViewState>) => setState(s => ({ ...s, ...p })), [])
  const query = writeState(state)
  useEffect(() => {
    const url = location.pathname + query
    if (url !== location.pathname + location.search) history[pushNext.current ? 'pushState' : 'replaceState'](null, '', url)
    pushNext.current = false
  }, [query])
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
    setState(s => {
      // Jumping to a record a filter hides turns that filter off.
      const hidden = new Set(s.hidden)
      hidden.delete(r.kind)
      if (r.retired_by) hidden.delete('retired')
      return { ...s, selected: id, hidden, attn: s.attn && needsAttention(r) }
    })
  }, [ix])
  const openLineage = useCallback((id: string) => {
    pushNext.current = true
    setState(s => {
      if (!s.lineage) setFrom(s.view)
      return { ...s, view: 'graph', lineage: id, selected: id }
    })
  }, [])
  const exitLineage = useCallback(() => setState(s => ({ ...s, lineage: null, view: from })), [from])

  useEffect(() => {
    const currentId = () => (document.activeElement as HTMLElement | null)?.closest('[data-row]')?.getAttribute('data-row') ?? state.selected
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
        setPalette(true)
        return
      }
      if (palette || help) return
      if (e.key === 'Escape') {
        if (state.lineage) exitLineage()
        else patch({ selected: null })
        return
      }
      const t = e.target
      const typing = t instanceof HTMLElement && (t.isContentEditable || ['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName))
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return
      if (pendingG.current) {
        clearTimeout(pendingG.current)
        pendingG.current = undefined
        if (e.key === 't' || e.key === 'g') patch({ view: e.key === 't' ? 'timeline' : 'graph', lineage: null })
        return
      }
      const inTimeline = state.view === 'timeline'
      if (e.key === '/') {
        e.preventDefault()
        document.getElementById('filter')?.focus()
      } else if (e.key === '?') setHelp(true)
      else if (e.key === 'g') pendingG.current = setTimeout(() => { pendingG.current = undefined }, 1000)
      else if (e.key === 'l') {
        const id = currentId()
        if (id) openLineage(id)
      } else if (inTimeline && (e.key === 'j' || e.key === 'ArrowDown')) {
        e.preventDefault()
        step(1)
      } else if (inTimeline && (e.key === 'k' || e.key === 'ArrowUp')) {
        e.preventDefault()
        step(-1)
      }
    }
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [state.lineage, state.selected, state.view, palette, help, listed, exitLineage, patch, select, openLineage])

  const props: ViewProps = { ix, rows: listed, state, fresh, filter, onSelect: select, onLineage: openLineage }
  return (
    <div className="flex h-full flex-col">
      <TopBar
        title={data?.title ?? ''} state={state} lineageSize={lineageSize} live={live} updatedAt={updatedAt}
        shown={rows.length} matching={filtering ? listed.length : null} total={data?.records.length ?? 0} counts={counts} attention={attention}
        filter={filter} theme={theme} onState={patch} onExitLineage={exitLineage} onFilter={setFilter}
        onSearch={() => setPalette(true)} onTheme={setTheme}
      />
      <main className="flex min-h-0 flex-1">
        <div className="relative min-w-0 flex-1">
          {!data ? <Empty title="Connecting" body="Waiting for docket graph --web." />
            : listed.length === 0 && !state.lineage ? <Empty title="Nothing to show" body="No record matches the filters." />
            : state.view === 'timeline' ? <TimelineView {...props} />
            : <GraphView {...props} exportRef={exportRef} colorMode={theme} onDir={dir => patch({ dir })} />}
        </div>
        {state.selected && <DetailPanel ix={ix} id={state.selected} onClose={() => patch({ selected: null })} lineage={state.lineage} onJump={select} onLineage={openLineage} onExitLineage={exitLineage} />}
      </main>
      <KeyHelp open={help} onOpenChange={setHelp} />
      <SearchPalette
        open={palette} onOpenChange={setPalette} records={data?.records ?? []} selected={state.selected} onPick={id => select(id)} onLineage={openLineage}
        commands={buildCommands({ state, patch, theme, setTheme, openLineage, copyLink: () => void navigator.clipboard?.writeText(location.href) })}
      />

    </div>
  )
}

function Empty({ title, body }: { title: string; body: string }) {
  return (
    <div className="grid h-full place-content-center text-center text-muted-foreground">
      <b className="mb-1 font-medium text-foreground">{title}</b>
      {body}
    </div>
  )
}

const KEYS: [string, string][] = [
  ['j  k  or  ↓  ↑', 'Move through rows'],
  ['Enter', 'Open the focused row'],
  ['l', 'Lineage of the focused or open record'],
  ['g t  /  g g', 'Switch to Timeline / Graph'],
  ['/', 'Filter'],
  ['⌘K', 'Jump to a record'],
  ['Esc', 'Close the panel, leave lineage'],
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
