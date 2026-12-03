import { afterEach, expect, it, vi } from 'vitest'
import { File as NodeFile, Blob as NodeBlob } from 'node:buffer'
import { webcrypto } from 'node:crypto'

afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.resetModules()
  localStorage.clear()
})

it('bounds parallel lanes and measures recent bytes rather than lifetime throughput', async () => {
  const { parallel, rollingRate } = await import('../../src/uploadWorkers')
  let active = 0,
    maximum = 0
  await parallel(9, 3, async () => {
    maximum = Math.max(maximum, ++active)
    await Promise.resolve()
    active--
  })
  expect(maximum).toBe(3)
  let now = 0
  const speed = rollingRate(() => now)
  for (let i = 1; i <= 5; i++) {
    now = i * 1000
    speed(i * 100)
  }
  now = 6000
  expect(speed(600)).toBe(100)
  for (let i = 7; i <= 10; i++) {
    now = i * 1000
    speed(600)
  }
  expect(speed(600)).toBe(0)
})

it('hashes slices in a reused worker and falls back after a worker failure', async () => {
  vi.stubGlobal('crypto', webcrypto)
  let instances = 0,
    broken = false
  class FakeWorker {
    onmessage!: (message: { data: string | null }) => void
    constructor() {
      instances++
    }
    postMessage() {
      this.onmessage({ data: broken ? null : 'worker-hash' })
    }
    terminate() {}
  }
  vi.stubGlobal('Worker', FakeWorker)
  const { hashSlice } = await import('../../src/uploadWorkers')
  const slice = new NodeBlob(['sample']) as unknown as Blob
  expect(await hashSlice(slice, 0)).toBe('worker-hash')
  expect(await hashSlice(slice, 0)).toBe('worker-hash')
  expect(instances).toBe(1)
  broken = true
  const { chunkHash } = await import('../../src/chunkHash')
  expect(await hashSlice(slice, 0)).toBe(await chunkHash(await slice.arrayBuffer()))
})

it('pipelines two files, sends bounded parallel chunks and ensures each directory once', async () => {
  vi.stubGlobal('crypto', webcrypto)
  vi.stubGlobal('Worker', undefined)
  const directories: string[] = []
  let peak = 0,
    inflight = 0
  const rounds = new Map<string, number>()
  const names: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, options: RequestInit) => {
      const payload = JSON.parse(options.body as string)
      if (url.includes('/mkdir')) {
        expect(payload.ensure).toBe(true)
        directories.push(payload.name)
        return new Response('{}')
      }
      const hits = rounds.get(payload.uploadId) || 0
      if (!hits) names.push(payload.name)
      rounds.set(payload.uploadId, hits + 1)
      return Response.json({
        name: payload.name,
        wark: payload.uploadId,
        hash: hits ? [] : payload.hash,
        purl: '/files/parent/child/',
      })
    }),
  )
  class Xhr {
    upload = {}
    status = 200
    onload!: () => void
    open() {}
    setRequestHeader() {}
    send() {
      peak = Math.max(peak, ++inflight)
      setTimeout(() => {
        inflight--
        this.onload()
      }, 50)
    }
  }
  vi.stubGlobal('XMLHttpRequest', Xhr)
  const { addUploads, uploads, restoreUploads, resetUploads } = await import('../../src/up2k')
  restoreUploads('transfer-test')
  const file = (name: string, chunks: number) =>
    new NodeFile(
      Array.from({ length: chunks }, (_, i) => Buffer.alloc(1048576, i)),
      name,
    ) as unknown as File
  addUploads([file('large', 6), file('small', 4)], 'parent/child')
  await vi.waitFor(() => expect(uploads.every((t) => t.stage === 'done')).toBe(true), {
    timeout: 10000,
  })
  expect(names[0]).toBe('small')
  expect(directories).toEqual(['parent', 'child'])
  expect(peak).toBeGreaterThanOrEqual(3)
  expect(peak).toBeLessThanOrEqual(6)
  resetUploads()
})

it('formats quota decimals without byte-rounding noise', async () => {
  const { quotaInGB } = await import('../../src/format')
  expect(quotaInGB(Math.round(0.1 * 1024 ** 3))).toBe('0.1')
  expect(quotaInGB(2 ** 62)).toBe('4294967296')
  expect(Math.round(Number(quotaInGB(1)) * 1024 ** 3)).toBe(1)
})
