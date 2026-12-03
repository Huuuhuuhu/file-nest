<script setup lang="ts">
import { computed } from 'vue'
import { FileText, Link, X } from '@lucide/vue'
import { formatDate } from '../api'
import type { Share } from '../types'
const props = defineProps<{ shares: Share[]; query: string; error: string; loading: boolean }>()
const emit = defineEmits<{ open: [share: Share]; revoke: [share: Share] }>()
const visibleShares = computed(() =>
  props.shares.filter((s) =>
    (s.kind === 'note' ? s.excerpt || '' : s.title)
      .toLowerCase()
      .includes(props.query.toLowerCase()),
  ),
)
</script>
<template>
  <div class="section-heading">
    <div>
      <h1>
        我的分享<span class="count-pill">{{ shares.length }}</span>
      </h1>
    </div>
  </div>
  <p v-if="error" class="notice error">{{ error }}</p>
  <div v-if="!visibleShares.length && !loading && !error" class="empty-state quiet">
    <span class="empty-icon"><Link :size="34" /></span>
    <h2>{{ query ? '没有找到相关分享' : '暂无分享' }}</h2>
  </div>
  <div v-if="visibleShares.length" class="share-list">
    <article v-for="share in visibleShares" :key="share.id" class="share-item">
      <span class="feature-icon"
        ><FileText v-if="share.kind === 'note'" :size="22" /><Link v-else :size="22"
      /></span>
      <div class="share-info">
        <div v-if="share.kind === 'note'" class="share-excerpt">
          {{ share.excerpt || '暂无内容' }}
        </div>
        <h3 v-else>{{ share.title }}</h3>
        <p>
          {{ share.expires ? '有效期至 ' + formatDate(share.expires) : '永久有效'
          }}<span v-if="share.protected"> · 密码保护</span>
        </p>
      </div>
      <span
        class="status-pill"
        :class="{ expired: share.expires && share.expires < Date.now() / 1000 }"
        >{{ share.expires && share.expires < Date.now() / 1000 ? '已过期' : '分享中' }}</span
      ><button
        class="control icon-button"
        aria-label="查看分享链接"
        title="查看链接"
        @click="emit('open', share)"
      >
        <Link :size="18" /></button
      ><button
        class="control icon-button danger"
        aria-label="取消分享"
        title="取消分享"
        @click="emit('revoke', share)"
      >
        <X :size="18" />
      </button>
    </article>
  </div>
</template>
