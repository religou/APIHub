import { api } from './client'

export const HTTP_METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE', 'HEAD', 'OPTIONS', 'TRACE'] as const

export interface Parameter {
  name: string
  location: 'path' | 'query' | 'header' | 'cookie'
  required: boolean
  type: string
  description: string
}

export interface RequestBody {
  content_type: string
  description: string
  schema: Record<string, unknown> | null
  example: unknown
}

export interface ApiResponse {
  status: string
  description: string
  content_type: string | null
  schema: Record<string, unknown> | null
  example: unknown
}

export interface ErrorCode {
  code: string
  message: string
  description: string
}

/** 一个 API 除归属外的全部内容，手工编辑、草稿和已发布内容共用这个结构。 */
export interface ApiContent {
  method: string
  path: string
  name: string
  description: string
  parameters: Parameter[]
  request_body: RequestBody | null
  responses: ApiResponse[]
  error_codes: ErrorCode[]
}

export interface Ref {
  id: number
  name: string
}

export interface ApiDetail extends ApiContent {
  id: number
  system: Ref
  group: Ref
  ai_fields: string[]
  deprecated: boolean
  can_manage: boolean
  updated_at: string
}

export interface Revision {
  id: number
  kind: 'created' | 'updated' | 'moved' | 'deprecated' | 'undeprecated'
  actor: { id: number; username: string; display_name: string } | null
  source_document_id: number | null
  snapshot: Record<string, unknown>
  changes: FieldChange[]
  created_at: string
}

export const getApi = (id: number) => api<ApiDetail>(`/apis/${id}`)
export const listRevisions = (id: number) => api<Revision[]>(`/apis/${id}/revisions`)
export const createApi = (systemId: number, body: ApiContent & { group_id: number }) =>
  api<ApiDetail>(`/systems/${systemId}/apis`, { method: 'POST', body: JSON.stringify(body) })

export interface FieldChange {
  field: string
  before: unknown
  after: unknown
}

export const editApi = (id: number, body: ApiContent) =>
  api<ApiDetail>(`/apis/${id}`, { method: 'PUT', body: JSON.stringify(body) })
export const moveApi = (id: number, groupId: number) =>
  api<ApiDetail>(`/apis/${id}/move`, { method: 'POST', body: JSON.stringify({ group_id: groupId }) })
export const setDeprecated = (id: number, deprecated: boolean) =>
  api<ApiDetail>(`/apis/${id}/deprecation`, { method: 'POST', body: JSON.stringify({ deprecated }) })

export const fieldLabels: Record<string, string> = {
  method: '方法',
  path: '路径',
  name: '名称',
  description: '描述',
  parameters: '请求参数',
  request_body: '请求体',
  responses: '返回值',
  error_codes: '错误码',
  group_id: '分组',
  deprecated: '废弃状态',
}
