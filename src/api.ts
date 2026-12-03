import type { FileEntry } from './types'
let actingUser = ''
export const setActingUser = (id: string) => {
  actingUser = id
}
export const actingUserId = () => actingUser
export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message)
  }
}
export async function api<T = any>(path: string, options: RequestInit = {}): Promise<T> {
  const response = await fetch(path, {
    ...options,
    headers: {
      'X-File-Nest': '1',
      ...(actingUser && !['/api/status', '/api/login', '/api/register', '/api/setup'].includes(path)
        ? { 'X-File-Nest-User': actingUser }
        : {}),
      ...(options.body ? { 'Content-Type': 'application/json' } : {}),
      ...options.headers,
    },
  })
  let data: any
  try {
    data = await response.json()
  } catch {
    throw new ApiError('服务返回了意外内容，请稍后重试', response.status)
  }
  if (!response.ok) {
    if (response.status === 401 && !path.includes('/public/') && !path.includes('/login'))
      window.dispatchEvent(new Event('session-expired'))
    throw new ApiError(data.error || `请求失败（${response.status}）`, response.status)
  }
  return data
}
export function post<T = any>(path: string, data: unknown = {}): Promise<T> {
  return api<T>(path, { method: 'POST', body: JSON.stringify(data) })
}
export const encodePath = (path: string) => path.split('/').map(encodeURIComponent).join('/')
export function fileURL(path: string, mode: 'dl' | 'zip' | 'play' | 'preview' = 'dl', shareId?: string) {
  const base = shareId ? '/shared/' + encodeURIComponent(shareId) + '/' : '/engine/files/'
  // Native media requests carry cookies but cannot set our acting-user header.
  const account =
    mode === 'play' && !shareId && actingUser ? '&user=' + encodeURIComponent(actingUser) : ''
  return base + encodePath(path) + (mode === 'zip' && path ? '/' : '') + '?' + mode + account
}
export function download(url: string) {
  const a = document.createElement('a')
  a.href = url
  a.download = ''
  document.body.append(a)
  a.click()
  a.remove()
}
export function formatDate(timestamp: number) {
  return new Intl.DateTimeFormat('zh-CN', {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  }).format(timestamp * 1000)
}

export function thumbURL(item: FileEntry, shareId?: string) {
  if (item.previewKind !== 'image' && item.mediaKind !== 'video') return undefined
  const prefix = shareId ? '/api/public/' + encodeURIComponent(shareId) : '/api'
  return prefix + '/thumb/' + encodePath(item.path) + '?v=' + item.modified + '-' + item.size
}
