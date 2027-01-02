import { request } from './http'
import type {
  MapData,
  RouteDetail,
  RoutePreview,
  RouteQueryResponse,
  RouteSummary,
  RouteUploadResult,
  Station,
  Track,
} from '../types'

export function uploadRoute(file: File, coordSys = 'wgs84') {
  const form = new FormData()
  form.append('file', file)
  form.append('coord_sys', coordSys)
  return request<RouteUploadResult>('/api/routes', { method: 'POST', body: form })
}

export function listRoutes() {
  return request<{ label: string; routes: RouteSummary[] }>('/api/state')
}

export function getRoute(routeId: string) {
  return request<RouteDetail>(`/api/routes/${routeId}`)
}

export function deleteRoute(routeId: string) {
  return request<{ label: string; deleted_route_id: string }>(`/api/routes/${routeId}`, {
    method: 'DELETE',
  })
}

export function routeArchiveUrl(routeId: string) {
  return `/api/routes/${routeId}/archive`
}

export function getRoutePreview(routeId: string) {
  return request<RoutePreview>(`/api/routes/${routeId}/preview`)
}

export function queryRoute(routeId: string, query: string) {
  return request<RouteQueryResponse>('/api/routes/query', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ route_id: routeId, query }),
  })
}

export interface StationInput {
  name: string
  note?: string
  lon: number
  lat: number
  alt?: number | null
  time?: string | null
}

export type StationPatchInput = Partial<StationInput>

export function addStation(routeId: string, input: StationInput) {
  return request<{ label: string; station: Station }>(`/api/routes/${routeId}/stations`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export function patchStation(routeId: string, stationId: string, input: StationPatchInput) {
  return request<{ label: string; station: Station }>(
    `/api/routes/${routeId}/stations/${stationId}`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(input),
    },
  )
}

export function deleteStation(routeId: string, stationId: string) {
  return request<{ label: string; deleted_station_id: string }>(
    `/api/routes/${routeId}/stations/${stationId}`,
    { method: 'DELETE' },
  )
}

export function reorderStations(routeId: string, stationIds: string[]) {
  return request<{ label: string; stations: Station[] }>(
    `/api/routes/${routeId}/stations/order`,
    {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ station_ids: stationIds }),
    },
  )
}

export function patchTrack(routeId: string, trackId: string, input: { name?: string; note?: string | null }) {
  return request<{ label: string; track: Track }>(`/api/routes/${routeId}/tracks/${trackId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export function getMapData() {
  return request<MapData>('/api/map-data')
}
