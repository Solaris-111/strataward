import { request } from './http'

export function generateNotebook() {
  return request<{ label: string; notebook: string }>('/api/notebook', { method: 'POST' })
}
