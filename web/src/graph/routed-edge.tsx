import { MarkerType, type Edge, type EdgeMarker, type EdgeProps } from '@xyflow/react'
import { memo } from 'react'
import type { LinkKind } from '@/lib/model'
import { curvePath, midpoint, roundedPath } from './elk-input'
import type { Point } from './elk-layout'

export type RoutedEdge = Edge<{ kind: LinkKind; points: Point[]; curve?: 'h' | 'v'; dim: boolean; label: string | null }, 'routed'>

export const EDGE_STYLE: Record<LinkKind, { stroke: string; width: number; dash?: string }> = {
  sup: { stroke: 'var(--ink)', width: 1.5 },
  ans: { stroke: 'var(--question)', width: 1.5, dash: '6 4' },
  supp: { stroke: 'var(--ink-3)', width: 1 },
  dep: { stroke: 'var(--ink-3)', width: 1, dash: '1.5 3' },
}

/** Midpoint label of a hovered card's edge: read from the citing card, then from the cited one. */
export const EDGE_LABEL: Record<LinkKind, [string, string]> = {
  sup: ['supersedes', 'superseded by'], ans: ['answers', 'answered by'], supp: ['cites', 'cited by'], dep: ['depends on', 'needed by'],
}

// Only supersession is directional on the page; the other kinds read from the legend.
// React Flow draws markers inside its viewport, so PNG and SVG export keep the arrowhead.
export const marker = (kind: LinkKind): EdgeMarker | undefined =>
  kind === 'sup' ? { type: MarkerType.ArrowClosed, color: EDGE_STYLE.sup.stroke, width: 14, height: 14 } : undefined

// Drawn from ELK's bend points, not React Flow's handle coordinates, so the
// orthogonal routing ELK computed survives.
export const RoutedEdgeView = memo(function RoutedEdgeView({ id, data, markerEnd }: EdgeProps<RoutedEdge>) {
  if (!data || data.points.length < 2) return null
  const s = EDGE_STYLE[data.kind]
  const mid = data.label ? midpoint(data.points) : null
  return (
    <g opacity={data.dim ? 0.35 : 1} className="transition-opacity">
      <path
        id={id} d={data.curve ? curvePath(data.points, data.curve) : roundedPath(data.points)} fill="none" stroke={s.stroke} strokeWidth={s.width} strokeDasharray={s.dash}
        strokeLinecap={s.dash && s.width === 1 ? 'round' : undefined} markerEnd={markerEnd}
      />
      {mid && (
        <text
          x={mid.x} y={mid.y} textAnchor="middle" dominantBaseline="central" fontSize={12} fill="var(--ink-2)"
          stroke="var(--paper)" strokeWidth={5} paintOrder="stroke" className="pointer-events-none select-none"
        >
          {data.label}
        </text>
      )}
    </g>
  )
})
