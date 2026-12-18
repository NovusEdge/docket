import type { Hidden } from './model'

export type EmptyAction = 'clear-filter' | 'show-attention-off' | 'show-all-kinds' | 'open-timeline'
export interface EmptyState { title: string; body: string; command?: string; action?: { label: string; does: EmptyAction } }

const HIDDEN_NOUN = { claim: 'Claims', decision: 'Decisions', question: 'Questions', retired: 'Retired records' } as const

/** Why the list is empty, naming the filters responsible and the one step that undoes them. */
export function explainEmpty({ total, hidden, attn, filter, listedBeforeFilter }: {
  total: number
  hidden: Hidden
  attn: boolean
  filter: string
  /** Rows the toggles leave, before the text filter. */
  listedBeforeFilter: number
}): EmptyState {
  if (total === 0) return { title: 'No records yet.', body: 'Record the first one with', command: 'docket claim "your proposition"' }
  if (filter.trim() && listedBeforeFilter > 0) {
    return { title: 'No record matches the filter.', body: `Nothing contains "${filter.trim()}".`, action: { label: 'Clear filter', does: 'clear-filter' } }
  }
  if (attn) {
    return { title: 'Nothing needs attention.', body: 'Only records that need attention are shown.', action: { label: 'Show all records', does: 'show-attention-off' } }
  }
  if (hidden.size) {
    const names = [...hidden].map(k => HIDDEN_NOUN[k])
    return { title: 'Everything is hidden.', body: `${names.join(', ')} ${names.length === 1 ? 'is' : 'are'} switched off.`, action: { label: 'Show all kinds', does: 'show-all-kinds' } }
  }
  return { title: 'Nothing to show.', body: 'This launch limited the records to a selection that matches none.' }
}
