import { describe, expect, test, vi } from 'vitest'
import { buildCommands, filterCommands } from './commands'
import { DEFAULT_STATE, type ViewState } from './url-state'

const build = (state: Partial<ViewState> = {}, over: Partial<Parameters<typeof buildCommands>[0]> = {}) => {
  const patch = vi.fn()
  const setTheme = vi.fn()
  const openLineage = vi.fn()
  const commands = buildCommands({ state: { ...DEFAULT_STATE, ...state }, patch, theme: 'system', setTheme, openLineage, copyLink: vi.fn(), ...over })
  const find = (label: string) => commands.find(c => c.label === label)!
  return { commands, find, patch, setTheme, openLineage }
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

  test('lineage appears only with a selected record', () => {
    expect(build().commands.some(c => c.label.startsWith('Show lineage'))).toBe(false)
    const t = build({ selected: 'd157' })
    t.find('Show lineage of d157').run()
    expect(t.openLineage).toHaveBeenCalledWith('d157')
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
