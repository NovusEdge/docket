import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react'
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/components/ui/sheet'
import { branchOf, isRetired, problemsOf, type LedgerIndex } from '@/lib/model'
import { evidenceRefs, localTime, relationSections, relativeAge, shortDate, type DetailRecord } from '@/lib/relations'
import { cn } from '@/lib/utils'
import { IdBadge, ProblemBadges } from './record-bits'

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

const ACTION = 'rounded-md border border-rule px-2.5 py-0.5 hover:bg-surface focus-visible:outline-2'

export function RecordDrawer({ ix, id, open, onOpenChange, onJump, onShowInGraph }: {
  ix: LedgerIndex
  id: string
  open: boolean
  onOpenChange(open: boolean): void
  onJump(id: string): void
  /** Given in the Timeline only: the Graph is already centred on the record. */
  onShowInGraph?(id: string): void
}) {
  const [copied, copy] = useCopy()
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

  return (
    <Sheet open={open} onOpenChange={onOpenChange} modal={false}>
      <SheetContent
        side="right" overlay={false} className="w-(--drawer) gap-0 overflow-y-auto sm:max-w-none"
        // Non-modal: clicks on the canvas must not close it, and opening it must not take focus from the canvas.
        onInteractOutside={e => e.preventDefault()} onOpenAutoFocus={e => e.preventDefault()}
      >
        <SheetHeader className="pb-0">
          <SheetTitle className="flex items-center gap-2 text-sm font-normal text-ink-2">
            <IdBadge record={r} className="border-ink bg-ink text-paper" />
            <span className="min-w-0 truncate"><span className="capitalize">{r.kind}</span> · {retired ? 'retired' : r.state} · {branchOf(r)}</span>
          </SheetTitle>
          <SheetDescription className="sr-only">Every field of record {id} and the records it links to.</SheetDescription>
        </SheetHeader>
        <div className="px-4 pb-4">
          <h2 className="mb-3 mt-1 text-[17px] font-semibold leading-[1.35] [text-wrap:pretty]">{r.text}</h2>
          {problemsOf(r).length ? <div className="mb-3 flex flex-wrap gap-1.5"><ProblemBadges record={r} /></div> : null}
          <div className="mb-3.5 flex flex-wrap gap-1.5">
            {onShowInGraph && <button className={ACTION} onClick={() => onShowInGraph(id)}>Show in graph</button>}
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
      </SheetContent>
    </Sheet>
  )
}
