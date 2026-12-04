<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { ArrowLeft, ArrowRight, Copy, Download, Minus, Plus } from '@lucide/vue'
import { fileURL } from '../api'
import { copyText } from '../clipboard'
import type { FileEntry } from '../types'
import Modal from './Modal.vue'
import HtmlPreview from './HtmlPreview.vue'

const props = defineProps<{
  file: FileEntry
  items: FileEntry[]
  shareId?: string
  userId?: string
}>()
const emit = defineEmits<{ close: []; change: [entry: FileEntry] }>()
const url = computed(() => fileURL(props.file.path, 'preview', props.shareId))
const isHtml = computed(() => props.file.previewKind === 'html')
const mode = ref<'web' | 'source'>('web')
const storageKey = computed(() => {
  const scope = props.shareId ? ['share', props.shareId] : ['user', props.userId]
  return scope[1] ? 'file-nest:html:' + JSON.stringify([...scope, props.file.path]) : undefined
})
const images = computed(() => props.items.filter((item) => item.previewKind === 'image'))
const index = computed(() => images.value.findIndex((item) => item.path === props.file.path))
const zoom = ref(1),
  literal = ref(''),
  ready = ref(false),
  error = ref(''),
  copied = ref(false)
function step(direction: number) {
  const next = images.value[index.value + direction]
  if (index.value >= 0 && next) emit('change', next)
}
function keydown(event: KeyboardEvent) {
  if (event.key === 'ArrowLeft') step(-1)
  if (event.key === 'ArrowRight') step(1)
}
watch(
  url,
  async (value, _, cleanup) => {
    const read = new AbortController()
    cleanup(() => read.abort())
    zoom.value = 1
    literal.value = error.value = ''
    copied.value = ready.value = false
    mode.value = 'web'
    if (props.file.previewKind !== 'text' && !isHtml.value) return
    try {
      const r = await fetch(value, { signal: read.signal })
      if (!r.ok) throw Error()
      const content = await r.text()
      if (read.signal.aborted) return
      literal.value = content
      ready.value = true
    } catch {
      if (!read.signal.aborted) error.value = '无法读取预览，可下载原文件。'
    }
  },
  { immediate: true },
)
async function copy() {
  try {
    await copyText({ kind: 'plain', text: literal.value, html: '' })
    copied.value = true
  } catch (e: any) {
    error.value = e.message
  }
}
onMounted(() => window.addEventListener('keydown', keydown))
onBeforeUnmount(() => window.removeEventListener('keydown', keydown))
</script>
<template>
  <Modal :title="file.name" wide :class="{ 'html-preview-modal': isHtml }" @close="emit('close')">
    <div class="preview-actions">
      <div v-if="isHtml" class="view-switch preview-modes" role="group" aria-label="HTML 预览方式">
        <button
          class="control text-button"
          :class="{ active: mode === 'web' }"
          :aria-pressed="mode === 'web'"
          @click="mode = 'web'"
        >
          网页
        </button>
        <button
          class="control text-button"
          :class="{ active: mode === 'source' }"
          :aria-pressed="mode === 'source'"
          @click="mode = 'source'"
        >
          源码
        </button>
      </div>
      <template v-if="file.previewKind === 'image'">
        <button
          class="control icon-button"
          aria-label="上一张"
          :disabled="index <= 0"
          @click="step(-1)"
        >
          <ArrowLeft :size="17" />
        </button>
        <button
          class="control icon-button"
          aria-label="下一张"
          :disabled="index >= images.length - 1"
          @click="step(1)"
        >
          <ArrowRight :size="17" />
        </button>
        <button
          class="control icon-button"
          aria-label="缩小"
          :disabled="zoom <= 1"
          @click="zoom -= 0.5"
        >
          <Minus :size="17" />
        </button>
        <button
          class="control icon-button"
          aria-label="放大"
          :disabled="zoom >= 4"
          @click="zoom += 0.5"
        >
          <Plus :size="17" />
        </button>
      </template>
      <button
        v-if="file.previewKind === 'text' || (isHtml && mode === 'source')"
        class="control text-button"
        :disabled="!ready"
        @click="copy"
      >
        <Copy :size="16" />{{ copied ? '已复制' : '复制' }}
      </button>
      <a class="text-button" :href="fileURL(file.path, 'dl', shareId)" download
        ><Download :size="16" />下载原文件</a
      >
    </div>
    <p v-if="error" class="notice error">{{ error }}</p>
    <div v-else-if="file.previewKind === 'image'" class="image-preview">
      <img
        :key="url"
        :src="url"
        :alt="file.name"
        :style="{ width: zoom * 100 + '%' }"
        @error="error = '无法读取图片，可下载原文件。'"
      />
    </div>
    <iframe
      v-else-if="file.previewKind === 'pdf'"
      class="pdf-preview"
      :src="url"
      :title="file.name"
    />
    <template v-else>
      <HtmlPreview
        v-if="isHtml && ready"
        v-show="mode === 'web'"
        :key="url"
        :html="literal"
        :title="file.name"
        :storage-key="storageKey"
      />
      <pre v-if="!isHtml || mode === 'source' || !ready" class="text-preview">{{
        ready ? literal : '正在读取…'
      }}</pre>
    </template>
  </Modal>
</template>
