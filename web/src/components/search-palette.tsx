import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from 'react'
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from '@/components/ui/command'
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog'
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

export function SearchPalette({ open, onOpenChange, records, selected, commands, onPick, onLineage }: {
  open: boolean
  onOpenChange(open: boolean): void
  records: DocketRecord[]
  selected?: string | null
  commands: PaletteCommand[]
  onPick(id: string): void
  onLineage(id: string): void
}) {
  const [query, setQuery] = useState('')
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
  const shown = useMemo(() => (query.trim() ? rankRecords(records, query) : recent.flatMap(id => byId.get(id) ?? [])), [records, byId, query, recent])
  const shownCommands = useMemo(() => filterCommands(commands, query), [commands, query])

  // cmdk keeps the list's scroll offset when the results change, so a query typed
  // after scrolling (or after a broad first letter) leaves result one out of view.
  const first = shown[0]?.id ?? (shownCommands[0] ? `cmd:${shownCommands[0].label}` : '')
  useLayoutEffect(() => {
    setValue(first)
    listRef.current?.scrollTo({ top: 0 })
  }, [query, first, open])

  const close = (next: boolean) => {
    onOpenChange(next)
    if (!next) setQuery('')
  }
  const pick = (id: string) => { onPick(id); close(false) }

  const onKeyDown = (e: KeyboardEvent) => {
    if (e.key !== 'Enter' || !(e.metaKey || e.ctrlKey) || !byId.has(value)) return
    e.preventDefault()
    onLineage(value)
    close(false)
  }

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent showCloseButton={false} className="top-[16%] w-[640px] translate-y-0 gap-0 overflow-hidden rounded-lg p-0 sm:max-w-[640px]">
        <DialogTitle className="sr-only">Search</DialogTitle>
        <DialogDescription className="sr-only">Search records by id or text, or run a command.</DialogDescription>
        <Command shouldFilter={false} value={value} onValueChange={setValue} onKeyDown={onKeyDown}>
          <CommandInput value={query} onValueChange={setQuery} placeholder="Search records or run a command" className="h-11 text-[14px]" />
          <CommandList ref={listRef} className="max-h-[min(440px,55vh)]">
            <CommandEmpty>{query.trim() ? 'No record or command matches.' : 'Nothing viewed yet.'}</CommandEmpty>
            {shown.length > 0 && (
              <CommandGroup heading={query.trim() ? `Records · ${shown.length}` : 'Recently viewed'}>
                {shown.map(r => <RecordRow key={r.id} record={r} query={query} onPick={() => pick(r.id)} />)}
              </CommandGroup>
            )}
            {shownCommands.length > 0 && (
              <CommandGroup heading="Commands">
                {shownCommands.map(c => (
                  <CommandItem key={c.label} value={`cmd:${c.label}`} onSelect={() => { close(false); c.run() }} className={ITEM}>
                    <span className="flex-1">{c.label}</span>
                    {c.keys && <Kbd>{c.keys}</Kbd>}
                  </CommandItem>
                ))}
              </CommandGroup>
            )}
          </CommandList>
        </Command>
        <div className="flex gap-4 border-t border-rule px-3 py-2 text-xs text-ink-3">
          <span><Kbd>↑</Kbd> <Kbd>↓</Kbd> move</span>
          <span><Kbd>Enter</Kbd> open</span>
          <span><Kbd>⌘</Kbd> <Kbd>Enter</Kbd> lineage</span>
          <span><Kbd>Esc</Kbd> close</span>
        </div>
      </DialogContent>
    </Dialog>
  )
}
