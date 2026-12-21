import { api } from './client'
import type { ApiContent, Ref } from './apis'

export type DocumentStatus = 'processing' | 'completed' | 'failed'
export type DraftStatus = 'pending' | 'approved' | 'rejected' | 'superseded'

export interface Actor {
    id: number
    username: string
    display_name: string
}

export interface SourceDocument {
    id: number
    filename: string
    size: number
    system: Ref | null
    uploader: Actor | null
    status: DocumentStatus
    error: string | null
    item_errors: string[]
    draft_count: number
    pending_count: number
    can_manage: boolean
    created_at: string
    processed_at: string | null
}

export interface Draft {
    id: number
    document_id: number
    system: Ref | null
    group: Ref | null
    proposed_group: string | null
    api_id: number | null
    kind: 'new' | 'update'
    method: string
    path: string
    name: string
    content: ApiContent
    ai_fields: string[]
    status: DraftStatus
    reject_reason: string | null
    reviewer: Actor | null
    reviewed_at: string | null
    created_at: string
    current: ApiContent | null
    can_review: boolean
}

export const documentStatusLabels: Record<
    DocumentStatus,
    { text: string; color: string }
> = {
    processing: { text: '整理中', color: 'processing' },
    completed: { text: '已完成', color: 'success' },
    failed: { text: '整理失败', color: 'error' },
}

export const draftStatusLabels: Record<
    DraftStatus,
    { text: string; color: string }
> = {
    pending: { text: '待审核', color: 'gold' },
    approved: { text: '已通过', color: 'green' },
    rejected: { text: '已驳回', color: 'red' },
    superseded: { text: '已被取代', color: 'default' },
}

export const listDocuments = () => api<SourceDocument[]>('/documents')
export const getDocument = (id: number) =>
    api<SourceDocument>(`/documents/${id}`)
export const reprocessDocument = (id: number) =>
    api<SourceDocument>(`/documents/${id}/reprocess`, { method: 'POST' })
export const documentFileUrl = (id: number) => `/api/documents/${id}/file`

export function uploadDocument(
    file: File,
    systemId: number | null,
    isComplete = false,
): Promise<SourceDocument> {
    const form = new FormData()
    form.append('file', file)
    if (systemId !== null) form.append('system_id', String(systemId))
    form.append('is_complete', String(isComplete))
    return api<SourceDocument>('/documents', { method: 'POST', body: form })
}

export function listDrafts(
    params: {
        document_id?: number
        system_id?: number
        status?: DraftStatus
    } = {},
) {
    const q = new URLSearchParams()
    for (const [k, v] of Object.entries(params))
        if (v !== undefined) q.set(k, String(v))
    return api<Draft[]>(`/drafts?${q}`)
}

export const approveDraft = (
    id: number,
    groupId?: number,
    content?: ApiContent,
) =>
    api<{ api_id: number }>(`/drafts/${id}/approve`, {
        method: 'POST',
        body: JSON.stringify({
            group_id: groupId ?? null,
            content: content ?? null,
        }),
    })

export interface BatchResult {
    draft_id: number
    ok: boolean
    api_id: number | null
    error: string | null
}

export const batchApprove = (draftIds: number[], groupId?: number) =>
    api<BatchResult[]>('/drafts/batch-approve', {
        method: 'POST',
        body: JSON.stringify({
            draft_ids: draftIds,
            group_id: groupId ?? null,
        }),
    })

export const rejectDraft = (id: number, reason: string) =>
    api<void>(`/drafts/${id}/reject`, {
        method: 'POST',
        body: JSON.stringify({ reason }),
    })

export const listUnassignedDrafts = () =>
    api<Draft[]>('/drafts?unassigned=true')

export const assignDraft = (id: number, systemId: number) =>
    api<Draft>(`/drafts/${id}/assign`, {
        method: 'POST',
        body: JSON.stringify({ system_id: systemId }),
    })

export type HintStatus = 'pending' | 'accepted' | 'dismissed'

export interface DeprecationHint {
  id: number
  api: { id: number; method: string; path: string; name: string; deprecated: boolean }
  system: Ref
  document_id: number
  status: HintStatus
  handled_by: Actor | null
  handled_at: string | null
  created_at: string
  can_handle: boolean
}

export const listHints = (status?: HintStatus) =>
  api<DeprecationHint[]>(`/deprecation-hints${status ? `?status=${status}` : ''}`)
export const acceptHint = (id: number) => api<DeprecationHint>(`/deprecation-hints/${id}/accept`, { method: 'POST' })
export const dismissHint = (id: number) => api<DeprecationHint>(`/deprecation-hints/${id}/dismiss`, { method: 'POST' })
