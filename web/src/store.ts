import { Unzip, UnzipInflate } from 'fflate'
import { gps } from 'exifr'
import type { Citation, Document, Gps, Hazard, Photo, RouteSummary, Station, Track } from './types'
import { request } from './api/http'
import { listHazards } from './api/hazards'
import { uploadPhoto } from './api/photos'
import { getMapData, uploadRoute } from './api/routes'
import { uploadDocument } from './api/rag'

export type Picture = Photo & {
  url: string
  title: string
  time: string
  route: string
  station?: number
  manual?: boolean
}
export type Doc = Document & { chunks: string[]; source?: string }
export type Entry = {
  revised?: boolean
  station: number
  time: string
  body: string
  extra: string
  photo: string
  route: string
  id: string
}
export type Survey = {
  routes: RouteSummary[]
  photos: Picture[]
  docs: Doc[]
  notes: Entry[]
  hazards: (Hazard & { route?: string })[]
  draft: string
  draftRoute?: string
}
export const num = (i: number) => String(i).padStart(2, '0')
export function photoName(p: Picture, title = p.title) {
  const extension = p.name.match(/\.[^.]+$/)?.[0].toLowerCase() || ''
  const label = title.trim() || p.name
  return extension && label.toLowerCase().endsWith(extension)
    ? label.slice(0, -extension.length) + extension
    : label + extension
}
export const coord = (g: Gps) =>
  Math.abs(g.lat).toFixed(4) +
  '° ' +
  (g.lat >= 0 ? 'N' : 'S') +
  '   ' +
  Math.abs(g.lon).toFixed(4) +
  '° ' +
  (g.lon >= 0 ? 'E' : 'W')
export const now = () =>
  new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 16)
const pics = Object.values(import.meta.glob<string>('./media/rock*.jpg', { eager: true, import: 'default' }))
export const sample = 'yosemite'
const points = [
  [-119.677, 37.7156],
  [-119.663, 37.716],
  [-119.65, 37.7168],
  [-119.641, 37.72],
  [-119.632, 37.724],
].map(([lon, lat]) => ({ lon, lat, alt: null, time: null }))
const stations = [0, 2, 4].map((p, i) => ({
  ...points[p],
  id: 'sample-station-' + i,
  name: ['隧道观景台', '新娘面纱瀑布入口', '酋长岩草甸'][i],
  note: ['Tunnel View', 'Bridalveil Fall Trailhead', 'El Capitan Meadow'][i],
  time: null,
  time_status: '无时间字段，待补录',
  sort_order: i + 1,
}))
export const demoRoute: RouteSummary = {
  id: sample,
  name: '优胜美地山谷',
  kml_name: 'yosemite-valley-schematic.kml',
  track_point_count: 5,
  invalid_coordinate_count: 0,
  invalid_time_count: 0,
  coord_sys: 'wgs84',
  uploaded_at: '2026-06-18T08:21:00+00:00',
  tracks: [{
    id: 'sample-track-0',
    name: '示意连线',
    note: '',
    point_count: 5,
    start_time: null,
    end_time: null,
    time_status: '无时间字段，待补录',
    points,
  }],
  stations,
}
const notes = [
  '观景台东侧可远眺谷地，两侧岩壁陡峭。',
  '入口旁可见溪流，河床分布大小不一的砾石。',
  '草甸北侧可见陡峭岩壁，岩性和产状待现场核实。',
]
function doc(title: string, chunks: string[]): Doc {
  return { id: title, title, chunks, chunk_count: chunks.length }
}
export function defaults(): Survey {
  return {
    routes: [demoRoute],
    photos: pics.map((url, i) => {
      const station = [0, 1, undefined, 2, 2, undefined][i]
      return {
        url,
        title: ['隧道观景台', '溪水砾石', '岩层近景', '岩石示例', '岩壁近景', '溪涧上游'][i],
        name: 'IMG_042' + (i + 1) + '.JPG',
        time: '2026-06-18T' + ['08:21', '09:14', '10:32', '10:45', '13:07', '14:28'][i],
        id: 'p' + i,
        width: 0,
        height: 0,
        gps: station === undefined ? null : stations[station],
        station,
        route: sample,
        gps_status: '示例',
      }
    }),
    notes: notes.map((body, i) => ({
      route: sample,
      id: 'n' + i,
      body,
      extra: '',
      time: '2026-06-18T' + ['08:21', '09:14', '10:45'][i],
      photo: 'p' + [0, 1, 3][i],
      station: i,
    })),
    hazards: [
      {
        route: sample,
        id: 'fall',
        title: '落石风险点',
        note: '',
        lat: 37.723,
        lon: -119.662,
        created_at: '2026-06-18T09:30',
      },
    ],
    docs: [
      doc('西岭实习手册.md', [
        '砂岩露头的现场记录应包括露头位置、观察时间和站点编号，并注明照片编号。',
        '描述岩石颜色、粒度和层理特征。未测量的项目保持为空。',
      ]),
      doc('野外记录指南.txt', [
        '记录砂岩时，区分新鲜面和风化面的颜色，注明颗粒大小、分选和磨圆程度。',
        '野外照片应附站点编号、拍摄方向和比例尺。',
        '产状测量需记录走向、倾向和倾角。未实测不填写数值。',
      ]),
      doc('路线说明.md', [
        '优胜美地山谷示例依次经过隧道观景台、新娘面纱瀑布入口、酋长岩草甸。站点近似，连线不代表可通行的道路。',
      ]),
    ],
    draft: '',
  }
}

