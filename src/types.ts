export interface User {
  id: string
  username: string
  avatar: boolean
  updated: number
}
export interface FileEntry {
  name: string
  path: string
  directory: boolean
  previewKind?: 'image' | 'text' | 'pdf' | 'html'
  mediaKind?: 'audio' | 'video'
  size: number
  modified: number
}
export interface Note {
  id: string
  kind: 'plain' | 'rich'
  text: string
  html: string
  revision: number
  created: number
  updated: number
}
export interface NoteSummary
  extends Pick<Note, 'id' | 'kind' | 'revision' | 'created' | 'updated'> {
  excerpt: string
  previewHtml: string
}
export interface Share {
  id: string
  kind: 'files' | 'note'
  title: string
  paths: string[]
  created: number
  expires: number
  protected: boolean
  excerpt?: string
}
export interface NoteDraft {
  kind: 'plain' | 'rich'
  text: string
  html: string
  revision?: number
}

export interface StorageBreakdown {
  key: string
  label: string
  bytes: number
  files: number
}

export interface StorageSummary {
  used: number
  files: number
  quota: number
  unlimited: boolean
  breakdown: StorageBreakdown[]
  disk: { total: number | null; used: number | null; free: number | null; simulated: boolean }
}
