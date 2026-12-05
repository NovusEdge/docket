import { useCallback, useEffect, useRef, useState, type PointerEvent as ReactPointerEvent, type ReactNode } from 'react'
import { X } from 'lucide-react'
import { Kbd } from '@/components/ui/kbd'
import { branchOf, isRetired, problemsOf, type LedgerIndex } from '@/lib/model'
import { evidenceRefs, localTime, relationSections, relativeAge, shortDate, type DetailRecord } from '@/lib/relations'
import { cn } from '@/lib/utils'
import { IdBadge, ProblemBadges } from './record-bits'

const WIDTH_KEY = 'docket-panel-width'
const MIN_WIDTH = 340
const MAX_WIDTH = 760

function readWidth(): number | null {
  try {
    const n = Number(localStorage.getItem(WIDTH_KEY))
    return n >= MIN_WIDTH && n <= MAX_WIDTH ? n : null
  } catch {
    return null
  }
}

function useCopy(): [string | null, (key: string, text: string) => void] {
  const [copied, setCopied] = useState<string | null>(null)
  const timer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined)
  useEffect(() => () => clearTimeout(timer.current), [])
  const copy = useCallback((key: string, text: string) => {
    navigator.clipboard?.writeText(text).then(() => {
      setCopied(key)
      clearTimeout(timer.current)
      timer.current = setTimeout(() => setCopied(null), 1200)
    }, () => {})
  }, [])
  return [copied, copy]
}

// null means "use the CSS clamp"; a drag replaces it with pixels kept across reloads.
function useResizableWidth() {
  const [width, setWidth] = useState<number | null>(readWidth)
  const onPointerDown = (e: ReactPointerEvent<HTMLDivElement>) => {
    const panel = e.currentTarget.parentElement!
    const startX = e.clientX
    const startWidth = panel.getBoundingClientRect().width
    let latest = startWidth
    const move = (ev: PointerEvent) => {
      latest = Math.min(MAX_WIDTH, Math.max(MIN_WIDTH, startWidth + startX - ev.clientX))
      setWidth(latest)
    }
    const up = () => {
      removeEventListener('pointermove', move)
      removeEventListener('pointerup', up)
      try { localStorage.setItem(WIDTH_KEY, String(Math.round(latest))) } catch { /* the width lasts for this page */ }
    }
    addEventListener('pointermove', move)
    addEventListener('pointerup', up)
    e.preventDefault()
  }
  const reset = () => {
    setWidth(null)
    try { localStorage.removeItem(WIDTH_KEY) } catch { /* nothing stored */ }
  }
  return { width, onPointerDown, reset }
}

const ACTION = 'rounded-md border border-rule px-2.5 py-0.5 hover:bg-surface focus-visible:outline-2'

