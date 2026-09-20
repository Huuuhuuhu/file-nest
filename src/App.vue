<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount, watch, defineAsyncComponent } from 'vue'
import {
  Layers,
  FolderClosed,
  FileText,
  Link,
  ArrowUpDown,
  Search,
  Upload,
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
  RefreshCw,
  LockKeyhole,
  Eye,
  EyeOff,
  LoaderCircle,
  UploadCloud,
  AlignLeft,
  ShieldCheck,
  HardDrive,
  Files,
} from '@lucide/vue'
import { api, post, fileURL, formatDate, download } from './api'
import type { FileEntry, Note, Share } from './types'
import { addUploads, restoreUploads, uploads, stopAll } from './up2k'
import { copyText, cleanHTML } from './clipboard'
import { getHumanReadableFilesize as size } from './vendor/quantum/filesizes.js'
import LoadingSpinner from './vendor/quantum/LoadingSpinner.vue'
import FileIcon from './components/FileIcon.vue'
import Modal from './components/Modal.vue'
const NoteEditor = defineAsyncComponent(() => import('./components/NoteEditor.vue'))
import ShareDialog from './components/ShareDialog.vue'
import Transfers from './components/Transfers.vue'
import PublicView from './components/PublicView.vue'

const publicId = location.pathname.match(/^\/s\/([^/]+)\/?$/)?.[1]
type Tab = 'files' | 'texts' | 'shares' | 'transfers'
const tabs: { id: Tab; label: string; icon: any }[] = [
  { id: 'files', label: '全部文件', icon: FolderClosed },
  { id: 'texts', label: '我的文本', icon: FileText },
  { id: 'shares', label: '我的分享', icon: Link },
  { id: 'transfers', label: '传输', icon: ArrowUpDown },
]
const initialized = ref(true),
  authenticated = ref(false),
  booting = ref(true),
  setupAllowed = ref(true),
  loginBusy = ref(false),
  loginPassword = ref(''),
  confirmPassword = ref(''),
  showPassword = ref(false),
  loginError = ref('')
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
  notes = ref<Note[]>([]),
  shares = ref<Share[]>([]),
  selected = ref<Set<string>>(new Set())
const fileInput = ref<HTMLInputElement>(),
  folderInput = ref<HTMLInputElement>(),
  searchInput = ref<HTMLInputElement>()
