import type { DocketRecord } from '@/lib/model'
import type { GraphInput } from './elk-input'

export const WHOLE_REPO = 'Whole repository'

/** The first path segment of the record's first scope entry; a root file, a glob with no directory, an empty scope or `.` is the whole repository. */
export function areaOf(r: DocketRecord): string {
  const first = r.scope?.[0]?.trim().replace(/^\.\//, '')
  if (!first || first === '.') return WHOLE_REPO
  const [segment, ...rest] = first.split('/')
  if (!rest.length && /[.*?[]/.test(segment)) return WHOLE_REPO
  return `${segment}/`
}

/** Areas with their records, the area holding the newest record first. */
export function areaGroups(input: GraphInput): { label: string; ids: string[] }[] {
  const groups = new Map<string, DocketRecord[]>()
  for (const r of input.nodes) groups.set(areaOf(r), [...(groups.get(areaOf(r)) ?? []), r])
  const newest = (g: DocketRecord[]) => g.reduce((a, b) => (a.ts >= b.ts ? a : b)).ts
  return [...groups.entries()]
    .sort(([, a], [, b]) => newest(b).localeCompare(newest(a)))
    .map(([label, rs]) => ({ label, ids: rs.map(r => r.id) }))
}
