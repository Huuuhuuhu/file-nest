<script setup lang="ts">
import { computed, ref } from 'vue'
import { ArrowUpRight, ChevronDown, ChevronUp, UploadCloud, X } from '@lucide/vue'
import { uploads, batchIds } from '../up2k'
import { size } from '../format'
defineEmits<{ open: [] }>()
const expanded = ref(false)
const batch = computed(() => uploads.filter((t) => batchIds.value.has(t.id)))
const count = computed(() => batch.value.filter((t) => t.stage === 'done').length)
const percent = computed(() => {
  const total = batch.value.reduce((n, t) => n + t.size, 0)
  return total
    ? Math.round((100 * batch.value.reduce((n, t) => n + t.loaded, 0)) / total)
    : count.value === batch.value.length
      ? 100
      : 0
})
const rate = computed(() => batch.value.reduce((n, t) => n + t.speed, 0))
</script>
<template>
  <aside v-if="batch.length" class="transfer-capsule" aria-label="上传进度">
    <div class="capsule-head">
      <button class="control text-button" :aria-expanded="expanded" @click="expanded = !expanded">
        <UploadCloud :size="16" />{{ count === batch.length ? '上传完成' : '文件上传' }} ·
        {{ percent }}%
        <component :is="expanded ? ChevronDown : ChevronUp" :size="14" />
      </button>
      <button
        class="control icon-button"
        aria-label="查看传输记录"
        title="查看传输记录"
        @click="$emit('open')"
      >
        <ArrowUpRight :size="17" />
      </button>
      <button
        v-if="count === batch.length"
        class="control icon-button"
        aria-label="收起上传提示"
        @click="batchIds.clear()"
      >
        <X :size="15" />
      </button>
    </div>
    <div v-if="expanded" class="capsule-detail">
      <progress :value="percent" max="100" /><span>已完成 {{ count }} / {{ batch.length }}</span
      ><span>{{ size(rate) }}/s</span>
    </div>
  </aside>
</template>
