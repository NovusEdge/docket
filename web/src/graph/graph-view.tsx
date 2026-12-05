import { Background, Controls, MiniMap, ReactFlow, ReactFlowProvider, useReactFlow } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { ArrowDown, ArrowRight } from 'lucide-react'
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type RefObject } from 'react'
import type { ExportFn, ViewProps } from '@/App'
import { Button } from '@/components/ui/button'
import { neighbours, otherEnd } from '@/lib/model'
import type { ThemeChoice } from '@/lib/theme'
import { cn } from '@/lib/utils'
import { CARD, edgeId, graphInput, newestComponent, roundAspect, signature, type GraphInput } from './elk-input'
import { runLayout, type Layout } from './elk-layout'
import { exportGraph } from './export'
import { RecordNodeView, type RecordNode } from './record-node'
import { marker, RoutedEdgeView, type RoutedEdge } from './routed-edge'
import { UnlinkedList } from './unlinked-list'

const nodeTypes = { record: RecordNodeView }
const edgeTypes = { routed: RoutedEdgeView }

type GraphProps = ViewProps & {
  exportRef: RefObject<ExportFn | null>
  colorMode: ThemeChoice
  onDir(dir: 'RIGHT' | 'DOWN'): void
}

export function GraphView(props: GraphProps) {
  return (
    <ReactFlowProvider>
      <Graph {...props} />
    </ReactFlowProvider>
  )
}

