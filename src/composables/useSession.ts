import { onBeforeUnmount, onMounted } from 'vue'

let lifetime = new AbortController()
export function sessionSignal() {
  return lifetime.signal
}
export function endSession() {
  lifetime.abort()
  lifetime = new AbortController()
}

const channelName = 'file-nest-auth'
export function useSession(sync: () => void) {
  let channel: BroadcastChannel | undefined
  function storage(event: StorageEvent) {
    if (event.key === channelName) sync()
  }
  function publish() {
    if (channel) channel.postMessage('changed')
    else {
      try {
        localStorage.setItem(channelName, crypto.randomUUID())
      } catch {}
    }
  }
  onMounted(() => {
    if (typeof BroadcastChannel !== 'undefined') {
      channel = new BroadcastChannel(channelName)
      channel.onmessage = sync
    }
    window.addEventListener('storage', storage)
  })
  onBeforeUnmount(() => {
    channel?.close()
    window.removeEventListener('storage', storage)
  })
  return publish
}
