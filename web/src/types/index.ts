// 与 docs/接口契约.md 的字段一一对应（2026-12-31 后端2 v1 契约同步）

export interface Gps {
  lat: number
  lon: number
}

export interface Photo {
  id: string
  name: string
  width: number
  height: number
  gps: Gps | null
  gps_status: string
}

export interface TrackPoint {
  lon: number
  lat: number
  alt: number | null
  time: string | null
}

export interface Track {
  id: string
  name: string
  note: string
  point_count: number
  start_time: string | null
  end_time: string | null
  time_status: string
  points?: TrackPoint[]
}

export interface Station {
  id: string
  name: string
  note: string
  lon: number
  lat: number
  alt: number | null
  time: string | null
  time_status: string
  sort_order: number
}

export type CoordSys = string // wgs84 | gcj02 | bd09 | EPSG:<code>（由后端校验）

export interface RouteSummary {
  id: string
  name: string
  kml_name: string
  track_point_count: number
  invalid_coordinate_count: number
  invalid_time_count: number
  coord_sys: CoordSys
  uploaded_at: string
  tracks: Track[]
  stations: Station[]
}

export interface RouteDetail {
  label: string
  route: RouteSummary
  tracks: (Track & { points: TrackPoint[] })[]
  stations: Station[]
}

export interface RouteUploadResult {
  label: string
  route: RouteSummary
}

export interface RouteQuerySource {
  title: string
  url: string
  fetched_at: string
  scope: string
}

export interface RouteQueryResponse {
  label: string
  status: 'online' | 'offline'
  sources: RouteQuerySource[]
  cached_at: string | null
  message?: string
}

export interface ChecklistItem {
  item: string
  source: string
}

export interface RoutePreview {
  label: string
  route_id: string
  generated_at: string
  checklist: ChecklistItem[]
}

export interface Citation {
  ref: number
  doc_id: string
  title: string
  chunk: number
  excerpt: string
}

export interface Document {
  id: string
  title: string
  chunk_count: number
}

export interface Hazard {
  id: string
  title: string
  note: string
  lat: number
  lon: number
  created_at: string
}

export interface AppState {
  label: string
  photos: Photo[]
  routes: RouteSummary[]
  notebook: string
}

export interface GeoJsonFeature {
  type: 'Feature'
  id: string
  geometry: {
    type: 'Point' | 'LineString'
    coordinates: [number, number] | [number, number][]
  }
  properties: Record<string, unknown> & {
    feature_id: string
    type: 'route' | 'station' | 'photo' | 'hazard'
    name: string
  }
}

export interface MapData {
  type: 'FeatureCollection'
  features: GeoJsonFeature[]
}
