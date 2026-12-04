<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  Folder,
  File,
  FileText,
  FileCode2,
  FileArchive,
  FileImage,
  Film,
  Music2,
  Play,
  Sheet,
} from '@lucide/vue'
const props = defineProps<{
  thumb?: string
  name: string
  directory?: boolean
  size?: number
  mediaKind?: 'audio' | 'video'
}>()
const loaded = ref(false)
const failed = ref(false)
watch(
  () => props.thumb,
  () => {
    loaded.value = failed.value = false
  },
  { flush: 'sync' },
)
const kind = computed(() => {
  if (props.directory) return { icon: Folder, color: 'folder' }
  if (props.mediaKind) return { icon: Play, color: props.mediaKind }
  const ext = props.name.split('.').pop()?.toLowerCase() || ''
  if (/^(png|jpe?g|gif|webp|heic|avif|svg)$/.test(ext)) return { icon: FileImage, color: 'image' }
  if (/^(mp4|mov|mkv|webm|avi)$/.test(ext)) return { icon: Film, color: 'video' }
  if (/^(mp3|wav|flac|m4a|ogg)$/.test(ext)) return { icon: Music2, color: 'audio' }
  if (/^(zip|7z|rar|tar|gz)$/.test(ext)) return { icon: FileArchive, color: 'archive' }
  if (/^(xls|xlsx|csv)$/.test(ext)) return { icon: Sheet, color: 'sheet' }
  if (/^(js|ts|py|json|html?|css|sh|yaml|yml)$/.test(ext)) return { icon: FileCode2, color: 'code' }
  if (/^(pdf|doc|docx|md|txt|rtf)$/.test(ext)) return { icon: FileText, color: 'document' }
  return { icon: File, color: 'generic' }
})
</script>
<template>
  <span class="file-icon" :class="kind.color">
    <component :is="kind.icon" :size="size || 23" :stroke-width="1.7" />
    <img
      v-if="thumb && !failed"
      :key="thumb"
      :src="thumb"
      alt=""
      loading="lazy"
      decoding="async"
      :class="{ loaded }"
      @load="loaded = true"
      @error="failed = true"
    />
  </span>
</template>
