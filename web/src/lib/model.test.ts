import { describe, expect, test } from 'vitest'
import { attentionCount, attentionMarks, buildIndex, chipsFor, defaultCentre, needsAttention, matchesFilter, kindCounts, inLinks, linkCount, newestLinked, outLinks, problemsOf, scopedRecords, visibleRecords, type DocketRecord } from './model'

const rec = (id: string, extra: Partial<DocketRecord> = {}): DocketRecord => ({
  id, kind: id.startsWith('c') ? 'claim' : id.startsWith('q') ? 'question' : 'decision',
  state: 'adopted', text: id, ts: `2026-09-0${id.length}T10:00:00+00:00`, branch: 'main', ...extra,
})

describe('buildIndex', () => {
  test('indexes every relation both ways and dedupes support across OR sets', () => {
    const ix = buildIndex([
      rec('c1'), rec('c2'), rec('q1'), rec('d1'),
      rec('d2', { supersedes: ['d1'], answers: ['q1'], supports: [['c1', 'c2'], ['c1']], depends_on: ['d1'] }),
    ])
    expect(outLinks(ix, 'd2').map(l => `${l.kind}:${l.to}`)).toEqual(['sup:d1', 'ans:q1', 'supp:c1', 'supp:c2', 'dep:d1'])
    expect(inLinks(ix, 'c1')).toEqual([{ from: 'd2', to: 'c1', kind: 'supp' }])
  })

  test('drops links to ids that are not in the payload', () => {
    const ix = buildIndex([rec('d2', { supersedes: ['d1'], supports: [['c9']] })])
    expect(outLinks(ix, 'd2')).toEqual([])
  })
})

describe('scopedRecords', () => {
  const records = [rec('d1'), rec('c1'), rec('q1')]
  test('keeps only the ids the server listed as shown', () => {
    expect(scopedRecords({ records, shown: ['c1', 'q1'], title: '' }).map(r => r.id)).toEqual(['c1', 'q1'])
  })
  test('keeps everything when the server did not filter', () => {
    expect(scopedRecords({ records, shown: null, title: '' })).toBe(records)
  })
})

describe('visibleRecords', () => {
  const records = [rec('d1', { retired_by: 'd2' }), rec('d2', { ts: '2026-09-09T00:00:00+00:00' }), rec('c1', { ts: '2026-09-01T00:00:00+00:00' })]
  test('hides retired records when asked and sorts newest first', () => {
    expect(visibleRecords({ records, shown: null, title: '' }, new Set(['retired'])).map(r => r.id)).toEqual(['d2', 'c1'])
  })
  test('restricts to shown ids when the server filtered', () => {
    expect(visibleRecords({ records, shown: ['d2'], title: '' }, new Set()).map(r => r.id)).toEqual(['d2'])
  })
  test('an empty ledger gives no rows', () => {
    expect(visibleRecords({ records: [], shown: null, title: '' }, new Set())).toEqual([])
  })
})

describe('newestLinked', () => {
  const ix = buildIndex([rec('c1'), rec('d1', { supports: [['c1']] }), rec('d2')])
  test('takes the first row, newest first, that has a link', () => {
    expect(newestLinked(ix, [rec('d2'), rec('d1'), rec('c1')])).toBe('d1')
  })
  test('is null when no row has a link', () => {
    expect(newestLinked(ix, [rec('d2')])).toBeNull()
  })
  test('a link to a record the filters hide does not count', () => {
    expect(newestLinked(ix, [rec('d2'), rec('d1')])).toBeNull()
  })
})

describe('defaultCentre', () => {
  test('a poll that adds a newer linked record keeps the centre already shown', () => {
    const ix = buildIndex([rec('c1'), rec('d1', { supports: [['c1']] }), rec('d9', { supports: [['c1']] })])
    expect(defaultCentre('d1', ix, [rec('d9'), rec('d1'), rec('c1')])).toBe('d1')
  })
  test('picks the newest linked record when the old centre is filtered out', () => {
    const ix = buildIndex([rec('c1'), rec('d1', { supports: [['c1']] }), rec('d9', { supports: [['c1']] })])
    expect(defaultCentre('d1', ix, [rec('d9'), rec('c1')])).toBe('d9')
    expect(defaultCentre(null, ix, [rec('d9'), rec('d1'), rec('c1')])).toBe('d9')
  })
})

