/**
 * Adapted from Copyparty v1.20.23 web/up2k.js (MIT, 9001).
 * Reused: deterministic chunk sizing, truncated SHA-512 identifiers, handshake
 * and missing-hash protocol. Vue task state, bounded queue, abort/retry are new.
 * See licenses/COPYPARTY-MIT.txt and THIRD_PARTY_NOTICES.md.
 */
import { hashSlice, hashWidth, parallel, rollingRate } from './uploadWorkers'
export { chunkHash } from './chunkHash'
import { reactive, markRaw, ref } from 'vue'
import { api, post, ApiError, encodePath } from './api'

export function chunkSize(filesize: number): number {
  let size = 1024 * 1024,
    step = 512 * 1024
  while (true) {
    for (let mul = 1; mul <= 2; mul++) {
      const chunks = Math.ceil(filesize / size)
      if (chunks <= 256 || (size >= 32 * 1024 * 1024 && chunks <= 4096)) return size
      size += step
      step *= mul
    }
  }
}
type Stage =
  | 'queued'
  | 'hashing'
  | 'preparing'
  | 'uploading'
  | 'verifying'
  | 'paused'
  | 'error'
  | 'done'
  | 'reselect'
export interface UploadTask {
  id: string
  name: string
  originalName: string
  size: number
  modified: number
  path: string
  stage: Stage
  loaded: number
  hashed: number
  error: string
  speed: number
  file?: File
}
// Retain the existing key so older unfinished tasks also survive this update.
const LEGACY_STORAGE = 'file-nest:pending-uploads'
let storage = LEGACY_STORAGE
export const uploads = reactive<UploadTask[]>([])
export const historyError = ref('')
export const batchIds = ref(new Set<string>())
const controllers = new Map<string, AbortController>()
let started = false
let hashing = false
let sending = 0
const prepared = new Map<string, string[]>()
const directories = new Map<string, Promise<void>>()
let saveTimer: ReturnType<typeof setTimeout> | undefined

export function restoreUploads(userId = 'owner') {
  if (started) return
  storage = userId === 'owner' ? LEGACY_STORAGE : `${LEGACY_STORAGE}:${userId}`
  started = true
  try {
    const values = JSON.parse(localStorage.getItem(storage) || '[]') as UploadTask[]
    if (!Array.isArray(values)) throw new Error('Invalid upload history')
    for (const t of values)
      if (
        t &&
        typeof t.id === 'string' &&
        typeof t.name === 'string' &&
        typeof t.originalName === 'string' &&
        typeof t.path === 'string' &&
        Number.isFinite(t.size) &&
        t.size >= 0 &&
        Number.isFinite(t.modified)
      )
        uploads.push({
          id: t.id,
          name: t.name,
          originalName: t.originalName,
          path: t.path,
          size: t.size,
          modified: t.modified,
          stage: t.stage === 'done' ? 'done' : 'reselect',
          loaded: t.stage === 'done' ? t.size : Number(t.loaded) || 0,
          hashed: Number(t.hashed) || 0,
          error: '',
          speed: 0,
        })
  } catch {
    historyError.value = '无法读取本浏览器的传输记录。'
  }
}
function persist() {
  if (started && !saveTimer) saveTimer = setTimeout(flush, 350)
}
function flush() {
  clearTimeout(saveTimer)
  saveTimer = undefined
  if (!started) return
  try {
    const completed = uploads.filter((t) => t.stage === 'done').slice(-250)
    localStorage.setItem(
      storage,
      JSON.stringify(
        uploads
          .filter((t) => t.stage !== 'done')
          .concat(completed)
          .map(({ file: _, ...task }) => task),
      ),
    )
    historyError.value = ''
  } catch {
    historyError.value = '浏览器未能保存传输记录，刷新后可能丢失。文件上传不受影响。'
  }
}
window.addEventListener('pagehide', flush)
export function addUploads(files: File[], path: string) {
  if (!uploads.some((t) => batchIds.value.has(t.id) && t.stage !== 'done'))
    batchIds.value = new Set()
  for (const file of files) {
    const relative = file.webkitRelativePath || file.name
    const directory = relative.includes('/') ? relative.slice(0, relative.lastIndexOf('/')) : ''
    const target = [path, directory].filter(Boolean).join('/')
    const existing = uploads.find(
      (t) =>
        ['reselect', 'paused', 'error'].includes(t.stage) &&
        t.originalName === file.name &&
        t.size === file.size &&
        t.modified === file.lastModified &&
        t.path === target,
    )
    const id = existing?.id || crypto.randomUUID()
    batchIds.value.add(id)
    if (existing) {
      existing.file = markRaw(file)
      existing.stage = 'queued'
      existing.error = ''
    } else
      uploads.push({
        id,
        name: file.name,
        originalName: file.name,
        size: file.size,
        modified: file.lastModified,
        path: target,
        stage: 'queued',
        loaded: 0,
        hashed: 0,
        speed: 0,
        error: '',
        file: markRaw(file),
      })
  }
  persist()
  pump()
}
export function pauseUpload(task: UploadTask) {
  prepared.delete(task.id)
  task.stage = 'paused'
  controllers.get(task.id)?.abort()
  task.speed = 0
  persist()
}
export function resumeUpload(task: UploadTask) {
  if (!task.file) {
    task.stage = 'reselect'
    return
  }
  task.stage = 'queued'
  task.error = ''
  pump()
}
export function cancelUpload(task: UploadTask) {
  pauseUpload(task)
  void api('/api/uploads/' + encodeURIComponent(task.id), { method: 'DELETE' }).catch(() => {
    historyError.value = '取消请求未送达，服务器会自动释放上传预留。'
  })
  const idx = uploads.indexOf(task)
  if (idx >= 0) uploads.splice(idx, 1)
  persist()
}
export function clearCompleted() {
  for (let i = uploads.length - 1; i >= 0; i--)
    if (uploads[i].stage === 'done') uploads.splice(i, 1)
  persist()
}
export function stopAll() {
  for (const task of uploads) if (!['done', 'reselect'].includes(task.stage)) pauseUpload(task)
}
export function resetUploads() {
  stopAll()
  flush()
  prepared.clear()
  batchIds.value.clear()
  directories.clear()
  uploads.splice(0)
  started = false
  historyError.value = ''
}
function abortCheck(signal: AbortSignal) {
  if (signal.aborted) throw new DOMException('已暂停', 'AbortError')
}
async function delay(ms: number, signal: AbortSignal) {
  abortCheck(signal)
  return new Promise<void>((resolve, reject) => {
    const abort = () => {
      clearTimeout(timer)
      reject(new DOMException('已暂停', 'AbortError'))
    }
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', abort)
      resolve()
    }, ms)
    signal.addEventListener('abort', abort, { once: true })
  })
}
async function retry<T>(fn: () => Promise<T>, signal: AbortSignal): Promise<T> {
  for (let i = 0; ; i++) {
    abortCheck(signal)
    try {
      return await fn()
    } catch (err) {
      if (
        signal.aborted ||
        i >= 4 ||
        (err instanceof ApiError && ![408, 429, 500, 502, 503, 504].includes(err.status))
      )
        throw err
      await delay(500 * 2 ** i, signal)
    }
  }
}
export function clearDirectoryCache() {
  directories.clear()
}

