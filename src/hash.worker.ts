import { chunkHash } from './chunkHash'

self.onmessage = async ({ data }: MessageEvent<Blob>) => {
  try {
    self.postMessage(await chunkHash(await data.arrayBuffer()))
  } catch {
    self.postMessage(null)
  }
}
