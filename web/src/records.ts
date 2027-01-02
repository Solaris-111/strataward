import { useEffect, useRef, useState } from 'react'
import { coord, num, photoName, sample, type Entry, type Survey, type Picture } from './store'
import type { RouteSummary } from './types'

export const isExamplePhoto = (p: Picture) => p.route === sample && /^p[0-5]$/.test(p.id)
export const isExampleNote = (e: Entry) => e.route === sample && /^n[0-2]$/.test(e.id) && !e.revised
export function stationChecklist(route: RouteSummary, entries: Entry[]) {
  const rows = route.stations.map((s, i) => ({
    name: 'S' + num(i + 1) + ' · ' + s.name,
    position: coord(s),
    count: 0,
  }))
  for (const e of entries) {
    if (rows[e.station]) rows[e.station].count++
  }
  return rows
}
export function exportNotebook(
  route: RouteSummary,
  entries: Entry[],
  photos: Picture[],
  serviceDraft: string,
) {
  const rows = stationChecklist(route, entries)
  const byId = new Map(photos.map((p) => [p.id, p]))
  const body = entries.map((e) => {
    const row = rows[e.station]
    const photo = byId.get(e.photo)
    return [
      '## ' + (row?.name || '未匹配站点'),
      row?.position,
      e.time.replace('T', ' ') +
        ' · ' +
        (isExampleNote(e)
          ? '示例记录'
          : e.route === sample && /^n[0-2]$/.test(e.id)
            ? '根据示例编辑'
            : '人工记录'),
      e.body,
      e.extra && '备注　' + e.extra,
      photo &&
        '关联照片　' +
          photoName(photo) +
          (photoName(photo) !== photo.name ? '（原文件名 ' + photo.name + '）' : '') +
          (isExamplePhoto(photo) ? '（AI 示意图，非实拍）' : '') +
          (photo.manual ? ' · 位置手动补录' : ''),
    ]
      .filter(Boolean)
      .join('\n')
  })
  return [
    '# 地质野簿 · ' + route.name,
    route.id === sample ? '示例路线 · 站点坐标为近似值，非导航用图' : '路线文件　' + route.kml_name,
    ...body,
    [
      '## 路线核对清单',
      rows.length + ' 个站点 · ' + entries.length + ' 条记录',
      ...rows.map((r) => r.name + ' · ' + r.position + ' · ' + r.count + ' 条记录'),
    ].join('\n'),
    serviceDraft && '## 附录 · 服务端草稿快照（全部资料，需单独核对）\n' + serviceDraft,
  ]
    .filter(Boolean)
    .join('\n\n')
}

function writeSnapshot(db: IDBDatabase, key: string, snapshot: Survey) {
  return new Promise<void>((resolve, reject) => {
    const tx = db.transaction('survey', 'readwrite')
    tx.onabort = () => reject(tx.error)
    tx.objectStore('survey').put(snapshot, key)
    tx.oncomplete = () => resolve()
  })
}

// Serialize snapshots in the existing database. Only the newest transaction may report success.
export function useSurveySave(
  store: Promise<IDBDatabase | null>,
  key: string,
  ready: boolean,
  data: Survey,
  notify: (s: string) => void,
) {
  const [status, state] = useState<'pending' | 'ok' | 'error' | 'unavailable'>('ok')
  const [attempt, retry] = useState(0)
  const confirmation = useRef('')
  const loaded = useRef<Survey | null>(null)
  const blocked = useRef(false)
  const changed = useRef(false)
  function initialize(snapshot: Survey, unavailable = false, readFailure = false) {
    loaded.current = snapshot
    confirmation.current = ''
    blocked.current = readFailure
    changed.current = false
    state(unavailable ? 'unavailable' : 'ok')
  }
  // Keep an uncommitted edit out of the autosave queue so a later discard really discards it.
  async function commit(snapshot: Survey) {
    const db = await store
    if (!db || blocked.current) throw new Error('浏览器存储不可用，请返回编辑页保留或复制内容。')
    try {
      await writeSnapshot(db, key, snapshot)
    } catch {
      throw new Error('保存失败，修改仍保留在编辑页。请检查浏览器存储空间后重试。')
    }
    initialize(snapshot)
  }
  useEffect(() => {
    if (!ready || data === loaded.current) return
    let current = true
    changed.current = true
    if (blocked.current) return
    state('pending')
    store
      .then(async (db) => {
        if (!current) return
        if (!db) {
          state('unavailable')
          return
        }
        await writeSnapshot(db, key, data)
        if (!current) return
        loaded.current = data
        changed.current = false
        state('ok')
        if (confirmation.current) notify(confirmation.current)
        confirmation.current = ''
      })
      .catch(() => {
        if (current) state('error')
      })
    return () => {
      current = false
    }
  }, [ready, key, data, store, notify, attempt])
  return {
    status,
    initialize,
    commit,
    changed,
    after: (text: string) => {
      confirmation.current = text
    },
    retry: () => retry((n) => n + 1),
  }
}
