<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount, watch, defineAsyncComponent } from 'vue'
import {
  Layers,
  FolderClosed,
  FileText,
  Link,
  ArrowUpDown,
  Search,
  Plus,
  FolderPlus,
  Menu,
  X,
  ChevronRight,
  Home,
  List,
  Grid2X2,
  Download,
  MoreHorizontal,
  Pencil,
  Trash2,
  MoveRight,
  Copy,
  Check,
  LogOut,
  Sun,
  Moon,
  ArrowUp,
  ArrowDown,
  LoaderCircle,
  UploadCloud,
  AlignLeft,
} from '@lucide/vue'
import { api, post, fileURL, thumbURL, formatDate, download, setActingUser } from './api'
import type { FileEntry, Note, NoteSummary, Share, StorageSummary, User } from './types'
import { addUploads, ensureDirectory, clearDirectoryCache, restoreUploads, uploads, resetUploads } from './up2k'
import { copyText, cleanHTML } from './clipboard'
import { size, sortFiles } from './format'
import LoadingSpinner from './vendor/quantum/LoadingSpinner.vue'
import FileIcon from './components/FileIcon.vue'
import Modal from './components/Modal.vue'
import FilePreview from './components/FilePreview.vue'
import FloatingTransfers from './components/FloatingTransfers.vue'
import MediaPlayer from './components/MediaPlayer.vue'
const NoteEditor = defineAsyncComponent(() => import('./components/NoteEditor.vue'))
import ShareDialog from './components/ShareDialog.vue'
import Transfers from './components/Transfers.vue'
import FolderPicker from './components/FolderPicker.vue'
import PublicView from './components/PublicView.vue'
import Avatar from './components/Avatar.vue'
import AuthView from './components/AuthView.vue'
import ProfileDialog from './components/ProfileDialog.vue'
import UploadButton from './components/UploadButton.vue'
import StorageDashboard from './components/StorageDashboard.vue'
import { droppedFiles } from './droppedFiles'
import { useFileDrag, isInternalDrag } from './fileDrag'

const publicId = location.pathname.match(/^\/s\/([^/]+)\/?$/)?.[1]
type Tab = 'files' | 'texts' | 'shares' | 'transfers'
const tabs: { id: Tab; label: string; icon: any }[] = [
  { id: 'files', label: '全部文件', icon: FolderClosed },
  { id: 'texts', label: '我的文本', icon: FileText },
  { id: 'shares', label: '我的分享', icon: Link },
  { id: 'transfers', label: '传输记录', icon: ArrowUpDown },
]
const initialized = ref(true),
  authenticated = ref(false),
  booting = ref(true),
  setupAllowed = ref(true),
  loginError = ref('')
const user = ref<User | null>(null),
  profileOpen = ref(false),
  storageSummary = ref<StorageSummary | null>(null),
  storageOpen = ref(false),
  storageLoading = ref(false)
const avatarURL = computed(() =>
  user.value?.avatar ? `/api/me/avatar?v=${user.value.id}-${user.value.updated}` : undefined,
)
const tab = ref<Tab>('files'),
  path = ref(''),
  query = ref(''),
  loading = ref(false),
  error = ref(''),
  mobileNav = ref(false),
  grid = ref(false),
  sort = ref('name'),
  ascending = ref(true)
const files = ref<FileEntry[]>([]),
  playing = ref<FileEntry | null>(null),
  notes = ref<NoteSummary[]>([]),
  shares = ref<Share[]>([]),
  selected = ref<Set<string>>(new Set())
const {
  target: dragTarget,
  draggedPaths,
  busy: movingFiles,
  failure: moveFailure,
  start: startFileDrag,
  over: folderDragOver,
  leave: folderDragLeave,
  drop: dropIntoFolder,
  reset: resetFileDrag,
  retry: retryFileMove,
} = useFileDrag({
  files,
  selected,
  account: () => user.value?.id,
  changed: filesRelocated,
  done: (count) => notify(`已移动 ${count} 项`),
})
const fileCounts = computed(() => {
  const folders = files.value.filter((file) => file.directory).length
  return `${folders} 个文件夹 · ${files.value.length - folders} 个文件`
})
const fileInput = ref<HTMLInputElement>(),
  folderInput = ref<HTMLInputElement>(),
  searchInput = ref<HTMLInputElement>()
const editNote = ref<Note | null>(null),
  editorOpen = ref(false),
  viewNote = ref<Note | null>(null)
const moveTarget = ref<{ entries: FileEntry[]; initialPath: string; copy: boolean } | null>(null)
const searchShortcut = /Mac|iPhone|iPad/.test(navigator.platform) ? '⌘ F' : 'Ctrl F'
const shareTarget = ref<{
  kind: 'files' | 'note'
  paths?: string[]
  noteId?: string
  title: string
  existing?: Share
} | null>(null)
const dialog = ref<{
    type: string
    title: string
    value: string
    item?: FileEntry
    targets?: string[]
    note?: Note
    share?: Share
  } | null>(null),
  actionBusy = ref(false),
  actionError = ref('')
