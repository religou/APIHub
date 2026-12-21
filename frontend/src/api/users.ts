import { api } from './client'
import type { Role, User } from './auth'

export const listUsers = () => api<User[]>('/users')

export const createUser = (body: { username: string; display_name: string; password: string; role: Role }) =>
  api<User>('/users', { method: 'POST', body: JSON.stringify(body) })

export const updateUser = (id: number, body: Partial<Pick<User, 'display_name' | 'role' | 'is_active'>>) =>
  api<User>(`/users/${id}`, { method: 'PATCH', body: JSON.stringify(body) })

export const resetPassword = (id: number, password: string) =>
  api<void>(`/users/${id}/reset-password`, { method: 'POST', body: JSON.stringify({ password }) })

export const changeOwnPassword = (old_password: string, new_password: string) =>
  api<void>('/auth/password', { method: 'POST', body: JSON.stringify({ old_password, new_password }) })
