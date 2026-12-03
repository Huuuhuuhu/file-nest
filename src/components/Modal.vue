<script lang="ts">
let openDialogs = 0
let originalOverflow = ''
</script>
<script setup lang="ts">
import { onMounted, onBeforeUnmount, ref, useId } from 'vue'
import { X } from '@lucide/vue'
const props = withDefaults(defineProps<{ title: string; wide?: boolean; busy?: boolean }>(), {
  wide: false,
  busy: false,
})
const emit = defineEmits<{ close: [] }>()
const titleId = useId()
const dialog = ref<HTMLDialogElement>()
let previous: HTMLElement | null = null
let backdropPress = false
onMounted(() => {
  previous = document.activeElement as HTMLElement
  dialog.value?.showModal()
  if (++openDialogs === 1) {
    originalOverflow = document.body.style.overflow
    document.body.style.overflow = 'hidden'
  }
})
onBeforeUnmount(() => {
  dialog.value?.close()
  if (--openDialogs === 0) document.body.style.overflow = originalOverflow
  previous?.focus()
})
function close() {
  if (!props.busy) emit('close')
}
function isBackdrop(event: MouseEvent) {
  if (!dialog.value || event.target !== dialog.value) return false
  const bounds = dialog.value.getBoundingClientRect()
  return (
    event.clientX < bounds.left ||
    event.clientX >= bounds.right ||
    event.clientY < bounds.top ||
    event.clientY >= bounds.bottom
  )
}
function startPointer(event: PointerEvent) {
  backdropPress = event.isPrimary && event.button === 0 && isBackdrop(event)
}
function backdropClick(event: MouseEvent) {
  // Dragging from an input to the backdrop can also produce a click on dialog.
  const dismiss = backdropPress && event.button === 0 && isBackdrop(event)
  backdropPress = false
  if (dismiss) close()
}
</script>
<template>
  <dialog
    ref="dialog"
    class="modal"
    :class="{ 'modal-wide': wide }"
    :aria-labelledby="titleId"
    @cancel.prevent="close"
    @pointerdown.capture="startPointer"
    @pointercancel="backdropPress = false"
    @click="backdropClick"
  >
    <header class="modal-header">
      <h2 :id="titleId">{{ title }}</h2>
      <button class="control icon-button" aria-label="关闭" :disabled="busy" @click="close">
        <X :size="20" />
      </button>
    </header>
    <slot />
  </dialog>
</template>