const dragDepth = ref(0),
  toast = ref(''),
  copiedNote = ref(''),
  theme = ref('light')
let toastTimer: ReturnType<typeof setTimeout>,
  searchTimer: ReturnType<typeof setTimeout>,
  loadVersion = 0
try {
  theme.value = localStorage.getItem('file-nest:theme') || 'light'
  grid.value = localStorage.getItem('file-nest:grid') === 'true'
} catch {}
watch(
  theme,
  (value) => {
    document.documentElement.dataset.theme = value
    document.querySelector('meta[name="theme-color"]')?.setAttribute('content', getComputedStyle(document.documentElement).getPropertyValue('--canvas').trim())
    try {
      localStorage.setItem('file-nest:theme', value)
    } catch {}
  },
  { immediate: true },
)
watch(grid, (value) => {
  try {
    localStorage.setItem('file-nest:grid', String(value))
  } catch {}
})
const pending = computed(() => uploads.filter((t) => t.stage !== 'done').length)
const breadcrumbs = computed(() =>
  path.value
    .split('/')
    .filter(Boolean)
    .map((name, i, parts) => ({ name, path: parts.slice(0, i + 1).join('/') })),
)
const sortedFiles = computed(() => sortFiles(files.value, sort.value, ascending.value))
const noteCards = computed(() => notes.value.map(note => ({ ...note, previewHtml: cleanHTML(note.previewHtml, true) })))
const allSelected = computed(
  () => files.value.length > 0 && files.value.every((f) => selected.value.has(f.path)),
)
const visibleShares = computed(() =>
  shares.value.filter((s) =>
    (s.kind === 'note' ? s.excerpt || '' : s.title)
      .toLowerCase()
      .includes(query.value.toLowerCase()),
  ),
)
const pageName = computed(() => tabs.find((t) => t.id === tab.value)?.label || '')
function notify(message: string) {
  toast.value = message
  clearTimeout(toastTimer)
  toastTimer = setTimeout(() => (toast.value = ''), 3500)
}
function parseLocation() {
  const params = new URLSearchParams(location.search)
  const next = params.get('tab')
  tab.value = tabs.some((t) => t.id === next) ? (next as Tab) : 'files'
  path.value = params.get('path') || ''
}
function navigate(next: Tab, folder = '') {
  resetFileDrag()
  if (mobileNav.value) (document.activeElement as HTMLElement)?.blur()
  tab.value = next
  path.value = folder
  query.value = ''
  selected.value = new Set()
  mobileNav.value = false
  const params = new URLSearchParams({ tab: next })
  if (folder) params.set('path', folder)
  history.pushState({}, '', '/?' + params)
  void load()
}
async function load() {
  if (!authenticated.value || publicId) return
  const version = ++loadVersion
  loading.value = true
  error.value = ''
  try {
    if (tab.value === 'files') {
      const result = await api(
        query.value.trim()
          ? '/api/search?q=' + encodeURIComponent(query.value.trim())
          : '/api/files?path=' + encodeURIComponent(path.value),
      )
      if (version === loadVersion) files.value = result.items
    }
    if (tab.value === 'texts') {
      const result = await api('/api/notes?q=' + encodeURIComponent(query.value))
      if (version === loadVersion) notes.value = result.items
    }
    if (tab.value === 'shares') {
      const result = await api('/api/shares')
      if (version === loadVersion) shares.value = result.items
    }
  } catch (err: any) {
    if (version === loadVersion) error.value = err.message
  } finally {
    if (version === loadVersion) loading.value = false
  }
}
watch(query, () => {
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => {
    selected.value = new Set()
    void load()
  }, 250)
})
async function loggedIn(value: User) {
  user.value = value
  setActingUser(value.id)
  initialized.value = true
  authenticated.value = true
  restoreUploads(value.id)
  await load()
  void loadStorage()
}
async function loadStorage() {
  if (!authenticated.value || !user.value) return
  storageLoading.value = true
  try {
    storageSummary.value = await api<StorageSummary>('/api/storage')
  } catch (err: any) {
    if (storageOpen.value) notify(err.message)
  } finally {
    storageLoading.value = false
  }
}
function openStorage() {
  storageOpen.value = true
  void loadStorage()
}
function profileSaved(value: User, message: string) {
  user.value = value
  profileOpen.value = false
  mobileNav.value = false
  dragDepth.value = 0
  notify(message)
}
async function logout() {
  try {
    await post('/api/logout')
    expired()
  } catch (err: any) {
    notify(err.message)
  }
}
function expired() {
  resetFileDrag()
  resetUploads()
  mobileNav.value = false
  dragDepth.value = 0
  setActingUser('')
  user.value = null
  storageSummary.value = null
  storageOpen.value = false
  profileOpen.value = false
  loadVersion++
  authenticated.value = false
  files.value = []
  notes.value = []
  shares.value = []
  selected.value = new Set()
  viewNote.value = null
  playing.value = null
  editorOpen.value = false
  shareTarget.value = null
  moveTarget.value = null
  dialog.value = null
  query.value = ''
  path.value = ''
}
function chooseUpload(folder = false) {
  ;(folder ? folderInput.value : fileInput.value)?.click()
}
function picked(event: Event) {
  const input = event.target as HTMLInputElement
  if (input.files?.length) {
    addUploads(Array.from(input.files), path.value)
    notify(`已添加 ${input.files.length} 个上传任务`)
  }
  input.value = ''
}
function toggle(entry: FileEntry) {
  const next = new Set(selected.value)
  next.has(entry.path) ? next.delete(entry.path) : next.add(entry.path)
  selected.value = next
}
function toggleAll() {
  selected.value = allSelected.value ? new Set() : new Set(files.value.map((f) => f.path))
}
function fileShare(entries: FileEntry[]) {
  shareTarget.value = {
    kind: 'files',
    paths: entries.map((f) => f.path + (f.directory ? '/' : '')),
    title: entries.length === 1 ? entries[0].name : `${entries.length} 项内容`,
  }
}
function newText() {
  editNote.value = null
  editorOpen.value = true
}
async function openNote(note: Pick<Note, 'id'>) {
  const account = user.value?.id
  try {
    const value = await api('/api/notes/' + note.id)
    if (account === user.value?.id) viewNote.value = value
  } catch (err: any) {
    notify(err.message)
  }
}
async function copyNote(note: Note) {
  try {
    await copyText(note)
    copiedNote.value = note.id
    notify('已复制')
    setTimeout(() => (copiedNote.value = ''), 2000)
  } catch (err: any) {
    notify(err.message)
  }
}
function beginEdit() {
  editNote.value = viewNote.value
  viewNote.value = null
  editorOpen.value = true
}
function noteSaved() {
  editorOpen.value = false
  viewNote.value = null
  editNote.value = null
  notify('已保存')
  if (tab.value !== 'texts') navigate('texts')
  else void load()
}
function showDialog(type: string, item?: FileEntry) {
  actionError.value = ''
  const title: Record<string, string> = {
    mkdir: '新建文件夹',
    rename: '重命名',
    delete: '删除内容',
  }
  dialog.value = {
    type,
    title: title[type],
    value: type === 'rename' ? item!.name : '',
    item,
    targets: item ? [item.path] : [...selected.value],
  }
}
async function performAction() {
  const d = dialog.value
  if (!d) return
  actionBusy.value = true
  actionError.value = ''
  try {
    if (d.type === 'mkdir') await post('/api/files/mkdir', { path: path.value, name: d.value })
    if (d.type === 'rename') {
      const parent = d.item!.path.split('/').slice(0, -1).join('/')
      await post('/api/files/move', {
        from: d.item!.path,
        to: [parent, d.value].filter(Boolean).join('/'),
      })
    }
    if (d.type === 'delete') await post('/api/files/delete', { paths: d.targets })
    if (d.type === 'deleteNote') {
      await api('/api/notes/' + d.note!.id, { method: 'DELETE' })
      viewNote.value = null
    }
    if (d.type === 'revoke') await api('/api/shares/' + d.share!.id, { method: 'DELETE' })
    dialog.value = null
    selected.value = new Set()
    notify(d.type === 'revoke' ? '分享已取消' : '操作完成')
    await load()
    if (d.type === 'delete') void loadStorage()
  } catch (err: any) {
    actionError.value = err.message
  } finally {
    actionBusy.value = false
  }
}
function confirmRevoke(share: Share) {
  actionError.value = ''
  dialog.value = { type: 'revoke', title: '取消分享', value: '', share }
}
function confirmDeleteNote(note: Note) {
  actionError.value = ''
  dialog.value = { type: 'deleteNote', title: '删除文本', value: '', note }
  viewNote.value = null
}
function shareNote(note: Note) {
  shareTarget.value = { kind: 'note', noteId: note.id, title: '文本分享' }
  viewNote.value = null
}
function selectionEntries() {
  return files.value.filter((f) => selected.value.has(f.path))
}
function chooseDestination(copy: boolean, item?: FileEntry) {
  const entries = item ? [item] : selectionEntries()
  if (!entries.length) return
  document.querySelectorAll<HTMLDetailsElement>('.more-menu[open]').forEach((menu) => {
    menu.open = false
  })
  moveTarget.value = {
    entries,
    copy,
    initialPath: item ? item.path.split('/').slice(0, -1).join('/') : path.value,
  }
}
function filesRelocated(paths: string[]) {
  selected.value = new Set([...selected.value].filter((value) => !paths.includes(value)))
  void load()
}
function relocationDone(count: number) {
  notify(`已${moveTarget.value?.copy ? '复制' : '移动'} ${count} 项`)
  moveTarget.value = null
}
async function downloadSelection() {
  try {
    const result = await post('/api/archive', { paths: [...selected.value] })
    download(result.url)
  } catch (err: any) {
    notify(err.message)
  }
}
async function drop(event: DragEvent) {
  event.preventDefault()
  dragDepth.value = 0
  if (
    !authenticated.value ||
    !event.dataTransfer ||
    isInternalDrag(event) ||
    (event.target as HTMLElement).closest('dialog')
  )
    return
  const destination = path.value,
    account = user.value?.id
  try {
    const result = await droppedFiles(event.dataTransfer)
    for (const folder of result.directories) {
      if (account !== user.value?.id) return
      await ensureDirectory([destination, folder].filter(Boolean).join('/'))
    }
    if (account !== user.value?.id) return
    if (result.files.length) {
      addUploads(result.files, destination)
      notify(`已添加 ${result.files.length} 个上传任务`)
    } else if (result.directories.length) {
      clearDirectoryCache()
      await load()
      notify('文件夹已上传')
    }
  } catch (err: any) {
    notify(err.message || '无法读取拖入的内容，请从上传按钮选择文件夹')
  }
}

