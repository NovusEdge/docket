import { ArrowDown, ArrowUp } from 'lucide-react'
import { chipsFor, isRetired, problemsOf, type DocketRecord, type LedgerIndex } from '@/lib/model'
import { cn } from '@/lib/utils'

const KIND_BADGE = {
  claim: 'border-transparent text-claim bg-claim-bg',
  decision: 'border-rule text-decision bg-decision-bg',
  question: 'border-transparent text-question bg-question-bg',
} as const

export function IdBadge({ record, className }: { record: DocketRecord; className?: string }) {
  return (
    <span className={cn('shrink-0 rounded-sm border px-1.5 font-mono text-xs font-semibold', KIND_BADGE[record.kind], isRetired(record) && 'border-rule bg-transparent text-ink-3 line-through', className)}>
      {record.id}
    </span>
  )
}

export function ProblemBadges({ record }: { record: DocketRecord }) {
  return problemsOf(record).map(p => (
    <span key={p} className="shrink-0 whitespace-nowrap rounded-sm bg-attn-bg px-1.5 text-xs text-attn">{p}</span>
  ))
}

const CHIP = 'inline-flex shrink-0 cursor-pointer items-center gap-1 whitespace-nowrap rounded-sm border border-transparent px-1.5 font-mono text-xs hover:border-ink-3'

export function LinkChips({ ix, id, onJump, onLineage }: { ix: LedgerIndex; id: string; onJump(id: string): void; onLineage(id: string): void }) {
  return chipsFor(ix, id).map(c => {
    if (c.kind === 'count') {
      return (
        <button key={c.label} className={cn(CHIP, 'bg-surface text-ink-3')} onClick={e => { e.stopPropagation(); onLineage(id) }}>
          {c.label}
        </button>
      )
    }
    const Arrow = c.dir === 'up' ? ArrowUp : ArrowDown
    return (
      <button key={c.label} className={cn(CHIP, c.kind === 'sup' ? 'bg-surface text-ink-2' : 'bg-question-bg text-question')} onClick={e => { e.stopPropagation(); onJump(c.target) }}>
        <Arrow className="size-3" />
        {c.label}
      </button>
    )
  })
}
