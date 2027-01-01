import { useEffect, useRef } from 'react'
import { Map } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'

type Pt = [number, number]
export type Camera = { center: Pt; zoom: number; bounds: [Pt, Pt, Pt, Pt]; height: number; width: number }
// The file preview uses the same crop and projection without a worker or WebGL.
export default function GeoBase({ camera, aerial }: { camera: Camera; aerial: string }) {
  const host = useRef<HTMLDivElement>(null)
  const ref = useRef<Map | null>(null)
  const initial = useRef(camera)
  useEffect(() => {
    const { center, zoom, bounds } = initial.current
    let map: Map
    try {
      map = new Map({
        container: host.current!,
        interactive: false,
        attributionControl: false,
        center,
        zoom,
        minZoom: 0,
        maxZoom: 24,
        renderWorldCopies: false,
        style: {
          version: 8,
          sources: { usgs: { type: 'image', url: aerial, coordinates: bounds } },
          layers: [{ id: 'usgs', type: 'raster', source: 'usgs', paint: { 'raster-fade-duration': 0 } }],
        },
      })
    } catch {
      return
    }
    ref.current = map
    return () => {
      ref.current = null
      map.remove()
    }
  }, [aerial])
  useEffect(() => {
    ref.current?.resize()
  }, [camera.width, camera.height])
  useEffect(() => {
    ref.current?.jumpTo({ center: camera.center, zoom: camera.zoom })
  }, [camera.center, camera.zoom])
  return <div ref={host} className="geobase" />
}