export function database() {
  return new Promise<IDBDatabase>((resolve, reject) => {
    const req = indexedDB.open('strataward-074', 1)
    req.onupgradeneeded = () => req.result.createObjectStore('survey')
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}
export async function read(db: IDBDatabase, key: string) {
  return new Promise<Survey | undefined>((resolve, reject) => {
    const req = db.transaction('survey').objectStore('survey').get(key)
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}
async function detail(route: RouteSummary) {
  const { tracks } = await request<{ tracks: Track[] }>('/api/routes/' + route.id)
  return { ...route, tracks }
}
export async function sync(saved?: Survey): Promise<Survey> {
  const [state, { documents }, { hazards }, geo] = await Promise.all([
    request<{ routes: RouteSummary[]; photos: Photo[]; notebook: string }>('/api/state'),
    request<{ documents: Document[] }>('/api/documents'),
    listHazards(),
    getMapData(),
  ])
  const features = new Map(
    (geo.features as { id: string; geometry: { coordinates: number[][] } }[]).map((f) => [
      f.id,
      f.geometry.coordinates,
    ]),
  )
  const routes = state.routes.map((r) => ({
    ...r,
    tracks: r.tracks.map((t, i) => ({
      ...t,
      points: (features.get('route-' + r.id + '-' + i) || []).map(([lon, lat]) => ({
        lon,
        lat,
        alt: null,
        time: null,
      })),
    })),
  }))
  // Local notes and manually placed photos must follow the same station after server reordering.
  const positions = new Map(routes.map((r) => [r.id, new Map(r.stations.map((s, i) => [s.id, i]))]))
  const previous = new Map(saved?.routes.map((r) => [r.id, r.stations]))
  function stationIndex(route: string, index: number) {
    const prior = previous.get(route)?.[index]
    if (!prior) return -1
    const current = positions.get(route)
    if (prior.id) return current?.get(prior.id) ?? -1
    // Older snapshots lack IDs. Never guess when two stations share a location.
    const matches = routes
      .find((r) => r.id === route)
      ?.stations.filter((s) => s.lon === prior.lon && s.lat === prior.lat && s.name === prior.name)
    return matches?.length === 1 ? (current?.get(matches[0].id) ?? -1) : -1
  }
  return {
    routes,
    hazards,
    docs: documents.map((d) => {
      const local = saved?.docs.find((x) => x.id === d.id && x.title === d.title)
      return { ...d, chunks: local?.chunks || [], source: local?.source }
    }),
    notes: (saved?.notes || []).map((e) => ({ ...e, station: stationIndex(e.route, e.station) })),
    draft: state.notebook || '',
    photos: state.photos.map((p) => {
      const photo = saved?.photos.find((x) => x.id === p.id)
      if (!photo) return { ...p, url: '', title: p.name, route: '', time: '' }
      if (photo.station === undefined) return photo
      return { ...photo, station: stationIndex(photo.route, photo.station) }
    }),
  }
}
const MiB = 1024 * 1024
function unpack(bytes: Uint8Array) {
  let found = false,
    complete = false,
    size = 0
  const chunks: Uint8Array[] = []
  const zip = new Unzip((file) => {
    if (found || !file.name.toLowerCase().endsWith('.kml')) return
    found = true
    file.ondata = (err, data, end) => {
      if (err) throw err
      size += data.length
      if (size > 2 * MiB) throw Error('解压后的 KML 超过 2 MiB')
      chunks.push(data)
      complete = end
    }
    file.start()
  })
  zip.register(UnzipInflate)
  for (let i = 0; i < bytes.length && !complete; i += 1024)
    zip.push(bytes.subarray(i, i + 1024), i + 1024 >= bytes.length)
  if (!complete) throw Error('KMZ 中未找到完整的 KML 文件')
  const result = new Uint8Array(size)
  let offset = 0
  for (const part of chunks) {
    result.set(part, offset)
    offset += part.length
  }
  return result
}
export async function routeFrom(file: File, live: boolean, coordSys = 'wgs84'): Promise<RouteSummary> {
  if (!/\.km[lz]$/i.test(file.name) || file.size > 8 * MiB)
    throw Error('请选择不超过 8 MiB 的 KML 或 KMZ 文件')
  if (live) return detail((await uploadRoute(file, coordSys)).route)
  const raw = new Uint8Array(await file.arrayBuffer())
  const body = /\.kmz$/i.test(file.name) ? unpack(raw) : raw
  if (body.length > 2 * MiB) throw Error('KML 文件不能超过 2 MiB')
  const xml = new TextDecoder().decode(body)
  if (/<!DOCTYPE/i.test(xml)) throw Error('不支持包含文档类型声明的路线')
  const tree = new DOMParser().parseFromString(xml, 'application/xml')
  if (tree.querySelector('parsererror')) throw Error('KML 文件结构不完整，请重新导出')
  const tracks: Track[] = [],
    stations: Station[] = []
  let invalid = 0
  for (const mark of tree.getElementsByTagNameNS('*', 'Placemark')) {
    const name = mark.getElementsByTagNameNS('*', 'name')[0]?.textContent?.trim() || '未命名站点'
    const note = mark.getElementsByTagNameNS('*', 'description')[0]?.textContent?.trim() || ''
    for (const track of mark.getElementsByTagNameNS('*', 'Track')) {
      const points = Array.from(track.getElementsByTagNameNS('*', 'coord')).flatMap((c) => {
        const [lon, lat, alt] = (c.textContent || '').trim().split(/\s+/).map(Number)
        if (!(Math.abs(lon) <= 180 && Math.abs(lat) <= 90)) {
          invalid++
          return []
        }
        return [{ lon, lat, alt: isFinite(alt) ? alt : null, time: null }]
      })
      if (points.length > 1)
        tracks.push({
          id: crypto.randomUUID(),
          name,
          note,
          points,
          point_count: points.length,
          start_time: null,
          end_time: null,
          time_status: '无时间字段，待补录',
        })
    }
    for (const geo of mark.getElementsByTagNameNS('*', 'coordinates')) {
      const points = (geo.textContent || '')
        .trim()
        .split(/\s+/)
        .flatMap((str) => {
          const [x, y, z] = str.split(','),
            lon = Number(x),
            lat = Number(y)
          if (!x || !y || !(Math.abs(lon) <= 180 && Math.abs(lat) <= 90)) {
            invalid++
            return []
          }
          return [{ lon, lat, alt: z && isFinite(+z) ? +z : null, time: null }]
        })
      if (geo.parentElement?.localName === 'Point' && points.length)
        stations.push({
          ...points[0],
          id: crypto.randomUUID(),
          name,
          note,
          time: null,
          time_status: '无时间字段，待补录',
          sort_order: stations.length + 1,
        })
      if (geo.parentElement?.localName === 'LineString' && points.length > 1)
        tracks.push({
          id: crypto.randomUUID(),
          name,
          note,
          points,
          point_count: points.length,
          start_time: null,
          end_time: null,
          time_status: '无时间字段，待补录',
        })
    }
  }
  if (!tracks.length && !stations.length)
    throw Error('没有找到有效站点或轨迹。请检查文件中是否有 Point 或 LineString。')
  return {
    id: crypto.randomUUID(),
    name: file.name.replace(/\.km[lz]$/i, ''),
    kml_name: file.name,
    tracks,
    stations,
    invalid_coordinate_count: invalid,
    invalid_time_count: 0,
    coord_sys: 'wgs84',
    uploaded_at: new Date().toISOString(),
    track_point_count: tracks.reduce((n, t) => n + t.point_count, 0),
  }
}
export async function photoFrom(file: File, live: boolean, route: string): Promise<Picture> {
  if (!/\.(jpe?g|png|webp|tiff?)$/i.test(file.name) || file.size > 12 * MiB)
    throw Error('请选择不超过 12 MiB 的 JPEG、PNG、WebP 或 TIFF 图片')
  const img = new Image()
  img.src = URL.createObjectURL(file)
  try {
    await img.decode()
  } catch {
    if (!live || !/\.tiff?$/i.test(file.name)) throw Error('浏览器无法预览，请转为 JPEG 或 PNG 后重试')
  } finally {
    URL.revokeObjectURL(img.src)
  }
  const width = img.naturalWidth,
    height = img.naturalHeight
  if (width * height > 24000000) throw Error('图片超过 2400 万像素，请缩小后重试')
  const c = document.createElement('canvas'),
    ratio = Math.min(1, 1600 / Math.max(width, height))
  c.width = width * ratio
  c.height = height * ratio
  if (width) c.getContext('2d')!.drawImage(img, 0, 0, c.width, c.height)
  const g = await gps(file).catch(() => null)
  const pos =
    g && Math.abs(g.latitude) <= 90 && Math.abs(g.longitude) <= 180
      ? { lat: g.latitude, lon: g.longitude }
      : null
  const photo = live
    ? (await uploadPhoto(file)).photo
    : {
        id: crypto.randomUUID(),
        name: file.name,
        width,
        height,
        gps: pos,
        gps_status: pos ? '已提取 GPS' : '待补录',
      }
  return {
    ...photo,
    url: width ? c.toDataURL('image/jpeg', 0.9) : '',
    title: file.name.replace(/\.[^.]+$/, ''),
    time: now(),
    route,
  }
}
// Keep the search windows and their original offsets together. The service counts
// Unicode code points while existing local indexes use JavaScript string offsets.
function* sourceWindows(source: string, codePoints = false) {
  let cursor = 0
  for (const paragraph of source.trim().split(/\n\s*\n/)) {
    const text = paragraph.trim()
    if (!text) continue
    const base = source.indexOf(text, cursor)
    cursor = base + text.length
    const offsets: number[] = []
    const tokens: string[] = []
    for (const m of text.matchAll(codePoints ? /\s+|\S/gu : /\s+|\S/g)) {
      offsets.push(base + m.index)
      tokens.push(/\s/.test(m[0]) ? ' ' : m[0])
    }
    offsets.push(cursor)
    for (let i = 0; i < Math.max(1, tokens.length - 40); i += 360) {
      yield {
        excerpt: tokens.slice(i, i + 400).join(''),
        start: offsets[i],
        end: offsets[Math.min(i + 400, tokens.length)],
      }
    }
  }
}

export function citationRange(source: string, citation: Citation, codePoints: boolean) {
  let number = 0
  for (const part of sourceWindows(source, codePoints)) {
    if (++number === citation.chunk) return part.excerpt === citation.excerpt ? part : undefined
  }
}

export async function docFrom(file: File, live: boolean): Promise<Doc> {
  if (!/\.(md|txt)$/i.test(file.name) || file.size > 128 * 1024)
    throw Error('仅支持不超过 128 KiB 的 TXT 或 MD')
  // Index a normalized copy. Keep the original whitespace, BOM and line endings for reading and download.
  const source = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(await file.arrayBuffer())
  const content = source.trim()
  if (!content || content.includes('\0')) throw Error('请选择有效的 UTF-8 文本')
  const chunks = Array.from(sourceWindows(source), (part) => part.excerpt)
  const metadata = live
    ? (await uploadDocument(file)).document
    : { ...doc(file.name, chunks), id: crypto.randomUUID() }
  return { ...metadata, chunks, source }
}
export function search(question: string, docs: Doc[]): Citation[] {
  const terms = question.toLowerCase().match(/[a-z0-9]+/g) || []
  const keys = Array.from(question.toLowerCase().matchAll(/(?=([\u3400-\u9fff]{2}))/g), (m) => m[1])
  const tokens = [...new Set([...keys, ...terms])]
  return docs
    .flatMap((d) =>
      d.chunks.map((excerpt, i) => ({
        doc_id: d.id,
        title: d.title,
        chunk: i + 1,
        excerpt,
        score: tokens.filter((k) => excerpt.toLowerCase().includes(k)).length,
      })),
    )
    .filter((x) => x.score >= (tokens.length > 5 ? 2 : 1))
    .sort((a, b) => b.score - a.score)
    .slice(0, 3)
    .map((hit, i) => ({ ...hit, ref: i + 1 }))
}
