import { ArrowDown, ArrowUp } from 'lucide-react'
import { memo, useLayoutEffect, useEffect, useMemo, useRef, useState } from 'react'
import type { ViewProps } from '@/App'
import { Highlight, IdBadge, ProblemBadges, RelationText } from '@/components/record-bits'
import { assignLanes, laneColor } from '@/lib/lanes'
import { branchOf, chipsFor, isRetired, linkCount, neighbours, otherEnd, type DocketRecord, type LedgerIndex } from '@/lib/model'
import { cn } from '@/lib/utils'
import { layoutRows, offscreenPills, ROW_H, type Pill } from './geometry'
import { gutterWidth, LaneGutter } from './lane-gutter'

const KIND_LABEL = { sup: 'supersession', ans: 'answer', supp: 'support', dep: 'dependency' } as const
const fmtDay = (d: string) => new Date(`${d}T00:00:00Z`).toLocaleDateString('en-GB', { weekday: 'short', day: 'numeric', month: 'short', timeZone: 'UTC' })

export function TimelineView({ ix, rows, state, fresh, filter, onSelect }: ViewProps) {
  const scroller = useRef<HTMLDivElement>(null)
  const [hover, setHover] = useState<string | null>(null)
  const [view, setView] = useState({ top: 0, bottom: 0 })
  const [width, setWidth] = useState(0)
  const { days, centre, height } = useMemo(() => layoutRows(rows), [rows])
  const lanes = useMemo(() => assignLanes(rows), [rows])
  const gutter = gutterWidth(lanes)
  const focus = hover ?? state.selected
  const related = useMemo(() => new Set(focus ? neighbours(ix, focus).map(l => otherEnd(l, focus)) : []), [ix, focus])
  const pills = focus ? offscreenPills(ix, focus, centre, view.top + 10, view.bottom - 10) : null
  const t = filter.trim().toLowerCase()
  const branchLabels = useMemo(() => branchRuns(rows, lanes.lane), [rows, lanes])
  // One tab stop for the whole list: the open record, else the first row.
  const tabStopId = rows.some(r => r.id === state.selected) ? state.selected : rows[0]?.id
  const centreRef = useRef(centre)
  centreRef.current = centre

  // The viewport only matters for pills, so scrolling re-renders nothing
  // until a row is hovered or selected.
  useEffect(() => {
    const el = scroller.current
    if (!el || !focus) return
    let frame = 0
    const update = () => {
      cancelAnimationFrame(frame)
      frame = requestAnimationFrame(() => setView({ top: el.scrollTop, bottom: el.scrollTop + el.clientHeight }))
    }
    update()
    el.addEventListener('scroll', update, { passive: true })
    addEventListener('resize', update)
    return () => {
      cancelAnimationFrame(frame)
      el.removeEventListener('scroll', update)
      removeEventListener('resize', update)
    }
  }, [focus])

  useEffect(() => {
    const el = scroller.current
    if (!el) return
    const ro = new ResizeObserver(() => setWidth(el.clientWidth))
    ro.observe(el)
    return () => ro.disconnect()
  }, [])

  // Only a change of selection scrolls; a poll that rebuilds the layout must
  // leave the reader where they are.
  useEffect(() => {
    const el = scroller.current
    const y = state.selected ? centreRef.current.get(state.selected) : undefined
    if (el && y !== undefined && (y < el.scrollTop + ROW_H || y > el.scrollTop + el.clientHeight - ROW_H)) {
      el.scrollTo({ top: y - el.clientHeight / 2, behavior: 'smooth' })
    }
  }, [state.selected])

  return (
    <div className="absolute inset-0">
      <div ref={scroller} className="absolute inset-0 scroll-pt-7 overflow-auto">
        <div className="relative mx-auto max-w-[1100px] pb-[60px]">
          <LaneGutter rows={rows} lanes={lanes} centre={centre} height={height} />
          {days.map(d => (
            <section key={d.day} style={{ height: d.height, contentVisibility: 'auto', containIntrinsicBlockSize: d.height }}>
              <div className="sticky top-0 z-[2] box-border flex h-7 items-end gap-2 border-t bg-paper px-3 pb-1 text-xs font-semibold">
                {fmtDay(d.day)}
                <small className="font-normal text-ink-3">· {d.rows.length} {d.rows.length === 1 ? 'record' : 'records'}</small>
              </div>
              {d.rows.map(({ record }) => (
                <Row
                  key={record.id} ix={ix} record={record} gutter={gutter} width={width}
                  branchLabel={branchLabels.get(record.id)}
                  selected={state.selected === record.id} related={related.has(record.id)}
                  fresh={fresh.has(record.id)} needle={t} tabStop={record.id === tabStopId}
                  onSelect={onSelect} onHover={setHover}
                />
              ))}
            </section>
          ))}
        </div>
      </div>
      {pills && <Pills list={pills.above} more={pills.moreAbove} up onJump={onSelect} />}
      {pills && <Pills list={pills.below} more={pills.moreBelow} up={false} onJump={onSelect} />}
    </div>
  )
}

