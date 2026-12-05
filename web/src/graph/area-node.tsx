import type { Node, NodeProps } from '@xyflow/react'
import { memo } from 'react'

export type AreaNode = Node<{ label: string; count: number }, 'area'>

// The label keeps a readable size on screen when the view is zoomed out: --zoom is set by ZoomVar.
const LABEL = { fontSize: 'min(calc(14px / var(--zoom, 1)), 34px)' }

export const AreaNodeView = memo(function AreaNodeView({ data, width, height }: NodeProps<AreaNode>) {
  return (
    // No fill: React Flow draws edges beneath nodes, and a fill would hide the routes across the box.
    <div className="rounded-[6px] border border-rule" style={{ width, height }}>
      <div className="flex items-baseline gap-2 px-3 pt-2 font-mono font-semibold text-ink-2" style={LABEL}>
        {data.label}
        <span className="font-normal text-ink-3">{data.count}</span>
      </div>
    </div>
  )
})
