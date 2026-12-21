import { api } from './client'

export type Role = 'platform_admin' | 'system_owner' | 'viewer'

export interface User {
  id: number
  username: string
  display_name: string
  role: Role
  is_active: boolean
}

export const roleLabels: Record<Role, string> = {
  platform_admin: '平台管理员',
  system_owner: '系统负责人',
  viewer: '查看者',
}

export const login = (username: string, password: string) =>
  api<User>('/auth/login', { method: 'POST', body: JSON.stringify({ username, password }) })

export const logout = () => api<void>('/auth/logout', { method: 'POST' })

export const fetchMe = () => api<User>('/auth/me')
