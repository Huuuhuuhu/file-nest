<script setup lang="ts">
import { ref, computed, onMounted, onBeforeUnmount, watch, toRefs } from 'vue'
import {
  FolderClosed,
  Search,
  FolderPlus,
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
  ArrowUp,
  ArrowDown,
  LoaderCircle,
  Link,
} from '@lucide/vue'
import type { FileEntry } from '../types'
import { fileURL, thumbURL, post, download, formatDate } from '../api'
import { sortFiles, size } from '../format'
import { useFileDrag } from '../fileDrag'
import { useFileWindow } from '../composables/useFileWindow'
import FileIcon from './FileIcon.vue'
import FilePreview from './FilePreview.vue'
import MediaPlayer from './MediaPlayer.vue'
import FolderPicker from './FolderPicker.vue'
import UploadButton from './UploadButton.vue'
import Modal from './Modal.vue'

const props = defineProps<{
  userId?: string
  files: FileEntry[]
  path: string
  query: string
  loading: boolean
  error: string
  positions: Map<string, number>
}>()
const { files, path, loading } = toRefs(props)
const selected = defineModel<Set<string>>('selected', { required: true })
const emit = defineEmits<{
  open: [path: string]
  choose: [folder: boolean]
  action: [name: string, item?: FileEntry]
  share: [entries: FileEntry[]]
  refresh: []
  notice: [message: string]
}>()
const grid = ref(false),
  sort = ref('name'),
  ascending = ref(true)
const playing = ref<FileEntry | null>(null)
try {
  grid.value = localStorage.getItem('file-nest:grid') === 'true'
} catch {}
watch(grid, (value) => {
  try {
    localStorage.setItem('file-nest:grid', String(value))
  } catch {}
})
const moveTarget = ref<{ entries: FileEntry[]; initialPath: string; copy: boolean } | null>(null)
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
  changed: filesRelocated,
  done: (count) => emit('notice', `已移动 ${count} 项`),
})
const fileCounts = computed(() => {
  const folders = files.value.filter((file) => file.directory).length
  return `${folders} 个文件夹 · ${files.value.length - folders} 个文件`
})
const breadcrumbs = computed(() =>
  path.value
    .split('/')
    .filter(Boolean)
    .map((name, i, parts) => ({ name, path: parts.slice(0, i + 1).join('/') })),
)
const sortedFiles = computed(() => sortFiles(files.value, sort.value, ascending.value))
const allSelected = computed(
  () => files.value.length > 0 && files.value.every((f) => selected.value.has(f.path)),
)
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
  emit('refresh')
}
function relocationDone(count: number) {
  emit('notice', `已${moveTarget.value?.copy ? '复制' : '移动'} ${count} 项`)
  moveTarget.value = null
}
async function downloadSelection() {
  try {
    const result = await post('/api/archive', { paths: [...selected.value] })
    download(result.url)
  } catch (err: any) {
    emit('notice', err.message)
  }
}
function closeMenus(event: Event) {
  if (event instanceof KeyboardEvent && event.key !== 'Escape') return
  const element = event.target as HTMLElement
  for (const menu of document.querySelectorAll<HTMLDetailsElement>('.more-menu[open]')) {
    if (event instanceof KeyboardEvent || !menu.contains(element) || element.closest('button'))
      menu.open = false
  }
}