export async function ensureDirectory(path: string, signal?: AbortSignal) {
  let parent = ''
  for (const name of path.split('/').filter(Boolean)) {
    signal?.throwIfAborted()
    const current = [parent, name].filter(Boolean).join('/')
    let pending = directories.get(current)
    if (!pending) {
      pending = post('/api/files/mkdir', { path: parent, name, ensure: true })
      directories.set(current, pending)
    }
    try {
      await pending
    } catch (error) {
      if (directories.get(current) === pending) directories.delete(current)
      throw error
    }
    parent = current
  }
}
interface Handshake {
  hash: string[]
  wark: string
  name: string
  purl: string
}
async function prepare(task: UploadTask, signal: AbortSignal) {
  const file = task.file!,
    size = chunkSize(file.size),
    hashes: string[] = []
  task.stage = 'hashing'
  task.hashed = task.loaded = 0
  if (!crypto.subtle) throw new Error('上传需要 HTTPS 或 localhost 安全连接')
  await parallel(Math.ceil(file.size / size), hashWidth, async (index, lane) => {
    abortCheck(signal)
    const slice = file.slice(index * size, (index + 1) * size)
    hashes[index] = await hashSlice(slice, lane)
    abortCheck(signal)
    task.hashed += slice.size
  })
  abortCheck(signal)
  prepared.set(task.id, hashes)
  task.stage = 'preparing'
}

