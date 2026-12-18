import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react'
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { Kbd } from '@/components/ui/kbd'
import { filterCommands, type PaletteCommand } from '@/lib/commands'
import { isRetired, type DocketRecord } from '@/lib/model'
import { shortDate } from '@/lib/relations'
import { matchRanges, rankRecords, stateLabel } from '@/lib/search'
import { cn } from '@/lib/utils'
import { IdBadge } from './record-bits'

export type { PaletteCommand }

const RECENT_KEY = 'docket-recent'
const RECENT_MAX = 8
const ITEM = 'h-8 gap-2.5 py-0 text-[13px] data-[selected=true]:bg-rule'
const ATTENTION_STATES = new Set(['open', 'disputed', 'unassessed'])

function readRecent(): string[] {
  try {
    const v = JSON.parse(sessionStorage.getItem(RECENT_KEY) ?? '[]')
    return Array.isArray(v) ? v.filter((x): x is string => typeof x === 'string') : []
  } catch {
    return []
  }
}

function Marked({ text, query }: { text: string; query: string }) {
  const parts: ReactNode[] = []
  let at = 0
  for (const [start, end] of matchRanges(text, query)) {
    parts.push(text.slice(at, start), <mark key={start} className="bg-transparent font-semibold text-ink underline decoration-ink-3 underline-offset-2">{text.slice(start, end)}</mark>)
    at = end
  }
  parts.push(text.slice(at))
  return <>{parts}</>
}

function RecordRow({ record, query, onPick }: { record: DocketRecord; query: string; onPick(): void }) {
  const retired = isRetired(record)
  return (
    <CommandItem value={record.id} onSelect={onPick} className={ITEM}>
      <span className="w-[6ch] shrink-0"><IdBadge record={record} /></span>
      <span className={cn('min-w-0 flex-1 truncate', retired && 'text-ink-3')}><Marked text={record.text} query={query} /></span>
      <span className="shrink-0 text-xs tabular-nums text-ink-3">{shortDate(record.ts)}</span>
      <span className={cn('w-[5.5rem] shrink-0 text-right text-xs', ATTENTION_STATES.has(record.state) && !retired ? 'text-attn' : 'text-ink-3')}>{stateLabel(record)}</span>
    </CommandItem>
  )
}

export function ToolbarSearch({ query, onQuery, records, selected, commands, onPick }: {
  /** Also the Timeline's row filter, so App owns it. */
  query: string
  onQuery(q: string): void
  records: DocketRecord[]
  selected?: string | null
  commands: PaletteCommand[]
  onPick(id: string): void
}) {
  const [open, setOpen] = useState(false)
  const [value, setValue] = useState('')
  const [recent, setRecent] = useState<string[]>(readRecent)
  const listRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!selected) return
    setRecent(prev => {
      const next = [selected, ...prev.filter(x => x !== selected)].slice(0, RECENT_MAX)
      try { sessionStorage.setItem(RECENT_KEY, JSON.stringify(next)) } catch { /* recents last for this page */ }
      return next
    })
  }, [selected])

  const byId = useMemo(() => new Map(records.map(r => [r.id, r])), [records])
  const shown = useMemo(() => (query.trim() ? rankRecords(records, query).slice(0, 50) : recent.flatMap(id => byId.get(id) ?? [])), [records, byId, query, recent])
  const shownCommands = useMemo(() => filterCommands(commands, query), [commands, query])

  // cmdk keeps the list's scroll offset when the results change, so a query typed
  // after scrolling (or after a broad first letter) leaves result one out of view.
  const first = shown[0]?.id ?? (shownCommands[0] ? `cmd:${shownCommands[0].label}` : '')
  useLayoutEffect(() => {
    setValue(first)
    listRef.current?.scrollTo({ top: 0 })
  }, [query, first, open])

  const leave = () => {
    setOpen(false)
    ;(document.activeElement as HTMLElement | null)?.blur()
  }
  const pick = (id: string) => { onPick(id); onQuery(''); leave() }

  return (
    <Command
      shouldFilter={false} value={value} onValueChange={setValue} className="relative w-60 overflow-visible bg-transparent"
      onKeyDown={e => {
        if (e.key !== 'Escape') return
        // The app's Escape closes the drawer; this one only leaves the search.
        e.preventDefault()
        onQuery('')
        leave()
      }}
    >
      {/* cmdk replaces any id with its own, so App's / and ⌘K find the input by this attribute. */}
      <CommandInput
        data-search value={query} placeholder="Search" aria-label="Search records or run a command" className="h-8"
        onValueChange={q => { onQuery(q); setOpen(true) }} onFocus={() => setOpen(true)} onBlur={() => setOpen(false)}
      />
      {open && (
        // preventDefault keeps focus in the input, so a click on a result lands before blur closes the list.
        <CommandList ref={listRef} onMouseDown={e => e.preventDefault()} className="absolute left-0 top-10 z-40 max-h-[min(440px,60vh)] w-[min(560px,90vw)] rounded-md border border-rule bg-paper p-1 shadow-lg">
          <CommandEmpty>{query.trim() ? 'No record or command matches.' : 'Nothing viewed yet.'}</CommandEmpty>
          {shown.length > 0 && (
            <CommandGroup heading={query.trim() ? `Records · ${shown.length}` : 'Recently viewed'}>
              {shown.map(r => <RecordRow key={r.id} record={r} query={query} onPick={() => pick(r.id)} />)}
            </CommandGroup>
          )}
          {shownCommands.length > 0 && (
            <CommandGroup heading="Commands">
              {shownCommands.map(c => (
                <CommandItem key={c.label} value={`cmd:${c.label}`} onSelect={() => { leave(); c.run() }} className={ITEM}>
                  <span className="flex-1">{c.label}</span>
                  {c.keys && <Kbd>{c.keys}</Kbd>}
                </CommandItem>
              ))}
            </CommandGroup>
          )}
        </CommandList>
      )}
    </Command>
  )
}
