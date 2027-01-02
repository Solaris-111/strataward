import { request } from './http'
import type { Citation, Document } from '../types'

export function listDocuments() {
  return request<{ label: string; documents: Document[] }>('/api/documents')
}

export function ask(question: string) {
  return request<{ label: string; answer: string; citations: Citation[] }>('/api/ask', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question }),
  })
}

export function uploadDocument(file: File) {
  const form = new FormData()
  form.append('file', file)
  return request<{ label: string; document: Document }>('/api/documents', {
    method: 'POST',
    body: form,
  })
}
