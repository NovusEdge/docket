import { Monitor, Moon, Sun } from 'lucide-react'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import type { Kind } from '@/lib/model'
import type { ThemeChoice } from '@/lib/theme'
import type { ViewState } from '@/lib/url-state'
import { cn } from '@/lib/utils'

type ToggleKey = Kind | 'retired'

const KINDS: { key: ToggleKey; label: string; short: string }[] = [
  { key: 'claim', label: 'Claims', short: 'C' },
  { key: 'decision', label: 'Decisions', short: 'D' },
  { key: 'question', label: 'Questions', short: 'Q' },
  { key: 'retired', label: 'Retired', short: 'R' },
]

const NEXT_THEME: Record<ThemeChoice, ThemeChoice> = { light: 'dark', dark: 'system', system: 'light' }
const THEME_ICON = { light: Sun, dark: Moon, system: Monitor }

const KBD = 'rounded-sm border border-rule px-1 font-mono text-xs leading-[1.3] text-ink-3'

export interface TopBarProps {
  title: string
  state: ViewState
  lineageSize: number
  live: boolean
  /** Records on screen, and every record in the ledger. */
  shown: number
  total: number
  /** Rows left by the text filter, or null while it does not narrow the list. */
  matching: number | null
  counts: Record<ToggleKey, number>
  /** Live records that need attention, whatever else is filtered. */
  attention: number
  /** HH:MM of the last successful poll; null before the first one. */
  updatedAt: string | null
  filter: string
  theme: ThemeChoice
  onState(patch: Partial<ViewState>): void
  onExitLineage(): void
  onFilter(text: string): void
  onSearch(): void
  onTheme(t: ThemeChoice): void
}

export function TopBar(p: TopBarProps) {
  const toggleKind = (k: ToggleKey) => {
    const hidden = new Set(p.state.hidden)
    if (hidden.has(k)) hidden.delete(k)
    else hidden.add(k)
    p.onState({ hidden })
  }
  const ThemeIcon = THEME_ICON[p.theme]
  return (
    <>
      <header className="flex h-10 shrink-0 items-center gap-3 overflow-hidden whitespace-nowrap border-b px-3">
        <span className="min-w-0 max-w-56 truncate font-semibold">{p.title}</span>
        <ToggleGroup
          type="single" value={p.state.view} className="shrink-0 rounded-sm border"
          onValueChange={v => v && p.onState({ view: v as ViewState['view'], lineage: null })}
        >
          {(['timeline', 'graph'] as const).map(v => (
            <ToggleGroupItem
              key={v} value={v}
              className="h-[26px] rounded-none px-2.5 text-ink-2 first:rounded-l-[3px] last:rounded-r-[3px] data-[state=on]:bg-ink data-[state=on]:text-paper"
            >
              {v === 'timeline' ? 'Timeline' : 'Graph'}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <label className="flex h-[26px] w-60 min-w-28 shrink items-center gap-2 rounded-sm border px-2 text-ink-3 focus-within:border-ink">
          <input
            id="filter" value={p.filter} onChange={e => p.onFilter(e.target.value)} placeholder="Filter records" aria-label="Filter records"
            className="min-w-0 flex-1 bg-transparent text-foreground outline-none placeholder:text-ink-3"
          />
          <kbd className={KBD}>/</kbd>
        </label>
        <div className="flex shrink-0">
          {KINDS.map(k => {
            const off = p.state.hidden.has(k.key)
            return (
              <button
                key={k.key} aria-pressed={!off} onClick={() => toggleKind(k.key)}
                className={cn('flex items-baseline gap-1.5 rounded-sm px-2 py-0.5 hover:bg-surface', off && 'text-ink-3 line-through')}
              >
                <b className="font-medium">
                  <span className="max-[1199px]:hidden">{k.label}</span>
                  <span className="min-[1200px]:hidden">{k.short}</span>
                </b>
                <span className="font-mono tabular-nums text-ink-3">{p.counts[k.key]}</span>
              </button>
            )
          })}
          <button
            aria-pressed={p.state.attn} onClick={() => p.onState({ attn: !p.state.attn })}
            className={cn('flex items-baseline gap-1.5 rounded-sm px-2 py-0.5 text-attn hover:bg-attn-bg', p.state.attn && 'bg-attn-bg')}
          >
            <b className="font-medium">
              <span className="max-[1199px]:hidden">Needs attention</span>
              <span className="min-[1200px]:hidden">Attn</span>
            </b>
            <span className="font-mono tabular-nums">{p.attention}</span>
          </button>
        </div>
        <div className="flex-1" />
        <span className="tabular-nums text-ink-2">
          {p.matching === null ? `${p.shown} of ${p.total}` : `${p.matching} of ${p.shown} match`}{p.updatedAt && ` · updated ${p.updatedAt}`}
        </span>
        <button onClick={p.onSearch} className="flex shrink-0 items-center gap-1.5 rounded-sm px-1.5 py-0.5 text-ink-2 hover:bg-surface">
          Jump to <kbd className={KBD}>⌘K</kbd>
        </button>
        <button
          onClick={() => p.onTheme(NEXT_THEME[p.theme])} title={`Theme: ${p.theme}`} aria-label={`Theme: ${p.theme}. Switch to ${NEXT_THEME[p.theme]}.`}
          className="grid size-7 shrink-0 place-items-center rounded-sm text-ink-2 hover:bg-surface"
        >
          <ThemeIcon className="size-4" />
        </button>
      </header>
      {p.state.lineage && p.lineageSize > 0 && (
        <div className="flex h-7 shrink-0 items-center gap-1.5 border-b bg-surface px-3 text-ink-2">
          <span>Lineage of <b className="font-mono font-semibold text-ink">{p.state.lineage}</b> · {p.lineageSize} records ·</span>
          <button onClick={p.onExitLineage} className="underline underline-offset-2 hover:text-ink">Esc to leave</button>
        </div>
      )}
      {!p.live && p.updatedAt && (
        <div role="status" className="flex h-7 shrink-0 items-center border-b bg-attn-bg px-3 text-attn">
          Server not responding since {p.updatedAt}. Showing the last copy. Restart with <code className="mx-1 font-mono">docket graph --web</code>.
        </div>
      )}
    </>
  )
}
