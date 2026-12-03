import type { FileEntry } from './types'

const names = new Intl.Collator('zh-CN', { numeric: true })
export function sortFiles(items: FileEntry[], key = 'name', ascending = true) {
  return [...items].sort((a, b) => {
    if (a.directory !== b.directory) return a.directory ? -1 : 1
    const order =
      key === 'size' ? a.size - b.size : key === 'modified' ? a.modified - b.modified : 0
    return (order || names.compare(a.name, b.name)) * (ascending ? 1 : -1)
  })
}
export function size(bytes: number) {
  if (bytes < 1024) return Math.round(bytes) + ' B'
  const units = ['KB', 'MB', 'GB', 'TB', 'PB', 'EB']
  const index = Math.min(units.length, Math.floor(Math.log2(bytes) / 10))
  return (bytes / 1024 ** index).toFixed(1) + ' ' + units[index - 1]
}