// The first row of each run of one non-main branch carries the branch name.
function branchRuns(rows: DocketRecord[], lane: Map<string, number>) {
  const labels = new Map<string, { name: string; colour: string }>()
  let prev = ''
  for (const r of rows) {
    const b = branchOf(r)
    if (b !== prev && b !== 'main') labels.set(r.id, { name: b, colour: laneColor(lane.get(b) ?? 0) })
    prev = b
  }
  return labels
}

const Row = memo(function Row({ ix, record: r, gutter, width, branchLabel, selected, related, fresh, needle, tabStop, onSelect, onHover }: {
  ix: LedgerIndex
  record: DocketRecord
  gutter: number
  width: number
  branchLabel?: { name: string; colour: string }
  selected: boolean
  related: boolean
  fresh: boolean
  needle: string
  tabStop: boolean
  onSelect(id: string): void
  onHover(id: string | null): void
}) {
  const chips = useMemo(() => chipsFor(ix, r.id), [ix, r.id])
  const row = useRef<HTMLDivElement>(null)
  const measure = useRef<HTMLSpanElement>(null)
  const [collapsed, setCollapsed] = useState(false)
  // Relations take at most 40% of the row; past that they fold into "N links".
  useLayoutEffect(() => {
    if (row.current && measure.current) setCollapsed(measure.current.offsetWidth > row.current.clientWidth * 0.4)
  }, [chips, width, branchLabel])
  return (
    <div
      ref={row}
      role="button"
      data-row={r.id}
      tabIndex={tabStop ? 0 : -1}
      aria-current={selected || undefined}
      onKeyDown={e => {
        if (e.target === e.currentTarget && (e.key === 'Enter' || e.key === ' ')) {
          e.preventDefault()
          onSelect(r.id)
        }
      }}
      className={cn(
        'grid h-[30px] cursor-pointer outline-none focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ink grid-cols-[44px_6ch_minmax(0,1fr)_fit-content(40%)] items-center gap-x-2.5 pr-3 transition-colors hover:bg-surface',
        (selected || related) && 'bg-surface',
        selected && 'shadow-[inset_0_0_0_1px_var(--ink)]',
        fresh && 'bg-attn-bg',
      )}
      style={{ marginLeft: gutter }}
      onClick={() => onSelect(r.id)}
      onMouseEnter={() => onHover(r.id)}
      onMouseLeave={() => onHover(null)}
    >
      <span className="pl-1.5 font-mono tabular-nums text-ink-3">{r.ts.slice(11, 16)}</span>
      <IdBadge record={r} inverted={selected} className="justify-self-start" />
      <span className={cn('min-w-0 truncate', isRetired(r) && 'text-ink-3')}><Highlight text={r.text} needle={needle} /></span>
      <span className="flex min-w-0 justify-end gap-2.5 overflow-hidden text-ink-3">
        {branchLabel && <span className="shrink-0 font-mono" style={{ color: branchLabel.colour }}>{branchLabel.name}</span>}
        <ProblemBadges record={r} />
        {collapsed ? <span className="shrink-0 whitespace-nowrap">{linkCount(chips)} links</span> : <RelationText chips={chips} onJump={onSelect} />}
      </span>
      <span ref={measure} aria-hidden className="pointer-events-none invisible absolute flex gap-2.5 whitespace-nowrap">
        {chips.map(c => <span key={c.label}>{c.label}</span>)}
      </span>
    </div>
  )
})

function Pills({ list, more, up, onJump }: { list: Pill[]; more: number; up: boolean; onJump(id: string): void }) {
  if (!list.length) return null
  const Arrow = up ? ArrowUp : ArrowDown
  return (
    <div className={cn('pointer-events-none absolute left-1/2 z-10 flex w-max -translate-x-1/2 gap-1.5', up ? 'top-2.5' : 'bottom-2.5')}>
      {list.map(p => (
        <button
          key={p.id} onClick={() => onJump(p.id)}
          className="pointer-events-auto inline-flex h-7 items-center whitespace-nowrap gap-1.5 rounded-sm border bg-paper px-2.5 text-xs text-ink-2 shadow-md hover:border-ink hover:text-ink"
        >
          <Arrow className="size-3" />
          <b className="font-mono font-medium">{p.id}</b>
          {KIND_LABEL[p.kind]} · {p.rows} rows
        </button>
      ))}
      {more > 0 && <span className="inline-flex h-7 items-center rounded-sm border bg-paper px-2.5 text-xs text-ink-2 shadow-md">+{more} more</span>}
    </div>
  )
}
