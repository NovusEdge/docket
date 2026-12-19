import { placeCards, type Forces, type Hood, type LayoutName } from './layout'

self.onmessage = (e: MessageEvent<{ seq: number; hood: Hood; layout: LayoutName; forces: Forces }>) => {
  const { seq, hood, layout, forces } = e.data
  postMessage({ seq, laid: placeCards(hood, layout, forces) })
}
