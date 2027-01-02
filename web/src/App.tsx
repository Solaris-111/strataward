import { exportNotebook, isExampleNote, isExamplePhoto, stationChecklist, useSurveySave } from './records'
import { Children, isValidElement, useLayoutEffect, useEffect, useRef, useState, type ReactNode } from 'react'
import {
  ArrowUpRight,
  BookOpen,
  Camera,
  Check,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Crosshair,
  FileText,
  Image as ImageIcon,
  Layers,
  Map as MapIcon,
  Menu,
  MessageSquareText,
  Pencil,
  Plus,
  Route as Track,
  TriangleAlert,
  Upload,
  X,
} from 'lucide-react'
import type { Citation, Gps, Hazard } from './types'
import type { LocationGroup } from './components/locations'
import Atlas from './components/Atlas'
import RouteReview from './components/RouteReview'
import SourceReader from './components/SourceReader'
import QuestionDock from './components/QuestionDock'
import { RemoveDocument, Tooltips } from './components/Feedback'
import { DropMenu, Preview } from './components/Interactions'
import {
  defaults,
  coord,
  database,
  docFrom,
  now,
  num,
  photoFrom,
  photoName,
  read,
  routeFrom,
  sample,
  search,
  sync,
  type Entry,
  type Picture,
  type Doc,
} from './store'
import { addStation } from './api/routes'
import { ask } from './api/rag'
import { addHazard, listHazards } from './api/hazards'
import { generateNotebook } from './api/notebook'
import model from './media/terrain0.png'
import match from './media/match.svg'
import empty from './media/empty.svg'

