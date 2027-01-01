// 与 docs/接口契约.md 的字段一一对应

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

export interface Track {
  name: string
  note: string
  point_count: number
  points?: { lon: number; lat: number; alt: number | null }[]
}

export interface Station {
  id?: string
  time?: string | null
  name: string
  note: string
  lon: number
  lat: number
  alt: number | null
}

export interface RouteSummary {
  id: string
  name: string
  kml_name: string
  track_point_count: number
  invalid_coordinate_count: number
  tracks: Track[]
  stations: Station[]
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
