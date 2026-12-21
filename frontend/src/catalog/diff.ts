import { fieldLabels, type ApiContent } from '../api/apis'

export const DIFF_FIELDS = [
  'method',
  'path',
  'name',
  'description',
  'parameters',
  'request_body',
  'responses',
  'error_codes',
] as const

export type DiffField = (typeof DIFF_FIELDS)[number]

export interface FieldDiff {
  field: DiffField
  label: string
  before: unknown
  after: unknown
  changed: boolean
}

/** 稳定序列化：对象的键按字母排序，避免键顺序不同被当成变化。 */
export function canonical(value: unknown): string {
  return JSON.stringify(value ?? null, (_, v) =>
    v && typeof v === 'object' && !Array.isArray(v)
      ? Object.fromEntries(Object.entries(v as Record<string, unknown>).sort(([a], [b]) => a.localeCompare(b)))
      : v,
  )
}

/** 逐字段比较当前已发布内容和草稿。 */
export function diffContent(before: ApiContent, after: ApiContent): FieldDiff[] {
  return DIFF_FIELDS.map((field) => {
    const b = before[field]
    const a = after[field]
    return { field, label: fieldLabels[field] ?? field, before: b, after: a, changed: canonical(b) !== canonical(a) }
  })
}

export function formatValue(value: unknown): string {
  if (value === null || value === undefined || value === '') return '（空）'
  if (Array.isArray(value) && value.length === 0) return '（无）'
  return typeof value === 'string' ? value : JSON.stringify(value, null, 2)
}
