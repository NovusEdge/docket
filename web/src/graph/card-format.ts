import { problemsOf, type DocketRecord } from '@/lib/model'

const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sept', 'Oct', 'Nov', 'Dec']

/** `2026-09-06T…` becomes `6 Sept`. Read from the string, so the reader's timezone cannot move the day. */
export const shortDate = (ts: string) => `${Number(ts.slice(8, 10))} ${MONTHS[Number(ts.slice(5, 7)) - 1]}`

const ATTENTION_STATES = ['open', 'unassessed', 'disputed']

export const marksOf = (r: DocketRecord): string[] => {
  const marks = problemsOf(r).filter(p => p !== 'disputed')
  return ATTENTION_STATES.includes(r.state) ? [r.state, ...marks] : marks
}

export type DetailLevel = 'full' | 'line' | 'tile'

export const detailLevel = (zoom: number): DetailLevel => (zoom >= 0.6 ? 'full' : zoom >= 0.3 ? 'line' : 'tile')