function keydown(e: KeyboardEvent) {
  if (
    (e.ctrlKey || e.metaKey) &&
    e.key.toLowerCase() === 'f' &&
    !e.altKey &&
    !e.shiftKey &&
    authenticated.value &&
    !publicId &&
    searchInput.value &&
    !searchInput.value.disabled &&
    !editorOpen.value &&
    !viewNote.value &&
    !shareTarget.value &&
    !dialog.value &&
    !moveTarget.value &&
    !profileOpen.value &&
    !moveFailure.value &&
    !document.querySelector('dialog[open]')
  ) {
    e.preventDefault()
    e.stopPropagation()
    searchInput.value.focus()
    searchInput.value.select()
  }
}
function closeMenus(event: Event) {
  if (event instanceof KeyboardEvent && event.key !== 'Escape') return
  const element = event.target as HTMLElement
  for (const menu of document.querySelectorAll<HTMLDetailsElement>('.more-menu[open]')) {
    if (event instanceof KeyboardEvent || !menu.contains(element) || element.closest('button')) menu.open = false
  }
}
function popstate() {
  playing.value = null
  parseLocation()
  query.value = ''
  void load()
}
let uploadTimer: ReturnType<typeof setTimeout>
function uploadDone() {
  clearTimeout(uploadTimer)
  uploadTimer = setTimeout(() => {
    if (tab.value === 'files') void load()
    void loadStorage()
  }, 400)
}
onMounted(async () => {
  if (publicId) {
    booting.value = false
    return
  }
  parseLocation()
  try {
    const status = await api('/api/status')
    initialized.value = status.initialized
    authenticated.value = status.authenticated
    setupAllowed.value = status.setupAllowed
    if (status.authenticated) {
      await loggedIn(status.user)
    }
  } catch (err: any) {
    loginError.value = err.message
  } finally {
    booting.value = false
  }
  window.addEventListener('keydown', keydown, { capture: true })
  document.addEventListener('click', closeMenus)
  document.addEventListener('keydown', closeMenus)
  window.addEventListener('popstate', popstate)
  window.addEventListener('session-expired', expired)
  window.addEventListener('upload-complete', uploadDone)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', keydown, { capture: true })
  document.removeEventListener('click', closeMenus)
  document.removeEventListener('keydown', closeMenus)
  window.removeEventListener('popstate', popstate)
  window.removeEventListener('session-expired', expired)
  window.removeEventListener('upload-complete', uploadDone)
  clearTimeout(uploadTimer)
  clearTimeout(toastTimer)
  clearTimeout(searchTimer)
})
</script>

