<script setup lang="ts">
import { ref, onBeforeUnmount, nextTick } from 'vue'
import { EditorContent, useEditor } from '@tiptap/vue-3'
import StarterKit from '@tiptap/starter-kit'
import Image from '@tiptap/extension-image'
import { TableKit } from '@tiptap/extension-table'
import { TextStyleKit } from '@tiptap/extension-text-style'
import TextAlign from '@tiptap/extension-text-align'
import Highlight from '@tiptap/extension-highlight'
import {
  Bold,
  Italic,
  List,
  ListOrdered,
  Heading2,
  Quote,
  Code2,
  Undo2,
  Redo2,
  Save,
  LoaderCircle,
  Type,
  Pilcrow,
} from '@lucide/vue'
import Modal from './Modal.vue'
import type { Note, NoteDraft } from '../types'
import { api } from '../api'
import { clipboardDraft, persistImages, cleanHTML } from '../clipboard'
const props = defineProps<{ note?: Note | null }>()
const emit = defineEmits<{ close: []; saved: [note: Note] }>()
const draft = ref<NoteDraft>({
  title: props.note?.title || '',
  kind: props.note?.kind || 'plain',
  text: props.note?.text || '',
  html: props.note?.html || '',
  revision: props.note?.revision,
})
const busy = ref(false),
  preparing = ref(false),
  error = ref(''),
  warning = ref(''),
  changed = ref(false),
  confirmDiscard = ref(false)
