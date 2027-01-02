import type { Gps, Hazard, RouteSummary } from '../types'
import type { Picture } from '../store'

export type LocationGroup = {
  x: number
  y: number
  stations: number[]
  alerts: Hazard[]
  images: Picture[]
}

// Group by screen distance without changing the coordinates used for records or export.
export function locations(
  route: RouteSummary,
  hazards: Hazard[],
  photos: Picture[],
  layers: boolean[],
  screen: (g: Gps) => { left: number; top: number },
  radius: number,
) {
  const cells = new Map<string, LocationGroup[]>(),
    all: LocationGroup[] = []
  function group(g: Gps) {
    const { left: x, top: y } = screen(g)
    const u = Math.floor(x / radius),
      v = Math.floor(y / radius)
    let best: LocationGroup | undefined,
      distance = radius
    for (let i = u - 1; i <= u + 1; i++)
      for (let j = v - 1; j <= v + 1; j++) {
        for (const item of cells.get(i + ',' + j) || []) {
          const d = Math.max(Math.abs(x - item.x), Math.abs(y - item.y))
          if (d < distance) {
            best = item
            distance = d
          }
        }
      }
    if (best) return best
    const key = u + ',' + v
    const item: LocationGroup = { x, y, stations: [], alerts: [], images: [] }
    if (!cells.has(key)) cells.set(key, [])
    cells.get(key)!.push(item)
    all.push(item)
    return item
  }
  if (layers[1]) route.stations.forEach((s, i) => group(s).stations.push(i))
  if (layers[2]) hazards.forEach((a) => group(a).alerts.push(a))
  if (layers[3])
    photos.forEach((p) => {
      if (p.gps) group(p.gps).images.push(p)
    })
  return all
}
