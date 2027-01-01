import { request } from './http'
import type { RouteSummary, Station } from '../types'

export function uploadRoute(file: File, coordSys = 'wgs84') {
  const form = new FormData()
  form.append('file', file)
  form.append('coord_sys', coordSys)
  return request<{ label: string; route: RouteSummary }>('/api/routes', { method: 'POST', body: form })
}

export function getMapData() {
  return request<{ type: string; features: unknown[] }>('/api/map-data')
}

export function addStation(routeId: string, station: Station) {
  return request<{ station: Station }>('/api/routes/' + encodeURIComponent(routeId) + '/stations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(station),
  })
}

export function getRoutePreview(routeId: string) {
  return request<{ checklist: { item: string; source: string }[] }>(
    '/api/routes/' + encodeURIComponent(routeId) + '/preview',
  )
}
