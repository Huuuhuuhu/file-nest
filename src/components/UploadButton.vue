<script setup lang="ts">
import { ref, onMounted, onBeforeUnmount } from 'vue'
import { Upload, FolderClosed, Files, ChevronDown } from '@lucide/vue'
const emit = defineEmits<{ choose: [folder: boolean] }>()
const menu = ref<HTMLDetailsElement>()
function choose(folder: boolean) {
  if (menu.value) menu.value.open = false
  emit('choose', folder)
}
function outside(event: Event) {
  if (!menu.value?.contains(event.target as Node) && menu.value) menu.value.open = false
}
function escape(event: KeyboardEvent) {
  if (event.key === 'Escape' && menu.value?.open) {
    menu.value.open = false
    menu.value.querySelector('summary')?.focus()
  }
}
onMounted(() => {
  document.addEventListener('click', outside)
  document.addEventListener('keydown', escape)
})
onBeforeUnmount(() => {
  document.removeEventListener('click', outside)
  document.removeEventListener('keydown', escape)
})
</script>
<template>
  <details ref="menu" class="upload-menu">
    <summary class="button" role="button" aria-label="上传文件" aria-haspopup="true">
      <Upload :size="17" /><span>上传文件</span><ChevronDown :size="14" />
    </summary>
    <div class="upload-options">
      <button class="control" type="button" @click="choose(false)">
        <Files :size="17" /><span>选择文件</span></button
      ><button class="control" type="button" @click="choose(true)">
        <FolderClosed :size="17" /><span>选择文件夹</span>
      </button>
    </div>
  </details>
</template>
