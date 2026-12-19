import { useReactFlow } from '@xyflow/react'
import { Check, History, Layers, ListFilter, Maximize, PanelRight, PanelRightClose, Settings2, Waypoints, type LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { Separator } from '@/components/ui/separator'
import { Slider } from '@/components/ui/slider'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group'
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip'
import { fitOptions } from '@/graph/graph-canvas'
import { FORCE_STEP_MAX, HOPS_ALL, HOPS_LEDGER } from '@/graph/layout'
import type { PaletteCommand } from '@/lib/commands'
import type { DocketRecord, Kind } from '@/lib/model'
import type { ThemeChoice } from '@/lib/theme'
import { filtersNarrowed, type ViewState } from '@/lib/url-state'
import { cn } from '@/lib/utils'
import { ToolbarSearch } from './toolbar-search'

type FilterKey = Kind | 'retired'
const KINDS: [FilterKey, string][] = [['claim', 'Claims'], ['decision', 'Decisions'], ['question', 'Questions'], ['retired', 'Retired']]
const hopsLabel = (hops: number) => (hops === HOPS_ALL ? 'All' : hops === HOPS_LEDGER ? 'Ledger' : String(hops))
const MENU_ITEM ='flex h-8 w-full items-center gap-2 rounded-sm px-2 text-left hover:bg-surface'

function Tip({ label, children }: { label: string; children: ReactNode }) {
  return <Tooltip><TooltipTrigger asChild>{children}</TooltipTrigger><TooltipContent>{label}</TooltipContent></Tooltip>
}

function Toggles<T extends string>({ value, options, onChange }: { value: T; options: [T, LucideIcon, string][]; onChange(v: T): void }) {
  return (
    <ToggleGroup type="single" size="sm" value={value} onValueChange={v => v && onChange(v as T)}>
      {options.map(([v, Icon, label]) => (
        // The tooltip trigger overwrites the item's data-state with its own, so the on style keys on aria-checked.
        <Tip key={v} label={label}><ToggleGroupItem value={v} aria-label={label} className="aria-checked:bg-ink aria-checked:text-paper"><Icon className="size-4" /></ToggleGroupItem></Tip>
      ))}
    </ToggleGroup>
  )
}

function FilterMenu({ state, patch, counts, attention }: Pick<ToolbarProps, 'state' | 'patch' | 'counts' | 'attention'>) {
  const toggle = (k: FilterKey) => {
    const hidden = new Set(state.hidden)
    if (hidden.has(k)) hidden.delete(k)
    else hidden.add(k)
    patch({ hidden })
  }
  return (
    <Popover>
      <Tip label="Filter records">
        <PopoverTrigger asChild>
          <Button variant="ghost" size="icon" className="relative size-8" aria-label="Filter records">
            <ListFilter className="size-4" />
            {filtersNarrowed(state) && <span className="absolute right-1.5 top-1.5 size-1.5 rounded-full bg-attn" />}
          </Button>
        </PopoverTrigger>
      </Tip>
      <PopoverContent align="end" className="w-56 p-1.5">
        {KINDS.map(([key, label]) => {
          const on = !state.hidden.has(key)
          return (
            <button key={key} role="menuitemcheckbox" aria-checked={on} className={MENU_ITEM} onClick={() => toggle(key)}>
              <Check className={cn('size-4', !on && 'invisible')} />
              <span className="flex-1">{label}</span>
              <span className="font-mono text-xs tabular-nums text-ink-3">{counts[key]}</span>
            </button>
          )
        })}
        <Separator className="my-1" />
        <button role="menuitemcheckbox" aria-checked={state.attn} className={cn(MENU_ITEM, 'text-attn')} onClick={() => patch({ attn: !state.attn })}>
          <Check className={cn('size-4', !state.attn && 'invisible')} />
          <span className="flex-1">Needs attention</span>
          <span className="font-mono text-xs tabular-nums">{attention}</span>
        </button>
      </PopoverContent>
    </Popover>
  )
}

export interface ToolbarProps {
  state: ViewState
  patch(p: Partial<ViewState>): void
  query: string
  onQuery(q: string): void
  records: DocketRecord[]
  commands: PaletteCommand[]
  onPick(id: string): void
  counts: Record<FilterKey, number>
  attention: number
  /** False when there is no record to show, which disables the drawer button. */
  hasRecord: boolean
  drawerOpen: boolean
  onDrawer(open: boolean): void
  theme: ThemeChoice
  onTheme(t: ThemeChoice): void
}

function Choice<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: [T, string][]; onChange(v: T): void }) {
  return (
    <div className="grid gap-1.5">
      <span className="text-xs text-ink-3">{label}</span>
      <ToggleGroup type="single" variant="outline" size="sm" value={value} onValueChange={v => v && onChange(v as T)} aria-label={label} className="w-full">
        {options.map(([v, text]) => (
          <ToggleGroupItem key={v} value={v} className="flex-1 data-[state=on]:bg-ink data-[state=on]:text-paper">{text}</ToggleGroupItem>
        ))}
      </ToggleGroup>
    </div>
  )
}

