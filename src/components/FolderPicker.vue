<script setup lang="ts">
import { ref, computed, onMounted } from 'vue'
import { FolderClosed, Home, ChevronRight, LoaderCircle, MoveRight, Copy } from '@lucide/vue'
import Modal from './Modal.vue'
import { api } from '../api'
import { relocateFiles } from '../fileOperations'
import type { FileEntry } from '../types'

const props = defineProps<{ entries: FileEntry[]; initialPath: string; copy: boolean }>()
const emit = defineEmits<{ close: []; changed: [paths: string[]]; done: [count: number] }>()
const path = ref(props.initialPath),
  items = ref<FileEntry[]>([]),
  pending = ref([...props.entries])
const loading = ref(false),
  busy = ref(false),
  error = ref('')
let version = 0
const folders = computed(() =>
  items.value
    .filter((item) => item.directory)
    .sort((a, b) => a.name.localeCompare(b.name, 'zh-CN', { numeric: true })),
)
const breadcrumbs = computed(() =>
  path.value
    .split('/')
    .filter(Boolean)
    .map((name, i, parts) => ({ name, path: parts.slice(0, i + 1).join('/') })),
)
function insideSource(folder: string) {
  return pending.value.some(
    (item) => item.directory && (folder === item.path || folder.startsWith(item.path + '/')),
  )
}
const sameFolder = computed(() =>
  pending.value.some((item) => item.path.split('/').slice(0, -1).join('/') === path.value),
)
const allowed = computed(
  () => !loading.value && !error.value && !insideSource(path.value) && !sameFolder.value,
)

async function browse(next: string) {
  if (busy.value) return
  const current = ++version
  path.value = next
  items.value = []
  loading.value = true
  error.value = ''
  try {
    const result = await api<{ items: FileEntry[] }>('/api/files?path=' + encodeURIComponent(next))
    if (current === version) items.value = result.items
  } catch (err: any) {
    if (current === version) error.value = err.message
  } finally {
    if (current === version) loading.value = false
  }
}
async function submit() {
  if (!allowed.value || busy.value) return
  busy.value = true
  error.value = ''
  const completed: string[] = []
  try {
    await relocateFiles(pending.value, path.value, props.copy, (path) => completed.push(path))
    emit('done', props.entries.length)
  } catch (err: any) {
    const finished = props.entries.length - pending.value.length
    error.value =
      (finished ? `已完成 ${finished} 项，剩余 ${pending.value.length} 项。` : '') + err.message
  } finally {
    if (completed.length) emit('changed', completed)
    busy.value = false
  }
}
onMounted(() => browse(path.value))
</script>

<template>
  <Modal :title="copy ? '复制到' : '移动到'" :busy="busy" @close="emit('close')">
    <div class="folder-picker">
      <nav class="breadcrumbs picker-breadcrumbs" aria-label="目标文件夹">
        <button class="control" :disabled="busy" @click="browse('')">
          <Home :size="15" />全部文件
        </button>
        <template v-for="crumb in breadcrumbs" :key="crumb.path">
          <ChevronRight :size="13" />
          <button class="control" :disabled="busy" @click="browse(crumb.path)">
            {{ crumb.name }}
          </button>
        </template>
      </nav>
      <div class="folder-picker-list" :aria-busy="loading">
        <div v-if="loading" class="picker-empty"><LoaderCircle class="spin" :size="22" /></div>
        <template v-else>
          <button
            v-for="folder in folders"
            :key="folder.path"
            class="control folder-picker-item"
            :disabled="busy || insideSource(folder.path)"
            :aria-label="'进入 ' + folder.name"
            @click="browse(folder.path)"
          >
            <FolderClosed :size="22" /><span>{{ folder.name }}</span
            ><ChevronRight :size="16" />
          </button>
          <div v-if="!folders.length && !error" class="picker-empty">没有子文件夹</div>
        </template>
      </div>
      <p v-if="error" class="notice error" role="alert">
        {{ error
        }}<button class="control text-button" :disabled="busy" @click="browse(path)">
          重新读取
        </button>
      </p>
      <footer class="modal-footer">
        <span class="picker-selection muted" :title="pending.map((item) => item.name).join('、')">{{
          sameFolder
            ? '内容已在此文件夹'
            : pending.length === 1
              ? pending[0].name
              : `${pending.length} 项内容`
        }}</span>
        <div class="button-row">
          <button class="control button secondary" :disabled="busy" @click="emit('close')">
            取消
          </button>
          <button class="control button" :disabled="!allowed || busy" @click="submit">
            <LoaderCircle v-if="busy" class="spin" :size="16" /><Copy
              v-else-if="copy"
              :size="16"
            /><MoveRight v-else :size="16" />{{ copy ? '复制到这里' : '移到这里' }}
          </button>
        </div>
      </footer>
    </div>
  </Modal>
</template>
