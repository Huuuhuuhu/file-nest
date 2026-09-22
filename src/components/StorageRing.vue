<script setup lang="ts">
import { computed } from 'vue'

const props = defineProps<{
  items: { key: string; bytes: number; label: string }[]
  total: number
  label: string
}>()
const segments = computed(() => {
  const total = Math.max(
    props.total,
    props.items.reduce((sum, item) => sum + item.bytes, 0),
  )
  let offset = 0
  return props.items
    .filter((item) => item.bytes > 0)
    .map((item) => {
      const length = total > 0 ? (item.bytes / total) * 100 : 0
      const segment = { ...item, length, offset }
      offset += length
      return segment
    })
})
</script>

<template>
  <div class="storage-ring">
    <svg viewBox="0 0 120 120" role="img" :aria-label="label">
      <circle class="storage-ring-track" cx="60" cy="60" r="48" />
      <circle
        v-for="segment in segments"
        :key="segment.key"
        :class="['storage-ring-segment', `storage-color-${segment.key}`]"
        cx="60"
        cy="60"
        r="48"
        pathLength="100"
        :stroke-dasharray="`${segment.length} ${100 - segment.length}`"
        :stroke-dashoffset="-segment.offset"
        transform="rotate(-90 60 60)"
      >
        <title>{{ segment.label }}</title>
      </circle>
    </svg>
    <div class="storage-ring-center" aria-hidden="true"><slot /></div>
  </div>
</template>
