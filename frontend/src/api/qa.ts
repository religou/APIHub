import { api } from './client'
import type { Ref } from './apis'

export interface Turn {
  role: 'user' | 'assistant'
  content: string
}

export interface Citation {
  id: number
  method: string
  path: string
  name: string
  deprecated: boolean
  system: Ref
  group: Ref
}

export interface Answer {
  answer: string
  citations: Citation[]
}

export const askQuestion = (question: string, history: Turn[]) =>
  api<Answer>('/qa/ask', { method: 'POST', body: JSON.stringify({ question, history }) })

export const rebuildIndex = () => api<{ indexed: number }>('/qa/reindex', { method: 'POST' })
