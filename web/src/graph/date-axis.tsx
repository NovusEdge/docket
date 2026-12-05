import { useStore } from '@xyflow/react'
import type { Axis } from './arrange'

export const AXIS_HEIGHT = 28
// Labels closer than this on screen are dropped, so zooming out thins them.
const LABEL_SPACE = 58

/** A strip pinned to the top of the canvas whose ticks follow the viewport's x pan and zoom. */
export function DateAxis({ axis }: { axis: Axis }) {
  const [tx, , zoom] = useStore(st => st.transform)
  const width = useStore(st => st.width)
  const screen = (x: number) => x * zoom + tx
  let lastLabel = -Infinity
  const ticks = axis.ticks.map(t => ({ ...t, sx: screen(t.x) })).filter(t => t.sx > -40 && t.sx < width + 40)
  const labelled = ticks.map(t => {
    const show = t.sx - lastLabel >= LABEL_SPACE
    if (show) lastLabel = t.sx
    return { ...t, show }
  })
  return (
    <div className="pointer-events-none absolute inset-x-0 top-0 z-[5] overflow-hidden border-b border-rule bg-paper font-mono text-xs text-ink-3" style={{ height: AXIS_HEIGHT }}>
      {labelled.map(t => (
        <span key={t.x} className="absolute bottom-0 border-l border-rule pl-1 leading-none" style={{ left: t.sx, height: t.show ? 14 : 6, paddingBottom: 2 }}>
          {t.show ? t.label : ''}
        </span>
      ))}
      {zoom >= 0.35 && axis.breaks.map(b => (
        <span key={`b${b.x}`} className="absolute top-1 -translate-x-1/2 whitespace-nowrap text-ink-2" style={{ left: screen(b.x) }}>
          {`⋯ ${b.days}d`}
        </span>
      ))}
    </div>
  )
}
