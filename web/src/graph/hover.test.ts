import { expect, test, vi } from 'vitest'
import { HoverStore, litBy } from './hover'

const edges = [
  { id: 'a', source: 'c1', target: 'd1' },
  { id: 'b', source: 'd1', target: 'd2' },
  { id: 'c', source: 'c3', target: 'c1' },
]

test('hovering a card lights its links and the cards at their other ends', () => {
  expect(new Set(litBy(edges, 'n:d1'))).toEqual(new Set(['n:d1', 'e:a', 'n:c1', 'e:b', 'n:d2']))
})

test('hovering a link lights it and its two cards only', () => {
  expect(new Set(litBy(edges, 'e:c'))).toEqual(new Set(['e:c', 'n:c3', 'n:c1']))
})

test('marks follow the hover and clear with it', () => {
  const s = new HoverStore()
  expect(s.mark('n:c3')).toBe('')
  s.set('n:d1', litBy(edges, 'n:d1'))
  expect([s.mark('n:d1'), s.mark('n:c1'), s.mark('e:a'), s.mark('n:c3'), s.mark('e:c')]).toEqual(['hot', 'lit', 'lit', 'dim', 'dim'])
  s.set(null, [])
  expect(s.mark('n:c3')).toBe('')
})

test('subscribers hear each change until they unsubscribe', () => {
  const s = new HoverStore()
  const heard = vi.fn()
  const stop = s.subscribe(heard)
  s.set('e:a', ['e:a'])
  stop()
  s.set(null, [])
  expect(heard).toHaveBeenCalledTimes(1)
})

test('a search lights its matches and dims the rest until it clears', () => {
  const s = new HoverStore()
  s.search(['n:d1'])
  expect(s.mark('n:d1')).toBe('lit')
  expect(s.mark('n:d2')).toBe('dim')
  expect(s.mark('e:a')).toBe('dim')
  s.search(null)
  expect(s.mark('n:d2')).toBe('')
})

test('a hover takes over from a search and hands back when it ends', () => {
  const s = new HoverStore()
  s.search(['n:d1'])
  s.set('n:d2', ['n:d2'])
  expect(s.mark('n:d1')).toBe('dim')
  expect(s.mark('n:d2')).toBe('hot')
  s.set(null, [])
  expect(s.mark('n:d1')).toBe('lit')
})
