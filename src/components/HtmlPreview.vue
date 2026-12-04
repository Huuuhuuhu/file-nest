<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'

const props = defineProps<{ html: string; title: string; storageKey?: string }>()
const frame = ref<HTMLIFrameElement>()
const failed = ref(false)
const limit = 64 * 1024
let port: MessagePort | undefined
let timeout: number | undefined

function connect(event: MessageEvent) {
  if (
    port ||
    event.source !== frame.value?.contentWindow ||
    event.origin !== 'null' ||
    event.data !== 'file-nest:html-viewer' ||
    !event.ports[0]
  )
    return
  port = event.ports[0]
  clearTimeout(timeout)
  failed.value = false
  const key = props.storageKey
  let saved: string | null = null
  if (key) {
    try {
      saved = localStorage.getItem(key)
    } catch {}
  }
  port.onmessage = ({ data }) => {
    if (!key || typeof data !== 'string' || data.length > limit) return
    try {
      if (data === '[]') localStorage.removeItem(key)
      else localStorage.setItem(key, data)
    } catch {}
  }
  port.postMessage({ html: props.html, saved, limit })
}
function loaded() {
  // A proxy error page can load in the frame without starting the viewer.
  if (!port)
    timeout = window.setTimeout(() => {
      failed.value = !port
    }, 3000)
}
onMounted(() => window.addEventListener('message', connect))
onBeforeUnmount(() => {
  window.removeEventListener('message', connect)
  clearTimeout(timeout)
  port?.close()
})
</script>
<template>
  <div class="html-preview">
    <p v-if="failed" class="notice error">网页预览加载失败，可查看源码或下载原文件。</p>
    <iframe
      ref="frame"
      src="/api/html-viewer"
      :title="title"
      sandbox="allow-scripts allow-modals allow-popups allow-popups-to-escape-sandbox"
      referrerpolicy="no-referrer"
      @load="loaded"
    />
  </div>
</template>
