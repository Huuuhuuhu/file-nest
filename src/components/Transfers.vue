<script setup lang="ts">
import { ref, onBeforeUnmount } from 'vue'
import { UploadCloud, Pause, Play, X, RefreshCw, FolderOpen, LoaderCircle } from '@lucide/vue'
import FileIcon from './FileIcon.vue'
import Modal from './Modal.vue'
import { api, ApiError } from '../api'
import type { FileEntry } from '../types'
import type { UploadTask } from '../up2k'
import {
  uploads,
  historyError,
  pauseUpload,
  resumeUpload,
  cancelUpload,
  clearCompleted,
} from '../up2k'
import { size } from '../format'
const emit = defineEmits<{ choose: []; open: [path: string] }>()
const opening = ref(''),
  openError = ref('')
let controller: AbortController | undefined
async function openFolder(task: UploadTask) {
  if (opening.value) return
  const request = new AbortController()
  controller = request
  opening.value = task.id
  openError.value = ''
  try {
    const result = await api<{ items: FileEntry[] }>(
      '/api/files?path=' + encodeURIComponent(task.path),
      { signal: request.signal },
    )
    if (request.signal.aborted) return
    if (
      !result.items.some(
        (file) => !file.directory && file.name === task.name && file.size === task.size,
      )
    ) {
      openError.value = '该文件可能已移动/已删除'
      return
    }
    emit('open', task.path)
  } catch (err: any) {
    if (!request.signal.aborted && !(err instanceof ApiError && err.status === 401))
      openError.value =
        err instanceof ApiError && err.status === 404 ? '该文件可能已移动/已删除' : err.message
  } finally {
    opening.value = ''
  }
}
onBeforeUnmount(() => controller?.abort())
const labels: Record<string, string> = {
  queued: '等待上传',
  hashing: '校验文件',
  preparing: '准备上传',
  uploading: '正在上传',
  verifying: '确认完成',
  paused: '已暂停',
  error: '上传失败',
  done: '上传完成',
  reselect: '选择原文件继续上传',
}
</script>
<template>
  <div class="section-heading">
    <div>
      <h1>
        传输记录<span class="count-pill">{{ uploads.length }}</span>
      </h1>
    </div>
    <button
      v-if="uploads.some((t) => t.stage === 'done')"
      class="control button secondary"
      @click="clearCompleted"
    >
      清除已完成
    </button>
  </div>
  <p v-if="historyError" class="notice warning" role="status">{{ historyError }}</p>
  <div v-if="!uploads.length" class="empty-state quiet">
    <span class="empty-icon"><UploadCloud :size="34" /></span>
    <h2>暂无传输记录</h2>
  </div>
  <div v-else class="transfer-list">
    <article v-for="task in uploads" :key="task.id" class="transfer-item">
      <FileIcon :name="task.name" />
      <div class="transfer-details">
        <div class="transfer-name">
          <strong>{{ task.name }}</strong
          ><span :class="['transfer-state', task.stage]">{{ labels[task.stage] }}</span>
        </div>
        <div
          class="progress-track"
          role="progressbar"
          :aria-valuenow="
            Math.round(
              ((task.stage === 'hashing' ? task.hashed : task.loaded) / (task.size || 1)) * 100,
            )
          "
          aria-valuemin="0"
          aria-valuemax="100"
          :aria-label="task.name + '上传进度'"
        >
          <div
            :style="{
              width:
                task.stage === 'done'
                  ? '100%'
                  : Math.round(
                      ((task.stage === 'hashing' ? task.hashed : task.loaded) / (task.size || 1)) *
                        100,
                    ) + '%',
            }"
            :class="{ complete: task.stage === 'done' }"
          />
        </div>
        <p v-if="task.error" class="error-inline">{{ task.error }}</p>
        <p v-else>
          {{ size(task.stage === 'hashing' ? task.hashed : task.loaded) }} / {{ size(task.size)
          }}<span v-if="task.speed > 0"> · {{ size(task.speed) }}/s</span
          ><span v-if="task.stage === 'reselect'"> · 重新选择同一文件即可续传</span>
        </p>
      </div>
      <div class="button-row">
        <button
          v-if="['queued', 'hashing', 'preparing', 'uploading', 'verifying'].includes(task.stage)"
          class="control icon-button"
          aria-label="暂停上传"
          @click="pauseUpload(task)"
        >
          <Pause :size="18" /></button
        ><button
          v-if="['paused', 'error'].includes(task.stage)"
          class="control icon-button"
          aria-label="继续上传"
          @click="resumeUpload(task)"
        >
          <Play :size="18" /></button
        ><button
          v-if="task.stage === 'reselect'"
          class="control icon-button"
          aria-label="重新选择文件"
          @click="emit('choose')"
        >
          <RefreshCw :size="18" /></button
        ><button
          v-if="task.stage === 'done'"
          class="control icon-button"
          aria-label="打开所在文件夹"
          :disabled="!!opening"
          @click="openFolder(task)"
        >
          <LoaderCircle v-if="opening === task.id" class="spin" :size="18" /><FolderOpen
            v-else
            :size="18"
          /></button
        ><button
          class="control icon-button"
          :aria-label="task.stage === 'done' ? '移除记录' : '取消上传'"
          @click="cancelUpload(task)"
        >
          <X :size="18" />
        </button>
      </div>
    </article>
  </div>
  <p v-if="uploads.some((t) => t.stage === 'reselect')" class="notice">
    浏览器刷新后需要重新选择原文件。已经传好的数据块会被自动识别，无须重传。
  </p>
  <Modal v-if="openError" title="无法打开所在文件夹" @close="openError = ''"
    ><div class="form-body">
      <p class="notice error" role="alert">{{ openError }}</p>
      <footer class="modal-footer">
        <span /><button class="control button" @click="openError = ''">知道了</button>
      </footer>
    </div></Modal
  >
</template>
