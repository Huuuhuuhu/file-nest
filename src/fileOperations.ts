import { api, actingUserId } from './api'
import type { FileEntry } from './types'

export const parentPath = (path: string) => path.split('/').slice(0, -1).join('/')

export function destinationError(entries: FileEntry[], destination: string): string {
  if (
    entries.some(
      (entry) =>
        entry.directory && (destination === entry.path || destination.startsWith(entry.path + '/')),
    )
  )
    return '不能移动或复制到自身或自己的子文件夹'
  if (entries.some((entry) => parentPath(entry.path) === destination)) return '内容已在此文件夹'
  return ''
}

/** Both the folder picker and drag/drop consume this queue only after each successful move.
 * On a partial failure the caller keeps the remaining entries for a safe retry.
 */
export async function relocateFiles(
  pending: FileEntry[],
  destination: string,
  copy: boolean,
  completed: (path: string) => void,
) {
  const invalid = destinationError(pending, destination)
  if (invalid) throw new Error(invalid)
  const account = actingUserId()
  const headers = { 'X-File-Nest-User': account }
  const listing = await api<{ items: FileEntry[] }>(
    '/api/files?path=' + encodeURIComponent(destination),
    { headers },
  )
  const names = new Set(listing.items.map((entry) => entry.name))
  for (const entry of pending) {
    if (names.has(entry.name))
      throw new Error(`目标位置有重名内容“${entry.name}”，请选择其他文件夹。`)
    names.add(entry.name)
  }
  while (pending.length) {
    if (actingUserId() !== account) throw new Error('账号已切换，请重新选择文件')
    const entry = pending[0]
    await api('/api/files/move', {
      method: 'POST',
      headers,
      body: JSON.stringify({
        from: entry.path,
        to: [destination, entry.name].filter(Boolean).join('/'),
        copy,
      }),
    })
    pending.shift()
    completed(entry.path)
  }
}
