function formatDetail(detail: unknown): string | null {
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (!item || typeof item !== 'object') return String(item)
        const entry = item as { loc?: unknown[]; msg?: string }
        const loc = Array.isArray(entry.loc) ? entry.loc[entry.loc.length - 1] : ''
        return loc ? `${String(loc)}：${entry.msg ?? ''}` : entry.msg ?? ''
      })
      .filter(Boolean)
      .join('；')
  }
  return null
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    signal: init?.signal ?? (init?.method && init.method !== 'GET' ? undefined : AbortSignal.timeout(10000)),
  })
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    throw new Error(formatDetail(body?.detail) ?? `请求失败 ${res.status}`)
  }
  return res.json()
}
