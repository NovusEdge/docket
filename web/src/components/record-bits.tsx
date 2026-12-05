import { Fragment } from 'react'
import { attentionMarks, isRetired, type Chip, type DocketRecord } from '@/lib/model'
import { cn } from '@/lib/utils'

const KIND_BADGE = {
  claim: 'border-transparent text-claim bg-claim-bg',
  decision: 'border-rule text-decision bg-decision-bg',
  question: 'border-transparent text-question bg-question-bg',
} as const

export function IdBadge({ record, inverted, className }: { record: DocketRecord; inverted?: boolean; className?: string }) {
  return (
    <span
      className={cn(
        'shrink-0 rounded-sm border px-1.5 font-mono text-xs font-semibold',
        KIND_BADGE[record.kind],
        isRetired(record) && 'border-rule bg-transparent text-ink-3 line-through',
        inverted && 'border-ink bg-ink text-paper',
        className,
      )}
    >
      {record.id}
    </span>
  )
}

export function ProblemBadges({ record }: { record: DocketRecord }) {
  return attentionMarks(record).map(p => (
    <span key={p} className="shrink-0 whitespace-nowrap rounded-sm bg-attn-bg px-1.5 text-xs text-attn">{p}</span>
  ))
}

/** `text` with every case-insensitive occurrence of `needle` (already lower-cased) in a <mark>. */
export function Highlight({ text, needle }: { text: string; needle: string }) {
  if (!needle) return text
  const lower = text.toLowerCase()
  const parts: React.ReactNode[] = []
  let at = 0
  for (let i = lower.indexOf(needle); i >= 0; i = lower.indexOf(needle, at)) {
    parts.push(text.slice(at, i), <mark key={i} className="rounded-[2px] bg-attn-bg text-inherit">{text.slice(i, i + needle.length)}</mark>)
    at = i + needle.length
  }
  parts.push(text.slice(at))
  return parts.map((p, i) => <Fragment key={i}>{p}</Fragment>)
}

/** Relation text for a timeline row. Supersession and answer targets jump; counts are plain text. */
export function RelationText({ chips, onJump }: { chips: Chip[]; onJump(id: string): void }) {
  return chips.map(c => c.kind === 'count' ? (
    <span key={c.label} className="shrink-0 whitespace-nowrap">{c.label}</span>
  ) : (
    <button
      key={c.label} tabIndex={-1} onClick={e => { e.stopPropagation(); onJump(c.target) }}
      className="shrink-0 cursor-pointer whitespace-nowrap hover:text-ink hover:underline underline-offset-2"
    >
      {c.label}
    </button>
  ))
}
