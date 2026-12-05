import { MiniMap, ReactFlow, ReactFlowProvider, useReactFlow, useStore } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type RefObject } from 'react'
import type { ExportFn, ViewProps } from '@/App'
import { neighbours, otherEnd } from '@/lib/model'
import type { Arrangement } from '@/lib/url-state'
import type { ThemeChoice } from '@/lib/theme'
import { drawnInput } from './arrange'
import { AXIS_HEIGHT } from './date-axis'
import { DateAxis } from './date-axis'
import { detailLevel } from './card-format'
import { CARD, edgeId, graphInput, newestComponent, roundAspect, signature, type GraphInput } from './elk-input'
import { runLayout, type Layout } from './elk-layout'
import { exportGraph } from './export'
import { GraphToolbar } from './graph-toolbar'
import { AreaNodeView, type AreaNode } from './area-node'
import { RecordNodeView, type RecordNode } from './record-node'
import { EDGE_LABEL, marker, RoutedEdgeView, type RoutedEdge } from './routed-edge'
import { UNLINKED_WIDTH, UnlinkedList } from './unlinked-list'

const nodeTypes = { record: RecordNodeView, area: AreaNodeView }
const edgeTypes = { routed: RoutedEdgeView }
const KIND_COLOR = { claim: 'var(--claim)', decision: 'var(--ink-3)', question: 'var(--question)' } as const
// React Flow reads its own variables before it falls back to the theme.
const CANVAS = { '--xy-background-color': 'var(--paper)', '--xy-minimap-background-color': 'var(--paper)', '--xy-minimap-mask-background-color': 'color-mix(in oklab, var(--ink) 8%, transparent)' } as CSSProperties

type GraphProps = ViewProps & {
  exportRef: RefObject<ExportFn | null>
  colorMode: ThemeChoice
  onDir(dir: 'RIGHT' | 'DOWN'): void
  onArr(arr: Arrangement): void
}

export function GraphView(props: GraphProps) {
  return (
    <ReactFlowProvider>
      <Graph {...props} />
    </ReactFlowProvider>
  )
}

