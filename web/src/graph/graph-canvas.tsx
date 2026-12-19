import { Background, BackgroundVariant, Panel, ReactFlow, useReactFlow, useStore, type FitViewOptions, type Node, type NodeProps } from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type CSSProperties, type RefObject } from 'react'
import type { ExportFn } from '@/App'
import { Button } from '@/components/ui/button'
import type { DocketRecord, LedgerIndex } from '@/lib/model'
import type { ThemeChoice } from '@/lib/theme'
import { exportGraph } from './export'
import { HoverContext, HoverStore, litBy } from './hover'
import { CARD, DEFAULT_FORCES, HOPS_ALL, HOPS_LEDGER, hoodKey, layoutBounds, linkId, linkPath, neighbourhood, wholeLedger, type Forces, type LayoutName, type Route } from './layout'
import { LinkEdgeView, type LinkEdge } from './link-edge'
import { FullDetail, RecordCardView, type RecordCard } from './record-card'
import { useLayout } from './use-layout'
import './graph.css'

type RingNode = Node<{ r: number }, 'ring'>
const RingNodeView = ({ data }: NodeProps<RingNode>) => (
  <svg width={data.r * 2} height={data.r * 2} className="graph-ring"><circle cx={data.r} cy={data.r} r={data.r - 1} /></svg>
)

const nodeTypes = { record: RecordCardView, ring: RingNodeView }
const edgeTypes = { link: LinkEdgeView }
// React Flow reads its own variable before it falls back to the theme.
const CANVAS = { '--xy-background-color': 'var(--paper)' } as CSSProperties
// Read from the ground's side: "c9 supports d62".
const RELATION = { supp: 'supports', dep: 'is required by', sup: 'is replaced by', ans: 'is answered by' } as const

// The drawer overlays the canvas, so fitting reserves its width on the right and the toolbar's height on top.
export const fitOptions = (drawerOpen: boolean): FitViewOptions => ({
  // The bottom leaves room for the unlinked-records chip.
  padding: { top: '84px', bottom: '72px', left: '40px', right: drawerOpen ? '440px' : '40px' },
  maxZoom: 1,
  duration: 250,
})

export interface GraphCanvasProps {
  ix: LedgerIndex
  /** Records the filters leave; the graph walks only through these, plus the root. */
  rows: DocketRecord[]
  root: string
  hops: number
  layout: LayoutName
  forces: Forces
  route: Route
  fresh: Set<string>
  drawerOpen: boolean
  colorMode: ThemeChoice
  exportRef: RefObject<ExportFn | null>
  onSelect(id: string): void
  onShowUnlinked(): void
  /** Ids matching the search box; they stay bright and the rest fade. Null when nothing is typed. */
  matches: Set<string> | null
}

