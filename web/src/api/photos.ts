import { request } from './http'
import type { AppState, Photo } from '../types'

export function uploadPhoto(file: File) {
  const form = new FormData()
  form.append('file', file)
  return request<{ label: string; photo: Photo }>('/api/photos', { method: 'POST', body: form })
}

export function getState() {
  return request<AppState>('/api/state')
}
