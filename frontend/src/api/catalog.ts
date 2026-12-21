import { api } from './client'

export interface Owner {
  id: number
  username: string
  display_name: string
}

export interface ApiSummary {
  id: number
  method: string
  path: string
  name: string
  deprecated: boolean
}

export interface Group {
  id: number
  system_id: number
  name: string
  apis: ApiSummary[]
}

export interface System {
  id: number
  name: string
  description: string
  owners: Owner[]
  groups: Group[]
  can_manage: boolean
}

export interface SystemInput {
  name: string
  description: string
  owner_ids: number[]
}

export const listSystems = () => api<System[]>('/systems')
export const createSystem = (body: SystemInput) => api<System>('/systems', { method: 'POST', body: JSON.stringify(body) })
export const updateSystem = (id: number, body: Partial<SystemInput>) =>
  api<System>(`/systems/${id}`, { method: 'PATCH', body: JSON.stringify(body) })
export const deleteSystem = (id: number) => api<void>(`/systems/${id}`, { method: 'DELETE' })

export const createGroup = (systemId: number, name: string) =>
  api<Group>(`/systems/${systemId}/groups`, { method: 'POST', body: JSON.stringify({ name }) })
export const renameGroup = (id: number, name: string) =>
  api<Group>(`/groups/${id}`, { method: 'PATCH', body: JSON.stringify({ name }) })
export const deleteGroup = (id: number) => api<void>(`/groups/${id}`, { method: 'DELETE' })
