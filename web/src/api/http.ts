export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    signal: init?.signal ?? (init?.method && init.method !== 'GET' ? undefined : AbortSignal.timeout(10000)),
  })
  if (!res.ok) {
    const body = await res.json().catch(() => null)
    const detail = body?.detail
    throw new Error(
      (Array.isArray(detail) ? detail.map((issue) => issue.msg).join('、') : detail) ||
        `请求失败 ${res.status}`,
    )
  }
  return res.json()
}
