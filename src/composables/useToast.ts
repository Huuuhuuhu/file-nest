import { onBeforeUnmount, ref } from 'vue'

export function useToast() {
  const toast = ref('')
  let timer: ReturnType<typeof setTimeout>
  function notify(message: string) {
    toast.value = message
    clearTimeout(timer)
    timer = setTimeout(() => {
      toast.value = ''
    }, 3500)
  }
  onBeforeUnmount(() => clearTimeout(timer))
  return { toast, notify }
}
