import { useEffect, useRef, useState } from 'react'
import type { Hood, Laid, LayoutName } from './layout'

export interface Placed { hood: Hood; layout: LayoutName; laid: Laid }

// Lays out off the main thread. The previous result stays on screen until the next one lands, which
// lets the cards glide; a reply to an older request is dropped, so fast clicks end on the last one.
export function useLayout(hood: Hood, layout: LayoutName): Placed | null {
  const [placed, setPlaced] = useState<Placed | null>(null)
  const worker = useRef<Worker | null>(null)
  const seq = useRef(0)

  useEffect(() => {
    const w = new Worker(new URL('./layout.worker.ts', import.meta.url), { type: 'module' })
    worker.current = w
    return () => w.terminate()
  }, [])

  useEffect(() => {
    const w = worker.current!
    const id = ++seq.current
    const onMessage = (e: MessageEvent<{ seq: number; laid: Laid }>) => {
      if (e.data.seq === id) setPlaced({ hood, layout, laid: e.data.laid })
    }
    w.addEventListener('message', onMessage)
    w.postMessage({ seq: id, hood, layout })
    return () => w.removeEventListener('message', onMessage)
  }, [hood, layout])

  return placed
}
