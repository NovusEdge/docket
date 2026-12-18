import { describe, expect, test, vi } from 'vitest'
import { buildCommands, filterCommands } from './commands'
import { DEFAULT_STATE, type ViewState } from './url-state'

const build = (state: Partial<ViewState> = {}, over: Partial<Parameters<typeof buildCommands>[0]> = {}) => {
  const patch = vi.fn()
  const setTheme = vi.fn()
  const showInGraph = vi.fn()
  const commands = buildCommands({ state: { ...DEFAULT_STATE, ...state }, patch, theme: 'system', setTheme, showInGraph, copyLink: vi.fn(), ...over })
  const find = (label: string) => commands.find(c => c.label === label)!
  return { commands, find, patch, setTheme, showInGraph }
}

describe('buildCommands', () => {
  test('switches to the view that is not showing', () => {
    const t = build({ view: 'timeline' })
    t.find('Switch to Graph view').run()
    expect(t.patch).toHaveBeenCalledWith({ view: 'graph' })
    expect(build({ view: 'graph' }).find('Switch to Timeline view')).toBeDefined()
  })

  test('each kind toggles by its current state', () => {
    const t = build({ hidden: new Set(['retired']) })
    expect(t.find('Show retired records')).toBeDefined()
    t.find('Hide claims').run()
    expect(t.patch).toHaveBeenCalledWith({ hidden: new Set(['retired', 'claim']) })
    t.find('Show retired records').run()
    expect(t.patch).toHaveBeenLastCalledWith({ hidden: new Set() })
  })

  test('show in graph appears only for a record selected in the timeline', () => {
    expect(build({ view: 'timeline' }).commands.some(c => c.label.endsWith('in the graph'))).toBe(false)
    expect(build({ view: 'graph', selected: 'd157' }).commands.some(c => c.label.endsWith('in the graph'))).toBe(false)
    const t = build({ view: 'timeline', selected: 'd157' })
    t.find('Show d157 in the graph').run()
    expect(t.showInGraph).toHaveBeenCalledWith('d157')
  })

  test('needs-attention toggles by its current state', () => {
    const on = build({ attn: false })
    on.find('Show only records that need attention').run()
    expect(on.patch).toHaveBeenCalledWith({ attn: true })
    const off = build({ attn: true })
    off.find('Show all records').run()
    expect(off.patch).toHaveBeenCalledWith({ attn: false })
  })

  test('export commands appear only with an exporter, which is given in the graph view', () => {
    expect(build().commands.some(c => c.label.startsWith('Export'))).toBe(false)
    const exportGraph = vi.fn()
    const t = build({ view: 'graph' }, { exportGraph })
    t.find('Export graph as PNG').run()
    t.find('Export graph as SVG').run()
    expect(exportGraph.mock.calls).toEqual([['png'], ['svg']])
  })

  test('theme cycles light, dark, system', () => {
    const next = (theme: 'light' | 'dark' | 'system') => {
      const t = build({}, { theme })
      t.find(`Change theme (now ${theme})`).run()
      return t.setTheme.mock.calls[0][0]
    }
    expect([next('light'), next('dark'), next('system')]).toEqual(['dark', 'system', 'light'])
  })
})

describe('filterCommands', () => {
  const cmds = [{ label: 'Hide claims', run() {} }, { label: 'Switch to Graph view', run() {} }]
  test('keeps commands containing every query word', () => {
    expect(filterCommands(cmds, 'graph sw').map(c => c.label)).toEqual(['Switch to Graph view'])
  })
  test('an empty query keeps all', () => {
    expect(filterCommands(cmds, ' ')).toHaveLength(2)
  })
})