export function GraphCanvas({ ix, rows, root, hops, layout, forces, route, fresh, drawerOpen, colorMode, exportRef, onSelect, onShowUnlinked, matches }: GraphCanvasProps) {
  const flow = useReactFlow()
  const box = useRef<HTMLDivElement>(null)
  const [exporting, setExporting] = useState(false)
  const hover = useMemo(() => new HoverStore(), [])
  useEffect(() => hover.search(matches && [...matches].map(id => `n:${id}`)), [hover, matches])
  const visible = useMemo(() => new Set(rows.map(r => r.id)), [rows])
  const computed = useMemo(
    () => (hops === HOPS_LEDGER ? wholeLedger(ix, root, rows.map(r => r.id), id => visible.has(id)) : neighbourhood(ix, root, hops, id => visible.has(id))),
    [ix, root, hops, rows, visible],
  )
  // Every poll that changes the ledger rebuilds the index. The neighbourhood keeps its identity while
  // its records and links stay the same, so the worker is not asked to lay it out again.
  const key = hoodKey(computed)
  const hood = useMemo(() => computed, [key])
  const placed = useLayout(hood, layout, layout === 'organic' ? forces : DEFAULT_FORCES)

  const nodes = useMemo<(RecordCard | RingNode)[]>(() => {
    if (!placed) return []
    const rings = placed.laid.rings.map((r, i): RingNode => ({
      id: `ring${i}`, type: 'ring', position: { x: -r, y: -r }, draggable: false, selectable: false, zIndex: -1, style: { pointerEvents: 'none' }, data: { r },
    }))
    const cards = placed.hood.ids.flatMap((id): RecordCard[] => {
      const record = ix.byId.get(id)
      const c = placed.laid.centers.get(id)
      if (!record || !c) return []
      return [{
        id, type: 'record', position: { x: c.x - CARD.w / 2, y: c.y - CARD.h / 2 }, width: CARD.w, height: CARD.h, draggable: false,
        data: { record, root: id === placed.hood.root, fresh: fresh.has(id) },
      }]
    })
    return [...rings, ...cards]
  }, [placed, ix, fresh])

  const edges = useMemo<LinkEdge[]>(() => {
    if (!placed) return []
    const { hood: h, laid } = placed
    return h.links.map(l => {
      const { d, mid } = linkPath(laid.centers.get(l.to)!, laid.centers.get(l.from)!, route)
      return {
        id: linkId(l), source: l.to, target: l.from, type: 'link',
        data: { d, mid, kind: l.kind, label: `${l.to} ${RELATION[l.kind]} ${l.from}`, touchesRoot: l.from === h.root || l.to === h.root },
      }
    })
  }, [placed, route])

  // A hover names elements of the old layout; drop it when the layout changes under the pointer.
  useEffect(() => hover.set(null, []), [edges, hover])

  // Refit when the centre, hops, layout or drawer change, never on a poll, so the reader's view stays put.
  const fitted = useRef<string | null>(null)
  useEffect(() => {
    if (!placed) return
    const h = placed.hood
    const want = `${h.root}|${h.hops}|${placed.layout}|${drawerOpen}`
    if (fitted.current === want) return
    fitted.current = want
    // Opens on the selection and its direct links; the whole neighbourhood at once is too small to read.
    // All and Ledger were asked for as an overview, so they frame everything.
    const near = h.hops >= HOPS_ALL ? undefined : h.ids.filter(id => id === h.root || h.dist.get(id) === 1).map(id => ({ id }))
    // fitView measures rendered nodes, which exist only after this commit has painted.
    requestAnimationFrame(() => void flow.fitView({ ...fitOptions(drawerOpen), nodes: near }))
  }, [placed, drawerOpen, flow])

  useEffect(() => {
    exportRef.current = format => {
      if (!placed) return
      setExporting(true)
      // Two frames: one for React to render full-detail cards, one for the browser to paint them.
      requestAnimationFrame(() => requestAnimationFrame(() => {
        exportGraph(format, layoutBounds(placed.laid))
          .catch(err => console.error('docket: graph export failed', err))
          .finally(() => setExporting(false))
      }))
    }
    return () => { exportRef.current = null }
  }, [exportRef, placed])

  return (
    <HoverContext value={hover}>
      <FullDetail value={exporting}>
        <div ref={box} className="graph-canvas absolute inset-0">
          <svg width="0" height="0" className="absolute">
            <defs>
              {/* userSpaceOnUse: the default scales the head with stroke width, so a hovered link's arrow tripled. */}
              <marker id="link-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="10" markerHeight="10" markerUnits="userSpaceOnUse" orient="auto">
                <path d="M0,0 L10,5 L0,10 z" fill="context-stroke" />
              </marker>
            </defs>
          </svg>
          <ReactFlow
            nodes={nodes} edges={edges} nodeTypes={nodeTypes} edgeTypes={edgeTypes} colorMode={colorMode}
            nodesConnectable={false} elementsSelectable={false} minZoom={0.08} maxZoom={2}
            proOptions={{ hideAttribution: true }} style={CANVAS}
            onNodeClick={(_, n) => n.type === 'record' && onSelect(n.id)}
            onNodeMouseEnter={(_, n) => n.type === 'record' && hover.set(`n:${n.id}`, litBy(edges, `n:${n.id}`))}
            onNodeMouseLeave={() => hover.set(null, [])}
            onEdgeMouseEnter={(_, e) => hover.set(`e:${e.id}`, litBy(edges, `e:${e.id}`))}
            onEdgeMouseLeave={() => hover.set(null, [])}
          >
            <Background variant={BackgroundVariant.Dots} gap={22} size={1.2} color="var(--rule)" />
            <ZoomVar target={box} />
            {!!computed.unlinked && (
              <Panel position="bottom-center">
                <Button variant="outline" size="sm" className="bg-paper font-normal text-ink-2" onClick={onShowUnlinked}>
                  {computed.unlinked} {computed.unlinked === 1 ? 'record has' : 'records have'} no links · list in Timeline
                </Button>
              </Panel>
            )}
          </ReactFlow>
        </div>
      </FullDetail>
    </HoverContext>
  )
}

// Writes the viewport scale to a CSS variable so zoomed-out cards can size text without re-rendering.
function ZoomVar({ target }: { target: RefObject<HTMLDivElement | null> }) {
  const zoom = useStore(st => st.transform[2])
  useLayoutEffect(() => { target.current?.style.setProperty('--zoom', String(zoom)) }, [zoom, target])
  return null
}
