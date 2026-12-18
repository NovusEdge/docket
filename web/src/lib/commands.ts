import type { Hidden, Kind } from './model'
import type { ThemeChoice } from './theme'
import type { ViewState } from './url-state'

export interface PaletteCommand { label: string; run(): void; keys?: string }

const KIND_TOGGLES: [Kind | 'retired', string][] = [
  ['claim', 'claims'], ['decision', 'decisions'], ['question', 'questions'], ['retired', 'retired records'],
]
const NEXT_THEME: Record<ThemeChoice, ThemeChoice> = { light: 'dark', dark: 'system', system: 'light' }

export function buildCommands({ state, patch, theme, setTheme, showInGraph, copyLink, exportGraph }: {
  state: ViewState
  patch(p: Partial<ViewState>): void
  theme: ThemeChoice
  setTheme(t: ThemeChoice): void
  showInGraph(id: string): void
  copyLink(): void
  /** Given only while the graph is showing. */
  exportGraph?(format: 'png' | 'svg'): void
}): PaletteCommand[] {
  const other = state.view === 'timeline' ? 'graph' : 'timeline'
  const commands: PaletteCommand[] = [
    { label: `Switch to ${other === 'graph' ? 'Graph' : 'Timeline'} view`, run: () => patch({ view: other }) },
  ]
  for (const [kind, noun] of KIND_TOGGLES) {
    const hidden = state.hidden.has(kind)
    commands.push({
      label: `${hidden ? 'Show' : 'Hide'} ${noun}`,
      run() {
        const next: Hidden = new Set(state.hidden)
        if (hidden) next.delete(kind)
        else next.add(kind)
        patch({ hidden: next })
      },
    })
  }
  if (state.selected && state.view === 'timeline') commands.push({ label: `Show ${state.selected} in the graph`, run: () => showInGraph(state.selected!) })
  commands.push({ label: state.attn ? 'Show all records' : 'Show only records that need attention', run: () => patch({ attn: !state.attn }) })
  if (exportGraph) {
    commands.push(
      { label: 'Export graph as PNG', run: () => exportGraph('png') },
      { label: 'Export graph as SVG', run: () => exportGraph('svg') },
    )
  }
  commands.push(
    { label: `Change theme (now ${theme})`, run: () => setTheme(NEXT_THEME[theme]) },
    { label: 'Copy link to this view', run: copyLink },
  )
  return commands
}

export function filterCommands(commands: PaletteCommand[], query: string): PaletteCommand[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean)
  return commands.filter(c => words.every(w => c.label.toLowerCase().includes(w)))
}
