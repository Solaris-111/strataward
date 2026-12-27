import { request } from './http'
import type { Hazard } from '../types'

export function addHazard(input: { title: string; note: string; lat: number; lon: number }) {
  return request<{ label: string; hazard: Hazard }>('/api/hazards', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
}

export function listHazards() {
  return request<{ label: string; hazards: Hazard[] }>('/api/hazards')
}
