import { request } from './http'
import type { RouteSummary } from '../types'

export function uploadRoute(file: File) {
  const form = new FormData()
  form.append('file', file)
  return request<{ label: string; route: RouteSummary }>('/api/routes', { method: 'POST', body: form })
}

export function getMapData() {
  return request<{ type: string; features: unknown[] }>('/api/map-data')
}
