<script setup lang="ts">
import { computed } from 'vue'
import { Plus, AlignLeft, Link, ChevronRight } from '@lucide/vue'
import { formatDate } from '../api'
import { cleanHTML } from '../clipboard'
import type { NoteSummary } from '../types'
const props = defineProps<{
  notes: NoteSummary[]
  query: string
  error: string
  loading: boolean
}>()
const emit = defineEmits<{ create: []; open: [note: NoteSummary]; share: [id: string] }>()
const noteCards = computed(() =>
  props.notes.map((note) => ({ ...note, previewHtml: cleanHTML(note.previewHtml, true) })),
)
</script>
<template>
  <div class="section-heading">
    <div>
      <h1>
        我的文本<span class="count-pill">{{ notes.length }}</span>
      </h1>
    </div>
    <button class="control button" @click="emit('create')"><Plus :size="19" />新建文本</button>
  </div>
  <p v-if="error" class="notice error">{{ error }}</p>
  <div v-if="!notes.length && !loading && !error" class="empty-state quiet">
    <span class="empty-icon"><AlignLeft :size="34" /></span>
    <h2>{{ query ? '没有找到相关文本' : '暂无文本' }}</h2>
  </div>
  <div class="notes-grid">
    <article v-for="note in noteCards" :key="note.id" class="note-card" :data-note-id="note.id">
      <button class="control note-card-main" @click="emit('open', note)">
        <div v-if="note.previewHtml" class="note-preview rich-body" v-html="note.previewHtml" />
        <div v-else class="note-preview literal-preview">
          {{ note.excerpt || '暂无内容' }}
        </div>
      </button>
      <footer>
        <span>{{ formatDate(note.updated) }}</span
        ><button
          class="control icon-button"
          title="分享文本"
          aria-label="分享文本"
          @click="emit('share', note.id)"
        >
          <Link :size="16" /></button
        ><button
          class="control icon-button"
          title="打开文本"
          aria-label="打开文本"
          @click="emit('open', note)"
        >
          <ChevronRight :size="17" />
        </button>
      </footer>
    </article>
  </div>
</template>
