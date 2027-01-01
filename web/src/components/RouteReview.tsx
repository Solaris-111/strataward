import { useLayoutEffect, useRef, useState } from 'react'
import { ArrowUpRight, BookOpen, Camera, ChevronDown, Map as MapIcon, Plus } from 'lucide-react'
import type { RouteSummary } from '../types'
import { coord, num, photoName, type Entry, type Picture } from '../store'
import { isExampleNote, isExamplePhoto } from '../records'
import Atlas from './Atlas'
import { getRoutePreview } from '../api/routes'

type Props = {
  live: boolean
  addStation: () => void
  route: RouteSummary
  index: number
  entries: Entry[]
  photos: Picture[]
  select: (i: number) => void
  openMap: () => void
  openBook: () => void
  add: () => void
  preview: (p: Picture) => void
  locate: () => void
}

function RoutePreview({ id }: { id: string }) {
  const [items, setItems] = useState<{ item: string; source: string }[]>()
  const [error, setError] = useState('')
  async function load() {
    setError('')
    try {
      setItems((await getRoutePreview(id)).checklist)
    } catch (e) {
      setError(e instanceof Error ? e.message : '读取失败')
    }
  }
  return (
    <details
      className="routePreview"
      onToggle={(e) => {
        if (e.currentTarget.open && !items) void load()
      }}
    >
      <summary>路线预习</summary>
      {error ? (
        <p role="alert">
          {error} <button onClick={load}>重试</button>
        </p>
      ) : items ? (
        <ul>
          {items.map(({ item, source }, i) => (
            <li key={i}>
              <small>{source}</small>
              {item}
            </li>
          ))}
        </ul>
      ) : (
        <p role="status">正在读取…</p>
      )}
    </details>
  )
}
export default function RouteReview({
  live,
  addStation,
  route,
  index,
  entries,
  photos,
  select,
  openMap,
  openBook,
  add,
  preview,
  locate,
}: Props) {
  const [expanded, expand] = useState<number | null>(null)
  const [missingOnly, filter] = useState(false)
  const rowRef = useRef<HTMLElement>(null)
  const rows = route.stations.map((station, i) => ({
    station,
    i,
    records: [] as Entry[],
    images: new Map<string, Picture>(),
  }))
  const byId = new Map(photos.map((p) => [p.id, p]))
  for (const p of photos) if (p.station !== undefined) rows[p.station]?.images.set(p.id, p)
  for (const e of entries) {
    const row = rows[e.station]
    if (!row) continue
    row.records.push(e)
    const p = byId.get(e.photo)
    if (p) row.images.set(p.id, p)
  }
  const missing = rows.filter((r) => !r.records.length)
  const pending = photos.filter((p) => !p.gps).length
  function reveal(i: number) {
    select(i)
    if (rows[i].records.length) filter(false)
    expand(i)
  }
  useLayoutEffect(() => {
    const el = rowRef.current
    if (!el) return
    const rect = el.getBoundingClientRect()
    const narrow = matchMedia('(max-width:850px)').matches
    if (rect.top < 78 || rect.bottom > window.innerHeight - (narrow ? 92 : 12))
      el.scrollIntoView({
        block: 'nearest',
        behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
      })
  }, [expanded])
  return (
    <section className="routeReview">
      <div className="routeContext">
        <Atlas small route={route} index={index} select={reveal} />
        <div className="routeSource">
          <span>
            <small data-clip="">{route.kml_name}</small>
            <small>{route.track_point_count} 个轨迹点</small>
          </span>
          <button className="newStation" onClick={addStation}>
            <Plus size={16} />
            添加站点
          </button>
          <button onClick={openMap}>
            <MapIcon size={17} />
            在地图中打开
            <ArrowUpRight size={15} />
          </button>
        </div>
      </div>
      <section className="routeLedger">
        <div className="ledgerTitle">
          <h3>站点核对</h3>
          {rows.length > 0 && (
            <span>
              {rows.length - missing.length} / {rows.length} 站有记录
            </span>
          )}
          {missing.length > 0 && (
            <button
              aria-pressed={missingOnly}
              onClick={() => {
                filter(!missingOnly)
                expand(null)
              }}
            >
              {missingOnly ? '查看全部' : '只看无记录'} · {missingOnly ? rows.length : missing.length}
            </button>
          )}
        </div>
        {rows.length === 0 && <p className="emptyRoute">此路线还没有观察站点。</p>}
        {(missingOnly ? missing : rows).map(({ station, i, records, images }) => {
          const active = expanded === i
          const first = records[0]
          return (
            <article
              key={i}
              ref={active ? rowRef : undefined}
              className={'ledgerRow' + (active ? ' expanded' : '')}
            >
              <button
                className="stationToggle"
                id={'review-toggle-' + i}
                aria-expanded={active}
                aria-controls={'review-panel-' + i}
                onClick={() => (active ? expand(null) : reveal(i))}
              >
                <b>{num(i + 1)}</b>
                <span className="ledgerName">{station.name}</span>
                <span className="ledgerCounts">
                  <span className={!first ? 'noRecord' : ''}>
                    <BookOpen size={15} />
                    {first ? records.length + ' 条记录' : '暂无记录'}
                  </span>
                  <span>
                    <Camera size={15} />
                    {images.size} 张照片
                  </span>
                </span>
                <ChevronDown size={18} />
              </button>
              <div
                hidden={!active}
                id={'review-panel-' + i}
                aria-labelledby={'review-toggle-' + i}
                className="ledgerDetails"
              >
                {active && (
                  <>
                    <small>
                      {station.note && station.note + '　'}
                      {coord(station)}
                      {station.time && <time>　{station.time.replace('T', ' ')}</time>}
                    </small>
                    {first ? (
                      <>
                        <strong>
                          {isExampleNote(first) ? '示例记录' : '观察记录'}　
                          <time>{first.time.replace('T', ' ')}</time>
                        </strong>
                        <p>{first.body}</p>
                      </>
                    ) : (
                      <p>还没有观察记录，可以直接为本站补记。</p>
                    )}
                    {images.size > 0 && (
                      <div className="ledgerImages">
                        {Array.from(images.values()).map((p) => (
                          <button
                            key={p.id}
                            aria-label={'查看照片 ' + photoName(p)}
                            data-tip={photoName(p)}
                            onClick={() => preview(p)}
                          >
                            {p.url ? <img loading="lazy" src={p.url} alt="" /> : photoName(p)}
                            {isExamplePhoto(p) && <span>AI 图</span>}
                          </button>
                        ))}
                      </div>
                    )}
                    <div className="ledgerActions">
                      {first && (
                        <button onClick={openBook}>
                          查看本站野簿 <ArrowUpRight size={15} />
                        </button>
                      )}
                      <button onClick={add}>
                        <Plus size={17} />
                        添加观察记录
                      </button>
                    </div>
                  </>
                )}
              </div>
            </article>
          )
        })}
        <div className="ledgerTotals">
          <span>
            {entries.length} 条观察 · {photos.length} 张照片
          </span>
          {pending > 0 && (
            <button onClick={locate}>
              {pending} 张照片待补录位置 <ArrowUpRight size={16} />
            </button>
          )}
        </div>
        {live && <RoutePreview key={rows.length} id={route.id} />}
      </section>
    </section>
  )
}
