<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { Download } from '@lucide/vue'
import { fileURL } from '../api'
import type { FileEntry } from '../types'
import Modal from './Modal.vue'

defineProps<{ file: FileEntry; shareId?: string }>()
const emit = defineEmits<{ close: [] }>()
const player = ref<HTMLMediaElement>()
const error = ref('')
const unavailable = '无法播放此文件，可能是格式不兼容或文件已失效。'

function playbackFailed(event: Event) {
  const code = (event.currentTarget as HTMLMediaElement).error?.code
  if (!code || code === 1) return
  error.value = code === 2 ? '网络中断，请重新打开播放器。' : unavailable
}

onMounted(() => {
  player.value?.play().catch((reason: DOMException) => {
    // When the browser requires a second tap, leave its native controls available.
    if (reason.name === 'NotSupportedError') error.value = unavailable
  })
})

onBeforeUnmount(() => {
  const media = player.value
  if (!media) return
  media.pause()
  media.removeAttribute('src')
  media.load()
})
</script>
<template>
  <Modal :title="file.name" :wide="file.mediaKind === 'video'" @close="emit('close')">
    <div class="player-body">
      <component
        :is="file.mediaKind"
        v-show="!error"
        ref="player"
        :src="fileURL(file.path, 'play', shareId)"
        :aria-label="file.name"
        controls
        playsinline
        preload="metadata"
        @error="playbackFailed"
      />
      <div v-if="error" class="player-error" role="alert">
        <p>{{ error }}</p>
        <a class="text-button" :href="fileURL(file.path, 'dl', shareId)" download>
          <Download :size="16" />下载原文件
        </a>
      </div>
    </div>
  </Modal>
</template>
<style scoped>
.player-body {
  padding: clamp(12px, 3vw, 22px);
}
.player-body video,
.player-body audio {
  display: block;
  width: 100%;
}
.player-body video {
  max-height: max(120px, calc(100dvh - 150px));
  border-radius: 8px;
  background: #101218;
}
.player-error {
  display: grid;
  justify-items: start;
  gap: 12px;
  color: var(--muted);
  font-size: 13px;
}
</style>