const plainInput = ref<HTMLTextAreaElement>()
let settingContent = false
const editor = useEditor({
  extensions: [
    StarterKit.configure({ link: { openOnClick: false } }),
    Image.configure({ allowBase64: true }),
    TableKit,
    TextStyleKit,
    TextAlign.configure({ types: ['heading', 'paragraph'] }),
    Highlight.configure({ multicolor: true }),
  ],
  content: draft.value.html,
  enableInputRules: false,
  enablePasteRules: false,
  editorProps: {
    attributes: {
      class: 'rich-editor rich-body',
      role: 'textbox',
      'aria-label': '文本正文',
      'aria-multiline': 'true',
    },
    handlePaste: (_view, event) => {
      void paste(event)
      return true
    },
  },
  onUpdate: ({ editor }) => {
    if (!settingContent) {
      draft.value.html = editor.getHTML()
      draft.value.text = editor.getText({ blockSeparator: '\n' })
      changed.value = true
    }
  },
})
function esc(text: string) {
  return text.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
}
async function paste(event: ClipboardEvent) {
  if (!event.clipboardData || preparing.value) return
  const value = clipboardDraft(event.clipboardData)
  if (draft.value.kind === 'plain' && value.kind === 'plain') return // Native textarea paste preserves characters exactly.
  event.preventDefault()
  error.value = ''
  preparing.value = true
  try {
    const converted = await persistImages(
      value.html || (value.text ? '<p>' + esc(value.text).replace(/\n/g, '<br>') + '</p>' : ''),
      value.images,
    )
    warning.value = converted.missing
      ? `有 ${converted.missing} 张图片未能取得，已在正文标出。请检查后再保存。`
      : ''
    if (draft.value.kind === 'plain') {
      const input = plainInput.value
      const start = input?.selectionStart ?? draft.value.text.length,
        end = input?.selectionEnd ?? start
      const before = draft.value.text.slice(0, start),
        after = draft.value.text.slice(end)
      draft.value.html =
        (before ? '<p>' + esc(before).replace(/\n/g, '<br>') + '</p>' : '') +
        converted.html +
        (after ? '<p>' + esc(after).replace(/\n/g, '<br>') + '</p>' : '')
      draft.value.text = before + value.text + after
      draft.value.kind = 'rich'
      settingContent = true
      editor.value?.commands.setContent(draft.value.html, { emitUpdate: false })
      settingContent = false
      await nextTick()
      editor.value?.commands.focus('end')
    } else {
      editor.value
        ?.chain()
        .focus()
        .insertContent(converted.html || esc(value.text))
        .run()
    }
    changed.value = true
  } catch (err: any) {
    error.value = err.message
  } finally {
    preparing.value = false
  }
}
function startRich() {
  draft.value.html = '<p>' + esc(draft.value.text).replace(/\n/g, '<br>') + '</p>'
  draft.value.kind = 'rich'
  editor.value?.commands.setContent(draft.value.html, { emitUpdate: false })
  changed.value = true
}
async function save() {
  if (busy.value || preparing.value) return
  error.value = ''
  busy.value = true
  try {
    const saved = await api<Note>(props.note ? '/api/notes/' + props.note.id : '/api/notes', {
      method: props.note ? 'PUT' : 'POST',
      body: JSON.stringify({ ...draft.value, html: cleanHTML(draft.value.html) }),
    })
    changed.value = false
    emit('saved', saved)
  } catch (err: any) {
    error.value = err.message
  } finally {
    busy.value = false
  }
}
function close() {
  if (changed.value) confirmDiscard.value = true
  else emit('close')
}
function beforeUnload(event: BeforeUnloadEvent) {
  if (changed.value) {
    event.preventDefault()
    event.returnValue = ''
  }
}
window.addEventListener('beforeunload', beforeUnload)
onBeforeUnmount(() => {
  window.removeEventListener('beforeunload', beforeUnload)
  editor.value?.destroy()
})
</script>
<template>
  <Modal :title="note ? '编辑文本' : '新建文本'" wide :busy="busy || preparing" @close="close">
    <form class="note-form" @submit.prevent="save">
      <input
        v-model="draft.title"
        class="note-title"
        placeholder="给这段内容起个名字…"
        aria-label="文本标题"
        maxlength="200"
        @input="changed = true"
      />
      <div class="editor-caption">
        <span class="type-pill"
          ><Pilcrow v-if="draft.kind === 'rich'" :size="14" /><Type v-else :size="14" />{{
            draft.kind === 'rich' ? '格式文本' : '纯文本 · Markdown 原文也会原样保留'
          }}</span
        ><button v-if="draft.kind === 'plain'" class="text-button" type="button" @click="startRich">
          使用格式编辑
        </button>
      </div>
      <div
        v-if="draft.kind === 'rich' && editor"
        class="editor-toolbar"
        role="toolbar"
        aria-label="文字格式"
      >
        <button
          type="button"
          title="加粗"
          :class="{ active: editor.isActive('bold') }"
          @click="editor.chain().focus().toggleBold().run()"
        >
          <Bold :size="17" />
        </button>
        <button type="button" title="斜体" @click="editor.chain().focus().toggleItalic().run()">
          <Italic :size="17" />
        </button>
        <button
          type="button"
          title="标题"
          @click="editor.chain().focus().toggleHeading({ level: 2 }).run()"
        >
          <Heading2 :size="19" />
        </button>
        <span class="separator" />
        <button
          type="button"
          title="无序列表"
          @click="editor.chain().focus().toggleBulletList().run()"
        >
          <List :size="18" />
        </button>
        <button
          type="button"
          title="有序列表"
          @click="editor.chain().focus().toggleOrderedList().run()"
        >
          <ListOrdered :size="18" />
        </button>
        <button type="button" title="引用" @click="editor.chain().focus().toggleBlockquote().run()">
          <Quote :size="17" />
        </button>
        <button
          type="button"
          title="代码块"
          @click="editor.chain().focus().toggleCodeBlock().run()"
        >
          <Code2 :size="18" />
        </button>
        <span class="separator" />
        <button type="button" title="撤销" @click="editor.chain().focus().undo().run()">
          <Undo2 :size="17" /></button
        ><button type="button" title="重做" @click="editor.chain().focus().redo().run()">
          <Redo2 :size="17" />
        </button>
      </div>
      <textarea
        v-if="draft.kind === 'plain'"
        ref="plainInput"
        v-model="draft.text"
        class="plain-editor"
        placeholder="把内容粘贴到这里。\n富文本会保留格式，纯文本保持原样。"
        aria-label="文本正文"
        spellcheck="false"
        autocapitalize="off"
        @paste="paste"
        @input="changed = true"
      />
      <EditorContent v-else :editor="editor" />
      <p v-if="preparing" class="editor-status">
        <LoaderCircle class="spin" :size="16" />正在保存粘贴的图片…
      </p>
      <p v-if="warning" class="notice warning" role="status">{{ warning }}</p>
      <p v-if="error" class="notice error" role="alert">{{ error }}</p>
      <div v-if="confirmDiscard" class="discard-bar">
        <span>放弃尚未保存的修改？</span
        ><button type="button" class="text-button" @click="confirmDiscard = false">继续编辑</button
        ><button type="button" class="text-button danger" @click="emit('close')">放弃修改</button>
      </div>
      <footer class="modal-footer">
        <span class="muted">{{ draft.text.length.toLocaleString() }} 字符</span>
        <div class="button-row">
          <button
            type="button"
            class="button secondary"
            :disabled="busy || preparing"
            @click="close"
          >
            取消</button
          ><button type="submit" class="button" :disabled="busy || preparing">
            <LoaderCircle v-if="busy" class="spin" :size="17" /><Save v-else :size="17" />保存文本
          </button>
        </div>
      </footer>
    </form>
  </Modal>
</template>
