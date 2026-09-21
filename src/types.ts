export interface FileEntry {
  name: string
  path: string
  directory: boolean
  size: number
  modified: number
}
export interface Note {
  id: string
  title: string
  kind: 'plain' | 'rich'
  text: string
  html: string
  revision: number
  created: number
  updated: number
}
export interface NoteSummary
  extends Pick<Note, 'id' | 'title' | 'kind' | 'revision' | 'created' | 'updated'> {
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
}
export interface NoteDraft {
  title: string
  kind: 'plain' | 'rich'
  text: string
  html: string
  revision?: number
}
