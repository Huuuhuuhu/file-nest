import DOMPurify from 'dompurify'
import {
  write as compatibilityWrite,
  writeText as compatibilityWriteText,
  ClipboardItem as CompatibilityItem,
} from 'clipboard-polyfill'
import type { NoteDraft } from './types'

const ALLOWED_TAGS = [
  'p',
  'br',
  'div',
  'span',
  'strong',
  'b',
  'em',
  'i',
  'u',
  's',
  'del',
  'h1',
  'h2',
  'h3',
  'h4',
  'h5',
  'h6',
  'ul',
  'ol',
  'li',
  'blockquote',
  'pre',
  'code',
  'a',
  'table',
  'thead',
  'tbody',
  'tfoot',
  'tr',
  'td',
  'th',
  'hr',
  'img',
  'mark',
  'sub',
  'sup',
]
export function cleanHTML(html: string, preview = false) {
  const safe = DOMPurify.sanitize(html, {
    ALLOWED_TAGS,
    ALLOWED_ATTR: [
      'href',
      'title',
      'src',
      'alt',
      'width',
      'height',
      'style',
      'colspan',
      'rowspan',
      'start',
    ],
    FORBID_TAGS: ['style', 'script'],
    // A card opens the note; links inside it must not be interactive descendants.
    FORBID_ATTR: preview ? ['href'] : [],
    ALLOW_DATA_ATTR: false,
  })
  const document = new DOMParser().parseFromString(safe, 'text/html')
  const styles = new Set([
    'color',
    'background-color',
    'font-weight',
    'font-style',
    'text-decoration',
    'text-align',
    'font-family',
    'font-size',
    'white-space',
    'vertical-align',
    'padding-left',
  ])
  for (const node of document.querySelectorAll<HTMLElement>('[style]')) {
    const keep: string[] = []
    for (const key of Array.from(node.style))
      if (
        styles.has(key) &&
        !/url\s*\(|expression|var\s*\(/i.test(node.style.getPropertyValue(key))
      )
        keep.push(`${key}:${node.style.getPropertyValue(key)}`)
    node.setAttribute('style', keep.join(';'))
  }
  if (preview) {
    for (const img of document.querySelectorAll('img')) {
      img.loading = 'lazy'
      img.decoding = 'async'
    }
  }
  return document.body.innerHTML
}
function dataURL(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(reader.result as string)
    reader.onerror = () => reject(new Error('图片读取失败'))
    reader.readAsDataURL(blob)
  })
}
async function boundedImage(response: Response, limit: number): Promise<Blob> {
  if (!response.ok || !response.body || Number(response.headers.get('content-length') || 0) > limit)
    throw new Error('图片读取失败或超过大小限制')
  const reader = response.body.getReader(),
    chunks: BlobPart[] = []
  let size = 0
  try {
    while (true) {
      const { value, done } = await reader.read()
      if (done) break
      size += value.byteLength
      if (size > limit) {
        await reader.cancel()
        throw new Error('图片超过大小限制')
      }
      chunks.push(value as BlobPart)
    }
  } finally {
    reader.releaseLock()
  }
  return new Blob(chunks, { type: (response.headers.get('content-type') || '').split(';')[0] })
}
export async function persistImages(
  html: string,
  images: File[] = [],
): Promise<{ html: string; missing: number }> {
  const document = new DOMParser().parseFromString(cleanHTML(html), 'text/html')
  let missing = 0,
    total = 0,
    imageIndex = 0
  const hasHTMLImages = !!document.querySelector('img')
  for (const img of document.querySelectorAll('img')) {
    const src = img.getAttribute('src') || ''
    if (src.startsWith('/api/notes/')) continue
    try {
      let blob: Blob
      if (images[imageIndex] && (!src || src.startsWith('file:') || src.startsWith('blob:')))
        blob = images[imageIndex++]
      else {
        const url = new URL(src, location.href)
        if (!['https:', 'http:', 'blob:', 'data:'].includes(url.protocol))
          throw new Error('unsupported')
        const r = await fetch(url, {
          credentials: url.origin === location.origin ? 'same-origin' : 'omit',
          signal: AbortSignal.timeout(10000),
        })
        blob = await boundedImage(r, 12 * 1024 * 1024 - total)
      }
      total += blob.size
      if (total > 12 * 1024 * 1024 || !/^image\/(png|jpeg|gif|webp)$/.test(blob.type))
        throw new Error('unsupported image')
      img.src = await dataURL(blob)
    } catch {
      missing++
      const label = document.createElement('span')
      label.textContent = `[图片未取得${img.alt ? '：' + img.alt : ''}]`
      img.replaceWith(label)
    }
  }
  if (!hasHTMLImages)
    for (; imageIndex < images.length; imageIndex++) {
      const image = images[imageIndex]
      total += image.size
      if (total > 12 * 1024 * 1024 || !/^image\/(png|jpeg|gif|webp)$/.test(image.type)) {
        missing++
        const label = document.createElement('span')
        label.textContent = '[图片未取得]'
        document.body.append(label)
        continue
      }
      const img = document.createElement('img')
      img.src = await dataURL(image)
      document.body.append(img)
    }
  return { html: document.body.innerHTML, missing }
}
export function clipboardDraft(data: DataTransfer): {
  kind: 'plain' | 'rich'
  text: string
  html: string
  images: File[]
} {
  const text = data.getData('text/plain'),
    html = data.getData('text/html')
  const images = Array.from(data.files || []).filter((f) => f.type.startsWith('image/'))
  // No Markdown parser or input rule. Literal Markdown remains literal even inside code HTML.
  return { kind: html || images.length ? 'rich' : 'plain', text, html: cleanHTML(html), images }
}
export async function copyText(value: Pick<NoteDraft, 'kind' | 'text' | 'html'>): Promise<void> {
  if (value.kind === 'plain') {
    try {
      if (navigator.clipboard) await navigator.clipboard.writeText(value.text)
      else await compatibilityWriteText(value.text)
    } catch {
      throw new Error('浏览器未允许复制，请选中正文后复制')
    }
    return
  }
  // Promises are constructed within the click handler, preserving Safari user activation.
  const html = (async () => {
    const doc = new DOMParser().parseFromString(cleanHTML(value.html), 'text/html')
    for (const img of doc.querySelectorAll('img')) {
      if (img.src.startsWith('data:')) continue
      const url = new URL(img.src, location.href)
      if (url.origin !== location.origin) throw new Error('图片未保存，无法完整复制')
      const r = await fetch(url, { credentials: 'same-origin' })
      if (!r.ok) throw new Error('图片读取失败，未复制不完整的内容')
      img.src = await dataURL(await r.blob())
    }
    return new Blob([doc.body.innerHTML], { type: 'text/html' })
  })()
  const plain = new Blob([value.text], { type: 'text/plain' })
  try {
    if (
      navigator.clipboard &&
      typeof ClipboardItem !== 'undefined' &&
      (!ClipboardItem.supports || ClipboardItem.supports('text/html'))
    ) {
      await navigator.clipboard.write([
        new ClipboardItem({ 'text/html': html, 'text/plain': plain }),
      ])
    } else {
      // Reuse the established copy-event fallback on browser ports lacking async HTML writes.
      await compatibilityWrite([
        new CompatibilityItem({ 'text/html': await html, 'text/plain': plain }),
      ])
    }
  } catch {
    throw new Error('浏览器未允许富文本复制，请选中正文后手动复制')
  }
}