const stepText = (v: number) => (v > 0 ? `+${v}` : String(v))

function ForceStep({ label, value, onChange }: { label: string; value: number; onChange(v: number): void }) {
  return (
    <div className="grid gap-1.5">
      <span className="text-xs text-ink-3">{label}</span>
      <div className="flex items-center gap-2">
        <Slider
          className="flex-1" min={-FORCE_STEP_MAX} max={FORCE_STEP_MAX} step={1} value={[value]} onValueChange={([v]) => onChange(v)}
          thumbLabel={label} thumbValueText={stepText(value)}
        />
        <span className="w-[3ch] text-right font-mono text-xs font-semibold text-ink-2">{stepText(value)}</span>
      </div>
    </div>
  )
}

function SettingsMenu({ state, patch, theme, onTheme }: Pick<ToolbarProps, 'state' | 'patch' | 'theme' | 'onTheme'>) {
  return (
    <Popover>
      <Tip label="Settings">
        <PopoverTrigger asChild>
          <Button variant="ghost" size="icon" className="size-8" aria-label="Settings"><Settings2 className="size-4" /></Button>
        </PopoverTrigger>
      </Tip>
      <PopoverContent align="end" className="grid w-64 gap-3 p-3">
        <Choice label="Graph layout" value={state.layout} onChange={layout => patch({ layout })} options={[['rings', 'Rings by hop'], ['organic', 'Organic']]} />
        {state.layout === 'organic' && (
          <>
            <ForceStep label="Spacing" value={state.spacing} onChange={spacing => patch({ spacing })} />
            <ForceStep label="Gravity" value={state.gravity} onChange={gravity => patch({ gravity })} />
          </>
        )}
        <Choice label="Links" value={state.links} onChange={links => patch({ links })} options={[['curved', 'Curved'], ['straight', 'Straight']]} />
        <Choice label="Theme" value={theme} onChange={onTheme} options={[['light', 'Light'], ['dark', 'Dark'], ['system', 'System']]} />
      </PopoverContent>
    </Popover>
  )
}

export function FloatingToolbar(p: ToolbarProps) {
  const flow = useReactFlow()
  const graph = p.state.view === 'graph'
  const besideDrawer = p.drawerOpen && p.hasRecord
  const sep = <Separator orientation="vertical" className="mx-1 data-[orientation=vertical]:h-5" />
  return (
    <nav
      aria-label="View controls"
      className={cn(
        'fixed top-3.5 z-30 flex -translate-x-1/2 items-center gap-1.5 rounded-xl border border-rule bg-paper p-1.5 shadow-lg transition-[left] duration-200 motion-reduce:transition-none',
        // With the drawer open the bar centres in the space left of it.
        besideDrawer ? 'left-[calc((100%-var(--drawer))/2)]' : 'left-1/2',
      )}
    >
      <ToolbarSearch query={p.query} onQuery={p.onQuery} records={p.records} selected={p.state.selected} commands={p.commands} onPick={p.onPick} />
      {sep}
      <Toggles value={p.state.view} onChange={view => p.patch({ view })} options={[['graph', Waypoints, 'Graph'], ['timeline', History, 'Timeline']]} />
      {graph && (
        <>
          {sep}
          <Tip label="Hops from the selected record. All: every record linked to it. Ledger: every record.">
            <div className="flex items-center gap-2 px-1.5">
              <Layers className="size-4 text-ink-2" />
              <Slider
                className="w-24" min={1} max={HOPS_LEDGER} step={1} value={[p.state.hops]} onValueChange={([hops]) => p.patch({ hops })}
                thumbLabel="Hops" thumbValueText={hopsLabel(p.state.hops)}
              />
              <span className="w-[6ch] font-mono text-xs font-semibold text-ink-2">{hopsLabel(p.state.hops)}</span>
            </div>
          </Tip>
          <Tip label="Fit to screen">
            <Button variant="ghost" size="icon" className="size-8" aria-label="Fit to screen" onClick={() => void flow.fitView(fitOptions(besideDrawer))}><Maximize className="size-4" /></Button>
          </Tip>
        </>
      )}
      {sep}
      <FilterMenu state={p.state} patch={p.patch} counts={p.counts} attention={p.attention} />
      <SettingsMenu state={p.state} patch={p.patch} theme={p.theme} onTheme={p.onTheme} />
      <Tip label={besideDrawer ? 'Hide details' : 'Show details'}>
        <Button variant="ghost" size="icon" className="size-8" aria-label={besideDrawer ? 'Hide details' : 'Show details'} disabled={!p.hasRecord} onClick={() => p.onDrawer(!p.drawerOpen)}>
          {besideDrawer ? <PanelRightClose className="size-4" /> : <PanelRight className="size-4" />}
        </Button>
      </Tip>
    </nav>
  )
}
