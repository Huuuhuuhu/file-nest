<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { HardDrive, LoaderCircle, Settings2 } from '@lucide/vue'
import Modal from './Modal.vue'
import { api } from '../api'
import type { StorageSummary } from '../types'
import { getHumanReadableFilesize as size } from '../vendor/quantum/filesizes.js'

const props = defineProps<{ summary: StorageSummary | null; open: boolean; loading: boolean }>()
const emit = defineEmits<{ open: []; close: []; saved: [summary: StorageSummary] }>()
const limitGB = ref('0')
const saving = ref(false)
const error = ref('')
const GB = 1024 ** 3
const usedPercent = computed(() => {
  if (!props.summary?.quota) return 0
  return Math.min(100, (props.summary.used / props.summary.quota) * 100)
})
const diskPercent = computed(() => {
  const disk = props.summary?.disk
  return disk?.total && disk.used !== null ? Math.min(100, (disk.used / disk.total) * 100) : 0
})
const displayLimit = computed(() => {
  if (!props.summary) return '读取中…'
  return props.summary.unlimited ? '不限额' : size(props.summary.quota)
})
function syncLimit() {
  limitGB.value = props.summary?.unlimited ? '0' : String((props.summary?.quota || 0) / GB)
  error.value = ''
}
watch(
  () => props.open,
  (open) => {
    if (open) syncLimit()
  },
)
watch(() => props.summary?.quota, syncLimit)
async function save() {
  const value = Number(limitGB.value)
  if (!Number.isFinite(value) || value < 0) {
    error.value = '请输入大于等于 0 的存储上限，0 表示不限额'
    return
  }
  saving.value = true
  error.value = ''
  try {
    const result = await api<StorageSummary>('/api/storage', {
      method: 'PUT',
      body: JSON.stringify({ limit: Math.round(value * GB) }),
    })
    emit('saved', result)
  } catch (err: any) {
    error.value = err.message
  } finally {
    saving.value = false
  }
}
</script>

<template>
  <button class="storage-dashboard" aria-label="打开存储空间" @click="emit('open')">
    <span class="storage-dashboard-icon"><HardDrive :size="16" /></span>
    <span class="storage-dashboard-copy">
      <strong>文件存储</strong>
      <span v-if="loading">读取中…</span>
      <span v-else-if="summary">{{ size(summary.used) }} / {{ displayLimit }}</span>
    </span>
    <span class="storage-dashboard-bar" aria-hidden="true"
      ><i :style="{ width: `${usedPercent}%` }"
    /></span>
    <Settings2 :size="14" class="storage-dashboard-action" />
  </button>
  <Modal v-if="open" title="存储空间" wide :busy="saving" @close="emit('close')">
    <div v-if="summary" class="storage-details">
      <div class="storage-overview">
        <div>
          <span class="muted">已使用</span><strong>{{ size(summary.used) }}</strong
          ><small>{{ summary.files }} 个文件</small>
        </div>
        <div>
          <span class="muted">存储上限</span><strong>{{ displayLimit }}</strong
          ><small>{{
            summary.unlimited ? '可继续上传' : `${usedPercent.toFixed(1)}% 已使用`
          }}</small>
        </div>
      </div>
      <div class="storage-progress" aria-label="账号文件存储使用量">
        <i :style="{ width: `${usedPercent}%` }" />
      </div>
      <section class="storage-section">
        <h3>文件类型</h3>
        <div
          v-for="item in summary.breakdown.filter((entry) => entry.files)"
          :key="item.key"
          class="storage-type"
        >
          <div>
            <span><i :class="`storage-dot ${item.key}`" />{{ item.label }}</span
            ><span>{{ size(item.bytes) }} · {{ item.files }} 个</span>
          </div>
          <div class="storage-type-track">
            <i
              :class="`storage-dot ${item.key}`"
              :style="{
                width: `${summary.used ? Math.max(1, (item.bytes / summary.used) * 100) : 0}%`,
              }"
            />
          </div>
        </div>
        <p v-if="!summary.files" class="muted storage-empty">还没有上传文件</p>
      </section>
      <section class="storage-section server-storage">
        <h3>服务器磁盘</h3>
        <div v-if="summary.disk.total !== null" class="server-storage-card">
          <div>
            <span>已用 {{ size(summary.disk.used || 0) }}</span
            ><span>可用 {{ size(summary.disk.free || 0) }}</span>
          </div>
          <div class="storage-type-track"><i :style="{ width: `${diskPercent}%` }" /></div>
          <small
            >总容量 {{ size(summary.disk.total)
            }}<span v-if="summary.disk.simulated"> · 开发环境数据</span></small
          >
        </div>
        <p v-else class="muted storage-empty">当前环境暂时无法读取服务器磁盘信息</p>
      </section>
      <form class="storage-limit" @submit.prevent="save">
        <label class="field"
          >存储上限（GB，0 表示不限额）<input
            v-model="limitGB"
            class="input"
            type="number"
            min="0"
            step="0.1"
            inputmode="decimal"
        /></label>
        <p class="muted fineprint">只统计文件内容，不包含文本、分享和传输记录。</p>
        <p v-if="error" class="notice error" role="alert">{{ error }}</p>
        <footer class="modal-footer">
          <span />
          <div class="button-row">
            <button
              type="button"
              class="button secondary"
              :disabled="saving"
              @click="emit('close')"
            >
              关闭</button
            ><button type="submit" class="button" :disabled="saving">
              <LoaderCircle v-if="saving" class="spin" :size="16" />保存上限
            </button>
          </div>
        </footer>
      </form>
    </div>
  </Modal>
</template>
