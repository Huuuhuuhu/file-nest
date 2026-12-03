<script setup lang="ts">
import { ref, onMounted } from 'vue'
import {
  Layers,
  LockKeyhole,
  Download,
  Copy,
  Check,
  ChevronRight,
  ArrowLeft,
  LoaderCircle,
  Link,
  AlertCircle,
} from '@lucide/vue'
import { api, post, fileURL, formatDate, download } from '../api'
import { copyText, cleanHTML } from '../clipboard'
import type { Share, Note, FileEntry } from '../types'
import FileIcon from './FileIcon.vue'
import MediaPlayer from './MediaPlayer.vue'
import { getHumanReadableFilesize as size } from '../vendor/quantum/filesizes.js'
const props = defineProps<{ id: string }>()
const share = ref<Share>(),
  note = ref<Note>(),
  items = ref<FileEntry[]>([]),
  playing = ref<FileEntry | null>(null),
  path = ref(''),
  locked = ref(false),
  password = ref(''),
  loading = ref(true),
  error = ref(''),
  copied = ref(false)
async function load() {
  loading.value = true
  error.value = ''
  try {
    const data = await api(
      '/api/public/' + encodeURIComponent(props.id) + '?path=' + encodeURIComponent(path.value),
    )
    share.value = data.share
    note.value = data.note
    items.value = data.items || []
    locked.value = !!data.locked
  } catch (err: any) {
    error.value = err.message
  } finally {
    loading.value = false
  }
}
async function unlock() {
  loading.value = true
  try {
    await post('/api/public/' + props.id + '/unlock', { password: password.value })
    password.value = ''
    await load()
  } catch (err: any) {
    error.value = err.message
    loading.value = false
  }
}
async function copy() {
  if (!note.value) return
  try {
    await copyText(note.value)
    copied.value = true
    setTimeout(() => (copied.value = false), 2000)
  } catch (err: any) {
    error.value = err.message
  }
}
function url(item?: FileEntry) {
  return fileURL(item?.path ?? path.value, !item || item.directory ? 'zip' : 'dl', props.id)
}
function openItem(item: FileEntry) {
  if (item.directory) enter(item.path)
  else if (item.mediaKind) playing.value = item
  else download(url(item))
}
function enter(next: string) {
  path.value = next
  void load()
}
onMounted(load)
</script>
<template>
  <div class="public-shell">
    <header class="public-header">
      <a href="/" class="brand"
        ><span class="brand-mark"><Layers :size="23" /></span><span>File Nest</span></a
      ><span class="muted">分享</span>
    </header>
    <main class="public-main">
      <div v-if="loading && !share" class="empty-state">
        <LoaderCircle class="spin" :size="28" />
        <p>正在读取分享…</p>
      </div>
      <div v-else-if="!share" class="empty-state">
        <span class="empty-icon"><AlertCircle :size="34" /></span>
        <h1>分享无法访问</h1>
        <p>{{ error }}</p>
      </div>
      <template v-else>
        <div class="public-intro">
          <h1>{{ share.title }}</h1>
          <p>
            {{ share.expires ? '有效期至 ' + formatDate(share.expires) : '永久有效'
            }}<span v-if="share.protected"> · 密码保护</span>
          </p>
        </div>
        <form v-if="locked" class="unlock-form" @submit.prevent="unlock">
          <span class="empty-icon"><LockKeyhole :size="30" /></span>
          <h2>请输入分享密码</h2>
          <input
            v-model="password"
            class="input"
            type="password"
            placeholder="分享密码"
            aria-label="分享密码"
            autocomplete="off"
            autocapitalize="off"
            spellcheck="false"
            required
          />
          <p v-if="error" class="notice error" role="alert">{{ error }}</p>
          <button class="button" :disabled="loading">
            {{ loading ? '正在验证…' : '打开分享' }}
          </button>
        </form>
        <template v-else>
          <p v-if="error" class="notice error" role="alert">{{ error }}</p>
          <article v-if="note" class="public-note">
            <div class="note-view-toolbar">
              <button class="button" @click="copy">
                <Check v-if="copied" :size="17" /><Copy v-else :size="17" />{{
                  copied ? '已复制' : '复制内容'
                }}
              </button>
            </div>
            <div
              v-if="note.kind === 'rich'"
              class="rich-body saved-body"
              v-html="cleanHTML(note.html)"
            />
            <pre v-else class="plain-body">{{ note.text }}</pre>
          </article>
          <section v-else class="public-files">
            <div class="public-file-toolbar">
              <button
                v-if="path"
                class="text-button"
                @click="enter(path.split('/').slice(0, -1).join('/'))"
              >
                <ArrowLeft :size="16" />上一级</button
              ><span v-else class="muted">{{ items.length }} 项内容</span
              ><button
                v-if="items.length > 1 || items.some((i) => i.directory)"
                class="button secondary"
                @click="download(url())"
              >
                <Download :size="17" />打包下载
              </button>
            </div>
            <div v-if="!items.length" class="empty-state small"><p>这个文件夹是空的</p></div>
            <div v-for="item in items" :key="item.path" class="public-file">
              <button
                class="public-file-open"
                :aria-label="item.mediaKind ? '播放 ' + item.name : undefined"
                @click="openItem(item)"
              >
                <FileIcon
                  :name="item.name"
                  :directory="item.directory"
                  :media-kind="item.mediaKind"
                />
                <span class="file-name">{{ item.name }}</span
                ><ChevronRight v-if="item.directory" :size="16" /></button
              ><span class="muted">{{ item.directory ? '文件夹' : size(item.size) }}</span
              ><button
                class="button secondary"
                :aria-label="'下载 ' + item.name"
                @click="download(url(item))"
              >
                <Download :size="17" /><span class="desktop-label">下载</span>
              </button>
            </div>
          </section>
        </template>
      </template>
    </main>
    <MediaPlayer v-if="playing" :file="playing" :share-id="id" @close="playing = null" />
    <footer class="public-footer"><Layers :size="14" /> File Nest</footer>
  </div>
</template>