const { container, visible, before, after } = useFileWindow(
  sortedFiles,
  grid,
  path,
  loading,
  props.positions,
)
let anchor = ''
function toggle(entry: FileEntry, range = false) {
  const next = new Set(selected.value)
  const order = sortedFiles.value
  const start = range && anchor ? order.findIndex((e) => e.path === anchor) : -1
  if (start >= 0) {
    const end = order.indexOf(entry)
    for (const item of order.slice(Math.min(start, end), Math.max(start, end) + 1))
      next.add(item.path)
  } else if (next.has(entry.path)) next.delete(entry.path)
  else next.add(entry.path)
  anchor = entry.path
  selected.value = next
}
function toggleAll() {
  selected.value = allSelected.value ? new Set() : new Set(files.value.map((f) => f.path))
}
function keydown(event: KeyboardEvent) {
  if (
    document.querySelector('dialog[open]') ||
    (event.target as Element)?.closest?.(
      'input:not([type="checkbox"]), textarea, select, [contenteditable=true]',
    )
  )
    return
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'a')
    selected.value = new Set(files.value.map((f) => f.path))
  else if (event.key === 'F2' && selected.value.size === 1)
    emit('action', 'rename', selectionEntries()[0])
  else if (event.key === 'Delete' && selected.value.size) emit('action', 'delete')
  else if (event.key === 'Backspace' && path.value)
    emit('open', path.value.split('/').slice(0, -1).join('/'))
  else return
  event.preventDefault()
}
watch(path, () => {
  anchor = ''
  playing.value = null
  resetFileDrag()
})
onMounted(() => {
  document.addEventListener('click', closeMenus)
  document.addEventListener('keydown', closeMenus)
  window.addEventListener('keydown', keydown)
})
onBeforeUnmount(() => {
  document.removeEventListener('click', closeMenus)
  document.removeEventListener('keydown', closeMenus)
  window.removeEventListener('keydown', keydown)
})
</script>
<template>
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
      <UploadButton @choose="emit('choose', $event)" />
      <button
        class="control button secondary"
        aria-label="新建文件夹"
        @click="emit('action', 'mkdir')"
      >
        <FolderPlus :size="17" /><span>新建文件夹</span>
      </button>
    </div>
  </div>
  <div class="file-toolbar">
    <div class="breadcrumbs">
      <button
        class="control"
        :class="{ 'drop-target': dragTarget === '' }"
        @click="emit('open', '')"
        @dragenter="folderDragOver($event, '')"
        @dragover="folderDragOver($event, '')"
        @dragleave="folderDragLeave($event, '')"
        @drop="dropIntoFolder($event, '')"
      >
        <Home :size="15" /><span>全部文件</span></button
      ><template v-for="crumb in breadcrumbs" :key="crumb.path"
        ><ChevronRight :size="13" /><button
          class="control"
          :class="{ 'drop-target': dragTarget === crumb.path }"
          @click="emit('open', crumb.path)"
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
        <select v-model="sort" class="sort-picker" aria-label="排序方式">
          <option value="name">名称</option>
          <option value="size">大小</option>
          <option value="modified">修改时间</option>
        </select>
        <button
          class="control icon-button"
          :aria-label="ascending ? '升序' : '降序'"
          @click="ascending = !ascending"
        >
          <component :is="ascending ? ArrowUp : ArrowDown" :size="15" />
        </button>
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
    ><button class="control text-button" @click="emit('share', selectionEntries())">
      <Link :size="16" />分享</button
    ><button class="control text-button" @click="chooseDestination(false)">
      <MoveRight :size="16" />移动到</button
    ><button class="control text-button danger" @click="emit('action', 'delete')">
      <Trash2 :size="16" />删除</button
    ><button class="control text-button selection-clear" @click="selected = new Set()">
      取消选择
    </button>
  </div>
  <p v-if="error" class="notice error" role="alert">
    {{ error }}<button class="control text-button" @click="emit('refresh')">重试</button>
  </p>
  <div v-if="loading && !files.length" class="empty-state">
    <LoaderCircle class="spin" :size="26" />
    <p>正在读取文件…</p>
  </div>
  <div v-else-if="!files.length && !error" class="empty-state quiet">
    <span class="empty-icon"
      ><Search v-if="query" :size="34" /><FolderClosed v-else :size="36" :stroke-width="1.4"
    /></span>
    <h2>
      {{ query ? '没有找到相关文件' : path ? '文件夹为空' : '暂无文件' }}
    </h2>
  </div>
  <div
    v-else-if="files.length"
    ref="container"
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
      /><button
        class="control"
        @click="sort === 'name' ? (ascending = !ascending) : (sort = 'name')"
      >
        名称<ArrowUp v-if="sort === 'name' && ascending" :size="13" /><ArrowDown
          v-else-if="sort === 'name'"
          :size="13"
        /></button
      ><button
        class="control size-col"
        @click="sort === 'size' ? (ascending = !ascending) : (sort = 'size')"
      >
        大小<component
          v-if="sort === 'size'"
          :is="ascending ? ArrowUp : ArrowDown"
          :size="13"
        /></button
      ><button
        class="control date-col"
        @click="sort === 'modified' ? (ascending = !ascending) : (sort = 'modified')"
      >
        修改时间<component
          v-if="sort === 'modified'"
          :is="ascending ? ArrowUp : ArrowDown"
          :size="13"
        /></button
      ><span />
    </div>
    <div v-if="before" class="file-spacer" :style="{ height: before + 'px' }" />
    <article
      v-for="item in visible"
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
        :aria-label="
          item.directory
            ? '打开文件夹 ' + item.name
            : item.mediaKind
              ? '播放 ' + item.name
              : item.name
        "
        :title="item.mediaKind ? '播放 ' + item.name : undefined"
        @click="item.directory ? emit('open', item.path) : (playing = item)"
      />
      <input
        type="checkbox"
        :aria-label="'选择 ' + item.name"
        :checked="selected.has(item.path)"
        @click="toggle(item, $event.shiftKey)"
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
      <span class="size-col file-size">{{ item.directory ? '文件夹' : size(item.size) }}</span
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
          @click="emit('share', [item])"
        >
          <Link :size="17" />
        </button>
        <details class="more-menu" name="file-actions">
          <summary class="icon-button" :aria-label="item.name + ' 更多操作'">
            <MoreHorizontal :size="18" />
          </summary>
          <div class="menu-panel">
            <button class="control" @click="emit('action', 'rename', item)">
              <Pencil :size="15" />重命名</button
            ><button class="control" @click="chooseDestination(false, item)">
              <MoveRight :size="15" />移动到</button
            ><button class="control" @click="chooseDestination(true, item)">
              <Copy :size="15" />复制到</button
            ><button class="control danger" @click="emit('action', 'delete', item)">
              <Trash2 :size="15" />删除
            </button>
          </div>
        </details>
      </div>
    </article>
    <div v-if="after" class="file-spacer" :style="{ height: after + 'px' }" />
  </div>
  <Modal v-if="moveFailure" title="移动未完成" :busy="movingFiles" @close="moveFailure = null">
    <div class="form-body">
      <p class="notice error" role="alert">{{ moveFailure.message }}</p>
      <footer class="modal-footer">
        <button class="control button secondary" @click="moveFailure = null">关闭</button
        ><button class="control button" :disabled="movingFiles" @click="retryFileMove">重试</button>
      </footer>
    </div>
  </Modal>
  <FilePreview
    v-if="playing?.previewKind"
    :file="playing"
    :user-id="userId"
    :items="sortedFiles"
    @change="playing = $event"
    @close="playing = null"
  />
  <MediaPlayer v-else-if="playing" :file="playing" @close="playing = null" />
  <FolderPicker
    v-if="moveTarget"
    v-bind="moveTarget"
    @close="moveTarget = null"
    @changed="filesRelocated"
    @done="relocationDone"
  />
</template>
