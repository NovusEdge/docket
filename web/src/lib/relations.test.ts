import { describe, expect, test } from 'vitest'
import { buildIndex, type DocketRecord } from './model'
import { evidenceRefs, relationSections, relativeAge, type DetailRecord } from './relations'

const rec = (id: string, extra: Partial<DetailRecord> = {}): DetailRecord => ({
  id, kind: id.startsWith('c') ? 'claim' : id.startsWith('q') ? 'question' : 'decision',
  state: 'adopted', text: `text of ${id}`, ts: '2026-09-05T10:00:00+00:00', branch: 'main', ...extra,
})
const sections = (records: DocketRecord[], id: string) => relationSections(buildIndex(records), id)

describe('relationSections', () => {
  test('orders sections and counts retired entries in the suffix', () => {
    const out = sections([
      rec('d1', { retired_by: 'd4' }), rec('d2', { retired_by: 'd4' }), rec('c1'), rec('c2'),
      rec('d4', { supersedes: ['d1', 'd2'], supports: [['c1', 'c2']] }),
    ], 'd4')
    expect(out.map(s => [s.label, s.suffix, s.entries.map(e => e.record.id)])).toEqual([
      ['Replaces', '2 retired', ['d2', 'd1']],
      ['Cites', '2', ['c2', 'c1']],
    ])
  })

  test('a mixed section shows the total, then how many are retired', () => {
    const out = sections([rec('c1', { retired_by: 'c9' }), rec('c2'), rec('d4', { supports: [['c1', 'c2']] })], 'd4')
    expect(out[0].suffix).toBe('2 · 1 retired')
  })

  test('incoming links get the reverse labels', () => {
    const out = sections([rec('q1'), rec('d1', { answers: ['q1'] }), rec('d2', { supersedes: ['d1'] })], 'd1')
    expect(out.map(s => s.label)).toEqual(['Replaced by', 'Answers'])
  })

  test('blocked_by drops the record itself and ids the payload lacks', () => {
    const out = sections([rec('d1'), rec('d2', { blocked_by: ['d2', 'd1', 'd99'] })], 'd2')
    expect(out).toEqual([expect.objectContaining({ label: 'Blocked by', entries: [expect.objectContaining({ record: expect.objectContaining({ id: 'd1' }) })] })])
  })

  test('lost grounds keep the reason for the right-hand column', () => {
    const out = sections([rec('d66'), rec('c30', { lost_grounds: [{ ground: 'd66', because: 'reverse' }, { ground: 'd77', because: 'gone' }] })], 'c30')
    expect(out).toHaveLength(1)
    expect(out[0].label).toBe('Lost grounds')
    expect(out[0].entries.map(e => [e.record.id, e.note])).toEqual([['d66', 'reverse']])
  })

  test('newest entry first within a section', () => {
    const out = sections([
      rec('c1', { ts: '2026-09-01T10:00:00+00:00' }), rec('c2', { ts: '2026-09-03T10:00:00+00:00' }),
      rec('d3', { supports: [['c1', 'c2']] }),
    ], 'd3')
    expect(out[0].entries.map(e => e.record.id)).toEqual(['c2', 'c1'])
  })

  test('a record with no relations has no sections', () => {
    expect(sections([rec('d1')], 'd1')).toEqual([])
  })
})

describe('evidenceRefs', () => {
  test('keeps refs and ignores entries without one', () => {
    expect(evidenceRefs([{ ref: 'https://x.test/a' }, { ref: 'docs/spec.md' }, {}])).toEqual([
      { ref: 'https://x.test/a', isUrl: true }, { ref: 'docs/spec.md', isUrl: false },
    ])
  })
  test('tolerates a missing list', () => {
    expect(evidenceRefs(undefined)).toEqual([])
  })
})

describe('relativeAge', () => {
  const now = Date.parse('2026-12-05T12:00:00Z')
  const age = (ts: string) => relativeAge(ts, now)
  test.each([
    ['2026-12-05T11:59:40Z', 'just now'],
    ['2026-12-05T11:30:00Z', '30 minutes ago'],
    ['2026-12-05T09:00:00Z', '3 hours ago'],
    ['2026-12-04T09:00:00Z', 'yesterday'],
    ['2026-11-28T12:00:00Z', '7 days ago'],
    ['2026-10-16T12:00:00Z', '7 weeks ago'],
    ['2026-03-05T12:00:00Z', '9 months ago'],
    ['2024-12-05T12:00:00Z', '2 years ago'],
  ])('%s reads %s', (ts, expected) => expect(age(ts)).toBe(expected))
})
