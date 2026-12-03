<script setup lang="ts">
import { ref, onBeforeUnmount } from 'vue'
import { EditorContent, useEditor, type JSONContent } from '@tiptap/vue-3'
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
} from '@lucide/vue'
import Modal from './Modal.vue'
import type { Note, NoteDraft } from '../types'
import { api } from '../api'
import { clipboardDraft, persistImages } from '../clipboard'
const props = defineProps<{ note?: Note | null }>()
const emit = defineEmits<{ close: []; saved: [note: Note] }>()
const draft = ref<NoteDraft>({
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
// Text nodes bypass HTML parsing. Markdown, indentation and literal tags remain text.
function literalContent(text: string): JSONContent {
  return {
    type: 'doc',
    content: text.split(/\r\n|\r|\n/).map((line) => ({
      type: 'paragraph',
      content: line ? [{ type: 'text', text: line }] : [],
    })),
  }
}
let documentChanged = false
const count = ref(draft.value.text.length)
const editor = useEditor({
  extensions: [
    StarterKit.configure({ link: { openOnClick: false } }),
    Image.configure({ allowBase64: true }),
    TableKit,
    TextStyleKit,
    TextAlign.configure({ types: ['heading', 'paragraph'] }),
    Highlight.configure({ multicolor: true }),
  ],
  content: draft.value.kind === 'rich' ? draft.value.html : literalContent(draft.value.text),
  parseOptions: { preserveWhitespace: 'full' },
  enableInputRules: false,
  enablePasteRules: false,
  editorProps: {
    attributes: {
      class: 'rich-editor rich-body',
      role: 'textbox',
      'aria-label': '文本正文',
      'aria-multiline': 'true',
      spellcheck: 'false',
      autocapitalize: 'off',
    },
    handlePaste: (_view, event) => {
      void paste(event)
      return true
    },
  },
  onUpdate: ({ editor }) => {
    documentChanged = true
    count.value = Math.max(0, editor.state.doc.content.size - 2)
    changed.value = true
  },
})
async function paste(event: ClipboardEvent) {
  event.preventDefault()
  const current = editor.value
  if (!event.clipboardData || !current || busy.value || preparing.value) return
  const value = clipboardDraft(event.clipboardData)
  if (!value.text && !value.html && !value.images.length) return
  const { from, to } = current.state.selection
  const replaceAll = current.isEmpty || (from <= 1 && to >= current.state.doc.content.size - 1)
  error.value = ''
  preparing.value = true
  current.setEditable(false, false)
  try {
    let html = value.html
    if (!html && value.images.length && value.text) {
      const paragraph = document.createElement('p')
      paragraph.textContent = value.text
      html = paragraph.outerHTML
    }
    const converted = await persistImages(html, value.images)
    warning.value = converted.missing
      ? `有 ${converted.missing} 张图片未能取得，已在正文标出。请检查后再保存。`
      : ''
    const content = converted.html || literalContent(value.text)
    if (replaceAll) {
      current.commands.setContent(content, {
        emitUpdate: false,
        parseOptions: { preserveWhitespace: 'full' },
      })
      // Preserve the original clipboard pair until the body actually changes.
      // Opening and saving without body edits must not normalize the original.
      documentChanged = false
      draft.value.kind = converted.html ? 'rich' : 'plain'
      draft.value.html = converted.html
      draft.value.text = value.text || current.getText({ blockSeparator: '\n' })
      count.value = draft.value.text.length
    } else {
      current.commands.insertContentAt(
        { from, to },
        typeof content === 'string' ? content : content.content!,
        { parseOptions: { preserveWhitespace: 'full' } },
      )
    }
    current.commands.focus(replaceAll ? 'end' : undefined)
    changed.value = true
  } catch (err: any) {
    error.value = err.message
  } finally {
    current.setEditable(true, false)
    preparing.value = false
  }
}
async function save() {
  if (busy.value || preparing.value) return
  error.value = ''
  busy.value = true
  editor.value?.setEditable(false, false)
  try {
    if (documentChanged && editor.value) {
      let formatted = false
      editor.value.state.doc.descendants((node) => {
        if (
          !['paragraph', 'text', 'hardBreak'].includes(node.type.name) ||
          node.marks.length ||
          node.attrs.textAlign
        )
          formatted = true
      })
      // Storage MIME follows the content, never a separate editor mode.
      draft.value.kind = formatted ? 'rich' : 'plain'
      draft.value.html = formatted ? editor.value.getHTML() : ''
      draft.value.text = editor.value.getText({ blockSeparator: '\n' })
    }
    const saved = await api<Note>(props.note ? '/api/notes/' + props.note.id : '/api/notes', {
      method: props.note ? 'PUT' : 'POST',
      body: JSON.stringify(draft.value),
    })
    changed.value = false
    emit('saved', saved)
  } catch (err: any) {
    error.value = err.message
  } finally {
    editor.value?.setEditable(true, false)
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
      <div
        v-if="editor"
        class="editor-toolbar"
        role="toolbar"
        aria-label="文字格式"
        :inert="busy || preparing"
      >
        <button
          class="control"
          type="button"
          title="加粗"
          :class="{ active: editor.isActive('bold') }"
          @click="editor.chain().focus().toggleBold().run()"
        >
          <Bold :size="17" />
        </button>
        <button
          class="control"
          type="button"
          title="斜体"
          :class="{ active: editor.isActive('italic') }"
          @click="editor.chain().focus().toggleItalic().run()"
        >
          <Italic :size="17" />
        </button>
        <button
          class="control"
          type="button"
          title="标题"
          :class="{ active: editor.isActive('heading') }"
          @click="editor.chain().focus().toggleHeading({ level: 2 }).run()"
        >
          <Heading2 :size="19" />
        </button>
        <span class="separator" />
        <button
          class="control"
          type="button"
          title="无序列表"
          :class="{ active: editor.isActive('bulletList') }"
          @click="editor.chain().focus().toggleBulletList().run()"
        >
          <List :size="18" />
        </button>
        <button
          class="control"
          type="button"
          title="有序列表"
          :class="{ active: editor.isActive('orderedList') }"
          @click="editor.chain().focus().toggleOrderedList().run()"
        >
          <ListOrdered :size="18" />
        </button>
        <button
          class="control"
          type="button"
          title="引用"
          :class="{ active: editor.isActive('blockquote') }"
          @click="editor.chain().focus().toggleBlockquote().run()"
        >
          <Quote :size="17" />
        </button>
        <button
          class="control"
          type="button"
          title="代码块"
          :class="{ active: editor.isActive('codeBlock') }"
          @click="editor.chain().focus().toggleCodeBlock().run()"
        >
          <Code2 :size="18" />
        </button>
        <span class="separator" />
        <button
          class="control"
          type="button"
          title="撤销"
          :disabled="!editor.can().undo()"
          @click="editor.chain().focus().undo().run()"
        >
          <Undo2 :size="17" /></button
        ><button
          class="control"
          type="button"
          title="重做"
          :disabled="!editor.can().redo()"
          @click="editor.chain().focus().redo().run()"
        >
          <Redo2 :size="17" />
        </button>
      </div>
      <EditorContent :editor="editor" />
      <p v-if="preparing" class="editor-status">
        <LoaderCircle class="spin" :size="16" />正在保存粘贴的图片…
      </p>
      <p v-if="warning" class="notice warning" role="status">{{ warning }}</p>
      <p v-if="error" class="notice error" role="alert">{{ error }}</p>
      <div v-if="confirmDiscard" class="discard-bar">
        <span>放弃尚未保存的修改？</span
        ><button type="button" class="control text-button" @click="confirmDiscard = false">
          继续编辑</button
        ><button type="button" class="control text-button danger" @click="emit('close')">
          放弃修改
        </button>
      </div>
      <footer class="modal-footer">
        <span class="muted">{{ count.toLocaleString() }} 字符</span>
        <div class="button-row">
          <button
            type="button"
            class="control button secondary"
            :disabled="busy || preparing"
            @click="close"
          >
            取消</button
          ><button type="submit" class="control button" :disabled="busy || preparing">
            <LoaderCircle v-if="busy" class="spin" :size="17" /><Save v-else :size="17" />保存文本
          </button>
        </div>
      </footer>
    </form>
  </Modal>
</template>
