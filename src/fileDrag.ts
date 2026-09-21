/** Internal drag/drop event handling adapted from Quantum v1.5.6
 * components/files/ListingItem.vue and Breadcrumbs.vue (Apache-2.0).
 * File Nest uses a local gesture token, account checks and the shared move queue.
 */
import { computed, onMounted, onBeforeUnmount, ref, watch, type Ref } from 'vue'
import type { FileEntry } from './types'
import { destinationError, relocateFiles } from './fileOperations'

export const INTERNAL_DRAG = 'application/x-file-nest-move'
export function isInternalDrag(event: DragEvent) {
  return Array.from(event.dataTransfer?.types || []).includes(INTERNAL_DRAG)
}

export function useFileDrag(options: {
  files: Ref<FileEntry[]>
  selected: Ref<Set<string>>
  account: () => string | undefined
  changed: (paths: string[]) => void
  done: (count: number) => void
}) {
  const gesture = ref<{ token: string; account: string; entries: FileEntry[] } | null>(null)
  const target = ref<string | null>(null),
    busy = ref(false)
  const failure = ref<{
    message: string
    pending: FileEntry[]
    destination: string
    account: string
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
      !options.account() ||
      busy.value ||
      (event.target as Element).closest('input, .row-actions') ||
      document.querySelector('dialog[open]')
    ) {
      event.preventDefault()
      return
    }
    if (!options.selected.value.has(item.path)) options.selected.value = new Set([item.path])
    const entries = options.files.value.filter((entry) => options.selected.value.has(entry.path))
    gesture.value = {
      token: crypto.randomUUID(),
      account: options.account()!,
      entries: entries.map((entry) => ({ ...entry })),
    }
    event.dataTransfer.setData(INTERNAL_DRAG, gesture.value.token)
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
  async function move(pending: FileEntry[], destination: string, account: string, total: number) {
    if (busy.value || options.account() !== account) return
    busy.value = true
    failure.value = null
    const completed: string[] = []
    try {
      await relocateFiles(pending, destination, false, (path) => completed.push(path))
      if (options.account() === account) options.done(total)
    } catch (err: any) {
      if (options.account() === account)
        failure.value = {
          pending,
          destination,
          account,
          total,
          message:
            (total !== pending.length
              ? `已移动 ${total - pending.length} 项，剩余 ${pending.length} 项。`
              : '') + err.message,
        }
    } finally {
      if (options.account() === account && completed.length) options.changed(completed)
      busy.value = false
    }
  }
  async function drop(event: DragEvent, destination: string) {
    if (!isInternalDrag(event)) return
    event.preventDefault()
    event.stopPropagation()
    const value = gesture.value
    reset()
    if (
      !value ||
      value.token !== event.dataTransfer?.getData(INTERNAL_DRAG) ||
      options.account() !== value.account ||
      busy.value ||
      destinationError(value.entries, destination)
    )
      return
    await move(value.entries, destination, value.account, value.entries.length)
  }
  function retry() {
    const value = failure.value
    if (value) void move(value.pending, value.destination, value.account, value.total)
  }
  watch(options.account, () => {
    reset()
    failure.value = null
  })
  onMounted(() => window.addEventListener('dragend', reset))
  onBeforeUnmount(() => window.removeEventListener('dragend', reset))
  return { target, draggedPaths, busy, failure, start, over, leave, drop, reset, retry }
}