async function transfer(task: UploadTask, signal: AbortSignal, hashes: string[]) {
  const file = task.file!,
    size = chunkSize(file.size)
  await ensureDirectory(task.path, signal)
  abortCheck(signal)
  let url = '/engine/files/' + encodePath(task.path) + (task.path ? '/' : '')
  const rate = rollingRate()
  let sent = 0
  const indexes = new Map(hashes.map((hash, index) => [hash, index]))
  for (let round = 0; round < 16; round++) {
    const handshake: Handshake = await retry(
      () =>
        api<Handshake>(url, {
          method: 'POST',
          signal,
          body: JSON.stringify({
            uploadId: task.id,
            name: task.name,
            size: file.size,
            lmod: file.lastModified / 1000,
            life: 0,
            hash: hashes,
          }),
        }),
      signal,
    )
    if (
      !Array.isArray(handshake.hash) ||
      typeof handshake.name !== 'string' ||
      !handshake.purl.startsWith('/files/')
    )
      throw new Error('上传服务返回了无效握手')
    task.name = handshake.name
    persist()
    url =
      '/engine' +
      handshake.purl
        .split('/')
        .map((p) => encodeURIComponent(p))
        .join('/')
    const missing = new Set(handshake.hash)
    // Repeated chunks are sent once; server materializes all matching positions.
    const missingBytes = hashes.reduce(
      (sum, hash, idx) => sum + (missing.has(hash) ? Math.min(size, file.size - idx * size) : 0),
      0,
    )
    task.loaded = file.size - missingBytes
    if (!missing.size) {
      task.loaded = file.size
      task.stage = 'done'
      task.speed = 0
      task.file = undefined
      persist()
      window.dispatchEvent(new Event('upload-complete'))
      return
    }
    task.stage = 'uploading'
    const chunks = [...missing]
    const progress = new Map<string, number>()
    let acknowledged = task.loaded
    await parallel(chunks.length, 3, async (i) => {
      abortCheck(signal)
      const hash = chunks[i],
        index = indexes.get(hash)
      if (index === undefined) throw new Error('服务端请求了不属于此文件的数据块')
      const chunk = file.slice(index * size, (index + 1) * size)
      const update = (value: number) => {
        progress.set(hash, value)
        const inflight = [...progress.values()].reduce((a, b) => a + b, 0)
        task.speed = rate(sent + inflight)
        task.loaded = Math.min(file.size, acknowledged + inflight)
      }
      await retry(() => sendChunk(url, chunk, handshake.wark, hash, signal, update), signal)
      sent += chunk.size
      progress.delete(hash)
      acknowledged += hashes.reduce(
        (n, h, idx) => n + (h === hash ? Math.min(size, file.size - idx * size) : 0),
        0,
      )
      update(0)
      progress.delete(hash)
    })
    // Verify with the original hash list after every round; success is never inferred from bytes sent.
    task.stage = 'verifying'
    task.speed = 0
  }
  throw new Error('服务端仍有未确认的数据块，请重试续传')
}
function sendChunk(
  url: string,
  chunk: Blob,
  wark: string,
  hash: string,
  signal: AbortSignal,
  progress: (bytes: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    const abort = () => xhr.abort()
    const done = (err?: Error) => {
      signal.removeEventListener('abort', abort)
      err ? reject(err) : resolve()
    }
    xhr.open('POST', url)
    xhr.timeout = 180000
    xhr.setRequestHeader('X-File-Nest', '1')
    xhr.setRequestHeader('Content-Type', 'application/octet-stream')
    xhr.setRequestHeader('X-Up2k-Hash', hash)
    xhr.setRequestHeader('X-Up2k-Wark', wark)
    xhr.upload.onprogress = (e) => progress(e.loaded)
    xhr.onload = () =>
      done(
        xhr.status >= 200 && xhr.status < 300
          ? undefined
          : new ApiError(`数据块上传失败（${xhr.status}）`, xhr.status),
      )
    xhr.onerror = () => done(new Error('网络连接中断'))
    xhr.ontimeout = () => done(new Error('网络超时'))
    xhr.onabort = () => done(new DOMException('已暂停', 'AbortError'))
    signal.addEventListener('abort', abort, { once: true })
    if (signal.aborted) {
      done(new DOMException('已暂停', 'AbortError'))
      return
    }
    xhr.send(chunk)
  })
}
function pump() {
  const smallest = (stage: Stage) =>
    uploads
      .filter((t) => t.stage === stage && !controllers.has(t.id))
      .reduce<
        UploadTask | undefined
      >((best, task) => (!best || task.size < best.size ? task : best), undefined)

  function run(task: UploadTask, work: (signal: AbortSignal) => Promise<void>, finish: () => void) {
    const controller = new AbortController()
    controllers.set(task.id, controller)
    work(controller.signal)
      .catch((error) => {
        if (!controller.signal.aborted) {
          task.stage = 'error'
          task.error = error.message || '上传失败'
        }
      })
      .finally(() => {
        controllers.delete(task.id)
        finish()
        persist()
        pump()
      })
  }
  while (sending < 2) {
    const task = smallest('preparing')
    if (!task) break
    const hashes = prepared.get(task.id)!
    prepared.delete(task.id)
    sending++
    run(
      task,
      (signal) => transfer(task, signal, hashes),
      () => {
        sending--
      },
    )
  }
  const task = smallest('queued')
  if (task && !hashing && prepared.size < 3) {
    hashing = true
    run(
      task,
      (signal) => prepare(task, signal),
      () => {
        hashing = false
      },
    )
  } else if (!hashing && !sending && !task) clearDirectoryCache()
}