const editNote = ref<Note | null>(null),
  editorOpen = ref(false),
  viewNote = ref<Note | null>(null)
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
const sortedFiles = computed(() =>
  [...files.value].sort((a, b) => {
    if (a.directory !== b.directory) return a.directory ? -1 : 1
    const value =
      sort.value === 'name'
        ? a.name.localeCompare(b.name, 'zh-CN', { numeric: true })
        : sort.value === 'size'
          ? a.size - b.size
          : a.modified - b.modified
    return ascending.value ? value : -value
  }),
)
const allSelected = computed(
  () => files.value.length > 0 && files.value.every((f) => selected.value.has(f.path)),
)
const visibleShares = computed(() =>
  shares.value.filter((s) => s.title.toLowerCase().includes(query.value.toLowerCase())),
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
async function login() {
  loginError.value = ''
  if (!initialized.value && loginPassword.value !== confirmPassword.value) {
    loginError.value = '两次输入的密码不一致'
    return
  }
  loginBusy.value = true
  try {
    await post(initialized.value ? '/api/login' : '/api/setup', { password: loginPassword.value })
    loginPassword.value = ''
    confirmPassword.value = ''
    initialized.value = true
    authenticated.value = true
    restoreUploads()
    await load()
  } catch (err: any) {
    loginError.value = err.message
  } finally {
    loginBusy.value = false
  }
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
  stopAll()
  authenticated.value = false
  files.value = []
  notes.value = []
  shares.value = []
  selected.value = new Set()
  viewNote.value = null
  editorOpen.value = false
  shareTarget.value = null
}
function chooseUpload(folder = false) {
  ;(folder ? folderInput.value : fileInput.value)?.click()
}
function picked(event: Event) {
  const input = event.target as HTMLInputElement
  if (input.files?.length) {
    addUploads(Array.from(input.files), path.value)
    notify(`已添加 ${input.files.length} 个上传任务`)
    navigate('transfers', path.value)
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
async function openNote(note: Note) {
  try {
    viewNote.value = await api('/api/notes/' + note.id)
  } catch (err: any) {
    notify(err.message)
  }
}
async function copyNote(note: Note) {
  try {
    await copyText(note)
    copiedNote.value = note.id
    notify(note.kind === 'rich' ? '已复制格式文本' : '已复制原文')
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
function noteSaved(note: Note) {
  editorOpen.value = false
  viewNote.value = note
  notify('文本已保存')
  if (tab.value !== 'texts') navigate('texts')
  else void load()
}
function showDialog(type: string, item?: FileEntry) {
  actionError.value = ''
  const title: Record<string, string> = {
    mkdir: '新建文件夹',
    rename: '重命名',
    move: '移动到',
    copy: '复制到',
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
    if (['move', 'copy'].includes(d.type))
      await post('/api/files/move', {
        from: d.item!.path,
        to: [d.value.replace(/^\/+|\/+$/g, ''), d.item!.name].filter(Boolean).join('/'),
        copy: d.type === 'copy',
      })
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
  shareTarget.value = { kind: 'note', noteId: note.id, title: note.title }
  viewNote.value = null
}
function selectionEntries() {
  return files.value.filter((f) => selected.value.has(f.path))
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
    (event.target as HTMLElement).closest('dialog')
  )
    return
  const entries = Array.from(event.dataTransfer.items)
    .map((item) => item.webkitGetAsEntry?.())
    .filter(Boolean)
  const output: File[] = []
  async function walk(entry: any, parent = ''): Promise<void> {
    if (entry.isFile) {
      const file = await new Promise<File>((resolve, reject) => entry.file(resolve, reject))
      Object.defineProperty(file, 'webkitRelativePath', { value: parent + file.name })
      output.push(file)
    } else {
      const reader = entry.createReader()
      let batch: any[]
      do {
        batch = await new Promise((resolve, reject) => reader.readEntries(resolve, reject))
        for (const child of batch) await walk(child, parent + entry.name + '/')
      } while (batch.length)
    }
  }
  try {
    if (entries.length) for (const entry of entries) await walk(entry)
    else output.push(...Array.from(event.dataTransfer.files))
    if (output.length) {
      addUploads(output, path.value)
      navigate('transfers', path.value)
      notify(`已添加 ${output.length} 个上传任务`)
    }
  } catch {
    notify('部分文件夹无法读取，请使用“上传文件夹”')
  }
}
function keydown(e: KeyboardEvent) {
  if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
    e.preventDefault()
    searchInput.value?.focus()
  }
}
function popstate() {
  parseLocation()
  query.value = ''
  void load()
}
function uploadDone() {
  if (tab.value === 'files') void load()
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
      restoreUploads()
      await load()
    }
  } catch (err: any) {
    loginError.value = err.message
  } finally {
    booting.value = false
  }
  window.addEventListener('keydown', keydown)
  window.addEventListener('popstate', popstate)
  window.addEventListener('session-expired', expired)
  window.addEventListener('upload-complete', uploadDone)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', keydown)
  window.removeEventListener('popstate', popstate)
  window.removeEventListener('session-expired', expired)
  window.removeEventListener('upload-complete', uploadDone)
  clearTimeout(toastTimer)
  clearTimeout(searchTimer)
})
</script>

<template>
  <PublicView v-if="publicId" :id="publicId" />
  <div v-else-if="booting" class="boot-screen">
    <span class="brand-mark"><Layers :size="26" /></span><LoadingSpinner size="small" />
    <p>正在打开你的空间…</p>
  </div>
  <div v-else-if="!authenticated" class="login-page">
    <div class="login-brand brand">
      <span class="brand-mark"><Layers :size="24" /></span><span>File Nest</span>
    </div>
    <main class="login-card">
      <div class="login-emblem"><Layers :size="34" :stroke-width="1.5" /></div>
      <span class="eyebrow">YOUR PERSONAL SPACE</span>
      <h1>{{ initialized ? '欢迎回来' : '给你的空间一把钥匙' }}</h1>
      <p>
        {{ initialized ? '文件与文本，都在这里等你。' : '设置一个访问密码，开始收纳文件与灵感。' }}
      </p>
      <form @submit.prevent="login">
        <label class="field"
          >{{ initialized ? '访问密码' : '设置访问密码' }}
          <div class="password-field">
            <input
              v-model="loginPassword"
              :type="showPassword ? 'text' : 'password'"
              :autocomplete="initialized ? 'current-password' : 'new-password'"
              autocapitalize="off"
              autocorrect="off"
              spellcheck="false"
              aria-label="访问密码"
              required
              autofocus
            /><button
              type="button"
              class="icon-button"
              :aria-label="showPassword ? '隐藏密码' : '显示密码'"
              @click="showPassword = !showPassword"
            >
              <EyeOff v-if="showPassword" :size="18" /><Eye v-else :size="18" />
            </button></div
        ></label>
        <label v-if="!initialized" class="field"
          >再次输入密码<input
            v-model="confirmPassword"
            class="input"
            type="password"
            autocomplete="new-password"
            autocapitalize="off"
            spellcheck="false"
            aria-label="再次输入密码"
            required
        /></label>
        <p v-if="loginError" class="notice error" role="alert">{{ loginError }}</p>
        <p v-if="!initialized && !setupAllowed" class="notice error">
          请先在服务器本地完成初始化。
        </p>
        <button
          class="button login-submit"
          :disabled="loginBusy || (!initialized && !setupAllowed)"
        >
          <LoaderCircle v-if="loginBusy" class="spin" :size="18" /><span>{{
            loginBusy ? '正在打开…' : initialized ? '进入我的空间' : '创建我的空间'
          }}</span
          ><MoveRight v-if="!loginBusy" :size="18" />
        </button>
      </form>
      <div class="login-footnote"><ShieldCheck :size="15" />只属于你的文件与文本空间</div>
    </main>
    <footer>你的文件与文本，随时接着用。</footer>
  </div>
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
      class="nav-backdrop"
      aria-label="关闭导航"
      @click="mobileNav = false"
    />
    <aside class="sidebar" :class="{ open: mobileNav }">
      <a class="brand" href="/" @click.prevent="navigate('files')"
        ><span class="brand-mark"><Layers :size="24" /></span
        ><span>File Nest<small>文件与文本，随时接着用</small></span></a
      >
      <button class="button sidebar-upload" @click="chooseUpload()">
        <Plus :size="20" />上传文件
      </button>
      <div class="nav-label">我的空间</div>
      <nav aria-label="主导航">
        <button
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
        <div class="private-space">
          <span class="status-dot" /><span>私人空间</span><LockKeyhole :size="13" />
        </div>
        <div class="account-row">
          <span class="avatar">我</span>
          <div><strong>我的账号</strong><small>默认仅自己可见</small></div>
          <button class="icon-button" title="退出登录" aria-label="退出登录" @click="logout">
            <LogOut :size="17" />
          </button>
        </div>
      </div>
    </aside>
    <div class="main-shell">
      <header class="topbar">
        <button class="icon-button mobile-menu" aria-label="打开导航" @click="mobileNav = true">
          <Menu :size="22" />
        </button>
        <div class="search-box">
          <Search :size="19" /><input
            ref="searchInput"
            v-model="query"
            :placeholder="
              tab === 'texts'
                ? '搜索标题或文本内容…'
                : tab === 'shares'
                  ? '搜索我的分享…'
                  : '搜索文件…'
            "
            aria-label="搜索"
            :disabled="tab === 'transfers'"
          /><button v-if="query" class="icon-button" aria-label="清空搜索" @click="query = ''">
            <X :size="15" /></button
          ><kbd v-else>Ctrl K</kbd>
        </div>
        <div class="topbar-actions">
          <button
            class="icon-button"
            :title="theme === 'light' ? '切换深色外观' : '切换浅色外观'"
            aria-label="切换外观"
            @click="theme = theme === 'light' ? 'dark' : 'light'"
          >
            <Moon v-if="theme === 'light'" :size="19" /><Sun v-else :size="19" /></button
          ><span class="topbar-divider" /><span class="avatar small-avatar">我</span>
        </div>
      </header>
      <main class="workspace">
        <template v-if="tab === 'files'">
          <div class="section-heading">
            <div>
              <span class="eyebrow">YOUR FILES, WITHIN REACH</span>
              <h1>
                {{ query ? '搜索结果' : path ? path.split('/').pop() : '全部文件'
                }}<span class="count-pill">{{ files.length }}</span>
              </h1>
              <p>
                {{
                  query
                    ? '在你的文件空间中找到这些内容。'
                    : '收好每一份文件，在需要的时候轻松找到。'
                }}
              </p>
            </div>
            <div class="button-row heading-actions">
              <button class="button secondary" @click="showDialog('mkdir')">
                <FolderPlus :size="17" /><span>新建文件夹</span></button
              ><button class="button" @click="chooseUpload()">
                <Upload :size="17" /><span>上传文件</span>
              </button>
            </div>
          </div>
          <div class="file-toolbar">
            <div class="breadcrumbs">
              <button @click="navigate('files')"><Home :size="15" /><span>全部文件</span></button
              ><template v-for="crumb in breadcrumbs" :key="crumb.path"
                ><ChevronRight :size="13" /><button @click="navigate('files', crumb.path)">
                  {{ crumb.name }}
                </button></template
              >
            </div>
            <div class="button-row">
              <button class="text-button folder-upload" @click="chooseUpload(true)">
                上传文件夹</button
              ><button class="icon-button" title="刷新" aria-label="刷新文件" @click="load">
                <RefreshCw :size="16" :class="{ spin: loading }" />
              </button>
              <div class="view-switch">
                <button
                  class="icon-button"
                  :class="{ active: !grid }"
                  title="列表视图"
                  aria-label="列表视图"
                  @click="grid = false"
                >
                  <List :size="18" /></button
                ><button
                  class="icon-button"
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
          <div v-if="selected.size" class="selection-bar">
            <span>已选择 {{ selected.size }} 项</span
            ><button class="text-button" @click="downloadSelection">
              <Download :size="16" />下载</button
            ><button class="text-button" @click="fileShare(selectionEntries())">
              <Link :size="16" />分享</button
            ><button class="text-button danger" @click="showDialog('delete')">
              <Trash2 :size="16" />删除</button
            ><button class="text-button selection-clear" @click="selected = new Set()">
              取消选择
            </button>
          </div>
          <p v-if="error" class="notice error" role="alert">
            {{ error }}<button class="text-button" @click="load">重试</button>
          </p>
          <div v-if="loading && !files.length" class="empty-state">
            <LoaderCircle class="spin" :size="26" />
            <p>正在读取文件…</p>
          </div>
          <div v-else-if="!files.length && !error" class="empty-state">
            <span class="empty-icon"
              ><Search v-if="query" :size="34" /><FolderClosed
                v-else
                :size="36"
                :stroke-width="1.4"
            /></span>
            <h2>
              {{ query ? '没有找到相关文件' : path ? '这个文件夹还很安静' : '给文件一个新落点' }}
            </h2>
            <p>{{ query ? '换个关键词试试。' : '把文件拖到这里，或选择文件上传。' }}</p>
            <button v-if="!query" class="button" @click="chooseUpload()">
              <Upload :size="17" />上传文件
            </button>
          </div>
          <div v-else-if="files.length" class="file-container" :class="{ 'grid-view': grid }">
            <div v-if="!grid" class="file-table-head">
              <input
                type="checkbox"
                aria-label="全选文件"
                :checked="allSelected"
                @change="toggleAll"
              /><button @click="sort === 'name' ? (ascending = !ascending) : (sort = 'name')">
                名称<ArrowUp v-if="sort === 'name' && ascending" :size="13" /><ArrowDown
                  v-else-if="sort === 'name'"
                  :size="13"
                /></button
              ><button
                class="size-col"
                @click="sort === 'size' ? (ascending = !ascending) : (sort = 'size')"
              >
                大小</button
              ><button
                class="date-col"
                @click="sort === 'modified' ? (ascending = !ascending) : (sort = 'modified')"
              >
                修改时间</button
              ><span />
            </div>
            <article
              v-for="item in sortedFiles"
              :key="item.path"
              class="file-row"
              :class="{ selected: selected.has(item.path), folder: item.directory }"
            >
              <input
                type="checkbox"
                :aria-label="'选择 ' + item.name"
                :checked="selected.has(item.path)"
                @change="toggle(item)"
              />
              <div class="file-identity">
                <FileIcon :name="item.name" :directory="item.directory" :size="grid ? 32 : 23" />
                <div class="file-text">
                  <button
                    class="file-name"
                    :title="item.name"
                    @click="
                      item.directory ? navigate('files', item.path) : download(fileURL(item.path))
                    "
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
                  class="icon-button"
                  :aria-label="'下载 ' + item.name"
                  title="下载"
                  @click="download(fileURL(item.path, item.directory))"
                >
                  <Download :size="17" /></button
                ><button
                  class="icon-button"
                  :aria-label="'分享 ' + item.name"
                  title="分享"
                  @click="fileShare([item])"
                >
                  <Link :size="17" />
                </button>
                <details class="more-menu">
                  <summary class="icon-button" :aria-label="item.name + ' 更多操作'">
                    <MoreHorizontal :size="18" />
                  </summary>
                  <div class="menu-panel">
                    <button @click="showDialog('rename', item)"><Pencil :size="15" />重命名</button
                    ><button @click="showDialog('move', item)">
                      <MoveRight :size="15" />移动到</button
                    ><button @click="showDialog('copy', item)"><Copy :size="15" />复制到</button
                    ><button class="danger" @click="showDialog('delete', item)">
                      <Trash2 :size="15" />删除
                    </button>
                  </div>
                </details>
              </div>
            </article>
          </div>
          <div v-if="files.length" class="list-footnote">
            <span
              >{{ files.filter((f) => f.directory).length }} 个文件夹 ·
              {{ files.filter((f) => !f.directory).length }} 个文件</span
            ><span>拖入文件即可上传</span>
          </div>
        </template>
        <template v-else-if="tab === 'texts'">
          <div class="section-heading">
            <div>
              <span class="eyebrow">PICK UP WHERE YOU LEFT OFF</span>
              <h1>
                我的文本<span class="count-pill">{{ notes.length }}</span>
              </h1>
              <p>贴进来，存起来。在另一台设备上接着用。</p>
            </div>
            <button class="button" @click="newText"><Plus :size="19" />新建文本</button>
          </div>
          <p v-if="error" class="notice error">{{ error }}</p>
          <div v-if="!notes.length && !loading" class="empty-state">
            <span class="empty-icon"><AlignLeft :size="34" /></span>
            <h2>{{ query ? '没有找到相关文本' : '让文字在设备间自由流动' }}</h2>
            <p>一段文字、一份清单，或带格式的内容。纯文本原样保留，富文本保留常用格式。</p>
            <button v-if="!query" class="button" @click="newText">
              <Plus :size="18" />新建文本
            </button>
          </div>
          <div class="notes-grid">
            <article v-for="note in notes" :key="note.id" class="note-card">
              <button class="note-card-main" @click="openNote(note)">
                <span class="note-card-type"
                  ><FileText :size="17" />{{ note.kind === 'rich' ? '格式文本' : '纯文本' }}</span
                >
                <h2>{{ note.title }}</h2>
                <p>{{ note.excerpt || '打开查看内容' }}</p>
              </button>
              <footer>
                <span>{{ formatDate(note.updated) }}</span
                ><button
                  class="icon-button"
                  title="分享文本"
                  :aria-label="'分享 ' + note.title"
                  @click="shareTarget = { kind: 'note', noteId: note.id, title: note.title }"
                >
                  <Link :size="16" /></button
                ><button
                  class="icon-button"
                  title="打开文本"
                  :aria-label="'打开 ' + note.title"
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
              <span class="eyebrow">A LITTLE MORE CONNECTED</span>
              <h1>
                我的分享<span class="count-pill">{{ shares.length }}</span>
              </h1>
              <p>分享出去的内容，始终由你掌握。</p>
            </div>
          </div>
          <p v-if="error" class="notice error">{{ error }}</p>
          <div v-if="!visibleShares.length && !loading" class="empty-state">
            <span class="empty-icon"><Link :size="34" /></span>
            <h2>还没有分享</h2>
            <p>在文件或文本旁点一下分享，链接就准备好了。</p>
          </div>
          <div class="share-list">
            <article v-for="share in visibleShares" :key="share.id" class="share-item">
              <span class="feature-icon"
                ><FileText v-if="share.kind === 'note'" :size="22" /><Link v-else :size="22"
              /></span>
              <div class="share-info">
                <h3>{{ share.title }}</h3>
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
                class="icon-button"
                aria-label="查看分享链接"
                title="查看链接"
                @click="shareTarget = { kind: share.kind, title: share.title, existing: share }"
              >
                <Link :size="18" /></button
              ><button
                class="icon-button danger"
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
      <footer class="workspace-footer">
        <span>File Nest</span><span>文件有处可放，文字有处可留。</span>
      </footer>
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
        <h2>松开，文件就到这里了</h2>
        <p>上传到 {{ path || '全部文件' }}</p>
      </div>
    </div>
    <NoteEditor v-if="editorOpen" :note="editNote" @close="editorOpen = false" @saved="noteSaved" />
    <Modal v-if="viewNote" :title="viewNote.title" wide @close="viewNote = null"
      ><div class="note-view-toolbar">
        <span class="type-pill">{{ viewNote.kind === 'rich' ? '格式文本' : '纯文本 · 原文' }}</span>
        <div class="button-row">
          <button
            class="icon-button"
            title="删除文本"
            aria-label="删除文本"
            @click="confirmDeleteNote(viewNote)"
          >
            <Trash2 :size="17" /></button
          ><button class="button secondary" @click="shareNote(viewNote)">
            <Link :size="16" />分享</button
          ><button class="button secondary" @click="beginEdit"><Pencil :size="16" />编辑</button
          ><button class="button" @click="copyNote(viewNote)">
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
          >{{
            ['move', 'copy'].includes(dialog.type)
              ? '目标文件夹（从全部文件开始，留空表示根目录）'
              : '名称'
          }}<input
            v-model="dialog.value"
            class="input"
            :required="!['move', 'copy'].includes(dialog.type)"
            aria-label="名称或目标路径"
            autofocus
            :placeholder="['move', 'copy'].includes(dialog.type) ? '例如：工作/资料' : ''"
        /></label>
        <p v-if="actionError" class="notice error" role="alert">{{ actionError }}</p>
        <footer class="modal-footer">
          <span />
          <div class="button-row">
            <button
              type="button"
              class="button secondary"
              :disabled="actionBusy"
              @click="dialog = null"
            >
              取消</button
            ><button
              type="submit"
              class="button"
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
