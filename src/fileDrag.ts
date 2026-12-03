/** Internal drag/drop event handling adapted from Quantum v1.5.6
 * components/files/ListingItem.vue and Breadcrumbs.vue (Apache-2.0).
 * Only gestures begun in this mounted file view can move its selection.
 */
import { computed, onMounted, onBeforeUnmount, ref, type Ref } from 'vue'
import type { FileEntry } from './types'
import { sessionSignal } from './composables/useSession'
import { destinationError, relocateFiles } from './fileOperations'

export const INTERNAL_DRAG = 'application/x-file-nest-move'
export function isInternalDrag(event: DragEvent) {
  return Array.from(event.dataTransfer?.types || []).includes(INTERNAL_DRAG)
}

export function useFileDrag(options: {
  files: Ref<FileEntry[]>
  selected: Ref<Set<string>>
  changed: (paths: string[]) => void
  done: (count: number) => void
}) {
  const gesture = ref<{ entries: FileEntry[] } | null>(null)
  const target = ref<string | null>(null),
    busy = ref(false)
  const failure = ref<{
    message: string
    pending: FileEntry[]
    destination: string
    total: number
  } | null>(null)
  const draggedPaths = computed(() => new Set(gesture.value?.entries.map((entry) => entry.path)))
  function reset() {
    gesture.value = null
    target.value = null
  }
  function start(event: DragEvent, item: FileEntry) {
    if (
      !event.dataTransfer ||
      busy.value ||
      (event.target as Element).closest('input, .row-actions') ||
      document.querySelector('dialog[open]')
    ) {
      event.preventDefault()
      return
    }
    const selection = options.selected.value.has(item.path)
      ? options.selected.value
      : new Set([item.path])
    options.selected.value = selection
    const entries = options.files.value.filter((entry) => selection.has(entry.path))
    gesture.value = {
      entries: entries.map((entry) => ({ ...entry })),
    }
    event.dataTransfer.setData(INTERNAL_DRAG, 'move')
    event.dataTransfer.effectAllowed = 'move'
  }
  function over(event: DragEvent, destination: string) {
    if (!isInternalDrag(event)) return
    event.stopPropagation()
    if (!gesture.value || busy.value || destinationError(gesture.value.entries, destination)) {
      target.value = null
      if (event.dataTransfer) event.dataTransfer.dropEffect = 'none'
      return
    }
    event.preventDefault()
    event.dataTransfer!.dropEffect = 'move'
    target.value = destination
  }
  function leave(event: DragEvent, destination: string) {
    if (
      event.relatedTarget instanceof Node &&
      (event.currentTarget as Element).contains(event.relatedTarget)
    )
      return
    if (target.value === destination) target.value = null
  }
  async function move(pending: FileEntry[], destination: string, total: number) {
    if (busy.value) return
    const signal = sessionSignal()
    busy.value = true
    failure.value = null
    const completed: string[] = []
    try {
      await relocateFiles(pending, destination, false, (path) => completed.push(path))
      if (!signal.aborted) options.done(total)
    } catch (err: any) {
      if (!signal.aborted)
        failure.value = {
          pending,
          destination,
          total,
          message:
            (total !== pending.length
              ? `已移动 ${total - pending.length} 项，剩余 ${pending.length} 项。`
              : '') + err.message,
        }
    } finally {
      if (!signal.aborted && completed.length) options.changed(completed)
      busy.value = false
    }
  }
  async function drop(event: DragEvent, destination: string) {
    if (!isInternalDrag(event)) return
    event.preventDefault()
    event.stopPropagation()
    const value = gesture.value
    const accepted = target.value === destination
    reset()
    if (!accepted || !value || busy.value) return
    await move(value.entries, destination, value.entries.length)
  }
  function retry() {
    const value = failure.value
    if (value) void move(value.pending, value.destination, value.total)
  }
  onMounted(() => window.addEventListener('dragend', reset))
  onBeforeUnmount(() => window.removeEventListener('dragend', reset))
  return { target, draggedPaths, busy, failure, start, over, leave, drop, reset, retry }
}
