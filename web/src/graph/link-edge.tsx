import { EdgeLabelRenderer, type Edge, type EdgeProps } from '@xyflow/react'
import { memo } from 'react'
import type { LinkKind } from '@/lib/model'
import { useMark } from './hover'
import type { Pt } from './layout'

export type LinkEdge = Edge<{ d: string; mid: Pt; kind: LinkKind; label: string; touchesRoot: boolean }, 'link'>

// Drawn from the layout's own endpoints; React Flow's handle coordinates would undo the card-border exits.
export const LinkEdgeView = memo(function LinkEdgeView({ id, data }: EdgeProps<LinkEdge>) {
  const mark = useMark(`e:${id}`)
  if (!data) return null
  const flowing = mark === '' ? data.touchesRoot : mark !== 'dim'
  return (
    <g className={mark ? `link is-${mark}` : 'link'}>
      <path d={data.d} className="link-hit" />
      <path d={data.d} className={`link-line k-${data.kind}`} markerEnd="url(#link-arrow)" />
      {flowing && <path d={data.d} className={`link-flow k-${data.kind}`} />}
      {mark === 'hot' && (
        <EdgeLabelRenderer>
          <div className="link-tip" style={{ transform: `translate(-50%, -130%) translate(${data.mid.x}px, ${data.mid.y}px)` }}>{data.label}</div>
        </EdgeLabelRenderer>
      )}
    </g>
  )
})