declare global {
  interface Window {
    __portable?: boolean
  }
}
const tabs = ['调查地图', '路线', '照片库', '野簿', '知识问答']
const icons = [MapIcon, Track, ImageIcon, BookOpen, MessageSquareText]
const kinds = { route: '导入路线', photo: '上传照片', doc: '资料入库' }
type Kind = keyof typeof kinds
type AnswerHit = Citation & { attachment?: Doc }
const example = '砂岩露头的现场记录要写哪些内容？'
function Action({
  children,
  click,
  disabled,
  light = false,
}: {
  children: ReactNode
  click: () => void
  disabled?: boolean
  light?: boolean
}) {
  return (
    <button className={'action ' + (light ? 'lime' : '')} disabled={disabled} onClick={click}>
      {children}
      <i />
      <ArrowUpRight size={20} />
    </button>
  )
}
function Dialog({
  title,
  close,
  children,
  wide = false,
}: {
  title: string
  close: () => void
  children: ReactNode
  wide?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const rows = Children.toArray(children)
  const tail = rows[rows.length - 1]
  const footer =
    isValidElement<{ className?: string }>(tail) &&
    (tail.type === Action || tail.props.className === 'between')
      ? rows.pop()
      : null
  useLayoutEffect(() => {
    const prior = document.activeElement
    const d = ref.current!
    d.showModal()
    return () => {
      d.close()
      if (prior instanceof HTMLElement && prior.isConnected) prior.focus({ preventScroll: true })
    }
  }, [])
  return (
    <dialog
      ref={ref}
      aria-label={title}
      className={wide ? 'wide' : ''}
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
    >
      <div className="between">
        <h2>{title}</h2>
        <button aria-label="关闭" data-tip="关闭" onClick={close}>
          <X />
        </button>
      </div>
      <div className="dialogBody">{rows}</div>
      {footer && <div className="dialogFooter">{footer}</div>}
    </dialog>
  )
}
function Importer({
  kind,
  busy,
  error,
  submit,
  close,
  live,
}: {
  kind: Kind
  busy: boolean
  error: string
  submit: (f: File, coordSys: string) => void
  close: () => void
  live: boolean
}) {
  const [file, set] = useState<File>(),
    [ok, check] = useState(false),
    [url, setUrl] = useState('')
  const input = useRef<HTMLInputElement>(null)
  const [issue, invalid] = useState('')
  const [coordSys, setCoordSys] = useState('wgs84')
  function chooseFile(list: FileList | null) {
    const f = list?.[0]
    if (!f) return
    invalid('')
    setUrl('')
    const valid =
      kind === 'route'
        ? /\.km[lz]$/i
        : kind === 'doc'
          ? /\.(md|txt)$/i
          : live
            ? /\.(jpe?g|png|webp|tiff?)$/i
            : /\.(jpe?g|png|webp)$/i
    const limit = { route: 8 * 1024 * 1024, photo: 12 * 1024 * 1024, doc: 128 * 1024 }[kind]
    if (list!.length > 1 || !valid.test(f.name) || f.size > limit || !f.size) {
      set(undefined)
      invalid(list!.length > 1 ? '请每次选择一个文件。' : '文件为空、格式不符或超过大小限制。请重新选择。')
      return
    }
    set(f)
  }
  useEffect(() => {
    if (!file || kind !== 'photo') return
    const blob = URL.createObjectURL(file)
    setUrl(blob)
    return () => URL.revokeObjectURL(blob)
  }, [file, kind])
  const info = {
    route: 'KML / KMZ · 最大 8 MiB',
    photo: 'JPEG、PNG、WebP' + (live ? '、TIFF' : '') + ' · 最大 12 MiB',
    doc: 'TXT / MD · UTF-8 · 最大 128 KiB',
  }
  return (
    <Dialog title={kinds[kind]} close={close} wide={kind === 'photo'}>
      <p>{info[kind]}</p>
      <input
        hidden
        ref={input}
        type="file"
        accept={
          {
            route: '.kml,.kmz',
            photo: '.jpg,.jpeg,.png,.webp' + (live ? ',.tif,.tiff' : ''),
            doc: '.txt,.md',
          }[kind]
        }
        onChange={(e) => {
          chooseFile(e.target.files)
          e.target.value = ''
        }}
      />
      <button
        className={'drop ' + kind}
        onClick={() => input.current?.click()}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault()
          chooseFile(e.dataTransfer.files)
        }}
      >
        {url ? <img src={url} alt="预览" /> : <Upload />}
        <strong>{file ? file.name : '点选文件或拖到这里'}</strong>
        {file && <small>{(file.size / 1024).toFixed(1)} KiB　更换文件</small>}
      </button>
      {kind === 'doc' ? (
        <label className="row">
          <input type="checkbox" checked={ok} onChange={(e) => check(e.target.checked)} />
          我确认可以使用这份资料进行检索
        </label>
      ) : null}
      {kind === 'route' && live && (
        <label className="routeCrs">
          文件坐标系
          <select value={coordSys} onChange={(e) => setCoordSys(e.target.value)}>
            <option value="wgs84">WGS84</option>
            <option value="gcj02">GCJ-02</option>
            <option value="bd09">BD-09</option>
          </select>
        </label>
      )}
      {live && <small>文件将上传至项目服务</small>}
      {(issue || error) && (
        <p role="alert" className="warning">
          {issue || error}
        </p>
      )}
      <Action
        disabled={busy || !file || (kind === 'doc' && !ok)}
        click={() => file && submit(file, coordSys)}
      >
        {busy ? '正在处理…' : { route: '导入并查看地图', doc: '确认入库', photo: '确认上传' }[kind]}
      </Action>
    </Dialog>
  )
}
function Terrain({ home = false }: { home?: boolean }) {
  return (
    <div className={'terrain ' + (home ? 'compass' : '')}>
      <img src={model} alt="西岭森林河谷教学模型" />
      {home ? (
        <b>
          XI LING / 01
          <br />
          西岭地貌示意
        </b>
      ) : (
        <svg viewBox="0 0 100 80">
          <path d="M44 58L50 49 59 40 70 33 85 21" fill="none" stroke="#122f28" strokeWidth=".65" />
          <path d="M44 58L50 49 59 40 70 33 85 21" stroke="#dafe59" fill="none" strokeWidth=".32" />
          {[
            [44, 58],
            [50, 49],
            [59, 40],
            [70, 33],
            [85, 21],
          ].map(([x, y], i) => (
            <g key={i}>
              <circle
                cx={x}
                cy={y}
                r="2"
                fill={i === 2 ? '#dafe59' : '#122f28'}
                stroke="white"
                strokeWidth=".16"
              />
              <text
                x={x}
                y={y + 0.52}
                fill={i === 2 ? '#122f28' : 'white'}
                textAnchor="middle"
                fontSize="1.5"
              >
                {num(i + 1)}
              </text>
            </g>
          ))}
        </svg>
      )}
    </div>
  )
}
const store = database().catch(() => null)
const local = location.protocol === 'file:' || window.__portable === true
export default function App() {
  const [live, setLive] = useState(() => !local && sessionStorage.getItem('sw-service') !== 'off'),
    [ready, readySet] = useState(false),
    [data, setData] = useState(defaults)
  const [page, setPage] = useState(-1),
    [rid, setRid] = useState(sample),
    [index, choose] = useState(0)
  const [group, setGroup] = useState<LocationGroup>()
  const [snap, setSnap] = useState(1)
  const dragStart = useRef<number | null>(null)
  const skipClick = useRef(false)
  function showGroup(g: LocationGroup) {
    setGroup(g)
    open('locations')
  }
  function seeRelated() {
    if (!related.length) open('photo')
    else if (related.length === 1) showPicture(related[0])
    else showGroup({ x: 0, y: 0, stations: [], alerts: [], images: related })
  }
  const [panel, show] = useState(true),
    [layers, setLayers] = useState([true, true, true, true])
  const [preview, setPreview] = useState(false),
    [modal, setModal] = useState(''),
    [message, say] = useState(''),
    [error, fail] = useState(''),
    [busy, wait] = useState(false)
  const [pid, choosePic] = useState('p2'),
    [filter, setFilter] = useState(0),
    [reverse, sort] = useState(() => {
      try {
        return localStorage.getItem('strataward-photo-order') !== 'asc'
      } catch {
        return true
      }
    }),
    [batch, flip] = useState(0)
  useEffect(() => {
    try {
      localStorage.setItem('strataward-photo-order', reverse ? 'desc' : 'asc')
    } catch {
      /* Transient order is fine. */
    }
  }, [reverse])
  const [mode, picking] = useState(''),
    [pin, point] = useState<Gps>(),
    [hazard, inspect] = useState<Hazard>()
  const [title, name] = useState(''),
    [note, describe] = useState(''),
    [edit, write] = useState<Entry>()
  const [files, changeFiles] = useState<Doc[]>([])
  const [pendingDoc, setPendingDoc] = useState('')
  const [dockKey, refreshDock] = useState(0)
  const [query, type] = useState(''),
    [question, setQuestion] = useState(''),
    [hits, answer] = useState<AnswerHit[]>([]),
    [citation, cite] = useState<AnswerHit>(),
    [document, view] = useState<Doc>()
  const [newTitle, setNewTitle] = useState('')
  const [readingId, readSource] = useState('')
  const [magnify, magnifySet] = useState(1)
  // Stay on the same loading surface until the first frame's images can be painted.
  useLayoutEffect(() => {
    const root = window.document.getElementById('root')!
    if (!ready) {
      root.inert = true
      if (root.getAttribute('aria-busy') !== 'true') root.setAttribute('aria-busy', 'true')
      return
    }
    let active = true
    const images = Array.from(root.querySelectorAll('img'))
    Promise.allSettled(images.map((image) => image.decode())).then(() => {
      if (!active) return
      root.inert = false
      root.setAttribute('aria-busy', 'false')
    })
    return () => {
      active = false
    }
  }, [ready])

  const addingStation = mode === 'station'
  const key = live ? 'service' : 'trial'
  const persistence = useSurveySave(store, key, ready, data, say)
  const initialEdit = useRef('')
  const dirty = page === 6 && !!edit && JSON.stringify(edit) !== initialEdit.current
  const pending = useRef<null | (() => void)>(null)
  function leave(action: () => void) {
    if (busy && addingStation) return
    if (!dirty) {
      action()
      return
    }
    pending.current = action
    open('discard')
  }
  useEffect(() => {
    function protect(e: BeforeUnloadEvent) {
      if (dirty || persistence.changed.current) {
        e.preventDefault()
        e.returnValue = true
      }
    }
    window.addEventListener('beforeunload', protect)
    return () => window.removeEventListener('beforeunload', protect)
  }, [dirty, persistence.changed])
  const route = data.routes.find((x) => x.id === rid) || data.routes[0],
    station = route?.stations[index]
  const photos = data.photos.filter((p) => !p.route || p.route === route?.id)
  const entries = data.notes.filter((e) => e.route === route?.id)
  const records = entries.filter((e) => e.station === index),
    entry = records[0]
  const related = photos.filter((p) => p.station === index || records.some((n) => n.photo === p.id))
  const unusedPhotos = []
  if (page === 3 && station) {
    const referenced = new Set(entries.map((e) => e.photo))
    for (const p of photos) {
      if (p.station === index && !referenced.has(p.id)) unusedPhotos.push(p)
    }
  }
  const picture = photos.find((p) => p.id === entry?.photo) || related[0]
  const filtered = photos
    .filter((p) => filter === 0 || (filter === 1 ? !!p.gps : !p.gps))
    .sort((a, b) => (reverse ? -1 : 1) * a.time.localeCompare(b.time))
  const visiblePhotos = filtered.slice(batch * 6, batch * 6 + 6)
  const photo = visiblePhotos.find((p) => p.id === pid) || visiblePhotos[0]
  const photoStation = photo?.station === undefined ? undefined : route?.stations[photo.station]
  const namedPhoto = photo && photoName(photo, newTitle)
  const nameIssue =
    !newTitle.trim() || !namedPhoto?.replace(/\.[^.]+$/, '').trim()
      ? '请填写照片名称'
      : /[\\/:*?"<>|]/.test(newTitle)
        ? '名称中不能包含路径或特殊符号'
        : photos.some((p) => p.id !== photo?.id && photoName(p).toLowerCase() === namedPhoto?.toLowerCase())
          ? '本路线已有同名照片，请换一个名称'
          : ''
  function renamePhoto() {
    if (!photo || nameIssue || busy || !namedPhoto) return
    const title = namedPhoto.replace(/\.[^.]+$/, '')
    if (!title) return
    setData((current) => ({
      ...current,
      photos: current.photos.map((p) => (p.id === photo.id ? { ...p, title } : p)),
    }))
    persistence.after('已更新照片显示名称')
    close()
  }
  const tabsIndex = page === 5 ? 4 : page === 6 ? 3 : page === 7 || page === -1 ? 0 : page
  const docs = data.docs
  const reference = modal === 'citation' ? citation : undefined
  const citedDoc = reference && (reference.attachment ?? docs.find((d) => d.id === reference.doc_id))
  const reading = readingId ? (citedDoc ?? docs.find((d) => d.id === readingId)) : undefined
  function restoreSource(doc: Doc, source: string) {
    const updated = { ...doc, source }
    setData((current) => ({
      ...current,
      docs: current.docs.map((d) => (d.id === doc.id ? updated : d)),
    }))
    if (document?.id === doc.id) view(updated)
  }
  const stats = docs.length + ' 份资料 / ' + docs.reduce((a, d) => a + d.chunk_count, 0) + ' 个片段'
  const close = () => {
    if (!busy) {
      if (modal === 'discard') pending.current = null
      if (modal === 'citation') cite(undefined)
      setModal('')
      fail('')
    }
  }
  const open = (v: string) => {
    setModal(v)
    fail('')
  }
  function dismissPreview() {
    const trigger = window.document.querySelector<HTMLElement>('[data-preview-current]')
    setPreview(false)
    requestAnimationFrame(() => {
      if (trigger?.isConnected) trigger.focus({ preventScroll: true })
    })
  }
  function go(i: number) {
    setPendingDoc('')
    setPreview(false)
    say('')
    setPage(i)
    setModal('')
    picking('')
    point(undefined)
    fail('')
    window.scrollTo(0, 0)
  }
  function select(i: number) {
    setSnap(1)
    choose(i)
    show(true)
  }
  function switchRoute(id: string, i = 0) {
    setLayers([true, true, true, true])
    setPreview(false)
    setRid(id)
    select(i)
    choosePic(id === sample ? 'p2' : '')
    flip(0)
    setFilter(0)
  }
  function showPicture(p: Picture, all = photos, descending = reverse) {
    choosePic(p.id)
    setFilter(0)
    flip(
      Math.max(
        0,
        Math.floor(
          [...all]
            .sort((a, b) => (descending ? -1 : 1) * a.time.localeCompare(b.time))
            .findIndex((x) => x.id === p.id) / 6,
        ),
      ),
    )
    go(2)
    setPreview(true)
  }
  function begin(e?: Entry, evidence?: Picture) {
    const next = e || {
      route: route.id,
      station: evidence?.station ?? index,
      photo: evidence?.id || '',
      id: crypto.randomUUID(),
      time: now(),
      body: '',
      extra: '',
    }
    if (evidence) select(next.station)
    initialEdit.current = JSON.stringify(next)
    write(next)
    go(6)
  }
  async function run(action: () => Promise<void>) {
    if (busy) return
    wait(true)
    fail('')
    try {
      await action()
    } catch (e) {
      fail(e instanceof Error ? e.message : '处理失败，请重试')
    } finally {
      wait(false)
    }
  }
  useEffect(() => {
    let active = true
    async function load() {
      const db = await store
      const saved = db ? await read(db, key) : undefined
      const result = live ? await sync(saved) : saved || defaults()
      if (!active) return
      persistence.initialize(result, !db)
      setData(result)
      switchRoute(result.routes[0]?.id || '', 0)
      setQuestion('')
      answer([])
      type('')
      changeFiles([])
      readySet(true)

      if (live) {
        go(result.routes.length ? 0 : -1)
        say('本机服务已连接')
      }
    }
    load().catch(() => {
      if (!active) return
      if (live) {
        sessionStorage.setItem('sw-service', 'off')
        setLive(false)
        say('服务未连接，已切换至本地模式')
      } else {
        persistence.initialize(data, true, true)
        readySet(true)
        say('本地记录无法读取，请更换浏览器后重试')
      }
    })
    return () => {
      active = false
    }
  }, [key, live])
  useEffect(() => {
    if (!live || !ready || page !== 0) return
    let active = true
    const timer = setInterval(() => {
      listHazards()
        .then(({ hazards }) => {
          if (active)
            setData((s) => (JSON.stringify(s.hazards) === JSON.stringify(hazards) ? s : { ...s, hazards }))
        })
        .catch(() => {
          if (active) say('危险标记同步暂时中断')
        })
    }, 5000)
    return () => {
      active = false
      clearInterval(timer)
    }
  }, [live, ready, page])
  useEffect(() => {
    if (message) {
      const t = setTimeout(() => say(''), 3600)
      return () => clearTimeout(t)
    }
  }, [message])
  useEffect(() => {
    function esc(e: KeyboardEvent) {
      if (e.key === 'Escape' && !modal) {
        if (busy) return
        if (mode === 'locate') {
          show(true)
          go(2)
          setPreview(true)
        } else {
          picking('')
          point(undefined)
        }
      }
    }
    window.addEventListener('keydown', esc)
    return () => window.removeEventListener('keydown', esc)
  }, [modal, mode, busy])
  async function upload(f: File, coordSys: string) {
    if (modal === 'route') {
      const r = await routeFrom(f, live, coordSys)
      setData({ ...data, routes: [r, ...data.routes] })
      switchRoute(r.id)
      go(0)
      say(r.invalid_coordinate_count ? '已跳过 ' + r.invalid_coordinate_count + ' 个无效坐标' : '路线已导入')
    } else if (modal === 'photo') {
      const p = await photoFrom(f, live, route?.id || '')
      setData({ ...data, photos: [p, ...data.photos] })

      if (p.gps) setLayers((l) => [l[0], l[1], l[2], true])
      showPicture(p, [p, ...photos])
      persistence.after(p.gps ? '已提取 GPS' : '未读到 GPS，可在地图上补录位置')
    } else {
      const d = await docFrom(f, live)
      setData({ ...data, docs: [d, ...docs] })
      go(5)
      persistence.after(d.title + ' 已入库')
    }
  }
  function removeDoc(d: Doc) {
    if (live || pendingDoc !== d.id) return
    setData((old) => ({ ...old, docs: old.docs.filter((x) => x.id !== d.id) }))
    if (document?.id === d.id) {
      setPreview(false)
      view(undefined)
    }
    answer((old) => old.filter((h) => h.doc_id !== d.id).map((h, i) => ({ ...h, ref: i + 1 })))
    persistence.after(d.title + ' 已从本地资料库移出')
  }
  function askNow(q: string) {
    if (!q.trim() || busy) return
    run(async () => {
      const text = q.trim()
      const attached = search(text, files).map((hit) => ({
        ...hit,
        title: '本次附件 · ' + hit.title,
        attachment: files.find((f) => f.id === hit.doc_id),
      }))
      const indexed = live ? (await ask(text)).citations : search(text, docs)
      const result = [...attached, ...indexed].slice(0, 3).map((hit, i) => ({ ...hit, ref: i + 1 }))
      setQuestion(text)
      answer(result)
      type('')
      changeFiles([])
    })
  }
  function startPick(v: string) {
    go(0)
    show(false)
    picking(v)
    name('')
    describe('')
  }
  function savePoint() {
    if (!pin) return
    if (addingStation) {
      const input = { name: title.trim(), note: note.trim(), lat: pin.lat, lon: pin.lon, alt: null }
      if (!input.name || busy) return
      if (route.stations.some((s) => s.lon === pin.lon && s.lat === pin.lat)) {
        fail('这里已有站点，请选择其他位置。')
        return
      }
      run(async () => {
        const created = live
          ? (await addStation(route.id, input)).station
          : {
              ...input,
              id: crypto.randomUUID(),
              time: null,
              time_status: '无时间字段，待补录',
              sort_order: route.stations.length + 1,
            }
        setData((previous) => ({
          ...previous,
          routes: previous.routes.map((r) =>
            r.id === route.id ? { ...r, stations: [...r.stations, created] } : r,
          ),
        }))
        setLayers((l) => [l[0], true, l[2], l[3]])
        select(route.stations.length)
        go(0)
        if (live) say('站点已添加')
        else persistence.after('站点已添加')
      })
      return
    }
    if (mode === 'locate' && photo) {
      setData({
        ...data,
        photos: data.photos.map((p) =>
          p.id === photo.id
            ? {
                ...p,
                gps: pin,
                manual: true,
                station: route.stations.findIndex((s) => s.lon === pin.lon && s.lat === pin.lat),
              }
            : p,
        ),
      })
      setLayers((l) => [l[0], l[1], l[2], true])
      showPicture(photo)
      show(true)
      persistence.after('已补录位置 · 可在地图的照片图层查看')
      return
    }
    run(async () => {
      const input = { title: title.trim(), note, lon: pin.lon, lat: pin.lat }
      const h = live
        ? (await addHazard(input)).hazard
        : { ...input, route: route.id, id: crypto.randomUUID(), created_at: now() }
      setData({ ...data, hazards: [h, ...data.hazards] })
      setLayers([layers[0], layers[1], true, layers[3]])
      go(0)
      show(true)
      inspect(h)
      open('hazard')
    })
  }
  const missingFields = [!edit?.body.trim() && '观察描述', !edit?.time && '观察时间']
    .filter(Boolean)
    .join('和')
  function withEntry(entry: Entry) {
    return { ...data, notes: [{ ...entry, revised: true }, ...data.notes.filter((e) => e.id !== entry.id)] }
  }
  function saveAndLeave() {
    const destination = pending.current
    if (!edit || missingFields || !destination || busy) return
    const snapshot = withEntry(edit)
    run(async () => {
      await persistence.commit(snapshot)
      setData(snapshot)
      pending.current = null
      initialEdit.current = JSON.stringify(edit)
      select(edit.station)
      destination()
      say('观察记录已保存在此浏览器')
    })
  }
  function saveEntry() {
    if (!edit || missingFields) return
    setData(withEntry(edit))
    select(edit.station)
    go(3)
    persistence.after('观察记录已保存在此浏览器')
  }
  function notebookText() {
    return exportNotebook(
      route,
      entries,
      photos,
      live && (!data.draftRoute || data.draftRoute === route.id) ? data.draft : '',
    )
  }
  function download() {
    const url = URL.createObjectURL(new Blob([notebookText()], { type: 'text/markdown;charset=utf-8' }))
    const link = window.document.createElement('a')
    link.href = url
    link.download = '野簿-' + route.name + '.md'
    link.click()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  }
  function draft() {
    if (!live) return
    run(async () => {
      const text = (await generateNotebook()).notebook
      setData({ ...data, draft: text, draftRoute: route.id })
    })
  }
  const chooser = route && (
    <DropMenu
      kind="route"
      glass={page === 0}
      label="切换路线"
      tip={route.name}
      trigger={<span data-clip="">{route.name}</span>}
    >
      {data.routes.map((x) => (
        <button
          key={x.id}
          role="menuitemradio"
          data-tip={x.name}
          aria-checked={x.id === route.id}
          onClick={() => {
            if (x.id !== route.id) {
              leave(() => {
                switchRoute(x.id)
                if (page === 6) go(3)
              })
            }
          }}
        >
          <span data-clip="">{x.name}</span>
          {x.id === route.id && <Check size={16} />}
        </button>
      ))}
    </DropMenu>
  )
  const stationRows = route && page === 3 ? stationChecklist(route, entries) : []
  const currentTab = useRef<HTMLButtonElement>(null)
  useLayoutEffect(() => {
    const tab = currentTab.current
    const list = tab?.parentElement
    if (!tab || !list) return
    const box = tab.getBoundingClientRect()
    const bounds = list.getBoundingClientRect()
    if (box.left < bounds.left || box.right > bounds.right)
      list.scrollLeft += box.left - bounds.left - (bounds.width - box.width) / 2
    if (box.top < bounds.top || box.bottom > bounds.bottom)
      list.scrollTop += box.top - bounds.top - (bounds.height - box.height) / 2
  }, [page, index, route?.id])
  const selectors = route && (page === 3 || page === 6) && (
    <div className="stations">
      {route.stations.map((s, i) => (
        <button
          key={i}
          className={i === index ? 'selected' : ''}
          aria-current={i === index ? 'true' : undefined}
          ref={i === index ? currentTab : undefined}
          onClick={() => {
            if (page === 6 && edit) {
              if (i !== edit.station) {
                select(i)
                write({ ...edit, station: i, photo: '' })
              }
            } else select(i)
          }}
        >
          <b>{num(i + 1)}</b>
          <span>{s.name}</span>
          {page === 3 && <small className="stationCount">{stationRows[i].count} 条</small>}
        </button>
      ))}
      {!station && <p>此路线只有轨迹，未包含观察站点。</p>}
    </div>
  )
  const docList = (
    <div className="docs">
      {!docs.length && <p>资料库为空，可添加 TXT 或 MD 文件。</p>}
      {docs.map((d) => (
        <div className="docRow" key={d.id}>
          <button
            data-tip={d.title}
            data-preview-current={page === 5 && preview && document?.id === d.id ? '' : undefined}
            aria-pressed={page === 5 ? preview && document?.id === d.id : undefined}
            className={page === 5 && preview && document?.id === d.id ? 'active' : ''}
            onClick={() => {
              view(d)
              if (page !== 5) go(5)
              setPreview(true)
            }}
          >
            <FileText />
            <span>
              <b className="docTitle" data-clip="">
                {d.title}
              </b>
              <small>{num(d.chunk_count)} 个片段</small>
            </span>
            {page === 5 && (
              <>
                <b className="previewLabel">预览</b>
                <ChevronRight size={16} />
              </>
            )}
          </button>
          {page === 5 && !live && (
            <RemoveDocument
              name={d.title}
              active={pendingDoc === d.id}
              toggle={(on) => setPendingDoc(on ? d.id : '')}
              remove={() => removeDoc(d)}
            />
          )}
        </div>
      ))}
    </div>
  )
  const nav = (
    <nav>
      {tabs.map((v, i) => {
        const Icon = icons[i]
        return (
          <button
            key={i}
            aria-current={tabsIndex === i ? 'page' : undefined}
            onClick={() => leave(() => go(i))}
          >
            <Icon />
            <span>{v}</span>
          </button>
        )
      })}
    </nav>
  )
  const blank = !route && [0, 1, 3].includes(page)
  const activePhoto = edit && photos.find((p) => p.id === edit.photo)
  if (!ready) return null
  return (
    <div className={'app page' + page}>
      <header>
        <Tooltips />
        <button className="brand" data-tip="返回开始调查" onClick={() => leave(() => go(-1))}>
          <svg width="33" height="29" viewBox="0 0 33 29">
            {[0, 7, 14].map((y) => (
              <path
                key={y}
                d={'M2 ' + (11 + y) + 'L16.5 ' + (3 + y) + 'L31 ' + (11 + y)}
                stroke="currentColor"
                strokeWidth="3.6"
                fill="none"
              />
            ))}
          </svg>
          STRATAWARD
        </button>
        {nav}
        <div className="account">
          <small>{persistence.status === 'pending' ? '保存中…' : live ? '本机服务' : '本地模式'}</small>
          <DropMenu
            kind="team"
            label="工作台菜单"
            trigger={
              <>
                <span>西岭调查组</span>
                <Menu className="menuIcon" />
              </>
            }
          >
            <div className="teamInfo" role="presentation">
              <b>西岭调查组</b>
              <small>{live ? '观察记录与照片位置保存在此浏览器' : '数据保存在此浏览器'}</small>
            </div>
            <button role="menuitem" onClick={() => leave(() => go(-1))}>
              开始调查
            </button>
            <button role="menuitem" onClick={() => leave(() => go(7))}>
              西岭地貌示意
            </button>
            <button role="menuitem" onClick={() => leave(() => go(5))}>
              本地资料库
            </button>
            <button role="menuitem" onClick={() => open('overview')}>
              工作台功能与拓展方向
            </button>
            {!local && (
              <button
                role="menuitem"
                onClick={() => {
                  leave(() => {
                    if (
                      persistence.changed.current &&
                      !window.confirm('切换模式会丢失尚未写入浏览器的改动。确定切换吗？')
                    )
                      return
                    readySet(false)
                    go(-1)
                    sessionStorage.setItem('sw-service', live ? 'off' : 'on')
                    setLive(!live)
                  })
                }}
              >
                {live ? '切换到本地试用' : '连接本机服务'}
              </button>
            )}
          </DropMenu>
        </div>
      </header>
      {(page === -1 || blank) && (
        <main className="startView">
          <section className="intro">
            <div className="projectTag">
              <span />
              叠岭　/　野外地质调查
            </div>
            <h1>从站点到野簿</h1>
            <p>
              在地图上记录观察、补齐照片位置，
              <br />
              按站点生成调查野簿。
            </p>
          </section>
          <section className="launch">
            {route && route.id !== sample && <Action click={() => go(0)}>继续调查 · {route.name}</Action>}
            {!live && (
              <button
                className={route?.id === sample ? 'action' : 'glass'}
                onClick={() => {
                  switchRoute(sample, 0)
                  go(0)
                }}
              >
                <MapIcon size={20} />
                体验示例路线
                <i />
                <ArrowUpRight size={19} />
              </button>
            )}
            <button className={live && !route ? 'action' : 'glass'} onClick={() => open('route')}>
              <Upload size={18} />
              导入路线文件<small>KML / KMZ</small>
            </button>
            <button className="aboutProduct" onClick={() => open('overview')}>
              工作台功能与拓展方向 <ArrowUpRight size={16} />
            </button>
          </section>
          {route ? (
            <div className="fieldPreview" aria-label="路线概览">
              <div className="previewMap" inert>
                <Atlas small route={route} index={0} select={() => {}} />
              </div>
              <div className="previewTitle">
                <small>{route.id === sample ? '示例路线' : '当前路线'}　 /　 FIELD SURVEY</small>
                <strong>{route.name}</strong>
              </div>
              <div className="routeStats">
                {[route.stations.length, photos.length, entries.length].map((v, i) => (
                  <span key={i}>
                    <b>{num(v)}</b>
                    {['站点', '照片', '记录'][i]}
                  </span>
                ))}
              </div>
              {photos.some((p) => p.url) && (
                <div className="fieldStrip">
                  {photos
                    .filter((p) => p.url)
                    .slice(0, 3)
                    .map((p) => (
                      <img key={p.id} alt="" src={p.url} />
                    ))}
                  {photos.some(isExamplePhoto) && <small>AI 示意图</small>}
                </div>
              )}
            </div>
          ) : (
            <div className="fieldPreview emptyRoute">
              <Track size={48} />
              <h2>等待导入第一条路线</h2>

              <button onClick={() => go(2)}>先整理照片 ↗</button>
            </div>
          )}
        </main>
      )}
      {page === 0 && route && (
        <main className={'workspace ' + (panel && station ? 'side ' : '') + (mode ? 'pick' : '')}>
          <Atlas
            key={route.id}
            route={route}
            index={index}
            select={select}
            layers={layers}
            photos={photos}
            hazards={data.hazards.filter((a) => !a.route || a.route === route.id)}
            openHazard={(h) => {
              inspect(h)
              open('hazard')
            }}
            openPhoto={showPicture}
            openGroup={showGroup}
            onBlank={() => {
              if (matchMedia('(max-width:850px)').matches) setSnap(0)
            }}
            pin={pin}
            pick={
              mode
                ? (position) => {
                    if (!busy) {
                      fail('')
                      point(position)
                    }
                  }
                : undefined
            }
            side={!!(panel && station)}
          />
          {!mode && (
            <>
              <div className="mapTop">
                {chooser}
                <DropMenu
                  kind="layers"
                  glass
                  label="图层"
                  trigger={
                    <>
                      <Layers />
                      图层
                    </>
                  }
                >
                  {['路线', '站点', '危险标记', '照片'].map((name, i) => (
                    <button
                      role="menuitemcheckbox"
                      aria-checked={layers[i]}
                      key={name}
                      onClick={() => setLayers((old) => old.map((v, j) => (i === j ? !v : v)))}
                    >
                      <span className="tick">{layers[i] && <Check size={14} />}</span>
                      {name}
                    </button>
                  ))}
                </DropMenu>
              </div>
              <div className="mapActions glass">
                <button onClick={() => open('photo')}>
                  <Camera />
                  上传照片
                </button>
                <button onClick={() => startPick('hazard')}>
                  <TriangleAlert />
                  标记危险
                </button>
              </div>
              {panel && station && (
                <aside className={'paper inspector snap' + snap}>
                  <button
                    className="sheetGrip"
                    aria-label={snap === 2 ? '收起站点详情' : '展开站点详情'}
                    aria-expanded={snap > 0}
                    onPointerDown={(e) => {
                      dragStart.current = e.clientY
                      skipClick.current = false
                      e.currentTarget.setPointerCapture(e.pointerId)
                    }}
                    onPointerCancel={() => {
                      dragStart.current = null
                    }}
                    onPointerUp={(e) => {
                      if (dragStart.current === null) return
                      const dy = e.clientY - dragStart.current
                      dragStart.current = null
                      if (Math.abs(dy) > 22) {
                        skipClick.current = true
                        setSnap(Math.max(0, Math.min(2, snap + (dy > 0 ? -1 : 1))))
                      }
                    }}
                    onClick={(e) => {
                      if (skipClick.current && e.detail) {
                        skipClick.current = false
                        return
                      }
                      setSnap(snap === 2 ? 0 : snap + 1)
                    }}
                  >
                    <span />
                    <b>
                      {num(index + 1)}　{station.name}
                    </b>
                    <ChevronDown size={18} />
                  </button>
                  <div className="between siteHeading">
                    <b className="eyebrow">STATION / {num(index + 1)}</b>
                    <button onClick={() => show(false)} aria-label="收起站点" data-tip="收起站点">
                      <X size={17} />
                    </button>
                  </div>
                  <h2>{station.name}</h2>
                  <small>
                    <Crosshair size={15} /> {coord(station)}
                  </small>
                  <div className="summary">
                    {picture?.url && (
                      <button
                        className="cover"
                        aria-label="查看关联照片"
                        data-tip="查看关联照片"
                        onClick={seeRelated}
                      >
                        <img alt={photoName(picture)} src={picture.url} />
                        {isExamplePhoto(picture) && <small>AI 示意图</small>}
                      </button>
                    )}
                    <div>
                      <b>{entry ? (isExampleNote(entry) ? '示例观察' : '现场观察') : '站点说明'}</b>
                      <p>{entry?.body || station.note || '还没有观察记录'}</p>
                    </div>
                  </div>
                  <div className="siteMore">
                    {records.slice(1).map((e) => (
                      <p key={e.id}>
                        <small>{e.time.replace('T', ' ')}</small>
                        {e.body}
                      </p>
                    ))}
                    {related.length > 0 && (
                      <div>
                        {related.map((p) => (
                          <button key={p.id} onClick={() => showPicture(p)} aria-label={photoName(p)}>
                            {p.url ? <img src={p.url} alt="" /> : photoName(p)}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                  <div className="between links">
                    <button onClick={seeRelated}>关联照片 {num(related.length)}</button>
                    <button onClick={() => go(3)}>野簿记录 {num(records.length)} ↗</button>
                  </div>
                  <Action click={() => begin()}>
                    <Plus size={18} />
                    添加观察记录
                  </Action>
                </aside>
              )}
            </>
          )}
          {!station && !mode && (
            <div className="trackHint paper">
              这条路线还没有站点。
              <button onClick={() => startPick('station')}>在地图上添加站点 ↗</button>
            </div>
          )}
          {mode && (
            <div className="paper pickBox">
              <div className="between">
                <h2>{mode === 'locate' ? '补录位置' : addingStation ? '添加站点' : '标记危险'}</h2>
                <button
                  disabled={busy}
                  aria-label="取消选点"
                  data-tip="取消选点"
                  onClick={() => {
                    show(true)
                    go(mode === 'locate' ? 2 : 0)
                    if (mode === 'locate') setPreview(true)
                  }}
                >
                  <X />
                </button>
              </div>
              <p>{pin ? coord(pin) : addingStation ? '点选地图上的站点位置' : '点选地图或已有站点'}</p>
              {mode !== 'locate' ? (
                <>
                  <label htmlFor="hazardName">{addingStation ? '站点名称' : '危险名称'}</label>
                  <input
                    id="hazardName"
                    disabled={busy}
                    maxLength={80}
                    value={title}
                    onChange={(e) => name(e.target.value)}
                  />
                  <label htmlFor="hazardInfo">
                    {addingStation ? '站点备注（选填）' : '现场情况（选填）'}
                  </label>
                  <textarea
                    id="hazardInfo"
                    disabled={busy}
                    maxLength={500}
                    value={note}
                    onChange={(e) => describe(e.target.value)}
                  />
                </>
              ) : (
                <p>{photo && photoName(photo)}</p>
              )}

              <Action click={savePoint} disabled={busy || !pin || (mode !== 'locate' && !title.trim())}>
                {busy ? '保存中…' : '确认保存'}
              </Action>
            </div>
          )}
        </main>
      )}
      {page === 1 && route && (
        <main className="padded">
          <div className="between">
            <h2>路线管理</h2>
            <Action click={() => open('route')}>导入路线</Action>
          </div>
          <div className="row routeHead">
            {chooser}
            <small>
              {route.tracks.length} 条轨迹 · {route.stations.length} 个站点
            </small>
          </div>
          <RouteReview
            live={live}
            addStation={() => startPick('station')}
            key={route.id}
            route={route}
            index={index}
            entries={entries}
            photos={photos}
            select={select}
            openMap={() => {
              select(index)
              go(0)
            }}
            openBook={() => go(3)}
            add={() => begin()}
            preview={showPicture}
            locate={() => {
              setFilter(2)
              choosePic('')
              flip(0)
              go(2)
            }}
          />
        </main>
      )}
      {page === 7 && (
        <main className="exhibit">
          <section>
            <b className="eyebrow">R / 01　 FIELD TRANSECT</b>
            <h1>
              西岭 <small>地质调查线</small>
            </h1>
            <p>XI LING　/　教学示意模型</p>
            <h3>4.8 km　05 站点　12 照片</h3>
          </section>
          <div className="modelZoom" style={{ transform: 'scale(' + magnify + ')' }}>
            <Terrain />
          </div>
          <div className="modelControls glass">
            <button
              aria-label="放大模型"
              data-tip="放大模型"
              onClick={() => magnifySet(Math.min(1.7, magnify + 0.15))}
            >
              ＋
            </button>
            <button
              aria-label="缩小模型"
              data-tip="缩小模型"
              onClick={() => magnifySet(Math.max(0.7, magnify - 0.15))}
            >
              −
            </button>
            <button onClick={() => magnifySet(1)}>复位</button>
          </div>
          <section className="paper">
            <b>STATION / 03</b>
            <h2>砂岩露头</h2>
            <p>灰黄色中粒砂岩，层理清晰。北侧可见薄层泥岩夹层。</p>

            <Action click={() => go(0)}>返回调查地图</Action>
          </section>
        </main>
      )}

      {page === 2 && (
        <main className="padded gallery">
          <div className="between">
            <div className="row">
              <h2>照片库</h2>
              {chooser}
            </div>
            <Action click={() => open('photo')}>
              <Plus size={18} />
              上传照片
            </Action>
          </div>
          <div className="galleryBody previewLayout">
            <section>
              <div className="between filters">
                <div className="row">
                  {['全部', '已定位', '待补录'].map((label, i) => (
                    <button
                      className={filter === i ? 'on' : ''}
                      key={i}
                      onClick={() => {
                        setFilter(i)
                        setPreview(false)
                        choosePic('')
                        flip(0)
                      }}
                    >
                      {label} {num(photos.filter((p) => !i || (i === 1 ? !!p.gps : !p.gps)).length)}
                    </button>
                  ))}
                </div>
                <button
                  onClick={() => {
                    sort(!reverse)
                    if (preview && photo) {
                      const nextOrder = [...filtered].sort(
                        (a, b) => (reverse ? 1 : -1) * a.time.localeCompare(b.time),
                      )
                      choosePic(photo.id)
                      flip(Math.floor(nextOrder.indexOf(photo) / 6))
                    } else flip(0)
                  }}
                >
                  记录时间{reverse ? '降序' : '升序'}
                  <ChevronDown size={15} />
                </button>
              </div>
              <div className="grid">
                {visiblePhotos.map((p) => (
                  <button
                    data-preview-current={preview && photo?.id === p.id ? '' : undefined}
                    aria-pressed={preview && photo?.id === p.id}
                    data-tip={photoName(p)}
                    className={'card ' + (preview && photo?.id === p.id ? 'active' : '')}
                    key={p.id}
                    onClick={() => {
                      choosePic(p.id)
                      setPreview(true)
                    }}
                    onDoubleClick={() => {
                      if (matchMedia('(min-width:900px)').matches) open('detail')
                    }}
                  >
                    {p.url ? <img alt={photoName(p)} src={p.url} /> : <ImageIcon />}
                    <em className={p.gps ? '' : 'pending'}>
                      {!p.gps
                        ? '待补录'
                        : p.station !== undefined && p.station >= 0
                          ? 'S ' + num(p.station + 1)
                          : '已定位'}
                    </em>
                    {isExamplePhoto(p) && <b className="imageSource">AI 图</b>}
                    {preview && p.id === photo?.id && <Check className="check" />}
                    <div className="between">
                      <b data-clip="">{photoName(p)}</b>
                    </div>
                    <small>{p.time.replace('T', ' ') || '时间未记录'}</small>
                  </button>
                ))}
              </div>
              {!filtered.length && <p className="empty">此分类暂无照片</p>}
              <div className="between">
                {filtered.length > 6 && (
                  <div className="row">
                    <button
                      aria-label="上一页"
                      data-tip="上一页"
                      disabled={!batch}
                      onClick={() => {
                        flip(batch - 1)
                        choosePic(filtered[(batch - 1) * 6].id)
                      }}
                    >
                      <ChevronLeft />
                    </button>
                    {batch + 1} / {Math.ceil(filtered.length / 6)}
                    <button
                      aria-label="下一页"
                      data-tip="下一页"
                      disabled={(batch + 1) * 6 >= filtered.length}
                      onClick={() => {
                        flip(batch + 1)
                        choosePic(filtered[(batch + 1) * 6].id)
                      }}
                    >
                      <ChevronRight />
                    </button>
                  </div>
                )}
              </div>
            </section>
            <Preview open={preview && !!photo} close={dismissPreview} identity={photo?.id} label="照片详情">
              {photo && (
                <>
                  <small>PHOTO / {num(filtered.indexOf(photo) + 1)}</small>
                  <div className="photoTitle">
                    <h2>{photoName(photo)}</h2>
                    <button
                      aria-label="修改照片显示名称"
                      data-tip="修改照片显示名称"
                      onClick={() => {
                        setNewTitle(photoName(photo).replace(/\.[^.]+$/, ''))
                        open('renamePhoto')
                      }}
                    >
                      <Pencil size={17} />
                    </button>
                  </div>
                  <p className="fileName">{isExamplePhoto(photo) ? 'AI 示意图' : '用户上传'}</p>
                  {photo.url ? (
                    <button
                      className="inspectImage"
                      onClick={() => open('detail')}
                      aria-label="放大照片"
                      data-tip="放大照片"
                    >
                      <img src={photo.url} alt={photo.title} />
                      <ArrowUpRight size={22} />
                    </button>
                  ) : (
                    <p>仅保存了元数据，暂无图片预览。</p>
                  )}
                  <dl>
                    <dt>原文件名</dt>
                    <dd>{photo.name}</dd>
                    <dt>{isExamplePhoto(photo) ? '示例时间' : '导入时间'}</dt>
                    <dd>{photo.time.replace('T', ' ') || '未记录'}</dd>
                    <dt>所属路线</dt>
                    <dd>{photo.route ? route?.name : '未关联'}</dd>
                    <dt>{photo.manual ? '手动补录' : '位置信息'}</dt>
                    <dd>{photo.gps ? coord(photo.gps) : '缺少 GPS 信息'}</dd>
                  </dl>
                  {photoStation && (
                    <div className="photoStation">
                      <small>已定位到站点 · {photoStation.name}</small>
                      <button className="action" onClick={() => begin(undefined, photo)}>
                        <BookOpen size={18} />
                        用此照片写观察
                        <ArrowUpRight size={17} />
                      </button>
                    </div>
                  )}
                  {!photo.gps && <p className="warning">缺少 GPS，补录后可在地图查看。</p>}
                  {route &&
                    (photoStation ? (
                      <button className="editLocation" onClick={() => startPick('locate')}>
                        <MapIcon size={17} />
                        修改位置
                      </button>
                    ) : (
                      <Action click={() => startPick('locate')}>{photo.gps ? '修改位置' : '补录位置'}</Action>
                    ))}
                </>
              )}
            </Preview>
          </div>
        </main>
      )}
      {(page === 3 || page === 6) && route && (
        <main className="columns">
          <aside className="rail">
            {chooser}
            <p>观察站点 / {route.stations.length}</p>
            {selectors}
            {station && (
              <button className="glass" onClick={() => (page === 6 ? leave(() => go(3)) : begin())}>
                {page === 6 ? '返回野簿' : '+ 新增观察记录'}
              </button>
            )}
          </aside>
          <section className="content">
            <div className="between">
              <h2>{page === 6 ? '观察记录' : '地质野簿'}</h2>
              {page === 3 ? (
                <button className="glass pill" onClick={() => open('export')}>
                  导出野簿
                </button>
              ) : (
                <button onClick={() => leave(() => go(3))}>返回野簿</button>
              )}
            </div>
            {page === 3 && (
              <div className="book notebook">
                <div>
                  {!records.length && (
                    <div className="paper">
                      <h2>{station?.name || '暂无站点'}</h2>
                      {station && <p>还没有观察记录</p>}
                      {station ? (
                        <Action click={() => begin()}>新增记录</Action>
                      ) : (
                        <>
                          <Action click={() => startPick('station')}>在地图上添加站点</Action>
                        </>
                      )}
                    </div>
                  )}
                  {records.map((e) => {
                    const p = photos.find((v) => v.id === e.photo)
                    return (
                      <article className="paper sheet" key={e.id}>
                        <div className="between">
                          <small>
                            S {num(index + 1)} / {e.time.replace('T', ' ')}
                          </small>
                          <em>{isExampleNote(e) ? '示例记录' : '人工记录'}</em>
                        </div>
                        <h2>{station?.name}</h2>
                        <small>
                          {route.name} / {station && coord(station)}
                        </small>
                        <div className={p ? 'observation hasPhoto' : 'observation'}>
                          <section>
                            <h4>现场观察</h4>
                            <p>{e.body}</p>
                            {e.extra && <p>附加备注　{e.extra}</p>}
                          </section>
                          {p && (
                            <section>
                              <h4>关联照片</h4>
                              <button className="row evidence" onClick={() => showPicture(p)}>
                                {p.url && <img alt="" src={p.url} />}
                                <span>
                                  {photoName(p)}
                                  <small>
                                    {isExamplePhoto(p) && 'AI 图 · '}
                                    {p.time.slice(11)} / {p.gps ? '已定位' : '待补录'}
                                  </small>
                                </span>
                              </button>
                            </section>
                          )}
                        </div>
                        <div className="between">
                          <small>{!p && '未关联照片'}</small>
                          <Action click={() => begin(e)}>编辑记录</Action>
                        </div>
                      </article>
                    )
                  })}
                </div>
                {unusedPhotos.length > 0 && (
                  <section className="unusedPhotos">
                    <h3>
                      本站未引用照片 <small>{unusedPhotos.length} 张</small>
                    </h3>
                    {unusedPhotos.map((p) => (
                      <div className="photoLine" key={p.id}>
                        <button
                          className="photoPreview"
                          onClick={() => showPicture(p)}
                          aria-label={'查看照片 ' + photoName(p)}
                        >
                          {p.url ? <img src={p.url} alt="" loading="lazy" /> : <Camera size={20} />}
                          <span>
                            {photoName(p)}
                            <small>
                              {isExamplePhoto(p) && 'AI 图 · '}
                              {p.time.replace('T', ' ')}
                            </small>
                          </span>
                        </button>
                        <button className="writeWithPhoto" onClick={() => begin(undefined, p)}>
                          <Plus size={16} />
                          用此照片写观察
                        </button>
                      </div>
                    ))}
                  </section>
                )}
              </div>
            )}
            {page === 6 && edit && (
              <div className="book edit">
                <section className="paper">
                  <label>
                    站点
                    <select
                      value={edit.station}
                      onChange={(e) => {
                        const i = +e.target.value
                        select(i)
                        write({ ...edit, station: i, photo: '' })
                      }}
                    >
                      {route.stations.map((s, i) => (
                        <option key={i} value={i}>
                          {num(i + 1)}　{s.name}
                        </option>
                      ))}
                    </select>
                  </label>
                  <label>
                    观察时间
                    <input
                      type="datetime-local"
                      value={edit.time}
                      onChange={(e) => write({ ...edit, time: e.target.value })}
                    />
                  </label>
                  <label>
                    观察描述
                    <textarea
                      value={edit.body}
                      placeholder="记录看到的岩石、地貌和现场情况"
                      onChange={(e) => write({ ...edit, body: e.target.value })}
                    />
                  </label>
                  <label>
                    附加备注
                    <input
                      value={edit.extra}
                      placeholder="选填，可记录待核对事项"
                      onChange={(e) => write({ ...edit, extra: e.target.value })}
                    />
                  </label>
                </section>
                <aside>
                  <h3>关联照片</h3>
                  {activePhoto?.url && <img className="frame" src={activePhoto.url} />}
                  <select
                    aria-label="关联照片"
                    value={edit.photo}
                    onChange={(e) => write({ ...edit, photo: e.target.value })}
                  >
                    <option value="">暂不关联</option>
                    {photos.map((p) => (
                      <option key={p.id} value={p.id}>
                        {photoName(p)}
                      </option>
                    ))}
                  </select>
                  <p>只选择与本条观察相关的照片。未实测的内容可以留空。</p>
                  <Action disabled={!!missingFields} click={saveEntry}>
                    保存观察记录
                  </Action>
                </aside>
              </div>
            )}
          </section>
        </main>
      )}
      {page === 4 && (
        <main className="columns qa">
          <aside className="rail">
            <h3>本地资料库</h3>
            <small>检索范围 / {stats}</small>
            {docList}
            <p>点击引用查看原文</p>
            <button className="glass" onClick={() => go(5)}>
              查看资料库
            </button>
          </aside>
          <section className="content">
            <div className="between">
              <h2>知识问答</h2>
              <div className="row">
                <button
                  disabled={busy}
                  onClick={() => {
                    setQuestion('')
                    changeFiles([])
                    refreshDock((k) => k + 1)
                    answer([])
                    type('')
                  }}
                >
                  新问答 ＋
                </button>
                <button className="pill" onClick={() => go(5)}>
                  资料库
                </button>
              </div>
            </div>
            <div className="qaTranscript" key={question} aria-live="polite">
              {question ? (
                <>
                  <p className="question">{question}</p>
                  <article className="paper result">
                    <div className="between">
                      <div className="row">
                        <img className="bot" alt="" src={hits.length ? match : empty} />
                        <b>
                          调查助手<small>本地检索</small>
                        </b>
                      </div>
                      <em>{hits.length ? '资料摘录' : '暂无依据'}</em>
                    </div>
                    <h3>{hits.length ? '找到 ' + hits.length + ' 条相关摘录' : '没有找到相关记录'}</h3>
                    {hits.length ? (
                      hits.map((h) => (
                        <div key={h.ref}>
                          <p>{h.excerpt}</p>
                          <button
                            className="ref"
                            onClick={() => {
                              cite(h)
                              open('citation')
                            }}
                          >
                            [{h.ref}] {h.title} · 片段 {num(h.chunk)} <ArrowUpRight size={16} />
                          </button>
                        </div>
                      ))
                    ) : (
                      <>
                        <p>当前资料中没有匹配的记录。可以换个关键词，或补充 TXT、MD 资料。</p>
                        <div className="row">
                          <Action
                            click={() => {
                              type(question)
                              window.document
                                .querySelector<HTMLTextAreaElement>('.questionDock textarea')
                                ?.focus({ preventScroll: true })
                            }}
                          >
                            修改问题
                          </Action>
                          <button onClick={() => open('doc')}>添加资料</button>
                        </div>
                      </>
                    )}
                  </article>
                </>
              ) : (
                <div className="empty">
                  <img className="bot" src={match} />
                  <h3>想核对哪条记录？</h3>
                  <p>检索资料库或本次附件，查看原文和出处。</p>
                  <small>示例问题</small>
                  {[example, '如何记录野外照片？', '产状测量需要记录什么？'].map((q) => (
                    <button key={q} className="ref" disabled={busy} onClick={() => askNow(q)}>
                      {q}
                      <ArrowUpRight size={16} />
                    </button>
                  ))}
                </div>
              )}
            </div>
            <QuestionDock
              key={dockKey}
              text={query}
              edit={type}
              files={files}
              changeFiles={changeFiles}
              submit={() => askNow(query)}
              busy={busy}
            />
          </section>
        </main>
      )}
      {page === 5 && (
        <main className="narrow library">
          <div className="between">
            <h2>资料库</h2>
            <button onClick={() => go(4)}>‹ 返回知识问答</button>
          </div>
          <div className="between">
            <div>
              <p>已收录 {stats}</p>
            </div>
            <Action click={() => open('doc')}>添加资料</Action>
          </div>
          <div className="previewLayout">
            <section>
              {docList}
              <button onClick={() => go(4)}>去知识问答 ↗</button>
            </section>
            <Preview
              label="资料预览"
              open={preview && !!document}
              identity={document?.id}
              close={dismissPreview}
            >
              {document && (
                <>
                  <h3>{document.title}</h3>
                  <div className="sourceEntry">
                    <small>{num(document.chunk_count)} 个片段</small>
                    <button onClick={() => readSource(document.id)}>
                      <BookOpen size={16} /> 查看全文 <ArrowUpRight size={15} />
                    </button>
                  </div>
                  {document.chunks.map((c, i) => (
                    <article key={i}>
                      <b>片段 {num(i + 1)}</b>
                      <p>{c}</p>
                    </article>
                  ))}
                  {!document.chunks.length && <p>选择原文件即可阅读全文。</p>}
                  <Action click={() => go(4)}>去提问</Action>
                </>
              )}
            </Preview>
          </div>
        </main>
      )}
      {reading && (
        <SourceReader
          key={reading.id}
          doc={reading}
          citation={reference}
          service={live && !reference?.attachment}
          restore={restoreSource}
          close={() => readSource('')}
        />
      )}
      {modal in kinds && (
        <Importer
          key={modal}
          kind={modal as Kind}
          live={live}
          close={close}
          busy={busy}
          error={error}
          submit={(f, coordSys) => run(() => upload(f, coordSys))}
        />
      )}
      {modal === 'renamePhoto' && photo && (
        <Dialog title="修改照片显示名称" close={close}>
          <label>
            照片名称
            <input
              value={newTitle}
              maxLength={120}
              onChange={(e) => setNewTitle(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.nativeEvent.isComposing) renamePhoto()
              }}
            />
          </label>
          <small>原文件「{photo.name}」会保留，工作台和野簿将显示新名称。</small>
          {nameIssue ? <p role="alert">{nameIssue}</p> : <p>显示为　{namedPhoto}</p>}
          <div className="between">
            <button onClick={close}>取消</button>
            <Action disabled={!!nameIssue || busy} click={renamePhoto}>
              保存名称
            </Action>
          </div>
        </Dialog>
      )}
      {modal === 'detail' && photo && (
        <Dialog title="照片详情" wide close={close}>
          {photo.url ? (
            <img className="large" src={photo.url} alt={photo.title} />
          ) : (
            <p>仅保存了元数据，暂无图片预览。</p>
          )}
          <h3>{photoName(photo)}</h3>
          <p>
            原文件名　{photo.name}　{photo.time.replace('T', ' ')}
          </p>
          <small>{isExamplePhoto(photo) ? 'AI 示意图' : '用户上传'}</small>
          <p>
            {photo.gps ? coord(photo.gps) : '缺少 GPS 信息'}　{photo.manual ? '手动补录' : photo.gps_status}
          </p>
          {route && <Action click={() => startPick('locate')}>{photo.gps ? '修改位置' : '补录位置'}</Action>}
        </Dialog>
      )}
      {modal === 'hazard' && hazard && (
        <Dialog title="危险详情" close={close}>
          <h3>{hazard.title}</h3>
          {hazard.note && <p>{hazard.note}</p>}
          <p>{coord(hazard)}</p>
          <small>
            {hazard.created_at.replace('T', ' ')}　{hazard.id === 'fall' ? '示例标记' : '用户标记'}
          </small>
          <Action click={close}>返回地图</Action>
        </Dialog>
      )}
      {modal === 'citation' && citation && (
        <Dialog title="查看引用" close={close}>
          <h3>{citation.title}</h3>
          <small>片段 {num(citation.chunk)}</small>
          <p className="quote">{citation.excerpt}</p>
          {citedDoc && (
            <div className="sourceEntry">
              <button onClick={() => readSource(citedDoc.id)}>
                <BookOpen size={16} /> 查看全文 <ArrowUpRight size={15} />
              </button>
            </div>
          )}
          <Action click={close}>返回问答</Action>
        </Dialog>
      )}
      {modal === 'export' && (
        <Dialog title="导出野簿" close={close}>
          {live && (
            <div className="draftControls">
              <small>全部资料生成的草稿将附在文末。</small>
              <button disabled={busy} onClick={draft}>
                {busy ? '更新中…' : '更新服务端草稿'}
              </button>
              {error && <p role="alert">{error}</p>}
            </div>
          )}
          <pre>{notebookText()}</pre>
          <div className="between">
            <button onClick={() => window.print()}>打印 / PDF</button>
            <Action click={download}>下载 Markdown</Action>
          </div>
        </Dialog>
      )}
      {modal === 'locations' && group && (
        <Dialog title={group.alerts.length ? '此处有危险标记' : '附近的站点与照片'} close={close}>
          <div className="locationList">
            {group.alerts.map((h) => (
              <button
                key={h.id}
                className="alertItem"
                onClick={() => {
                  if (mode) {
                    point(h)
                    close()
                  } else {
                    inspect(h)
                    open('hazard')
                  }
                }}
              >
                <TriangleAlert />
                <span>
                  {h.title}
                  <small>{h.note || coord(h)}</small>
                </span>
                <ChevronRight />
              </button>
            ))}
            {group.stations.map((i) => (
              <button
                key={i}
                onClick={() => {
                  if (mode) point(route.stations[i])
                  else select(i)
                  close()
                }}
              >
                <MapIcon />
                <span>
                  站点 {num(i + 1)}　{route.stations[i].name}
                  <small>{coord(route.stations[i])}</small>
                </span>
                <ChevronRight />
              </button>
            ))}
            {group.images.map((p) => (
              <button
                key={p.id}
                onClick={() => {
                  if (mode && p.gps) {
                    point(p.gps)
                    close()
                  } else showPicture(p)
                }}
              >
                {p.url && <img src={p.url} alt="" />}
                <span>
                  {photoName(p)}
                  <small>
                    {p.time.replace('T', ' ')}
                    {isExamplePhoto(p) ? ' · AI 示意图' : ''}
                  </small>
                </span>
                <ChevronRight />
              </button>
            ))}
          </div>
        </Dialog>
      )}
      {modal === 'overview' && (
        <Dialog title="叠岭能做什么？" close={close}>
          <div className="valueList">
            <h3>现场记录，回到地图上核对</h3>
            <p>
              导入路线，在站点添加观察和危险标记。照片没有 GPS 时，可直接在地图上补录位置，原照片保持不变。
            </p>
            <h3>整理野簿，保留依据</h3>
            <p>
              按站点关联照片、记录时间和坐标，导出 Markdown 或打印成
              PDF。问答从资料和附件中检索摘录，可点开引用核对原文。
            </p>
            <h3>
              可拓展方向 <em>规划中</em>
            </h3>
            <p>小组协同复核，站点与照片同步至 GIS 软件。</p>
          </div>
          <Action click={close}>返回工作台</Action>
        </Dialog>
      )}
      {modal === 'discard' && (
        <Dialog title="离开这条观察记录？" close={close}>
          <p aria-live="polite">
            {busy
              ? '正在保存观察记录…'
              : missingFields
                ? '请返回编辑页补全' + missingFields + '后再保存。'
                : '还有修改未保存，离开前要保存吗？'}
          </p>
          {error && (
            <p className="leaveError" role="alert">
              {error}
            </p>
          )}
          <div className="between" data-leave-actions="">
            <button disabled={busy} onClick={close}>
              继续编辑
            </button>
            <button
              className="dropChanges"
              disabled={busy}
              onClick={() => {
                const fn = pending.current
                pending.current = null
                close()
                fn?.()
              }}
            >
              放弃修改并离开
            </button>
            <button className="saveAndLeave" disabled={busy || !!missingFields} onClick={saveAndLeave}>
              {busy ? '正在保存…' : '保存修改并离开'}
            </button>
          </div>
        </Dialog>
      )}
      {(persistence.status === 'error' || persistence.status === 'unavailable') && (
        <div className="saveWarning" role="alert">
          <span>
            {persistence.status === 'error' ? '写入失败，请检查存储空间。' : '浏览器存储不可用。'}{' '}
            新改动仅在本次会话中有效。
          </span>
          {persistence.status === 'error' && <button onClick={persistence.retry}>重试保存</button>}
          {route && entries.length > 0 && <button onClick={download}>导出野簿</button>}
        </div>
      )}
      {message && (
        <div className="toast" role="status">
          {message}
        </div>
      )}
      {error && !modal && (
        <button className="toast" role="alert" onClick={() => fail('')}>
          {error} <X size={14} />
        </button>
      )}
    </div>
  )
}
