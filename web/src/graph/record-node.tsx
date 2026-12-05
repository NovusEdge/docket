import { Handle, Position, type Node, type NodeProps } from '@xyflow/react'
import { memo } from 'react'
import { attentionMarks, isRetired, type DocketRecord } from '@/lib/model'
import { cn } from '@/lib/utils'
import { shortDate, type DetailLevel } from './card-format'
import { CARD } from './elk-input'

export type RecordNode = Node<{ record: DocketRecord; dim: boolean; selected: boolean; fresh: boolean; level: DetailLevel }, 'record'>

export const KIND_TAG = {
  claim: 'border-transparent bg-claim-bg text-claim',
  decision: 'border-rule text-ink',
  question: 'border-transparent bg-question-bg text-question',
} as const

export function IdTag({ record, inverted, className }: { record: DocketRecord; inverted?: boolean; className?: string }) {
  return (
    <span
      className={cn(
        'shrink-0 rounded-[3px] border px-1.5 font-mono text-xs font-semibold',
        KIND_TAG[record.kind],
        isRetired(record) && 'border-rule bg-transparent text-ink-3 line-through',
        inverted && 'border-ink bg-ink text-paper no-underline',
        className,
      )}
    >
      {record.id}
    </span>
  )
}

const TINT = { claim: 'bg-claim-bg text-claim', decision: 'bg-surface text-ink', question: 'bg-question-bg text-question' } as const

// Zoomed out, text keeps a fixed size on screen: --zoom is the viewport scale, set by ZoomVar.
const onScreen = (px: number, max: number) => ({ fontSize: `min(calc(${px}px / var(--zoom, 1)), ${max}px)` })

export const RecordNodeView = memo(function RecordNodeView({ data }: NodeProps<RecordNode>) {
  const r = data.record
  const marks = attentionMarks(r)
  const tile = data.level === 'tile'
  const line = data.level === 'line'
  return (
    <div
      className={cn(
        'flex cursor-pointer flex-col gap-1 rounded-[4px] border border-rule bg-paper px-2.5 py-2 transition-opacity hover:border-ink-3',
        isRetired(r) && 'border-dashed',
        data.dim && 'opacity-35',
        data.fresh && 'border-ink bg-surface',
        data.selected && 'border-ink outline outline-1 -outline-offset-1 outline-ink',
        tile && cn('items-center justify-center font-mono font-semibold', TINT[r.kind], marks.length > 0 && 'border-attn', isRetired(r) && 'text-ink-3'),
        line && 'justify-center gap-0.5 leading-tight',
      )}
      style={{ width: CARD.w, height: CARD.h, ...(tile && onScreen(12, 44)) }}
    >
      {/* React Flow drops edges between nodes that have no handles; these stay invisible. */}
      <Handle type="target" position={Position.Left} className="!opacity-0" isConnectable={false} />
      <Handle type="source" position={Position.Right} className="!opacity-0" isConnectable={false} />
      {tile ? r.id : line ? (
        <>
          <div className={cn('font-mono font-semibold', isRetired(r) && 'text-ink-3 line-through')} style={onScreen(12, 30)}>{r.id}</div>
          <div className={cn('truncate', isRetired(r) ? 'text-ink-3' : 'text-ink')} style={onScreen(12, 30)}>{r.text}</div>
        </>
      ) : (
        <>
          <div className="flex h-5 shrink-0 items-center gap-2">
            <IdTag record={r} inverted={data.selected} />
            <span className="font-mono text-xs text-ink-3">{shortDate(r.ts)}</span>
            <div className="flex-1" />
            {marks.map(m => (
              <span key={m} className="shrink-0 whitespace-nowrap rounded-[3px] bg-attn-bg px-1.5 text-xs text-attn">{m}</span>
            ))}
          </div>
          <div className={cn('line-clamp-3 text-[12.5px] leading-4', isRetired(r) ? 'text-ink-3' : 'text-ink')}>{r.text}</div>
        </>
      )}
    </div>
  )
})
