import { chunkHash } from './chunkHash'

export const hashWidth = Math.min(4, Math.max(2, navigator.hardwareConcurrency || 2))
const workers: Worker[] = []
let useWorkers = typeof Worker !== 'undefined'

// Each lane processes one slice at a time. File bytes are read inside the worker.
export async function hashSlice(blob: Blob, lane: number): Promise<string> {
  if (useWorkers) {
    try {
      const worker = (workers[lane] ??= new Worker(new URL('./hash.worker.ts', import.meta.url), {
        type: 'module',
      }))
      return await new Promise<string>((resolve, reject) => {
        worker.onmessage = ({ data }) => (data ? resolve(data) : reject())
        worker.onerror = worker.onmessageerror = reject
        worker.postMessage(blob)
      })
    } catch {
      useWorkers = false
      workers[lane]?.terminate()
    }
  }
  return chunkHash(await blob.arrayBuffer())
}

export async function parallel(
  count: number,
  width: number,
  job: (index: number, lane: number) => Promise<void>,
) {
  let next = 0
  const results = await Promise.allSettled(
    Array.from({ length: Math.min(width, count) }, async (_, lane) => {
      while (next < count) {
        const i = next++
        try {
          await job(i, lane)
        } catch (error) {
          next = count
          throw error
        }
      }
    }),
  )
  for (const result of results) if (result.status === 'rejected') throw result.reason
}

export function rollingRate(now = () => performance.now()) {
  let samples = [{ time: now(), bytes: 0 }]
  return (bytes: number) => {
    const time = now()
    while (samples.length > 1 && samples[1].time <= time - 2500) samples.shift()
    const base = samples[0]
    if (time - samples[samples.length - 1].time >= 150) samples.push({ time, bytes })
    return Math.max(0, (bytes - base.bytes) / Math.max(0.1, (time - base.time) / 1000))
  }
}
