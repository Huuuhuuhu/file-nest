<script setup lang="ts">
import { UploadCloud, Pause, Play, X, RefreshCw, FolderOpen } from '@lucide/vue'
import FileIcon from './FileIcon.vue'
import {
  uploads,
  historyError,
  pauseUpload,
  resumeUpload,
  cancelUpload,
  clearCompleted,
} from '../up2k'
import { getHumanReadableFilesize as size } from '../vendor/quantum/filesizes.js'
const emit = defineEmits<{ choose: []; open: [path: string] }>()
const labels: Record<string, string> = {
  queued: '等待上传',
  hashing: '校验文件',
  uploading: '正在上传',
  paused: '已暂停',
  error: '上传失败',
  done: '上传完成',
  reselect: '选择原文件继续上传',
}
</script>
<template>
  <div class="section-heading">
    <div>
      <h1>传输</h1>
    </div>
    <button class="button secondary" @click="clearCompleted">清除已完成</button>
  </div>
  <p v-if="historyError" class="notice warning" role="status">{{ historyError }}</p>
  <div v-if="!uploads.length" class="empty-state">
    <span class="empty-icon"><UploadCloud :size="34" /></span>
    <h2>暂无传输任务</h2>
    <p>上传进度会显示在这里。</p>
    <button class="button" @click="emit('choose')"><UploadCloud :size="18" />上传文件</button>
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
          v-if="['queued', 'hashing', 'uploading'].includes(task.stage)"
          class="icon-button"
          aria-label="暂停上传"
          @click="pauseUpload(task)"
        >
          <Pause :size="18" /></button
        ><button
          v-if="['paused', 'error'].includes(task.stage)"
          class="icon-button"
          aria-label="继续上传"
          @click="resumeUpload(task)"
        >
          <Play :size="18" /></button
        ><button
          v-if="task.stage === 'reselect'"
          class="icon-button"
          aria-label="重新选择文件"
          @click="emit('choose')"
        >
          <RefreshCw :size="18" /></button
        ><button
          v-if="task.stage === 'done'"
          class="icon-button"
          aria-label="打开所在文件夹"
          @click="emit('open', task.path)"
        >
          <FolderOpen :size="18" /></button
        ><button
          class="icon-button"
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
</template>