describe('chipsFor', () => {
  const ix = buildIndex([
    rec('c1'), rec('q1'), rec('d1'),
    rec('d2', { supersedes: ['d1'], answers: ['q1'], supports: [['c1']], depends_on: ['d1'] }),
    rec('d3', { supersedes: ['d2'], depends_on: ['d2'] }),
  ])

  test('names supersede and answer targets and folds support and dependency into cites counts', () => {
    expect(chipsFor(ix, 'd2')).toEqual([
      { kind: 'sup', label: 'replaces d1', target: 'd1' },
      { kind: 'sup', label: 'replaced by d3', target: 'd3' },
      { kind: 'ans', label: 'answers q1', target: 'q1' },
      { kind: 'count', label: 'cites 2', n: 2 },
      { kind: 'count', label: 'cited by 1', n: 1 },
    ])
  })

  test('linkCount adds every link behind the chips', () => {
    expect(linkCount(chipsFor(ix, 'd2'))).toBe(6)
    expect(linkCount(chipsFor(ix, 'c1'))).toBe(1)
  })
})

describe('problemsOf', () => {
  test('names every reason a record needs attention, in a fixed order', () => {
    expect(problemsOf(rec('c1', { support: 'unsupported', review_owed: [{}], state: 'disputed' }))).toEqual(['disputed', 'review owed', 'unsupported'])
    expect(problemsOf(rec('q1', { state: 'open' }))).toEqual(['open'])
    expect(problemsOf(rec('c3', { state: 'unassessed', support: 'unsupported' }))).toEqual(['unassessed', 'unsupported'])
    expect(problemsOf(rec('c2'))).toEqual([])
  })

  test('a conflicted question needs attention and an unbuilt decision does not', () => {
    expect(problemsOf(rec('q3', { state: 'conflicted', conflict: ['c1', 'c2'] }))).toEqual(['conflicted'])
    expect(problemsOf(rec('d5', { kind: 'decision', state: 'adopted', built: false }))).toEqual([])
    expect(problemsOf(rec('d6', { kind: 'decision', state: 'adopted', built: true }))).toEqual([])
  })

  test('a resolved question and an empty review list are fine', () => {
    expect(problemsOf(rec('q2', { state: 'resolved', review_owed: [] }))).toEqual([])
  })
})

describe('needsAttention', () => {
  const records = [
    rec('q1', { state: 'open' }), rec('d1', { review_owed: [{}] }), rec('d2'),
    rec('d3', { state: 'disputed', retired_by: 'd9' }), rec('c1', { support: 'unsupported' }),
  ]
  test('retired records are left out', () => {
    expect(records.filter(needsAttention).map(r => r.id)).toEqual(['q1', 'd1', 'c1'])
    expect(attentionCount(records)).toBe(3)
  })
  test('marks list each reason once and a retired record carries none', () => {
    expect(attentionMarks(rec('q2', { state: 'open', review_owed: [{}] }))).toEqual(['open', 'review owed'])
    expect(attentionMarks(records[3])).toEqual([])
  })
  test('visibleRecords narrows to them on request', () => {
    const p = { records, shown: null, title: '' }
    expect(visibleRecords(p, new Set(), true).map(r => r.id).sort()).toEqual(['c1', 'd1', 'q1'])
    expect(visibleRecords(p, new Set(), false)).toHaveLength(5)
  })
})

describe('kindCounts', () => {
  test('counts live records by kind and retired records apart', () => {
    const records = [rec('c1'), rec('d1', { retired_by: 'd2' }), rec('d2'), rec('d3'), rec('q1'), rec('c2', { retired_by: 'd3' })]
    expect(kindCounts(records)).toEqual({ claim: 1, decision: 2, question: 1, retired: 2 })
  })
})

describe('matchesFilter', () => {
  test('matches the id or the text, ignoring case; an empty needle matches everything', () => {
    const r = rec('d12', { text: 'Installer refresh' })
    expect(matchesFilter(r, 'install')).toBe(true)
    expect(matchesFilter(r, 'd12')).toBe(true)
    expect(matchesFilter(r, 'graph')).toBe(false)
    expect(matchesFilter(r, '')).toBe(true)
  })
})
