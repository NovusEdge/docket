import { useReactFlow } from '@xyflow/react'
import { ArrowDown, ArrowRight, Info, Maximize, ZoomIn, ZoomOut } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import type { LinkKind, Kind } from '@/lib/model'
import type { Arrangement } from '@/lib/url-state'
import { cn } from '@/lib/utils'
import { EDGE_STYLE } from './routed-edge'
import { KIND_TAG } from './record-node'

const BUTTON = 'grid h-7 min-w-7 place-items-center rounded-[3px] px-1.5 text-ink-2 hover:bg-surface hover:text-ink'

function ToolButton({ title, active, onClick, children }: { title: string; active?: boolean; onClick(): void; children: ReactNode }) {
  return (
    <button type="button" title={title} aria-label={title} aria-pressed={active} className={cn(BUTTON, active && 'bg-surface text-ink')} onClick={onClick}>
      {children}
    </button>
  )
}

const ARRANGEMENT_NAMES: Partial<Record<Arrangement, string>> = { flow: 'Flow', chrono: 'Time', areas: 'Areas', radial: 'Radial', organic: 'Organic' }
/** Arrangements where the direction buttons mean something. */
const hasDirection = (arr: Arrangement) => arr === 'flow' || arr === 'areas'

const Divider = () => <span className="mx-0.5 h-4 w-px bg-rule" />

const EDGE_NAMES: [LinkKind, string][] = [['sup', 'Supersession'], ['ans', 'Answer'], ['supp', 'Support'], ['dep', 'Dependency']]
const KIND_NAMES: [Kind, string][] = [['decision', 'Decision'], ['claim', 'Claim'], ['question', 'Question']]

function Legend() {
  return (
    <div className="absolute bottom-12 left-3 z-10 grid w-56 gap-1 rounded-[4px] border border-rule bg-paper p-3 text-ink-2">
      {EDGE_NAMES.map(([kind, name]) => {
        const s = EDGE_STYLE[kind]
        return (
          <div key={kind} className="flex items-center gap-3">
            <svg width="36" height="8" aria-hidden>
              <line x1="0" y1="4" x2={kind === 'sup' ? 30 : 36} y2="4" stroke={s.stroke} strokeWidth={s.width} strokeDasharray={s.dash} strokeLinecap={s.dash && s.width === 1 ? 'round' : undefined} />
              {kind === 'sup' && <path d="M29 0.5 L36 4 L29 7.5 Z" fill={s.stroke} />}
            </svg>
            {name}
          </div>
        )
      })}
      <div className="mt-1 grid gap-1 border-t border-rule pt-2">
        {KIND_NAMES.map(([kind, name]) => (
          <div key={kind} className="flex items-center gap-3">
            <span className={cn('w-9 rounded-[3px] border px-1.5 text-center font-mono text-xs font-semibold', KIND_TAG[kind])}>{kind[0]}1</span>
            {name}
          </div>
        ))}
        <div className="flex items-center gap-3">
          <span className="h-4 w-9 rounded-[3px] border border-dashed border-rule" />
          Retired
        </div>
      </div>
    </div>
  )
}

export function GraphToolbar({ dir, onDir, arr, onArr, locked, onExport, status }: {
  dir: 'RIGHT' | 'DOWN'
  onDir(dir: 'RIGHT' | 'DOWN'): void
  arr: Arrangement
  onArr(arr: Arrangement): void
  /** A lineage is always drawn as Flow, so the choice is hidden. */
  locked: boolean
  onExport(format: 'png' | 'svg'): void
  status: string | null
}) {
  const flow = useReactFlow()
  const [legend, setLegend] = useState(false)
  return (
    <>
      {legend && <Legend />}
      <div className="absolute bottom-3 left-3 z-10 flex items-center gap-0.5 rounded-[4px] border border-rule bg-paper p-0.5">
        {!locked && (
          <>
            {(Object.entries(ARRANGEMENT_NAMES) as [Arrangement, string][]).map(([a, name]) => (
              <ToolButton key={a} title={`${name} arrangement`} active={arr === a} onClick={() => onArr(a)}>{name}</ToolButton>
            ))}
            <Divider />
          </>
        )}
        {hasDirection(arr) && (
          <>
            <ToolButton title="Left to right" active={dir === 'RIGHT'} onClick={() => onDir('RIGHT')}><ArrowRight className="size-4" /></ToolButton>
            <ToolButton title="Top to bottom" active={dir === 'DOWN'} onClick={() => onDir('DOWN')}><ArrowDown className="size-4" /></ToolButton>
            <Divider />
          </>
        )}
        <ToolButton title="Zoom in" onClick={() => void flow.zoomIn({ duration: 150 })}><ZoomIn className="size-4" /></ToolButton>
        <ToolButton title="Zoom out" onClick={() => void flow.zoomOut({ duration: 150 })}><ZoomOut className="size-4" /></ToolButton>
        <ToolButton title="Fit all records" onClick={() => void flow.fitView({ padding: 0.05, duration: 200 })}><Maximize className="size-4" /></ToolButton>
        <Divider />
        <ToolButton title="Export PNG" onClick={() => onExport('png')}><span className="font-mono text-xs">PNG</span></ToolButton>
        <ToolButton title="Export SVG" onClick={() => onExport('svg')}><span className="font-mono text-xs">SVG</span></ToolButton>
        <Divider />
        <ToolButton title="Legend" active={legend} onClick={() => setLegend(!legend)}><Info className="size-4" /></ToolButton>
        {status && <span className="px-2 text-ink-2">{status}</span>}
      </div>
    </>
  )
}
