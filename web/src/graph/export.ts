import { toPng, toSvg } from 'html-to-image'
import type { Bounds } from './layout'

const PAD = 24
/** Safari's canvas area limit, the smallest of the major browsers; past it toPng yields a blank image. */
export const MAX_EXPORT_PIXELS = 16_777_216

export function exportPixelRatio(width: number, height: number) {
  return Math.min(2, Math.sqrt(MAX_EXPORT_PIXELS / (width * height)))
}

// Renders the React Flow viewport at a transform that frames the whole layout, not just the part on
// screen, as the React Flow docs recommend.
export async function exportGraph(format: 'png' | 'svg', b: Bounds) {
  const viewport = document.querySelector<HTMLElement>('.react-flow__viewport')
  if (!viewport) return
  const width = b.width + PAD * 2
  const height = b.height + PAD * 2
  const options = {
    backgroundColor: getComputedStyle(document.body).backgroundColor,
    width,
    height,
    style: { width: `${width}px`, height: `${height}px`, transform: `translate(${PAD - b.x}px, ${PAD - b.y}px) scale(1)` },
    pixelRatio: exportPixelRatio(width, height),
  }
  const url = format === 'png' ? await toPng(viewport, options) : await toSvg(viewport, options)
  const a = document.createElement('a')
  a.href = url
  a.download = `docket-graph.${format}`
  a.click()
}
