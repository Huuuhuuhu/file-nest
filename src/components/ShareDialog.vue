<script setup lang="ts">
import { ref, computed } from 'vue'
import { Link, Copy, Check, ArrowUpRight, LoaderCircle, Download, LockKeyhole } from '@lucide/vue'
import Modal from './Modal.vue'
import { copyText } from '../clipboard'
import { post } from '../api'
import type { Share } from '../types'
const props = defineProps<{
  kind: 'files' | 'note'
  paths?: string[]
  noteId?: string
  title: string
  existing?: Share
}>()
const emit = defineEmits<{ close: []; created: [share: Share] }>()
const minutes = ref(7 * 1440),
  password = ref(''),
  withPassword = ref(false),
  result = ref<Share | null>(props.existing || null),
  busy = ref(false),
  error = ref(''),
  copied = ref('')
const shareURL = computed(() => (result.value ? location.origin + '/s/' + result.value.id : ''))
const directURL = computed(() => {
  const s = result.value
  if (!s || s.kind !== 'files' || s.protected) return ''
  if (s.paths.length === 1 && !s.paths[0].endsWith('/'))
    return (
      location.origin +
      '/shared/' +
      s.id +
      '/' +
      encodeURIComponent(s.paths[0].split('/').pop()!) +
      '?dl'
    )
  return location.origin + '/shared/' + s.id + '/?zip'
})
async function create() {
  busy.value = true
  error.value = ''
  try {
    result.value = await post<Share>('/api/shares', {
      kind: props.kind,
      paths: props.paths,
      noteId: props.noteId,
      minutes: Number(minutes.value),
      password: withPassword.value ? password.value : '',
    })
    emit('created', result.value)
  } catch (err: any) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}
async function copy(value: string, name: string) {
  try {
    await copyText({ kind: 'plain', text: value, html: '' })
    copied.value = name
    setTimeout(() => (copied.value = ''), 2000)
  } catch {
    error.value = '浏览器不允许自动复制，请选中链接手动复制'
  }
}
</script>
<template>
  <Modal :title="kind === 'note' ? '分享文本' : '分享文件'" :busy="busy" @close="emit('close')">
    <div v-if="kind === 'files'" class="share-summary">
      <span class="feature-icon"><Link :size="24" /></span>
      <div>
        <h3>{{ title }}</h3>
      </div>
    </div>
    <form v-if="!result" class="form-body" @submit.prevent="create">
      <label class="field"
        >有效期<select v-model="minutes">
          <option :value="60">1 小时</option>
          <option :value="1440">1 天</option>
          <option :value="10080">7 天</option>
          <option :value="43200">30 天</option>
          <option :value="0">永久有效</option>
        </select></label
      >
      <label class="check-label"
        ><input v-model="withPassword" type="checkbox" /><LockKeyhole
          :size="16"
        />设置访问密码</label
      >
      <input
        v-if="withPassword"
        v-model="password"
        type="text"
        class="input"
        aria-label="分享密码"
        placeholder="输入访问密码"
        required
        maxlength="64"
        spellcheck="false"
        autocapitalize="off"
        autocomplete="off"
      />
      <p class="muted fineprint">
        持有链接{{ withPassword ? '和密码' : '' }}的人可以{{
          kind === 'note' ? '查看并复制这条文本' : '下载所选内容'
        }}。你可以随时取消分享。
      </p>
      <p v-if="error" class="notice error" role="alert">{{ error }}</p>
      <footer class="modal-footer">
        <span /><button class="control button" :disabled="busy">
          <LoaderCircle v-if="busy" class="spin" :size="17" /><Link v-else :size="17" />创建分享链接
        </button>
      </footer>
    </form>
    <div v-else class="form-body">
      <div class="success-note"><Check :size="18" />分享链接已创建</div>
      <label class="field"
        >分享页面
        <div class="copy-field">
          <input
            :value="shareURL"
            aria-label="分享链接"
            readonly
            @focus="($event.target as HTMLInputElement).select()"
          /><button
            class="control icon-button"
            aria-label="复制分享链接"
            @click="copy(shareURL, 'page')"
          >
            <Check v-if="copied === 'page'" :size="18" /><Copy v-else :size="18" />
          </button></div
      ></label>
      <label v-if="directURL" class="field"
        >{{
          result.paths.length === 1 && !result.paths[0].endsWith('/')
            ? '直接下载链接'
            : '打包下载链接'
        }}
        <div class="copy-field">
          <input
            :value="directURL"
            aria-label="直接下载链接"
            readonly
            @focus="($event.target as HTMLInputElement).select()"
          /><button
            class="control icon-button"
            aria-label="复制下载链接"
            @click="copy(directURL, 'direct')"
          >
            <Check v-if="copied === 'direct'" :size="18" /><Copy v-else :size="18" />
          </button></div
      ></label>
      <p v-if="result.protected" class="muted fineprint">
        分享已设置访问密码，接收者打开分享页面输入密码后即可访问。
      </p>
      <p v-if="error" class="notice error" role="alert">{{ error }}</p>
      <footer class="modal-footer">
        <a :href="shareURL" target="_blank" rel="noopener" class="text-button"
          >打开分享页面<ArrowUpRight :size="16" /></a
        ><button class="control button" @click="emit('close')">完成</button>
      </footer>
    </div>
  </Modal>
</template>
