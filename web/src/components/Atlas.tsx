import { lazy, Suspense, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Maximize, Minus, Plus, Camera, MapPin } from 'lucide-react'
import type { Gps, Hazard, RouteSummary } from '../types'
import { locations, type LocationGroup } from './locations'
import { num, photoName, sample, type Picture } from '../store'
import aerial from '../media/map0.jpg'

const GeoBase = lazy(() => import('./GeoBase'))
function pair(p: XY): [number, number] {
  const g = inverse(p)
  return [g.lon, g.lat]
}
type XY = { x: number; y: number }
type Props = {
  route: RouteSummary
  index: number
  select: (i: number) => void
  hazards?: Hazard[]
  photos?: Picture[]
  openHazard?: (h: Hazard) => void
  openPhoto?: (p: Picture) => void
  layers?: boolean[]
  pick?: (g: Gps) => void
  pin?: Gps
  small?: boolean
  side?: boolean
  openGroup?: (g: LocationGroup) => void
  onBlank?: () => void
}
const size = 2 ** 23 * 0.7,
  rad = Math.PI / 180
// The 1440 × 900 aerial crop is registered to a fixed point in Web Mercator.
function project(g: Gps) {
  return {
    x: 514 + ((g.lon + 119.655) * size) / 360,
    y:
      472 +
      ((Math.asinh(Math.tan(37.72 * rad)) -
        Math.asinh(Math.tan(Math.max(-85.051, Math.min(85.051, g.lat)) * rad))) *
        size) /
        (2 * Math.PI),
  }
}
function inverse(p: XY): Gps {
  return {
    lon: ((p.x - 514) * 360) / size - 119.655,
    lat: Math.atan(Math.sinh(Math.asinh(Math.tan(37.72 * rad)) - ((p.y - 472) * 2 * Math.PI) / size)) / rad,
  }
}
const origin = { x: 0, y: 0, k: 1 }
export default function Atlas({
  route,
  index,
  select,
  hazards = [],
  photos = [],
  openHazard,
  openPhoto,
  layers = [true, true, true, false],
  pick,
  pin,
  small,
  side,
  openGroup,
  onBlank,
}: Props) {
  const wrap = useRef<HTMLDivElement>(null)
  const [box, setBox] = useState({ w: 0, h: 0 })
  const [move, update] = useState(origin)
  const drag = useRef(new Map<number, XY>())
  const shifted = useRef(false)
  useLayoutEffect(() => {
    const obs = new ResizeObserver(([e]) => setBox({ w: e.contentRect.width, h: e.contentRect.height }))
    obs.observe(wrap.current!)
    return () => obs.disconnect()
  }, [])
  const { w, h } = box
  const geo = useMemo(() => {
    const lines = route.tracks.map((t) => (t.points || []).map(project))
    const dots = route.stations.map(project)
    let l = Infinity,
      t = Infinity,
      r = -Infinity,
      b = -Infinity
    for (const p of [...lines.flat(), ...dots]) {
      l = Math.min(l, p.x)
      r = Math.max(r, p.x)
      b = Math.max(b, p.y)
      t = Math.min(t, p.y)
    }
    return {
      lines,
      dots,
      cx: (l + r) / 2,
      cy: (t + b) / 2,
      dx: Math.max(100, r - l),
      dy: Math.max(100, b - t),
      inside: l >= 0 && r <= 1440 && t >= 0 && b <= 900,
    }
  }, [route])
  const area = w - ((side || !!pick) && w > 850 ? Math.min(416, w * 0.31) : 0)
  const factor = Math.max(
    0.00001,
    Math.min((area * (small ? 0.78 : w <= 850 ? 0.78 : 0.75)) / geo.dx, (h * 0.54) / geo.dy),
  )
  const ox = area / 2,
    oy = h * (small ? 0.54 : w <= 850 ? 0.57 : 0.54)
  const scale = move.k * factor,
    x = ox - geo.cx * scale + move.x,
    y = oy - geo.cy * scale + move.y
  function screen(p: XY) {
    return { left: x + p.x * scale, top: y + p.y * scale }
  }
  function zoom(ratio: number, cx = ox, cy = oy) {
    update((m) => {
      const k = Math.min(24, Math.max(0.4, m.k * ratio)),
        r = k / m.k
      return { k, x: m.x * r + (cx - ox) * (1 - r), y: m.y * r + (cy - oy) * (1 - r) }
    })
  }
  function locate(cx: number, cy: number) {
    const g = inverse({ x: (cx - x) / scale, y: (cy - y) / scale })
    if (Math.abs(g.lon) <= 180) pick?.(g)
  }
  const center = inverse({ x: (ox - x) / scale, y: (oy - y) / scale })
  const meters = (40075016.69 * Math.cos(center.lat * rad)) / (size * scale)
  const groups = locations(route, hazards, photos, layers, (g) => screen(project(g)), small ? 36 : 54)
  const length =
    [
      0.01, 0.02, 0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000,
      50000, 100000, 200000, 500000, 1000000, 2000000, 5000000,
    ]
      .filter((m) => m / meters <= (w <= 850 ? 55 : 108))
      .pop() || 1
  return (
    <div
      className={'atlas ' + (small ? 'mini ' : '') + (pick ? 'picking' : '')}
      ref={wrap}
      tabIndex={0}
      aria-label="调查地图，可拖动、缩放或用方向键平移"
      onKeyDown={(e) => {
        if (e.target !== e.currentTarget) return
        const a: Record<string, number[]> = {
          ArrowUp: [0, 30],
          ArrowDown: [0, -30],
          ArrowLeft: [30, 0],
          ArrowRight: [-30, 0],
        }
        if (a[e.key]) {
          e.preventDefault()
          update({ ...move, x: move.x + a[e.key][0], y: move.y + a[e.key][1] })
        }
        if (e.key === 'Enter') locate(ox, oy)
        if (e.key === '+' || e.key === '-') zoom(e.key === '+' ? 1.3 : 1 / 1.3)
      }}
      onWheel={(e) => {
        if (small) return
        const rect = e.currentTarget.getBoundingClientRect()
        zoom(Math.exp(-e.deltaY * 0.0018), e.clientX - rect.left, e.clientY - rect.top)
      }}
      onPointerDown={(e) => {
        if ((e.target as Element).closest('button') || e.button !== 0) return
        e.currentTarget.setPointerCapture(e.pointerId)
        drag.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
        shifted.current = drag.current.size > 1
      }}
      onPointerMove={(e) => {
        const p = drag.current.get(e.pointerId)
        if (!p) return
        const dx = e.clientX - p.x,
          dy = e.clientY - p.y
        if (!shifted.current && Math.hypot(dx, dy) < 4) return
        shifted.current = true
        const other = Array.from(drag.current.values()).find((z) => z !== p)
        if (other) {
          const rect = e.currentTarget.getBoundingClientRect()
          zoom(
            Math.hypot(e.clientX - other.x, e.clientY - other.y) /
              Math.max(1, Math.hypot(p.x - other.x, p.y - other.y)),
            (other.x + p.x) / 2 - rect.left,
            (other.y + p.y) / 2 - rect.top,
          )
        } else update((m) => ({ ...m, x: m.x + dx, y: m.y + dy }))
        drag.current.set(e.pointerId, { x: e.clientX, y: e.clientY })
      }}
      onPointerCancel={(e) => drag.current.delete(e.pointerId)}
      onPointerUp={(e) => {
        if (!drag.current.delete(e.pointerId) || shifted.current) return
        const rect = e.currentTarget.getBoundingClientRect()
        if (pick) locate(e.clientX - rect.left, e.clientY - rect.top)
        else onBlank?.()
      }}
    >
      {geo.inside && (
        <img
          draggable={false}
          className="aerial"
          src={aerial}
          style={{ width: 1440 * scale, height: 900 * scale, left: x, top: y }}
          alt="优胜美地山谷航拍底图"
        />
      )}
      {!window.__portable && location.protocol !== 'file:' && geo.inside && w > 0 && h > 0 && (
        <Suspense fallback={null}>
          <GeoBase
            aerial={aerial}
            camera={{
              center: pair({ x: (w / 2 - x) / scale, y: (h / 2 - y) / scale }),
              zoom: Math.log2((scale * size) / 512),
              width: w,
              height: h,
              bounds: [
                pair({ x: 0, y: 0 }),
                pair({ x: 1440, y: 0 }),
                pair({ x: 1440, y: 900 }),
                pair({ x: 0, y: 900 }),
              ],
            }}
          />
        </Suspense>
      )}
      {layers[0] && (
        <svg className="lines" width="100%" height="100%">
          {geo.lines.map((line, i) => (
            <g key={i} transform={'translate(' + x + ' ' + y + ') scale(' + scale + ')'}>
              {[0, 1].map((v) => (
                <polyline
                  key={v}
                  points={line.map((p) => p.x + ',' + p.y).join(' ')}
                  fill="none"
                  vectorEffect="non-scaling-stroke"
                  stroke={v ? '#dafe59' : '#10291d'}
                  strokeWidth={v ? 3 : 7}
                  strokeDasharray={v ? '12 6' : undefined}
                  strokeLinecap="round"
                />
              ))}
            </g>
          ))}
        </svg>
      )}
      {groups.map((group) => {
        const { stations, alerts, images } = group
        const n = stations.includes(index) ? index : stations[0]
        const site = route.stations[n]
        const total = stations.length + alerts.length + images.length
        const title = site?.name || alerts[0]?.title || (images[0] ? photoName(images[0]) : '')
        const note = [
          stations.length > 1 ? stations.length + ' 个站点' : '',
          alerts.length ? alerts.length + ' 处危险' : '',
          images.length ? images.length + ' 张照片' : '',
        ]
          .filter(Boolean)
          .join(' · ')
        function activate() {
          if (pick) {
            if (stations.length > 1 && openGroup) openGroup(group)
            else {
              const pos = site || alerts[0] || images[0]?.gps
              if (pos) pick(pos)
            }
          } else if (
            total > 1 &&
            openGroup &&
            (!site || stations.length > 1 || alerts.length || images.some((p) => p.station !== n))
          )
            openGroup(group)
          else if (site) select(n)
          else if (alerts.length) openHazard?.(alerts[0])
          else openPhoto?.(images[0])
        }
        const classes = [
          'marker',
          site ? 'site' : alerts.length ? 'danger' : 'pic',
          site && index === n ? 'chosen' : '',
          alerts.length ? 'hasAlert' : '',
        ].join(' ')
        return (
          <button
            className={classes}
            key={site ? 's' + n : alerts[0]?.id || images[0].id}
            style={{ left: group.x, top: group.y }}
            onClick={activate}
            aria-label={title}
            aria-description={note || undefined}
            data-tip={note ? title + ' · ' + note : title}
          >
            {site ? (
              stations.length > 1 ? (
                stations.length + '站'
              ) : (
                num(n + 1)
              )
            ) : alerts.length ? (
              '!'
            ) : (
              <Camera size={18} />
            )}
            {site && (
              <span
                data-clip=""
                style={
                  group.x > w - 100
                    ? { right: -8, left: 'auto', transform: 'none' }
                    : group.x < 100
                      ? { left: -8, transform: 'none' }
                      : undefined
                }
              >
                {site.name}
              </span>
            )}
            {alerts.length > 0 && total > 1 && (
              <b className="alertCount">!{alerts.length > 1 ? alerts.length : ''}</b>
            )}
            {images.length > 0 && total > 1 && (
              <b className="pictureCount">
                <Camera size={13} />
                {images.length}
              </b>
            )}
          </button>
        )
      })}
      {pin && <MapPin className="pin" fill="#dafe59" size={36} style={screen(project(pin))} />}
      {!small && (
        <div className="zoom glass">
          <button aria-label="放大" data-tip="放大" onClick={() => zoom(1.4)}>
            <Plus />
          </button>
          <button aria-label="缩小" data-tip="缩小" onClick={() => zoom(1 / 1.4)}>
            <Minus />
          </button>
          <button aria-label="适合窗口" data-tip="适合窗口" onClick={() => update(origin)}>
            <Maximize size={19} />
          </button>
        </div>
      )}
      <div className="credit">
        <b>
          {geo.inside ? 'USGS / The National Map' : '离线坐标网格'}
          {route.id === sample ? ' · 示例' : ''} · 非导航用图
        </b>
        {!small && (
          <span>
            <i style={{ width: length / meters }} />
            {length >= 1000 ? length / 1000 + ' km' : length + ' m'}
          </span>
        )}
      </div>
    </div>
  )
}
