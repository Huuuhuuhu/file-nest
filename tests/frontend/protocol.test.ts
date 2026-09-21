import { describe, it, expect, vi } from 'vitest'
import { webcrypto, createHash } from 'node:crypto'
import { chunkSize, chunkHash } from '../../src/up2k'
import { cleanHTML, clipboardDraft, copyText, persistImages } from '../../src/clipboard'

describe('Copyparty protocol compatibility', () => {
  it.each([
    [0, 1],
    [268435456, 1],
    [268435457, 1.5],
    [402653184, 1.5],
    [402653185, 2],
    [536870913, 3],
    [1073741825, 6],
    [137438953472, 32],
    [137438953473, 48],
  ])('chunk size for %i bytes', (bytes, mib) => expect(chunkSize(bytes)).toBe(mib * 1048576))
  it('uses the exact 33-byte SHA-512 base64url identifier', async () => {
    vi.stubGlobal('crypto', webcrypto)
    const bytes = new TextEncoder().encode('中文 Aa:Test-XX\n')
    expect(await chunkHash(bytes.buffer)).toBe(
      createHash('sha512').update(bytes).digest().subarray(0, 33).toString('base64url'),
    )
    vi.unstubAllGlobals()
  })
})
describe('clipboard formats', () => {
  function data(text: string, html = '') {
    return {
      getData: (type: string) => (type === 'text/html' ? html : text),
      files: [],
    } as unknown as DataTransfer
  }
  it('keeps Markdown, whitespace, code and casing exactly', () => {
    const source = '## Aa:Title\r\n\t- item  \n```ts\nconst X = 1\n```\n'
    expect(clipboardDraft(data(source))).toEqual({
      kind: 'plain',
      text: source,
      html: '',
      images: [],
    })
  })
  it('retains semantic HTML with a plain-text companion', () => {
    const value = clipboardDraft(
      data(
        'Title\nBold\nA\tB',
        '<h2>Title</h2><p><strong>Bold</strong></p><table><tr><td>A</td><td>B</td></tr></table>',
      ),
    )
    expect(value.kind).toBe('rich')
    expect(value.html).toContain('<strong>Bold</strong>')
    expect(value.html).toContain('<table>')
  })
  it('does not interpret syntax-highlighted Markdown as rendered headings', () => {
    const value = clipboardDraft(
      data('## Title', '<pre><span style="color:#aa0000">##</span> Title</pre>'),
    )
    expect(value.html).toContain('##')
    expect(value.html).not.toContain('<h2>')
  })
  it('removes scripts, handlers, tracking style, unsafe URL and custom data', () => {
    const safe = cleanHTML(
      '<p style="color:red;position:fixed;background-image:url(https://evil.invalid/a)">x</p><script>alert(1)</script><a href="javascript:alert(1)">link</a><img src="x" onerror="alert(1)" data-thing="bad">',
    )
    expect(safe).toContain('color:red')
    for (const bad of [
      '<script',
      'onerror',
      'javascript:',
      'position',
      'background-image',
      'data-thing',
    ])
      expect(safe).not.toContain(bad)
  })
  it('plain copy uses the literal source', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined)
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true })
    await copyText({ kind: 'plain', text: '## Aa\n\t  ', html: '' })
    expect(writeText).toHaveBeenCalledWith('## Aa\n\t  ')
  })
  it('card previews preserve formatting without nesting active links in a button', () => {
    const html =
      '<h2>Title</h2><p><strong>Bold</strong> <a href="https://example.com/">link</a></p>'
    const preview = cleanHTML(html, true)
    expect(preview).toContain('<h2>Title</h2>')
    expect(preview).toContain('<strong>Bold</strong>')
    expect(preview).not.toContain('href=')
    expect(cleanHTML(html)).toContain('href="https://example.com/"')
  })
  it('retains clipboard image files alongside a plain-text companion', async () => {
    const png = Uint8Array.from(
      atob(
        'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l9sAAAAASUVORK5CYII=',
      ),
      (c) => c.charCodeAt(0),
    )
    const value = await persistImages('<p>图片说明</p>', [
      new File([png], 'image.png', { type: 'image/png' }),
    ])
    expect(value.missing).toBe(0)
    expect(value.html).toContain('图片说明')
    expect(value.html).toContain('data:image/png;base64,')
    const unsupported = await persistImages('', [
      new File(['<svg/>'], 'image.svg', { type: 'image/svg+xml' }),
    ])
    expect(unsupported.missing).toBe(1)
    expect(unsupported.html).toContain('图片未取得')
  })
})
