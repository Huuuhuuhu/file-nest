<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { X } from '@lucide/vue'
const props = withDefaults(defineProps<{ title: string; wide?: boolean; busy?: boolean }>(), {
  wide: false,
  busy: false,
})
const emit = defineEmits<{ close: [] }>()
const dialog = ref<HTMLDialogElement>()
let previous: HTMLElement | null = null
onMounted(() => {
  previous = document.activeElement as HTMLElement
  dialog.value?.showModal()
  document.body.style.overflow = 'hidden'
})
onBeforeUnmount(() => {
  document.body.style.overflow = ''
  previous?.focus()
})
function close() {
  if (!props.busy) emit('close')
}
</script>
<template>
  <dialog
    ref="dialog"
    class="modal"
    :class="{ 'modal-wide': wide }"
    aria-labelledby="dialog-title"
    @cancel.prevent="close"
    @click="
      (e) => {
        if (e.target === dialog) close()
      }
    "
  >
    <header class="modal-header">
      <h2 id="dialog-title">{{ title }}</h2>
      <button class="icon-button" aria-label="关闭" :disabled="busy" @click="close">
        <X :size="20" />
      </button>
    </header>
    <slot />
  </dialog>
</template>
