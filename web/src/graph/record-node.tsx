import { Handle, Position, type Node, type NodeProps } from '@xyflow/react'
import { memo } from 'react'
import { isRetired, type DocketRecord } from '@/lib/model'
import { cn } from '@/lib/utils'
import { marksOf, shortDate } from './card-format'
import { CARD } from './elk-input'

export type RecordNode = Node<{ record: DocketRecord; dim: boolean; selected: boolean; fresh: boolean }, 'record'>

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

export const RecordNodeView = memo(function RecordNodeView({ data }: NodeProps<RecordNode>) {
  const r = data.record
  const marks = marksOf(r)
  return (
    <div
      className={cn(
        'flex cursor-pointer flex-col gap-1 rounded-[4px] border border-rule bg-paper px-2.5 py-2 transition-opacity hover:border-ink-3',
        isRetired(r) && 'border-dashed',
        data.dim && 'opacity-35',
        data.fresh && 'border-ink bg-surface',
        data.selected && 'border-ink outline outline-1 -outline-offset-1 outline-ink',
      )}
      style={{ width: CARD.w, height: CARD.h }}
    >
      {/* React Flow drops edges between nodes that have no handles; these stay invisible. */}
      <Handle type="target" position={Position.Left} className="!opacity-0" isConnectable={false} />
      <Handle type="source" position={Position.Right} className="!opacity-0" isConnectable={false} />
      <div className="flex h-5 shrink-0 items-center gap-2">
        <IdTag record={r} inverted={data.selected} />
        <span className="font-mono text-xs text-ink-3">{shortDate(r.ts)}</span>
        <div className="flex-1" />
        {marks.map(m => (
          <span key={m} className="shrink-0 whitespace-nowrap rounded-[3px] bg-attn-bg px-1.5 text-xs text-attn">{m}</span>
        ))}
      </div>
      <div className={cn('line-clamp-3 text-[12.5px] leading-4', isRetired(r) ? 'text-ink-3' : 'text-ink')}>{r.text}</div>
    </div>
  )
})