export function DetailPanel({ ix, id, lineage, onClose, onJump, onLineage, onExitLineage }: {
  ix: LedgerIndex
  id: string
  lineage?: string | null
  onClose(): void
  onJump(id: string): void
  onLineage(id: string): void
  onExitLineage?(): void
}) {
  const [copied, copy] = useCopy()
  const { width, onPointerDown, reset } = useResizableWidth()
  const r = ix.byId.get(id) as DetailRecord | undefined
  if (!r) return null
  const retired = isRetired(r)
  const alternatives = r.alternatives ?? []
  const evidence = evidenceRefs(r.evidence)
  const sections = relationSections(ix, id)
  const fields: [string, ReactNode][] = [
    ['Choice', r.choice],
    ['Rationale', r.rationale],
    ['Cost if wrong', r.cost_if_wrong],
    ['Alternatives', alternatives.length ? <ul className="space-y-1.5">{alternatives.map(a => <li key={a}>{a}</li>)}</ul> : null],
    ['Evidence', evidence.length ? (
      <ul className="space-y-1">
        {evidence.map(e => (
          <li key={e.ref} className="break-all">
            {e.isUrl ? <a href={e.ref} target="_blank" rel="noreferrer noopener" className="underline decoration-rule underline-offset-2 hover:decoration-ink">{e.ref}</a> : <span className="font-mono">{e.ref}</span>}
          </li>
        ))}
      </ul>
    ) : null],
    ['Revisit', r.revisit],
    ['Scope', r.scope?.length ? <span className="font-mono">{r.scope.join('  ')}</span> : null],
  ]
  const present = fields.filter(([, v]) => v)
  const inLineage = lineage === id

  return (
    <aside
      style={width ? { width } : undefined}
      className={cn(
        'relative flex w-[clamp(340px,30vw,520px)] shrink-0 flex-col border-l border-rule bg-paper',
        'transition-[opacity,translate] duration-150 starting:translate-x-2 starting:opacity-0 motion-reduce:transition-none',
        'max-[900px]:fixed max-[900px]:inset-y-0 max-[900px]:right-0 max-[900px]:top-10 max-[900px]:z-30 max-[900px]:max-w-full',
      )}
    >
      <div
        role="separator" aria-orientation="vertical" aria-label="Resize panel" title="Drag to resize, double-click to reset"
        onPointerDown={onPointerDown} onDoubleClick={reset}
        className="absolute inset-y-0 -left-1 z-10 w-2 cursor-col-resize touch-none after:absolute after:inset-y-0 after:left-[3px] after:w-px hover:after:bg-ink-3 active:after:bg-ink"
      />
      <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-4 pt-3.5">
        <div className="flex items-center gap-2 text-ink-2">
          <IdBadge record={r} className="border-ink bg-ink text-paper" />
          <span className="min-w-0 truncate">
            <span className="capitalize">{r.kind}</span> · {retired ? 'retired' : r.state} · {branchOf(r)}
          </span>
          <span className="flex-1" />
          <button className="rounded-sm p-0.5 hover:bg-surface" aria-label="Close panel" title="Close" onClick={onClose}>
            <X className="size-4" />
          </button>
        </div>
        <h2 className="mb-3 mt-2.5 text-[17px] font-semibold leading-[1.35] [text-wrap:pretty]">{r.text}</h2>
        {problemsOf(r).length ? (
          <div className="mb-3 flex flex-wrap gap-1.5"><ProblemBadges record={r} /></div>
        ) : null}
        <div className="mb-3.5 flex flex-wrap gap-1.5">
          <button className={cn(ACTION, 'inline-flex items-center gap-1.5')} onClick={() => (inLineage && onExitLineage ? onExitLineage() : onLineage(id))}>
            {inLineage ? 'Leave lineage' : 'Lineage'}{!inLineage && <Kbd>L</Kbd>}
          </button>
          <button className={ACTION} onClick={() => copy('id', id)}>{copied === 'id' ? 'Copied' : 'Copy id'}</button>
          <button className={cn(ACTION, 'font-mono')} title="Copy command" onClick={() => copy('cmd', `docket show ${id}`)}>
            {copied === 'cmd' ? 'Copied' : `docket show ${id}`}
          </button>
        </div>
        {present.length > 0 && (
          <dl className="grid grid-cols-[84px_minmax(0,1fr)] gap-x-3 gap-y-2.5">
            {present.map(([label, value]) => (
              <div key={label} className="contents">
                <dt className="text-ink-3">{label}</dt>
                <dd className="max-w-[60ch]">{value}</dd>
              </div>
            ))}
          </dl>
        )}
        {sections.map(s => (
          <section key={s.label}>
            <h3 className="mb-1 mt-4 flex justify-between border-t border-rule pt-2.5 text-xs font-semibold">
              {s.label}<span className="font-normal text-ink-3">{s.suffix}</span>
            </h3>
            {s.entries.map(({ record, note }) => (
              <button
                key={record.id} onClick={() => onJump(record.id)}
                className="-mx-1.5 grid h-[26px] w-[calc(100%+12px)] grid-cols-[6ch_minmax(0,1fr)_auto] items-center gap-2 rounded-sm px-1.5 text-left hover:bg-surface"
              >
                <IdBadge record={record} className="justify-self-start" />
                <span className={cn('truncate', isRetired(record) ? 'text-ink-3' : 'text-ink-2')}>{record.text}</span>
                <span className="text-xs text-ink-3">{note ?? shortDate(record.ts)}</span>
              </button>
            ))}
          </section>
        ))}
        <footer className="mt-4 text-xs text-ink-3">
          {r.author ? `${r.author} · ` : ''}{localTime(r.ts)} · {relativeAge(r.ts)}
        </footer>
      </div>
    </aside>
  )
}
