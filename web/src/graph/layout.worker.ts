import { placeCards, type Hood, type LayoutName } from './layout'

self.onmessage = (e: MessageEvent<{ seq: number; hood: Hood; layout: LayoutName }>) => {
  const { seq, hood, layout } = e.data
  postMessage({ seq, laid: placeCards(hood, layout) })
}
