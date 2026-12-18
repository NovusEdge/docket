import { createContext, useContext, useSyncExternalStore } from 'react'

export type Mark = '' | 'hot' | 'lit' | 'dim'

// Hover lives outside React state so the node and edge arrays keep their identity while the pointer
// moves: each card and link subscribes to its own mark and re-renders only when that mark changes.
export class HoverStore {
  private hot: string | null = null
  private lit = new Set<string>()
  private listeners = new Set<() => void>()

  subscribe = (listener: () => void) => {
    this.listeners.add(listener)
    return () => { this.listeners.delete(listener) }
  }

  set(hot: string | null, lit: Iterable<string>) {
    this.hot = hot
    this.lit = new Set(lit)
    this.listeners.forEach(l => l())
  }

  mark(key: string): Mark {
    if (!this.hot) return ''
    return key === this.hot ? 'hot' : this.lit.has(key) ? 'lit' : 'dim'
  }
}

/** The keys a hover on `hot` lights: the element itself, the links touching it and the cards at their ends. */
export function litBy(edges: { id: string; source: string; target: string }[], hot: string): string[] {
  const keys = [hot]
  for (const e of edges) {
    if (hot === `e:${e.id}` || hot === `n:${e.source}` || hot === `n:${e.target}`) keys.push(`e:${e.id}`, `n:${e.source}`, `n:${e.target}`)
  }
  return keys
}

export const HoverContext = createContext<HoverStore>(new HoverStore())

export function useMark(key: string): Mark {
  const store = useContext(HoverContext)
  return useSyncExternalStore(store.subscribe, () => store.mark(key))
}