function Graph({ ix, rows, state, fresh, filter, onSelect, exportRef, colorMode, onDir }: GraphProps) {
  const flow = useReactFlow()
  const box = useRef<HTMLDivElement>(null)
  const [laid, setLaid] = useState<{ sig: string; layout: Layout; input: GraphInput } | null>(null)
  const [hover, setHover] = useState<string | null>(null)
  // The view key the viewport was last opened for; a relayout under the same
  // key (a poll that added a record) keeps the reader's pan and zoom.
  const opened = useRef<string | null>(null)
  // Measured once: a later resize (the detail panel opening) must not relayout under the reader.
  const [aspect, setAspect] = useState<number | null>(null)
  useLayoutEffect(() => {
    const { width, height } = box.current!.getBoundingClientRect()
    setAspect(roundAspect(width, height))
  }, [])
  const dir = state.dir
  const viewKey = `${dir}|${state.lineage ?? ''}`
  const input = useMemo(() => graphInput(ix, rows, state.lineage), [ix, rows, state.lineage])
  const sig = signature(input, dir, aspect ?? 0)

  // Keyed on sig alone: it covers input and dir, and text-only polls leave it unchanged.
  useEffect(() => {
    if (aspect === null || laid?.sig === sig) return
    let stale = false
    runLayout(input, dir, aspect).then(layout => {
      if (!stale) setLaid({ sig, layout, input })
    })
    return () => { stale = true }
  }, [sig, aspect])

  // The viewport comes from ELK's bounds and the container size, not fitView,
  // which sees no nodes until React Flow has rendered them.
  useEffect(() => {
    if (!laid || opened.current === viewKey || laid.sig !== sig || !box.current) return
    opened.current = viewKey
    if (state.lineage) {
      const { width, height } = box.current.getBoundingClientRect()
      const pad = 48
      const zoom = Math.min(1, (width - pad * 2) / laid.layout.width, (height - pad * 2) / laid.layout.height)
      flow.setViewport({ x: (width - laid.layout.width * zoom) / 2, y: (height - laid.layout.height * zoom) / 2, zoom })
      return
    }
    const { width, height } = box.current.getBoundingClientRect()
    const selected = state.selected ? laid.layout.pos.get(state.selected) : undefined
    if (selected) {
      flow.setViewport({ x: width / 2 - (selected.x + CARD.w / 2), y: height / 2 - (selected.y + CARD.h / 2), zoom: 1 })
      return
    }
    // The newest component opens readable; fitting the whole ledger would shrink the text to nothing.
    const newest = [...newestComponent(laid.input)].map(id => laid.layout.pos.get(id)).filter(p => p !== undefined)
    if (!newest.length) return
    const pad = 24
    const left = Math.min(...newest.map(p => p.x))
    const top = Math.min(...newest.map(p => p.y))
    const w = Math.max(...newest.map(p => p.x)) + CARD.w - left
    const h = Math.max(...newest.map(p => p.y)) + CARD.h - top
    const zoom = Math.max(0.5, Math.min(1, (width - pad * 2) / w, (height - pad * 2) / h))
    flow.setViewport({ x: pad - left * zoom + Math.max(0, (width - pad * 2 - w * zoom) / 2), y: pad - top * zoom + Math.max(0, (height - pad * 2 - h * zoom) / 2), zoom })
  }, [laid, viewKey, sig, state.lineage, state.selected, flow])

  useEffect(() => {
    exportRef.current = f => { if (laid) void exportGraph(f, laid.layout) }
    return () => { exportRef.current = null }
  }, [exportRef, laid])

  // Only a new selection recentres; a relayout from a poll must not.
  useEffect(() => {
    const p = state.selected && !state.lineage ? laid?.layout.pos.get(state.selected) : undefined
    if (p) void flow.setCenter(p.x + CARD.w / 2, p.y + CARD.h / 2, { zoom: flow.getZoom(), duration: 250 })
  }, [state.selected])

  // In a lineage every card is already related, so only hovering dims.
  const focus = hover ?? (state.lineage ? null : state.selected)
  const near = useMemo(() => (focus ? new Set([focus, ...neighbours(ix, focus).map(l => otherEnd(l, focus))]) : null), [ix, focus])
  const t = filter.trim().toLowerCase()

  const nodes = useMemo<RecordNode[]>(() => {
    if (!laid) return []
    return laid.input.nodes.filter(r => laid.layout.pos.has(r.id)).map(r => ({
      id: r.id,
      type: 'record',
      position: laid.layout.pos.get(r.id)!,
      width: CARD.w,
      height: CARD.h,
      draggable: false,
      data: {
        record: ix.byId.get(r.id) ?? r,
        selected: state.selected === r.id,
        fresh: fresh.has(r.id),
        dim: (!!near && !near.has(r.id)) || (!!t && !(r.id.includes(t) || r.text.toLowerCase().includes(t))),
      },
    }))
  }, [laid, ix, state.selected, fresh, near, t])

  const edges = useMemo<RoutedEdge[]>(() => {
    if (!laid) return []
    return laid.input.links.map(l => ({
      id: edgeId(l),
      source: l.to,
      target: l.from,
      type: 'routed',
      markerEnd: marker(l.kind),
      data: { kind: l.kind, points: laid.layout.points.get(edgeId(l)) ?? [], dim: !!focus && l.from !== focus && l.to !== focus },
    }))
  }, [laid, focus])

  return (
    <div ref={box} className="absolute inset-0">
      <ReactFlow
        nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes} colorMode={colorMode}
        nodesConnectable={false} elementsSelectable={false} minZoom={0.15} maxZoom={2.5} panOnScroll
        proOptions={{ hideAttribution: true }}
        onNodeClick={(_, n) => onSelect(n.id)}
        onNodeMouseEnter={(_, n) => setHover(n.id)}
        onNodeMouseLeave={() => setHover(null)}
      >
        <Background gap={20} size={1} />
        <Controls showInteractive={false} position="bottom-left" />
        <MiniMap pannable zoomable position="bottom-right" nodeColor={n => `var(--${(n as RecordNode).data.record.kind})`} />
      </ReactFlow>
      <div className="absolute bottom-[136px] left-[15px] z-10 flex flex-col overflow-hidden rounded-md border bg-background shadow-sm">
        {(['RIGHT', 'DOWN'] as const).map(d => (
          <Button
            key={d} variant="ghost" size="icon" className={cn('rounded-none', dir === d && 'bg-muted')}
            title={d === 'RIGHT' ? 'Left to right' : 'Top to bottom'} onClick={() => onDir(d)}
          >
            {d === 'RIGHT' ? <ArrowRight /> : <ArrowDown />}
          </Button>
        ))}
      </div>
      {!state.lineage && <UnlinkedList records={input.unlinked} onSelect={onSelect} />}
      {laid?.sig !== sig && (
        <div className="absolute left-1/2 top-2/5 z-10 -translate-x-1/2 rounded-md border bg-background px-4 py-2.5 text-muted-foreground shadow-md">Laying out…</div>
      )}
    </div>
  )
}
