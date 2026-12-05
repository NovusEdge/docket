import { PanelRightClose } from 'lucide-react'
import type { DocketRecord } from '@/lib/model'
import { isRetired } from '@/lib/model'
import { cn } from '@/lib/utils'
import { shortDate } from './card-format'
import { IdTag } from './record-node'

export const UNLINKED_WIDTH = 300

type Props = { records: DocketRecord[]; selected: string | null; open: boolean; onToggle(): void; onSelect(id: string): void }

export function UnlinkedList({ records, selected, open, onToggle, onSelect }: Props) {
  if (!records.length) return null
  const label = `${records.length} unlinked`
  if (!open) {
    return (
      <button
        type="button" onClick={onToggle}
        className="absolute right-0 top-3 z-10 rounded-l-[4px] border border-r-0 border-rule bg-paper px-3 py-1.5 text-ink-2 hover:bg-surface hover:text-ink"
      >
        {label}
      </button>
    )
  }
  return (
    <aside className="absolute inset-y-0 right-0 z-10 flex flex-col border-l border-rule bg-paper" style={{ width: UNLINKED_WIDTH }}>
      <div className="flex h-9 shrink-0 items-center justify-between border-b border-rule pl-3 pr-1.5 font-semibold">
        {label}
        <button type="button" title="Collapse" aria-label="Collapse unlinked records" onClick={onToggle} className="grid size-7 place-items-center rounded-[3px] text-ink-2 hover:bg-surface hover:text-ink">
          <PanelRightClose className="size-4" />
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto">
        {[...records].reverse().map(r => (
          <button
            key={r.id} type="button" onClick={() => onSelect(r.id)}
            className={cn(
              'grid h-[30px] w-full grid-cols-[5ch_minmax(0,1fr)_auto] items-center gap-2 px-3 text-left hover:bg-surface',
              selected === r.id && 'bg-surface shadow-[inset_0_0_0_1px_var(--ink)]',
            )}
          >
            <IdTag record={r} inverted={selected === r.id} className="justify-self-start" />
            <span className={cn('truncate', isRetired(r) ? 'text-ink-3' : 'text-ink')}>{r.text}</span>
            <span className="font-mono text-xs text-ink-3">{shortDate(r.ts)}</span>
          </button>
        ))}
      </div>
    </aside>
  )
}