function Graph({ ix, rows, state, fresh, filter, onSelect, exportRef, colorMode, onDir, onArr }: GraphProps) {
  const flow = useReactFlow()
  const box = useRef<HTMLDivElement>(null)
  const [laid, setLaid] = useState<{ sig: string; layout: Layout; input: GraphInput } | null>(null)
  const [exporting, setExporting] = useState(false)
  const [hover, setHover] = useState<string | null>(null)
  // The view key the viewport was last opened for; a relayout under the same
  // key (a poll that added a record) keeps the reader's pan and zoom.
  const opened = useRef<string | null>(null)
  // The selection the viewport was last centred on, so a relayout that lands after a selection still centres it.
  const centred = useRef<string | null>(null)
  const [size, setSize] = useState({ w: 0, h: 0 })
  useLayoutEffect(() => {
    const watch = new ResizeObserver(([e]) => setSize({ w: e.contentRect.width, h: e.contentRect.height }))
    watch.observe(box.current!)
    return () => watch.disconnect()
  }, [])
  const dir = state.dir
  // A lineage is a chain, which only Flow draws.
  const arr: Arrangement = state.lineage ? 'flow' : state.arr
  const all = useMemo(() => graphInput(ix, rows, state.lineage), [ix, rows, state.lineage])
  // Open when the canvas keeps a usable width beside the column; decided once so selecting a record (which narrows the canvas) does not toggle it.
  const [columnOpen, setColumnOpen] = useState<boolean | null>(null)
  // The aspect ratio is fixed at the first measurement, so a later resize (the detail panel opening) does not relayout
  // under the reader. It describes the visible width, which the open column takes 300 px from.
  const [aspect, setAspect] = useState<number | null>(null)
  if (columnOpen === null && size.w > 0) {
    const open = size.w - UNLINKED_WIDTH >= 640
    setColumnOpen(open)
    setAspect(roundAspect(size.w - (open && all.unlinked.length ? UNLINKED_WIDTH : 0), size.h))
  }
  const { input, root } = useMemo(() => drawnInput(all, arr, state.selected), [all, arr, state.selected])
  const viewKey = `${arr}|${dir}|${state.lineage ?? ''}|${root ?? ''}`
  const sig = signature(input, dir, aspect ?? 0, arr, root)

  // Keyed on sig alone: it covers input and dir, and text-only polls leave it unchanged.
  useEffect(() => {
    if (aspect === null || laid?.sig === sig) return
    let stale = false
    runLayout(input, { arr, dir, aspect, root }).then(layout => {
      if (!stale) setLaid({ sig, layout, input })
    })
    return () => { stale = true }
  }, [sig, aspect])

  // The viewport comes from ELK's bounds and the container size, not fitView,
  // which sees no nodes until React Flow has rendered them.
  useEffect(() => {
    if (!laid || opened.current === viewKey || laid.sig !== sig || !box.current) return
    opened.current = viewKey
    centred.current = state.selected
    if (state.lineage || arr === 'radial') {
      const { width, height } = box.current.getBoundingClientRect()
      const pad = 48
      const zoom = Math.min(1, (width - pad * 2) / laid.layout.width, (height - pad * 2) / laid.layout.height)
      flow.setViewport({ x: (width - laid.layout.width * zoom) / 2, y: (height - laid.layout.height * zoom) / 2, zoom })
      return
    }
    const { width, height } = box.current.getBoundingClientRect()
    const selected = state.selected ? laid.layout.pos.get(state.selected) : undefined
    if (selected) {
      const free = width - (columnOpen && laid.input.unlinked.length ? UNLINKED_WIDTH : 0)
      flow.setViewport({ x: free / 2 - (selected.x + CARD.w / 2), y: height / 2 - (selected.y + CARD.h / 2), zoom: 1 })
      return
    }
    if (arr === 'chrono') {
      // Time runs rightwards, so the newest end is the one worth opening on.
      const free = width - (columnOpen && laid.input.unlinked.length ? UNLINKED_WIDTH : 0)
      flow.setViewport({ x: free - 24 - laid.layout.width * 0.5, y: AXIS_HEIGHT - 20 + 8, zoom: 0.5 })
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
    flow.setViewport({ x: pad - left * zoom, y: pad - top * zoom, zoom })
  }, [laid, viewKey, sig, state.lineage, state.selected, flow])

  useEffect(() => {
    exportRef.current = f => { void onExport(f) }
    return () => { exportRef.current = null }
  }, [exportRef, laid])

  // Only a new selection recentres; a relayout from a poll must not. A selection that un-hides records relays out
  // first, so this also runs when the layout lands.
  useEffect(() => {
    if (!laid || laid.sig !== sig || state.lineage || centred.current === state.selected) return
    centred.current = state.selected
    const p = state.selected && arr !== 'radial' ? laid.layout.pos.get(state.selected) : undefined
    if (p) void flow.setCenter(p.x + CARD.w / 2, p.y + CARD.h / 2, { zoom: flow.getZoom(), duration: 250 })
  }, [state.selected, laid, sig])

  // The export snapshots the DOM, so cards must be at full detail whatever the zoom is.
  const onExport = async (format: 'png' | 'svg') => {
    if (!laid) return
    setExporting(true)
    await new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))
    await exportGraph(format, laid.layout).finally(() => setExporting(false))
  }

  // In a lineage every card is already related, so only hovering dims.
  const focus = hover ?? (state.lineage ? null : state.selected)
  const near = useMemo(() => (focus ? new Set([focus, ...neighbours(ix, focus).map(l => otherEnd(l, focus))]) : null), [ix, focus])
  const showMap = !state.lineage && !!laid && (laid.layout.width > size.w * 2 || laid.layout.height > size.h * 2)
  // The selector returns the level, so cards re-render when a threshold is crossed, not on every zoom frame.
  const zoomLevel = useStore(st => detailLevel(st.transform[2]))
  const level = exporting ? 'full' : zoomLevel
  const t = filter.trim().toLowerCase()

  const nodes = useMemo<(RecordNode | AreaNode)[]>(() => {
    if (!laid) return []
    // A parent must precede its children in the list.
    const boxes: AreaNode[] = (laid.layout.groups ?? []).map(g => ({
      id: g.id, type: 'area', position: { x: g.x, y: g.y }, width: g.width, height: g.height,
      draggable: false, selectable: false, focusable: false, zIndex: -1, data: { label: g.label, count: g.count },
    }))
    const origin = new Map(boxes.map(b => [b.id, b.position]))
    const cards: RecordNode[] = laid.input.nodes.filter(r => laid.layout.pos.has(r.id)).map(r => {
      const abs = laid.layout.pos.get(r.id)!
      const parentId = laid.layout.parentOf?.get(r.id)
      const at = parentId ? origin.get(parentId)! : { x: 0, y: 0 }
      return {
        id: r.id,
        type: 'record',
        ...(parentId && { parentId }),
        position: { x: abs.x - at.x, y: abs.y - at.y },
        width: CARD.w,
        height: CARD.h,
        draggable: false,
        data: {
          record: ix.byId.get(r.id) ?? r,
          selected: state.selected === r.id,
          fresh: fresh.has(r.id),
          level,
          dim: (!!near && !near.has(r.id)) || (!!t && !(r.id.includes(t) || r.text.toLowerCase().includes(t))),
        },
      }
    })
    return [...boxes, ...cards]
  }, [laid, ix, state.selected, fresh, near, t, level])

  const edges = useMemo<RoutedEdge[]>(() => {
    if (!laid) return []
    return laid.input.links.map(l => ({
      id: edgeId(l),
      source: l.to,
      target: l.from,
      type: 'routed',
      markerEnd: marker(l.kind),
      data: {
        kind: l.kind,
        points: laid.layout.points.get(edgeId(l)) ?? [],
        curve: laid.layout.curves?.get(edgeId(l)),
        dim: !!focus && l.from !== focus && l.to !== focus,
        label: hover === l.from ? EDGE_LABEL[l.kind][0] : hover === l.to ? EDGE_LABEL[l.kind][1] : null,
      },
    }))
  }, [laid, focus, hover])

  return (
    <div ref={box} className="absolute inset-0">
      <ReactFlow
        nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes} colorMode={colorMode}
        nodesConnectable={false} elementsSelectable={false} minZoom={0.15} maxZoom={2.5} panOnScroll
        proOptions={{ hideAttribution: true }} style={CANVAS}
        onNodeClick={(_, n) => onSelect(n.id)}
        onNodeMouseEnter={(_, n) => setHover(n.id)}
        onNodeMouseLeave={() => setHover(null)}
      >
        <ZoomVar target={box} />
        {laid?.layout.axis && <DateAxis axis={laid.layout.axis} />}
        {showMap && <MiniMap pannable zoomable position="bottom-right" style={{ marginRight: columnOpen && input.unlinked.length ? UNLINKED_WIDTH + 15 : 15 }} nodeColor={n => (n.type === 'area' ? 'transparent' : KIND_COLOR[(n as RecordNode).data.record.kind])} />}
      </ReactFlow>
      <GraphToolbar dir={dir} onDir={onDir} arr={arr} onArr={onArr} locked={!!state.lineage} onExport={onExport} status={laid ? (arr === 'radial' && root ? `Radial \u00b7 ${root} \u00b7 ${input.nodes.length} records` : null) : `Laying out ${input.nodes.length} records`} />
      {!state.lineage && <UnlinkedList records={input.unlinked} selected={state.selected} open={!!columnOpen} onToggle={() => setColumnOpen(!columnOpen)} onSelect={onSelect} />}
    </div>
  )
}

// Writes the viewport scale to a CSS variable so zoomed-out cards can size text without re-rendering.
function ZoomVar({ target }: { target: RefObject<HTMLDivElement | null> }) {
  const zoom = useStore(st => st.transform[2])
  useLayoutEffect(() => { target.current?.style.setProperty('--zoom', String(zoom)) }, [zoom, target])
  return null
}
