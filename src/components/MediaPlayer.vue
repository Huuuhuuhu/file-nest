<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Download } from '@lucide/vue'
import { fileURL } from '../api'
import type { FileEntry } from '../types'
import Modal from './Modal.vue'

const props = defineProps<{ file: FileEntry; shareId?: string }>()
const emit = defineEmits<{ close: [] }>()
const player = ref<HTMLMediaElement>()
const error = ref('')
const unavailable = '无法播放此文件，可能是格式不兼容或文件已失效。'
interface SubtitleTrack {
  id: number
  label: string
  language: string
  default: boolean
}
const tracks = ref<SubtitleTrack[]>([])
const subtitleNotice = ref('')
const vSubtitleMode = {
  beforeMount(element: HTMLTrackElement) {
    // Keep the browser from fetching its own preferred language during insertion.
    element.track.mode = element.default ? 'showing' : 'disabled'
  },
}
function subtitlesLoaded(event: Event) {
  subtitleNotice.value = ''
  const element = event.currentTarget as HTMLTrackElement
  // Activate the native renderer once cues are available, respecting the viewer's current choice.
  if (element.default && element.track.mode === 'showing') {
    element.track.mode = 'hidden'
    element.track.mode = 'showing'
  }
}
const subtitleURL = computed(() =>
  props.file.mediaKind === 'video' && /\.(mkv|webm)$/i.test(props.file.path)
    ? fileURL(props.file.path, 'subtitles', props.shareId)
    : '',
)
watch(
  subtitleURL,
  async (url, _, cleanup) => {
    tracks.value = []
    subtitleNotice.value = ''
    if (!url) return
    const controller = new AbortController()
    cleanup(() => controller.abort())
    try {
      const response = await fetch(url, { signal: controller.signal })
      if (!response.ok) throw Error()
      const data = await response.json()
      if (controller.signal.aborted) return
      tracks.value = data.tracks
      if (tracks.value.length) subtitleNotice.value = '正在加载字幕…'
    } catch {
      if (!controller.signal.aborted) subtitleNotice.value = '无法读取内嵌字幕。'
    }
  },
  { immediate: true },
)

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
      >
        <track
          v-for="track in tracks"
          :key="subtitleURL + track.id"
          v-subtitle-mode
          kind="subtitles"
          :src="subtitleURL + '=' + track.id"
          :srclang="track.language"
          :label="track.label"
          :default="track.default"
          @load="subtitlesLoaded"
          @error="subtitleNotice = '字幕加载失败，可重新打开视频重试。'"
        />
      </component>
      <p v-if="subtitleNotice && !error" class="subtitle-notice" role="status">
        {{ subtitleNotice }}
      </p>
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
.subtitle-notice {
  margin: 8px 0 0;
  color: var(--muted);
  font-size: 12px;
}
</style>
