import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch, type Ref } from 'vue'
import type { FileEntry } from '../types'

export function useFileWindow(
  items: Ref<FileEntry[]>,
  grid: Ref<boolean>,
  directory: Ref<string>,
  loading: Ref<boolean>,
  positions: Map<string, number>,
) {
  const container = ref<HTMLElement>()
  const offset = ref(0),
    height = ref(window.innerHeight),
    columns = ref(1),
    stride = ref(78),
    gap = ref(0)
  let frame = 0,
    observer: ResizeObserver | undefined,
    restoring = true
  function measure() {
    frame = 0
    const el = container.value
    if (!el) return
    const row = el.querySelector<HTMLElement>('.file-row')
    const style = getComputedStyle(el)
    gap.value = grid.value ? parseFloat(style.rowGap) || 0 : 0
    columns.value = grid.value ? Math.max(1, style.gridTemplateColumns.split(' ').length) : 1
    stride.value = Math.max(1, (row?.getBoundingClientRect().height || 78) + gap.value)
    height.value = innerHeight
    const header = el.querySelector('.file-table-head')?.getBoundingClientRect().height || 0
    offset.value = Math.max(0, -el.getBoundingClientRect().top - header)
  }
  function schedule() {
    if (!frame) frame = requestAnimationFrame(measure)
  }
  const range = computed(() => {
    if (items.value.length < 200) return { start: 0, end: items.value.length }
    const row = Math.floor(offset.value / stride.value)
    const start = Math.min(
      Math.max(0, row - 6) * columns.value,
      Math.max(0, items.value.length - columns.value),
    )
    return {
      start,
      end: Math.min(
        items.value.length,
        (row + Math.ceil(height.value / stride.value) + 7) * columns.value,
      ),
    }
  })
  const visible = computed(() => items.value.slice(range.value.start, range.value.end))
  const space = (count: number) =>
    Math.max(0, Math.ceil(count / columns.value) * stride.value - gap.value)
  const before = computed(() => space(range.value.start))
  const after = computed(() => space(items.value.length - range.value.end))
  async function restore() {
    if (!restoring || loading.value) return
    await nextTick()
    if (loading.value || !restoring) return
    restoring = false
    measure()
    window.scrollTo(0, positions.get(directory.value) || 0)
    measure()
  }
  watch(
    directory,
    (next, prev) => {
      positions.set(prev, window.scrollY)
      restoring = true
      offset.value = 0
      void restore()
    },
    { flush: 'sync' },
  )
  watch(
    loading,
    () => {
      void restore()
    },
    { flush: 'post' },
  )
  watch(
    container,
    (el, old) => {
      if (old) observer?.unobserve(old)
      if (el) observer?.observe(el)
      schedule()
    },
    { flush: 'post' },
  )
  watch(grid, schedule, { flush: 'post' })
  onMounted(() => {
    observer = new ResizeObserver(schedule)
    if (container.value) observer.observe(container.value)
    window.addEventListener('scroll', schedule, { passive: true })
    window.addEventListener('resize', schedule)
    void restore()
  })
  onBeforeUnmount(() => {
    positions.set(directory.value, window.scrollY)
    window.removeEventListener('scroll', schedule)
    window.removeEventListener('resize', schedule)
    observer?.disconnect()
    cancelAnimationFrame(frame)
  })
  return { container, visible, before, after }
}
