<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount, watch, h, defineAsyncComponent } from 'vue'
import {
  Layers,
  FolderClosed,
  FileText,
  Link,
  ArrowUpDown,
  Search,
  Menu,
  X,
  Pencil,
  Trash2,
  Copy,
  Check,
  LogOut,
  Sun,
  Moon,
  LoaderCircle,
  UploadCloud,
} from '@lucide/vue'
import { api, post, formatDate } from './api'
import type { FileEntry, Note, NoteSummary, Share, StorageSummary, User } from './types'
import {
  addUploads,
  ensureDirectory,
  clearDirectoryCache,
  restoreUploads,
  uploads,
  resetUploads,
} from './up2k'
import { copyText } from './clipboard'
import FilesView from './components/FilesView.vue'
import NotesView from './components/NotesView.vue'
import SharesView from './components/SharesView.vue'
import { endSession, sessionSignal, useSession } from './composables/useSession'
import { useToast } from './composables/useToast'
import LoadingSpinner from './vendor/quantum/LoadingSpinner.vue'
import Modal from './components/Modal.vue'
import FloatingTransfers from './components/FloatingTransfers.vue'
const NoteEditor = defineAsyncComponent({
  loader: () => import('./components/NoteEditor.vue'),
  delay: 0,
  loadingComponent: { render: () => h(Modal, { title: '正在打开文本', busy: true }) },
})
import ShareDialog from './components/ShareDialog.vue'
import Transfers from './components/Transfers.vue'
import PublicView from './components/PublicView.vue'
import Avatar from './components/Avatar.vue'
import AuthView from './components/AuthView.vue'
import ProfileDialog from './components/ProfileDialog.vue'
import StorageDashboard from './components/StorageDashboard.vue'
import { droppedFiles } from './droppedFiles'
import { isInternalDrag } from './fileDrag'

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
  mobileNav = ref(false)
const files = ref<FileEntry[]>([]),
  notes = ref<NoteSummary[]>([]),
  shares = ref<Share[]>([]),
  selected = ref<Set<string>>(new Set())
const fileInput = ref<HTMLInputElement>(),
  folderInput = ref<HTMLInputElement>(),
  searchInput = ref<HTMLInputElement>()
const editNote = ref<Note | null>(null),
  editorOpen = ref(false),
  viewNote = ref<Note | null>(null)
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
  copiedNote = ref(''),
  theme = ref('light')
const { toast, notify } = useToast()
const scrollPositions = new Map<string, number>()
let searchTimer: ReturnType<typeof setTimeout>,
  loadVersion = 0
try {
  theme.value = localStorage.getItem('file-nest:theme') || 'light'
} catch {}
watch(
  theme,
  (value) => {
    document.documentElement.dataset.theme = value
    document
      .querySelector('meta[name="theme-color"]')
      ?.setAttribute(
        'content',
        getComputedStyle(document.documentElement).getPropertyValue('--canvas').trim(),
      )
    try {
      localStorage.setItem('file-nest:theme', value)
    } catch {}
  },
  { immediate: true },
)
const pending = computed(() => uploads.filter((t) => t.stage !== 'done').length)
const pageName = computed(() => tabs.find((t) => t.id === tab.value)?.label || '')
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
const publish = useSession(async () => {
  if (publicId) return
  expired()
  try {
    const status = await api('/api/status')
    if (status.user) await loggedIn(status.user)
  } catch (err: any) {
    if (err.name !== 'AbortError') loginError.value = err.message
  }
})
async function signedIn(value: User) {
  publish()
  await loggedIn(value)
}
async function loggedIn(value: User) {
  user.value = value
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
  publish()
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
    publish()
  } catch (err: any) {
    notify(err.message)
  }
}
function expired() {
  endSession()
  scrollPositions.clear()
  resetUploads()
  mobileNav.value = false
  dragDepth.value = 0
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
  editorOpen.value = false
  shareTarget.value = null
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
    signal = sessionSignal()
  try {
    const result = await droppedFiles(event.dataTransfer)
    for (const folder of result.directories) {
      await ensureDirectory([destination, folder].filter(Boolean).join('/'), signal)
    }
    signal.throwIfAborted()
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
    !document.querySelector('dialog[open]')
  ) {
    e.preventDefault()
    e.stopPropagation()
    searchInput.value.focus()
    searchInput.value.select()
  }
}
function popstate() {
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
  window.addEventListener('popstate', popstate)
  window.addEventListener('session-expired', expired)
  window.addEventListener('upload-complete', uploadDone)
})
onBeforeUnmount(() => {
  window.removeEventListener('keydown', keydown, { capture: true })
  window.removeEventListener('popstate', popstate)
  window.removeEventListener('session-expired', expired)
  window.removeEventListener('upload-complete', uploadDone)
  clearTimeout(uploadTimer)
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
    @authenticated="signedIn"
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
        <button
          class="control"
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
          <button
            class="control icon-button"
            title="退出登录"
            aria-label="退出登录"
            @click="logout"
          >
            <LogOut :size="17" />
          </button>
        </div>
      </div>
    </aside>
    <div class="main-shell">
      <header class="topbar">
        <button
          class="control icon-button mobile-menu"
          aria-label="打开导航"
          @click="mobileNav = true"
        >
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
          /><button
            v-if="query"
            class="control icon-button"
            aria-label="清空搜索"
            @click="query = ''"
          >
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
        <FilesView
          v-if="tab === 'files'"
          :key="user?.id"
          :user-id="user?.id"
          v-model:selected="selected"
          :files="files"
          :path="path"
          :query="query"
          :error="error"
          :loading="loading"
          :positions="scrollPositions"
          @open="navigate('files', $event)"
          @choose="chooseUpload"
          @action="showDialog"
          @share="fileShare"
          @refresh="load"
          @notice="notify"
        />
        <NotesView
          v-else-if="tab === 'texts'"
          :notes="notes"
          :query="query"
          :loading="loading"
          :error="error"
          @create="newText"
          @open="openNote"
          @share="shareTarget = { kind: 'note', noteId: $event, title: '文本分享' }"
        />
        <SharesView
          v-else-if="tab === 'shares'"
          :shares="shares"
          :query="query"
          :loading="loading"
          :error="error"
          @open="shareTarget = { kind: $event.kind, title: $event.title, existing: $event }"
          @revoke="confirmRevoke"
        />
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
    <NoteEditor v-if="editorOpen" :note="editNote" @close="editorOpen = false" @saved="noteSaved" />
    <FloatingTransfers v-if="tab !== 'transfers'" @open="navigate('transfers', path)" />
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
          ><button class="control button secondary" @click="beginEdit">
            <Pencil :size="16" />编辑</button
          ><button class="control button" @click="copyNote(viewNote)">
            <Check v-if="copiedNote === viewNote.id" :size="17" /><Copy v-else :size="17" />{{
              copiedNote === viewNote.id ? '已复制' : '复制内容'
            }}
          </button>
        </div>
      </div>
      <div v-if="viewNote.kind === 'rich'" class="rich-body saved-body" v-html="viewNote.html" />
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