<template>
  <PublicView v-if="publicId" :id="publicId" />
  <div v-else-if="booting" class="boot-screen">
    <span class="brand-mark"><Layers :size="26" /></span><LoadingSpinner size="small" />
    <p>正在加载…</p>
  </div>
  <AuthView
    v-else-if="!authenticated"
    :initialized="initialized"
    :setup-allowed="setupAllowed"
    :initial-error="loginError"
    @authenticated="loggedIn"
  />
  <div
    v-else
    class="app-shell"
    @dragenter.prevent="
      (e) => {
        if (e.dataTransfer?.types.includes('Files') && !(e.target as HTMLElement).closest('dialog'))
          dragDepth++
      }
    "
    @dragleave.prevent="dragDepth = Math.max(0, dragDepth - 1)"
    @dragover.prevent
    @drop="drop"
  >
    <button
      v-if="mobileNav"
      class="control nav-backdrop"
      aria-label="关闭导航"
      @click="mobileNav = false"
    />
    <aside class="sidebar" :class="{ open: mobileNav }">
      <a class="brand" href="/" @click.prevent="navigate('files')"
        ><span class="brand-mark"><Layers :size="24" /></span><span>File Nest</span></a
      >
      <nav aria-label="主导航">
        <button class="control"
          v-for="item in tabs"
          :key="item.id"
          :class="{ active: tab === item.id }"
          :aria-current="tab === item.id ? 'page' : undefined"
          @click="navigate(item.id)"
        >
          <component :is="item.icon" :size="20" :stroke-width="1.7" /><span>{{ item.label }}</span
          ><span v-if="item.id === 'transfers' && pending" class="nav-badge">{{ pending }}</span>
        </button>
      </nav>
      <div class="sidebar-bottom">
        <StorageDashboard
          :summary="storageSummary"
          :open="storageOpen"
          :loading="storageLoading"
          @open="openStorage"
          @close="storageOpen = false"
          @saved="
            (value) => {
              storageSummary = value
              notify('存储上限已更新')
            }
          "
        />
        <div class="account-row">
          <button class="control account-profile" @click="profileOpen = true">
            <Avatar :src="avatarURL" /><strong>{{ user?.username }}</strong>
          </button>
          <button class="control icon-button" title="退出登录" aria-label="退出登录" @click="logout">
            <LogOut :size="17" />
          </button>
        </div>
      </div>
    </aside>
    <div class="main-shell">
      <header class="topbar">
        <button class="control icon-button mobile-menu" aria-label="打开导航" @click="mobileNav = true">
          <Menu :size="22" />
        </button>
        <div class="search-box">
          <Search :size="19" /><input
            ref="searchInput"
            v-model="query"
            :placeholder="
              tab === 'texts' ? '搜索文本内容…' : tab === 'shares' ? '搜索我的分享…' : '搜索文件…'
            "
            aria-label="搜索"
            :disabled="tab === 'transfers'"
          /><button v-if="query" class="control icon-button" aria-label="清空搜索" @click="query = ''">
            <X :size="15" /></button
          ><kbd v-else-if="tab !== 'transfers'">{{ searchShortcut }}</kbd>
        </div>
        <div class="topbar-actions">
          <button
            class="control icon-button"
            :title="theme === 'light' ? '切换深色外观' : '切换浅色外观'"
            aria-label="切换外观"
            @click="theme = theme === 'light' ? 'dark' : 'light'"
          >
            <Moon v-if="theme === 'light'" :size="19" /><Sun v-else :size="19" /></button
          ><span class="topbar-divider" /><button
            class="control profile-trigger"
            aria-label="编辑账号"
            @click="profileOpen = true"
          >
            <Avatar :src="avatarURL" />
          </button>
        </div>
      </header>
      <main class="workspace">
        <template v-if="tab === 'files'">
          <div class="section-heading">
            <div>
              <h1>
                {{ query ? '搜索结果' : path ? path.split('/').pop() : '全部文件'
                }}<span
                  class="count-summary"
                  tabindex="0"
                  :aria-label="fileCounts"
                  aria-describedby="file-count-tooltip"
                  ><span class="count-pill">{{ files.length }}</span
                  ><span id="file-count-tooltip" class="count-tooltip" role="tooltip">{{
                    fileCounts
                  }}</span></span
                >
              </h1>
            </div>
            <div class="button-row heading-actions">
              <UploadButton @choose="chooseUpload" />
              <button class="control button secondary" aria-label="新建文件夹" @click="showDialog('mkdir')">
                <FolderPlus :size="17" /><span>新建文件夹</span>
              </button>
            </div>
          </div>
          <div class="file-toolbar">
            <div class="breadcrumbs">
              <button class="control"
                :class="{ 'drop-target': dragTarget === '' }"
                @click="navigate('files')"
                @dragenter="folderDragOver($event, '')"
                @dragover="folderDragOver($event, '')"
                @dragleave="folderDragLeave($event, '')"
                @drop="dropIntoFolder($event, '')"
              >
                <Home :size="15" /><span>全部文件</span></button
              ><template v-for="crumb in breadcrumbs" :key="crumb.path"
                ><ChevronRight :size="13" /><button class="control"
                  :class="{ 'drop-target': dragTarget === crumb.path }"
                  @click="navigate('files', crumb.path)"
                  @dragenter="folderDragOver($event, crumb.path)"
                  @dragover="folderDragOver($event, crumb.path)"
                  @dragleave="folderDragLeave($event, crumb.path)"
                  @drop="dropIntoFolder($event, crumb.path)"
                >
                  {{ crumb.name }}
                </button></template
              >
            </div>
            <div class="button-row">
              <template v-if="grid">
                <select v-model="sort" class="sort-picker" aria-label="排序方式"><option value="name">名称</option><option value="size">大小</option><option value="modified">修改时间</option></select>
                <button class="control icon-button" :aria-label="ascending ? '升序' : '降序'" @click="ascending = !ascending"><component :is="ascending ? ArrowUp : ArrowDown" :size="15"/></button>
              </template>
              <div class="view-switch">
                <button
                  class="control icon-button"
                  :class="{ active: !grid }"
                  title="列表视图"
                  aria-label="列表视图"
                  @click="grid = false"
                >
                  <List :size="18" /></button
                ><button
                  class="control icon-button"
                  :class="{ active: grid }"
                  title="网格视图"
                  aria-label="网格视图"
                  @click="grid = true"
                >
                  <Grid2X2 :size="17" />
                </button>
              </div>
            </div>
          </div>
          <div v-if="selected.size" class="selection-bar" :inert="movingFiles">
            <span>已选择 {{ selected.size }} 项</span
            ><button class="control text-button" @click="downloadSelection">
              <Download :size="16" />下载</button
            ><button class="control text-button" @click="fileShare(selectionEntries())">
              <Link :size="16" />分享</button
            ><button class="control text-button" @click="chooseDestination(false)">
              <MoveRight :size="16" />移动到</button
            ><button class="control text-button danger" @click="showDialog('delete')">
              <Trash2 :size="16" />删除</button
            ><button class="control text-button selection-clear" @click="selected = new Set()">
              取消选择
            </button>
          </div>
          <p v-if="error" class="notice error" role="alert">
            {{ error }}<button class="control text-button" @click="load">重试</button>
          </p>
          <div v-if="loading && !files.length" class="empty-state">
            <LoaderCircle class="spin" :size="26" />
            <p>正在读取文件…</p>
          </div>
          <div v-else-if="!files.length && !error" class="empty-state quiet">
            <span class="empty-icon"
              ><Search v-if="query" :size="34" /><FolderClosed
                v-else
                :size="36"
                :stroke-width="1.4"
            /></span>
            <h2>
              {{ query ? '没有找到相关文件' : path ? '文件夹为空' : '暂无文件' }}
            </h2>
          </div>
          <div
            v-else-if="files.length"
            class="file-container"
            :class="{ 'grid-view': grid }"
            :aria-busy="movingFiles"
            :inert="movingFiles"
          >
            <div v-if="!grid" class="file-table-head">
              <input
                type="checkbox"
                aria-label="全选文件"
                :checked="allSelected"
                @change="toggleAll"
              /><button class="control" @click="sort === 'name' ? (ascending = !ascending) : (sort = 'name')">
                名称<ArrowUp v-if="sort === 'name' && ascending" :size="13" /><ArrowDown
                  v-else-if="sort === 'name'"
                  :size="13"
                /></button
              ><button
                class="control size-col"
                @click="sort === 'size' ? (ascending = !ascending) : (sort = 'size')"
              >
                大小<component v-if="sort === 'size'" :is="ascending ? ArrowUp : ArrowDown" :size="13"/></button
              ><button
                class="control date-col"
                @click="sort === 'modified' ? (ascending = !ascending) : (sort = 'modified')"
              >
                修改时间<component v-if="sort === 'modified'" :is="ascending ? ArrowUp : ArrowDown" :size="13"/></button
              ><span />
            </div>
            <article
              v-for="item in sortedFiles"
              :key="item.path"
              class="file-row"
              :class="{
                selected: selected.has(item.path),
                folder: item.directory,
                'drop-target': dragTarget === item.path,
                'drag-source': draggedPaths.has(item.path),
              }"
              :draggable="!movingFiles"
              :data-file-path="item.path"
              @dragstart="startFileDrag($event, item)"
              @dragenter="item.directory && folderDragOver($event, item.path)"
              @dragover="item.directory && folderDragOver($event, item.path)"
              @dragleave="item.directory && folderDragLeave($event, item.path)"
              @drop="item.directory && dropIntoFolder($event, item.path)"
            >
              <button
                v-if="item.directory || item.mediaKind || item.previewKind"
                class="control entry-open"
                :aria-label="item.directory ? '打开文件夹 ' + item.name : item.mediaKind ? '播放 ' + item.name : item.name"
                :title="item.mediaKind ? '播放 ' + item.name : undefined"
                @click="item.directory ? navigate('files', item.path) : (playing = item)"
              />
              <input
                type="checkbox"
                :aria-label="'选择 ' + item.name"
                :checked="selected.has(item.path)"
                @change="toggle(item)"
              />
              <div class="file-identity">
                <FileIcon
                  :name="item.name"
                  :directory="item.directory"
                  :media-kind="item.mediaKind"
                  :size="grid ? 32 : 23"
                  :thumb="grid ? thumbURL(item) : undefined"
                />
                <div class="file-text">
                  <span
                    v-if="item.directory || item.mediaKind || item.previewKind"
                    class="file-name"
                    :title="item.name"
                    >{{ item.name }}</span
                  >
                  <button
                    v-else
                    class="control file-name"
                    :title="item.name"
                    @click="download(fileURL(item.path))"
                  >
                    {{ item.name }}</button
                  ><span v-if="query" class="file-subtitle">{{ item.path }}</span
                  ><span v-else-if="grid" class="file-subtitle">{{
                    item.directory ? '文件夹' : size(item.size)
                  }}</span>
                </div>
              </div>
              <span class="size-col file-size">{{
                item.directory ? '文件夹' : size(item.size)
              }}</span
              ><span class="date-col file-date">{{ formatDate(item.modified) }}</span>
              <div class="row-actions">
                <button
                  class="control icon-button"
                  :aria-label="'下载 ' + item.name"
                  title="下载"
                  @click="download(fileURL(item.path, item.directory ? 'zip' : 'dl'))"
                >
                  <Download :size="17" /></button
                ><button
                  class="control icon-button"
                  :aria-label="'分享 ' + item.name"
                  title="分享"
                  @click="fileShare([item])"
                >
                  <Link :size="17" />
                </button>
                <details class="more-menu" name="file-actions">
                  <summary class="icon-button" :aria-label="item.name + ' 更多操作'">
                    <MoreHorizontal :size="18" />
                  </summary>
                  <div class="menu-panel">
                    <button class="control" @click="showDialog('rename', item)"><Pencil :size="15" />重命名</button
                    ><button class="control" @click="chooseDestination(false, item)">
                      <MoveRight :size="15" />移动到</button
                    ><button class="control" @click="chooseDestination(true, item)">
                      <Copy :size="15" />复制到</button
                    ><button class="control danger" @click="showDialog('delete', item)">
                      <Trash2 :size="15" />删除
                    </button>
                  </div>
                </details>
              </div>
            </article>
          </div>
        </template>
        <template v-else-if="tab === 'texts'">
          <div class="section-heading">
            <div>
              <h1>
                我的文本<span class="count-pill">{{ notes.length }}</span>
              </h1>
            </div>
            <button class="control button" @click="newText"><Plus :size="19" />新建文本</button>
          </div>
          <p v-if="error" class="notice error">{{ error }}</p>
          <div v-if="!notes.length && !loading && !error" class="empty-state quiet">
            <span class="empty-icon"><AlignLeft :size="34" /></span>
            <h2>{{ query ? '没有找到相关文本' : '暂无文本' }}</h2>
          </div>
          <div class="notes-grid">
            <article v-for="note in noteCards" :key="note.id" class="note-card" :data-note-id="note.id">
              <button class="control note-card-main" @click="openNote(note)">
                <div
                  v-if="note.previewHtml"
                  class="note-preview rich-body"
                  v-html="note.previewHtml"
                />
                <div v-else class="note-preview literal-preview">
                  {{ note.excerpt || '暂无内容' }}
                </div>
              </button>
              <footer>
                <span>{{ formatDate(note.updated) }}</span
                ><button
                  class="control icon-button"
                  title="分享文本"
                  aria-label="分享文本"
                  @click="shareTarget = { kind: 'note', noteId: note.id, title: '文本分享' }"
                >
                  <Link :size="16" /></button
                ><button
                  class="control icon-button"
                  title="打开文本"
                  aria-label="打开文本"
                  @click="openNote(note)"
                >
                  <ChevronRight :size="17" />
                </button>
              </footer>
            </article>
          </div>
        </template>
        <template v-else-if="tab === 'shares'">
          <div class="section-heading">
            <div>
              <h1>
                我的分享<span class="count-pill">{{ shares.length }}</span>
              </h1>
            </div>
          </div>
          <p v-if="error" class="notice error">{{ error }}</p>
          <div v-if="!visibleShares.length && !loading && !error" class="empty-state quiet">
            <span class="empty-icon"><Link :size="34" /></span>
            <h2>{{ query ? '没有找到相关分享' : '暂无分享' }}</h2>
          </div>
          <div v-if="visibleShares.length" class="share-list">
            <article v-for="share in visibleShares" :key="share.id" class="share-item">
              <span class="feature-icon"
                ><FileText v-if="share.kind === 'note'" :size="22" /><Link v-else :size="22"
              /></span>
              <div class="share-info">
                <div v-if="share.kind === 'note'" class="share-excerpt">
                  {{ share.excerpt || '暂无内容' }}
                </div>
                <h3 v-else>{{ share.title }}</h3>
                <p>
                  {{ share.expires ? '有效期至 ' + formatDate(share.expires) : '永久有效'
                  }}<span v-if="share.protected"> · 密码保护</span>
                </p>
              </div>
              <span
                class="status-pill"
                :class="{ expired: share.expires && share.expires < Date.now() / 1000 }"
                >{{
                  share.expires && share.expires < Date.now() / 1000 ? '已过期' : '分享中'
                }}</span
              ><button
                class="control icon-button"
                aria-label="查看分享链接"
                title="查看链接"
                @click="shareTarget = { kind: share.kind, title: share.title, existing: share }"
              >
                <Link :size="18" /></button
              ><button
                class="control icon-button danger"
                aria-label="取消分享"
                title="取消分享"
                @click="confirmRevoke(share)"
              >
                <X :size="18" />
              </button>
            </article>
          </div>
        </template>
        <Transfers v-else @choose="chooseUpload()" @open="navigate('files', $event)" />
      </main>
    </div>
    <input
      ref="fileInput"
      type="file"
      multiple
      hidden
      aria-label="上传文件选择器"
      @change="picked"
    /><input
      ref="folderInput"
      type="file"
      webkitdirectory
      multiple
      hidden
      aria-label="上传文件夹选择器"
      @change="picked"
    />
    <div v-if="dragDepth" class="drop-overlay">
      <div>
        <UploadCloud :size="46" />
        <h2>松开鼠标上传文件</h2>
        <p>上传到 {{ path || '全部文件' }}</p>
      </div>
    </div>
    <ProfileDialog
      v-if="profileOpen && user"
      :user="user"
      @close="profileOpen = false"
      @saved="profileSaved"
    />
    <Modal v-if="moveFailure" title="移动未完成" :busy="movingFiles" @close="moveFailure = null">
      <div class="form-body">
        <p class="notice error" role="alert">{{ moveFailure.message }}</p>
        <footer class="modal-footer">
          <button class="control button secondary" @click="moveFailure = null">关闭</button
          ><button class="control button" :disabled="movingFiles" @click="retryFileMove">重试</button>
        </footer>
      </div>
    </Modal>
    <NoteEditor v-if="editorOpen" :note="editNote" @close="editorOpen = false" @saved="noteSaved" />
    <FloatingTransfers v-if="tab !== 'transfers'" @open="navigate('transfers', path)" />
    <FilePreview v-if="playing?.previewKind" :file="playing" :items="sortedFiles" @change="playing = $event" @close="playing = null" />
    <MediaPlayer v-else-if="playing" :file="playing" @close="playing = null" />
    <Modal v-if="viewNote" title="文本" wide @close="viewNote = null"
      ><div class="note-view-toolbar">
        <div class="button-row">
          <button
            class="control icon-button"
            title="删除文本"
            aria-label="删除文本"
            @click="confirmDeleteNote(viewNote)"
          >
            <Trash2 :size="17" /></button
          ><button class="control button secondary" @click="shareNote(viewNote)">
            <Link :size="16" />分享</button
          ><button class="control button secondary" @click="beginEdit"><Pencil :size="16" />编辑</button
          ><button class="control button" @click="copyNote(viewNote)">
            <Check v-if="copiedNote === viewNote.id" :size="17" /><Copy v-else :size="17" />{{
              copiedNote === viewNote.id ? '已复制' : '复制内容'
            }}
          </button>
        </div>
      </div>
      <div
        v-if="viewNote.kind === 'rich'"
        class="rich-body saved-body"
        v-html="cleanHTML(viewNote.html)"
      />
      <pre v-else class="plain-body">{{ viewNote.text }}</pre>
      <footer class="modal-footer">
        <span class="muted">{{ viewNote.text.length.toLocaleString() }} 字符</span
        ><span class="muted">更新于 {{ formatDate(viewNote.updated) }}</span>
      </footer></Modal
    >
    <ShareDialog
      v-if="shareTarget"
      v-bind="shareTarget"
      @close="shareTarget = null"
      @created="
        () => {
          if (tab === 'shares') load()
        }
      "
    />
    <FolderPicker
      v-if="moveTarget"
      v-bind="moveTarget"
      @close="moveTarget = null"
      @changed="filesRelocated"
      @done="relocationDone"
    />
    <Modal v-if="dialog" :title="dialog.title" :busy="actionBusy" @close="dialog = null"
      ><form class="form-body" @submit.prevent="performAction">
        <template v-if="['delete', 'deleteNote', 'revoke'].includes(dialog.type)"
          ><p class="confirm-description">
            {{
              dialog.type === 'revoke'
                ? '取消后，原分享链接将无法再访问。'
                : dialog.type === 'deleteNote'
                  ? '将删除这条文本及其图片和分享链接。此操作无法撤销。'
                  : `将永久删除 ${dialog.targets?.length} 项内容。此操作无法撤销。`
            }}
          </p></template
        ><label v-else class="field"
          >名称<input v-model="dialog.value" class="input" required aria-label="名称" autofocus
        /></label>
        <p v-if="actionError" class="notice error" role="alert">{{ actionError }}</p>
        <footer class="modal-footer">
          <span />
          <div class="button-row">
            <button
              type="button"
              class="control button secondary"
              :disabled="actionBusy"
              @click="dialog = null"
            >
              取消</button
            ><button
              type="submit"
              class="control button"
              :class="{ 'danger-button': ['delete', 'deleteNote', 'revoke'].includes(dialog.type) }"
              :disabled="actionBusy"
            >
              <LoaderCircle v-if="actionBusy" class="spin" :size="16" />{{
                actionBusy ? '处理中…' : '确定'
              }}
            </button>
          </div>
        </footer>
      </form></Modal
    >
  </div>
  <div v-if="toast" class="toast" role="status"><Check :size="17" />{{ toast }}</div>
</template>
