import { api } from './client'

export type LlmKind = 'chat' | 'embedding'

export interface LlmConfig {
  kind: LlmKind
  base_url: string
  model: string
  has_api_key: boolean
  updated_at: string | null
}

export interface LlmConfigInput {
  base_url: string
  model: string
  /** 不传表示保留原来的密钥 */
  api_key?: string
}

export const listLlmConfig = () => api<LlmConfig[]>('/llm-config')
export const saveLlmConfig = (kind: LlmKind, body: LlmConfigInput) =>
  api<LlmConfig>(`/llm-config/${kind}`, { method: 'PUT', body: JSON.stringify(body) })
export const testLlmConfig = (kind: LlmKind, body: Partial<LlmConfigInput>) =>
  api<{ ok: boolean; error: string | null }>(`/llm-config/${kind}/test`, { method: 'POST', body: JSON.stringify(body) })
export const getLlmStatus = () => api<{ chat: boolean; embedding: boolean }>('/llm-status')
