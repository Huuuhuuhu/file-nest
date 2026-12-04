import { test, expect, type BrowserContext, type Locator } from '@playwright/test'
import { randomFillSync } from 'node:crypto'
import { readFileSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
const PASSWORD = 'Browser-Test_Aa:9m-Qz'
const headers = { 'X-File-Nest': '1' }
let loginCookies: Awaited<ReturnType<BrowserContext['cookies']>> = []

test.beforeAll(async ({ request }) => {
  const status = await request.get('/api/status')
  if (!(await status.json()).initialized) {
    const setup = await request.post('/api/setup', { headers, data: { password: PASSWORD } })
    expect(setup.status()).toBe(200)
  } else {
    const login = await request.post('/api/login', { headers, data: { password: PASSWORD } })
    expect(login.status()).toBe(200)
  }
  // Reuse a session within each worker rather than rate-limiting our own test run.
  loginCookies = (await request.storageState()).cookies
})
test.beforeEach(async ({ page, context }) => {
  await context.addCookies(loginCookies)
  await page.goto('/')
  await expect(page.locator('.app-shell')).toBeVisible()
})

async function checkSampleVideo(dialog: Locator, browserName: string) {
  const video = dialog.locator('video')
  const state = () =>
    video.evaluate((v: HTMLVideoElement) =>
      v.error ? 'failed' : Number.isFinite(v.duration) ? 'ready' : 'loading',
    )
  await expect.poll(state).not.toBe('loading')
  if ((await state()) === 'failed') {
    // The native H.264 decoder is optional in the Windows WebKit test port.
    expect([process.platform, browserName]).toEqual(['win32', 'webkit'])
    await expect(dialog.getByRole('link', { name: '下载原文件' })).toBeVisible()
    return false
  }
  expect(await video.evaluate((v: HTMLVideoElement) => v.duration)).toBe(4)
  return true
}

test('shows embedded Chinese subtitles by default and keeps cues in sync after seeking', async ({
  page,
  browserName,
}) => {
  test.skip(
    ['ffprobe', 'ffmpeg'].some(
      (tool) => spawnSync(tool, ['-version'], { stdio: 'ignore' }).status !== 0,
    ),
    'Requires the optional Matroska subtitle tools',
  )
  const name = `字幕 #${browserName}-${Date.now()}.mkv`
  const requests: string[] = []
  page.on('request', (req) => {
    const query = new URL(req.url()).searchParams
    if (query.has('subtitles')) requests.push(query.get('subtitles')!)
  })
  await page.getByLabel('上传文件选择器').setInputFiles({
    name,
    mimeType: 'video/x-matroska',
    buffer: readFileSync('tests/fixtures/captions.mkv'),
  })
  const play = page.getByRole('button', { name: '播放 ' + name, exact: true })
  await expect(play).toBeVisible()
  expect(requests).toEqual([])
  await play.click()
  const video = page.locator('dialog video')
  await expect(video.locator('track[default]')).toHaveAttribute('label', '简体中文')
  await expect
    .poll(() => video.evaluate((v: HTMLVideoElement) => !!v.error || v.readyState >= 1))
    .toBe(true)
  if (await video.evaluate((v: HTMLVideoElement) => !!v.error)) {
    expect(browserName).toBe('webkit')
    await expect(page.getByRole('link', { name: '下载原文件' })).toBeVisible()
    return
  }
  await video.evaluate((v: HTMLVideoElement) => {
    v.pause()
    v.currentTime = 0.8
  })
  const caption = () =>
    video.evaluate((v: HTMLVideoElement) => {
      const showing = Array.from(v.textTracks).find((t) => t.mode === 'showing')
      return (showing?.activeCues?.[0] as VTTCue | undefined)?.text
    })
  await expect.poll(caption).toBe('第一句字幕')
  expect(requests).toContain('2')
  expect(requests).not.toContain('1')
  await video.evaluate((v: HTMLVideoElement) => {
    v.currentTime = 2.7
  })
  await expect.poll(caption).toBe('拖动后的字幕')
  if (browserName === 'chromium') {
    // activeCues can be populated even when the native renderer paints no captions.
    const box = (await video.boundingBox())!
    const clip = {
      x: Math.ceil(box.x + box.width * 0.2),
      y: Math.ceil(box.y + box.height * 0.55),
      width: Math.floor(box.width * 0.6),
      height: Math.floor(box.height * 0.44),
    }
    await page.mouse.move(0, 0)
    const frame = () => page.screenshot({ clip, animations: 'disabled' })
    const visible = await frame()
    await video.evaluate((v: HTMLVideoElement) => {
      Array.from(v.textTracks).find((t) => t.mode === 'showing')!.mode = 'hidden'
    })
    await expect.poll(async () => (await frame()).equals(visible)).toBe(false)
  }
  await video.evaluate((v: HTMLVideoElement) => {
    for (const track of Array.from(v.textTracks))
      track.mode = track.language === 'en' ? 'showing' : 'disabled'
  })
  await expect.poll(caption).toBe('Second cue')
  await video.evaluate((v: HTMLVideoElement) => {
    for (const track of Array.from(v.textTracks)) track.mode = 'disabled'
  })
  expect(await caption()).toBeUndefined()
})

test('opens and seeks a video on demand, including from a share', async ({
  page,
  browserName,
  browser,
}) => {
  test.setTimeout(90000)
  const name = `片段 #1-${browserName}-${Date.now()}.mp4`
  const sample = readFileSync('tests/fixtures/playback.mp4')
  const requests: string[] = []
  page.on('request', (r) => {
    if (new URL(r.url()).searchParams.has('play')) requests.push(r.url())
  })
  await page.getByLabel('上传文件选择器').setInputFiles({
    name,
    mimeType: 'video/mp4',
    buffer: sample,
  })
  await page.getByRole('button', { name: '查看传输记录' }).click()
  const task = page.locator('.transfer-item').filter({ hasText: name })
  await expect(task).toContainText('上传完成')
  await task.getByRole('button', { name: '打开所在文件夹' }).click()
  const open = page.getByRole('button', { name: '播放 ' + name, exact: true })
  await expect(open).toBeVisible()
  expect(requests).toHaveLength(0)
  await open.focus()
  await open.press('Enter')
  const dialog = page.getByRole('dialog', { name, exact: true })
  const video = dialog.locator('video')
  await expect(video).toHaveAttribute('playsinline', '')
  if (await checkSampleVideo(dialog, browserName)) {
    if (browserName === 'chromium')
      expect(await video.evaluate((v: HTMLVideoElement) => v.videoWidth)).toBe(112)
    await video.evaluate((v: HTMLVideoElement) => {
      v.pause()
      v.currentTime = 2
    })
    await expect
      .poll(() => video.evaluate((v: HTMLVideoElement) => !v.seeking && v.currentTime))
      .toBe(2)
    await video.evaluate((v: HTMLVideoElement) => v.play())
    await expect
      .poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime))
      .toBeGreaterThan(2)
  }
  const element = await video.elementHandle()
  await dialog.getByRole('button', { name: '关闭' }).click()
  expect(await element!.evaluate((v: HTMLVideoElement) => v.paused && !v.hasAttribute('src'))).toBe(
    true,
  )
  await expect(open).toBeFocused()
  if (browserName === 'chromium') expect(requests.length).toBeGreaterThan(0)

  const share = await page.request.post('/api/shares', {
    headers,
    data: { kind: 'files', paths: [name] },
  })
  const id = (await share.json()).id
  const guest = await browser.newContext({ viewport: page.viewportSize() })
  try {
    const sharedPage = await guest.newPage()
    await sharedPage.goto(new URL('/s/' + id, page.url()).href)
    await sharedPage.bringToFront()
    const sharedOpen = sharedPage.getByRole('button', { name: '播放 ' + name })
    const extraInset = await sharedOpen.evaluate((button) => {
      const row = button.closest('.public-file')!
      const iconLeft = button.querySelector('.file-icon')!.getBoundingClientRect().left
      return (
        iconLeft - row.getBoundingClientRect().left - parseFloat(getComputedStyle(row).paddingLeft)
      )
    })
    expect(Math.abs(extraInset)).toBeLessThan(1)
    await sharedOpen.click()
    const shared = sharedPage.getByRole('dialog', { name, exact: true })
    await expect(shared.locator('video')).toHaveAttribute(
      'src',
      '/shared/' + id + '/' + encodeURIComponent(name) + '?play',
    )
    await checkSampleVideo(shared, browserName)
  } finally {
    await guest.close()
    await page.request.delete('/api/shares/' + id, { headers })
  }
})

test('offers the original download when an audio file cannot be decoded', async ({
  page,
  browserName,
}) => {
  const name = `损坏的录音-${browserName}.mp3`
  await page.getByLabel('上传文件选择器').setInputFiles({
    name,
    mimeType: 'audio/mpeg',
    buffer: Buffer.from('invalid audio'),
  })
  await page.getByRole('button', { name: '查看传输记录' }).click()
  const task = page.locator('.transfer-item').filter({ hasText: name })
  await expect(task).toContainText('上传完成')
  await task.getByRole('button', { name: '打开所在文件夹' }).click()
  await page.getByRole('button', { name: '播放 ' + name }).click()
  const dialog = page.getByRole('dialog', { name, exact: true })
  await expect(dialog.locator('audio')).toHaveCount(1)
  const original = dialog.getByRole('link', { name: '下载原文件' })
  await expect(original).toBeVisible()
  const downloaded = page.waitForEvent('download')
  await original.click()
  expect((await downloaded).suggestedFilename()).toBe(name)
})

test('duplicate uploads retain numbered copies and show handshake preparation', async ({
  page,
  browserName,
}) => {
  const stem = `duplicate-${browserName}-${Date.now()}`
  const file = {
    name: `${stem}.txt`,
    mimeType: 'text/plain',
    buffer: Buffer.from('repeat the same content'),
  }
  let release!: () => void
  const gate = new Promise<void>((resolve) => {
    release = resolve
  })
  let held = false
  await page.route('**/engine/files/**', async (route) => {
    if (!held && route.request().headers()['content-type']?.includes('application/json')) {
      held = true
      await gate
    }
    await route.continue()
  })
  await page.getByLabel('上传文件选择器').setInputFiles(file)
  await page.getByRole('button', { name: '查看传输记录' }).click()
  const first = page.locator('.transfer-item').filter({ hasText: `${stem}.txt` })
  await expect(first).toContainText('准备上传')
  release()
  await expect(first).toContainText('上传完成')
  await first.getByRole('button', { name: '打开所在文件夹' }).click()
  await page.getByLabel('上传文件选择器').setInputFiles(file)
  await page.getByRole('button', { name: '查看传输记录' }).click()
  const second = page.locator('.transfer-item').filter({ hasText: `${stem} (1).txt` })
  await expect(second).toContainText('上传完成')
  await second.getByRole('button', { name: '打开所在文件夹' }).click()
  await expect(page.getByRole('button', { name: `${stem}.txt`, exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: `${stem} (1).txt`, exact: true })).toBeVisible()
})

test('uploads, pauses, resumes, downloads, and shares through the real engine', async ({
  page,
  browserName,
}) => {
  const name = `上传-${browserName}-${Date.now()}.txt`
  // Copyparty deduplicates identical contents even under a different filename.
  // Each browser needs fresh bytes so pause/resume exercises a real upload.
  const contents = randomFillSync(Buffer.alloc(4 * 1048576 + 7))
  let delayed = false,
    releaseChunk!: () => void
  const chunkGate = new Promise<void>((resolve) => {
    releaseChunk = resolve
  })
  await page.route('**/engine/files/**', async (route) => {
    // Hold the first request until pause is observed. A fixed sleep races fast
    // uploads and WebKit's actionability checks on busy Windows hosts.
    if (route.request().headers()['x-up2k-hash'] && !delayed) {
      delayed = true
      await chunkGate
    }
    try {
      await route.continue()
    } catch {}
  })
  await page
    .getByLabel('上传文件选择器')
    .setInputFiles({ name, mimeType: 'text/plain', buffer: contents })
  await page.getByRole('button', { name: '查看传输记录' }).click()
  const task = page.locator('.transfer-item').filter({ hasText: name })
  await expect(task).toBeVisible()
  await task.getByRole('button', { name: '暂停上传' }).click()
  await expect(task).toContainText('已暂停')
  releaseChunk()
  await task.getByRole('button', { name: '继续上传' }).click()
  await expect(task).toContainText('上传完成', { timeout: 30000 })
  await page.reload()
  await expect(task).toContainText('上传完成')
  await expect(task.getByRole('button', { name: '重新选择文件' })).toHaveCount(0)
  await task.getByRole('button', { name: '打开所在文件夹' }).click()
  const row = page.locator('.file-row').filter({ hasText: name })
  await expect(row).toBeVisible()
  const response = await page.request.get('/engine/files/' + encodeURIComponent(name) + '?dl')
  expect(await response.body()).toEqual(contents)
  const downloadEvent = page.waitForEvent('download')
  await row.getByRole('button', { name: '下载 ' + name, exact: true }).click()
  expect((await downloadEvent).suggestedFilename()).toBe(name)
  await row.getByRole('button', { name: '分享 ' + name, exact: true }).click()
  await page.getByRole('button', { name: '创建分享链接' }).click()
  const link = await page.getByLabel('分享链接', { exact: true }).inputValue()
  const direct = await page.getByLabel('直接下载链接').inputValue()
  const anonymous = await page.context().browser()!.newContext()
  const publicPage = await anonymous.newPage()
  await publicPage.goto(link)
  await expect(publicPage.getByRole('heading', { name, exact: true })).toBeVisible()
  expect(await (await anonymous.request.get(direct)).body()).toEqual(contents)
  expect((await anonymous.request.get('http://127.0.0.1:8766/api/files')).status()).toBe(401)
  await anonymous.close()
  await page.getByRole('button', { name: '完成', exact: true }).click()
  await page.screenshot({ path: `test-results/files-${browserName}.png`, fullPage: true })
  await page.goto('/?tab=transfers')
  await expect(task).toContainText('上传完成')
  await page.getByRole('button', { name: '清除已完成', exact: true }).click()
  await page.reload()
  await expect(task).toHaveCount(0)
  expect(
    await (await page.request.get('/engine/files/' + encodeURIComponent(name) + '?dl')).body(),
  ).toEqual(contents)
})

test('Chinese TXT downloads keep their type and name on private and public pages', async ({
  page,
  browserName,
}) => {
  const name = `小说 100% ${browserName}-${Date.now()}.txt`
  const contents = Buffer.from('第一章\r\n保持原始正文和换行。\n', 'utf8')
  await page
    .getByLabel('上传文件选择器')
    .setInputFiles({ name, mimeType: 'text/plain', buffer: contents })
  await page.getByRole('button', { name: '查看传输记录' }).click()
  const task = page.locator('.transfer-item').filter({ hasText: name })
  await expect(task).toContainText('上传完成')
  await task.getByRole('button', { name: '打开所在文件夹' }).click()
  const row = page.locator('.file-row').filter({ hasText: name })
  const response = await page.request.get('/engine/files/' + encodeURIComponent(name) + '?dl')
  expect(response.headers()['content-type']).toBe('text/plain')
  expect(await response.body()).toEqual(contents)
  const privateDownload = page.waitForEvent('download')
  await row.getByRole('button', { name: '下载 ' + name, exact: true }).click()
  expect((await privateDownload).suggestedFilename()).toBe(name)
  await row.getByRole('button', { name: '分享 ' + name, exact: true }).click()
  await page.getByRole('button', { name: '创建分享链接' }).click()
  const link = await page.getByLabel('分享链接', { exact: true }).inputValue()
  const direct = await page.getByLabel('直接下载链接').inputValue()
  const anonymous = await page.context().browser()!.newContext()
  try {
    const shared = await anonymous.request.get(direct)
    expect(shared.headers()['content-type']).toBe('text/plain')
    expect(shared.headers()['x-content-type-options']).toBe('nosniff')
    expect(await shared.body()).toEqual(contents)
    const publicPage = await anonymous.newPage()
    await publicPage.goto(link)
    await expect(publicPage.getByRole('heading', { name, exact: true })).toBeVisible()
    const publicDownload = publicPage.waitForEvent('download')
    await publicPage.getByRole('button', { name: '下载 ' + name, exact: true }).click()
    expect((await publicDownload).suggestedFilename()).toBe(name)
  } finally {
    await anonymous.close()
  }
})

test('literal Markdown and rich HTML survive save/reopen; images stay private', async ({
  page,
  browserName,
}) => {
  await page.goto('/?tab=texts')
  await page.getByRole('button', { name: '新建文本', exact: true }).first().click()
  await expect(page.getByRole('toolbar', { name: '文字格式' })).toBeVisible()
  await expect(page.getByRole('button', { name: '使用格式编辑' })).toHaveCount(0)
  const source = `## Aa:Title-${browserName}\r\n\n\t- 原文  \n\`\`\`ts\nconst X = 1\n\`\`\`\n<literal>`
  await expect(page.getByLabel('文本标题')).toHaveCount(0)
  await page.getByLabel('文本正文').evaluate((el, source) => {
    const data = new DataTransfer()
    data.setData('text/plain', source)
    const event = new ClipboardEvent('paste', {
      clipboardData: data,
      bubbles: true,
      cancelable: true,
    })
    el.dispatchEvent(event)
  }, source)
  await expect(page.locator('.rich-editor')).toContainText('## Aa:Title')
  await expect(page.locator('.rich-editor h2')).toHaveCount(0)
  const plainSaved = page.waitForResponse(
    (r) => r.url().endsWith('/api/notes') && r.request().method() === 'POST' && r.status() === 201,
  )
  await page.getByRole('button', { name: '保存文本' }).click()
  const plainNote = await (await plainSaved).json()
  expect(plainNote).not.toHaveProperty('title')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByRole('status')).toHaveText('已保存')
  const plainCard = page.locator(`[data-note-id="${plainNote.id}"]`)
  await expect(page.locator('.note-card-title')).toHaveCount(0)
  await expect(plainCard.locator('.literal-preview')).toHaveJSProperty('textContent', source)
  await plainCard.locator('.note-card-main').click()
  await expect(page.locator('.plain-body')).toHaveJSProperty('textContent', source)
  await page.getByRole('button', { name: '关闭', exact: true }).click()
  await page.getByRole('button', { name: '新建文本', exact: true }).first().click()
  await page.getByLabel('文本正文').evaluate((el) => {
    const data = new DataTransfer()
    data.setData('text/plain', '标题\n粗体 红字\n列一\t列二')
    data.setData(
      'text/html',
      '<h2>标题</h2><p><strong>粗体</strong> <span style="color:red">红字</span></p><table><tr><td>列一</td><td>列二</td></tr></table><img alt="内嵌图片" src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l9sAAAAASUVORK5CYII="><script>alert(1)</script>',
    )
    el.dispatchEvent(
      new ClipboardEvent('paste', { clipboardData: data, bubbles: true, cancelable: true }),
    )
  })
  await expect(page.locator('.rich-editor')).toBeVisible()
  await expect(page.getByRole('button', { name: '保存文本' })).toBeEnabled()
  await page.screenshot({ path: `test-results/editor-${browserName}.png`, fullPage: true })
  const richSaved = page.waitForResponse(
    (r) => r.url().endsWith('/api/notes') && r.request().method() === 'POST' && r.status() === 201,
  )
  await page.getByRole('button', { name: '保存文本' }).click()
  const richNote = await (await richSaved).json()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByRole('status')).toHaveText('已保存')
  const richCard = page.locator(`[data-note-id="${richNote.id}"]`)
  await expect(richCard.locator('.note-preview h2')).toHaveText('标题')
  await expect(richCard.locator('.note-preview strong')).toHaveText('粗体')
  await expect(richCard.locator('.note-preview table')).toBeAttached()
  await expect(page.locator('.note-card-type, .type-pill')).toHaveCount(0)
  await page.screenshot({ path: `test-results/previews-${browserName}.png`, fullPage: true })
  await richCard.locator('.note-card-main').click()
  await expect(page.locator('.saved-body h2')).toHaveText('标题')
  await expect(page.locator('.saved-body strong')).toHaveText('粗体')
  await expect(page.locator('.saved-body table')).toBeVisible()
  const img = page.locator('.saved-body img')
  await expect(img).toBeVisible()
  expect(
    await img.evaluate((el: HTMLImageElement) => el.complete && el.naturalWidth === 1),
  ).toBeTruthy()
  await page.screenshot({ path: `test-results/text-${browserName}.png`, fullPage: true })
  const supportsRichClipboard = await page.evaluate(
    () =>
      typeof ClipboardItem !== 'undefined' &&
      (!ClipboardItem.supports || ClipboardItem.supports('text/html')),
  )
  await page.getByRole('button', { name: '复制内容', exact: true }).click()
  if (!supportsRichClipboard && browserName === 'webkit' && process.platform === 'win32') {
    // Windows Playwright WebKit has no HTML pasteboard implementation. Test the
    // honest failure UI here, not a pretend Safari clipboard success.
    await expect(page.getByRole('status')).toContainText('浏览器未允许富文本复制')
    await expect(page.getByRole('button', { name: '已复制', exact: true })).toHaveCount(0)
    test.info().annotations.push({
      type: 'platform-limit',
      description:
        'Windows WebKit lacks HTML clipboard support; actual iOS Safari clipboard remains unverified.',
    })
  } else await expect(page.getByRole('button', { name: '已复制', exact: true })).toBeVisible()
})

test('existing source text uses the same editor and supports formatting without a mode switch', async ({
  page,
  browserName,
}) => {
  const source = '## Literal\r\n  indentation\r\n\t<not-html>\r\n'
  const created = await page.request.post('/api/notes', {
    headers,
    data: {
      kind: 'plain',
      text: source,
      html: '',
    },
  })
  expect(created.status()).toBe(201)
  const note = await created.json()
  await page.goto('/?tab=texts')
  const card = page.locator(`[data-note-id="${note.id}"]`)
  await card.locator('.note-card-main').click()
  await page.getByRole('button', { name: '编辑', exact: true }).click()
  await expect(page.getByRole('toolbar', { name: '文字格式' })).toBeVisible()
  await expect(page.locator('.rich-editor h2')).toHaveCount(0)
  await expect(page.locator('.rich-editor')).toContainText('<not-html>')
  await expect(page.getByLabel('文本标题')).toHaveCount(0)
  await page.getByRole('button', { name: '保存文本' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  const renamed = await (await page.request.get('/api/notes/' + note.id)).json()
  expect(renamed.text).toBe(source)
  expect(renamed.html).toBe('')
  await card.locator('.note-card-main').click()
  await page.getByRole('button', { name: '编辑', exact: true }).click()
  await page.getByLabel('文本正文').click()
  // Native selection also models touch selection; desktop modifier shortcuts
  // differ in the Windows WebKit port with an iPhone device profile.
  await page.getByLabel('文本正文').evaluate((el) => {
    const selection = window.getSelection()!
    selection.selectAllChildren(el)
    document.dispatchEvent(new Event('selectionchange'))
  })
  await expect
    .poll(() => page.evaluate(() => window.getSelection()?.toString()))
    .toContain('## Literal')
  await page.getByRole('button', { name: '加粗', exact: true }).click()
  await expect(page.locator('.rich-editor strong').first()).toHaveText('## Literal')
  await page.getByRole('button', { name: '保存文本' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(card.locator('.note-preview strong').first()).toHaveText('## Literal')
})

test('a failed save keeps the editor and content; retry closes it only after success', async ({
  page,
  browserName,
}) => {
  await page.goto('/?tab=texts')
  await page.getByRole('button', { name: '新建文本', exact: true }).first().click()
  const source = '## 保留原文-' + browserName
  await page.getByLabel('文本正文').fill(source)
  await expect(page.locator('.rich-editor h2')).toHaveCount(0)
  await page.route(
    '**/api/notes',
    (route) =>
      route.fulfill({
        status: 503,
        contentType: 'application/json',
        body: JSON.stringify({ error: '暂时无法保存' }),
      }),
    { times: 1 },
  )
  await page.getByRole('button', { name: '保存文本' }).click()
  await expect(page.getByRole('alert')).toHaveText('暂时无法保存')
  await expect(page.getByRole('dialog')).toBeVisible()
  await expect(page.getByLabel('文本正文')).toHaveText(source)
  await page.getByRole('button', { name: '保存文本' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByRole('status')).toHaveText('已保存')
  await expect(page.locator('.note-card').filter({ hasText: source })).toHaveCount(1)
})

test('real browser clipboard write/read roundtrip', async ({ page, context, browserName }) => {
  test.skip(
    browserName !== 'chromium',
    'Windows WebKit lacks HTML clipboard support and clipboard-read permission automation.',
  )
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  const seeded = await page.request.post('/api/notes', {
    headers,
    data: {
      kind: 'rich',
      text: '标题\n粗体 红字\n列一\t列二',
      html: '<h2>标题</h2><p><strong>粗体</strong> 红字</p><table><tr><td>列一</td><td>列二</td></tr></table><img src="data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l9sAAAAASUVORK5CYII=">',
    },
  })
  expect(seeded.status()).toBe(201)
  const seededNote = await seeded.json()
  await page.goto('/?tab=texts')
  await page.locator(`[data-note-id="${seededNote.id}"]`).getByRole('button').first().click()
  await page.getByRole('button', { name: '复制内容', exact: true }).click()
  await expect(page.getByRole('button', { name: '已复制', exact: true })).toBeVisible()
  const contents = await page.evaluate(async () => {
    const item = (await navigator.clipboard.read())[0]
    return {
      types: item.types,
      html: await (await item.getType('text/html')).text(),
      text: await (await item.getType('text/plain')).text(),
    }
  })
  expect(contents.types).toContain('text/html')
  expect(contents.types).toContain('text/plain')
  expect(contents.html).toContain('<strong>粗体</strong>')
  expect(contents.html).toContain('data:image/png;base64,')
  // Windows clipboard canonicalizes LF to CRLF; storage tests assert exact source bytes.
  expect(contents.text.replace(/\r\n/g, '\n')).toBe('标题\n粗体 红字\n列一\t列二')
})

test('empty pages use one compact status and the file actions stay on one line', async ({
  page,
  browserName,
}) => {
  await page.route(/\/api\/(files|notes|shares)(\?.*)?$/, (route) =>
    route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ items: [] }),
    }),
  )
  for (const tab of ['files', 'texts', 'shares', 'transfers']) {
    await page.goto('/?tab=' + tab)
    const empty = page.locator('main .empty-state.quiet')
    await expect(empty).toBeVisible()
    await expect(empty.getByRole('button')).toHaveCount(0)
    await expect(empty.locator('p')).toHaveCount(0)
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
    ).toBeTruthy()
    if (tab === 'files') {
      const upload = page
        .locator('.heading-actions')
        .getByRole('button', { name: '上传文件', exact: true })
      const folder = page
        .locator('.heading-actions')
        .getByRole('button', { name: '新建文件夹', exact: true })
      const first = (await upload.boundingBox())!,
        second = (await folder.boundingBox())!
      expect(Math.abs(first.y - second.y)).toBeLessThan(2)
      expect(second.x).toBeGreaterThan(first.x)
      await expect(
        page.getByRole('main').getByRole('button', { name: '上传文件', exact: true }),
      ).toHaveCount(1)
    }
    if (tab === 'texts')
      await expect(page.getByRole('button', { name: '新建文本', exact: true })).toHaveCount(1)
    await page.screenshot({ path: `test-results/empty-${tab}-${browserName}.png`, fullPage: true })
  }
})

test('Ctrl+F and Cmd+F focus application search and cancel browser find only when usable', async ({
  page,
}) => {
  await page.goto('/?tab=texts')
  const search = page.getByRole('textbox', { name: '搜索', exact: true })
  await page.keyboard.press('Control+f')
  await expect(search).toBeFocused()
  await search.fill('正文查找')
  await page.keyboard.press('Meta+f')
  await expect(search).toBeFocused()
  expect(
    await search.evaluate((el: HTMLInputElement) => [el.selectionStart, el.selectionEnd]),
  ).toEqual([0, 4])
  const dispatchFind = () =>
    page.evaluate(
      () =>
        !window.dispatchEvent(
          new KeyboardEvent('keydown', {
            key: 'f',
            ctrlKey: true,
            bubbles: true,
            cancelable: true,
          }),
        ),
    )
  expect(await dispatchFind()).toBe(true)
  await page.getByRole('button', { name: '新建文本', exact: true }).click()
  expect(await dispatchFind()).toBe(false)
  await page.getByRole('button', { name: '关闭', exact: true }).click()
  await page.goto('/?tab=transfers')
  expect(await dispatchFind()).toBe(false)
})

test('folder tiles open by their body; uploads target that folder and moves use a folder picker', async ({
  page,
  browserName,
}) => {
  test.setTimeout(90000)
  const scope = `目录-${browserName}-${Date.now()}`
  async function newFolder(name: string) {
    await page
      .locator('.heading-actions')
      .getByRole('button', { name: '新建文件夹', exact: true })
      .click()
    await page.getByRole('textbox', { name: '名称', exact: true }).fill(name)
    await page.getByRole('button', { name: '确定', exact: true }).click()
    await expect(page.getByRole('dialog')).toHaveCount(0)
    await expect(
      page.getByRole('button', { name: '打开文件夹 ' + name, exact: true }),
    ).toBeVisible()
  }
  await newFolder(scope)
  await page.getByRole('button', { name: '网格视图' }).click()
  // Click blank card space rather than its name; checkboxes/actions stay separate.
  await page
    .getByRole('button', { name: '打开文件夹 ' + scope, exact: true })
    .click({ position: { x: 12, y: 75 } })
  await expect(page.locator('.workspace > .file-toolbar .breadcrumbs button').last()).toHaveText(
    scope,
  )
  await newFolder('来源')
  await newFolder('目标')
  const sourceRow = page.locator('.file-row.folder').filter({ hasText: '来源' })
  await sourceRow.getByRole('checkbox').check()
  await expect(page.locator('.file-toolbar .breadcrumbs button').last()).toHaveText(scope)
  await page.locator('.selection-bar').getByRole('button', { name: '移动到', exact: true }).click()
  await expect(page.getByRole('button', { name: '进入 来源', exact: true })).toBeDisabled()
  await page.getByRole('button', { name: '取消', exact: true }).click()
  await page.getByRole('button', { name: '取消选择', exact: true }).click()
  await page
    .getByRole('button', { name: '打开文件夹 来源', exact: true })
    .click({ position: { x: 12, y: 75 } })
  const a = Buffer.from('甲文件 ' + scope),
    b = Buffer.from('乙文件 ' + scope)
  await page.getByLabel('上传文件选择器').setInputFiles([
    { name: '甲.txt', mimeType: 'text/plain', buffer: a },
    { name: '乙.txt', mimeType: 'text/plain', buffer: b },
  ])
  await page.getByRole('button', { name: '查看传输记录' }).click()
  await expect(page.locator('.transfer-state.done')).toHaveCount(2)
  await page.getByRole('button', { name: '打开所在文件夹' }).first().click()
  await expect(page.locator('.file-toolbar .breadcrumbs button').last()).toHaveText('来源')
  await page.getByRole('checkbox', { name: '选择 甲.txt', exact: true }).check()
  await page.getByRole('checkbox', { name: '选择 乙.txt', exact: true }).check()
  await page.locator('.selection-bar').getByRole('button', { name: '移动到', exact: true }).click()
  await expect(page.getByRole('dialog').getByRole('textbox')).toHaveCount(0)
  await expect(page.getByRole('button', { name: '移到这里' })).toBeDisabled()
  await page
    .getByRole('navigation', { name: '目标文件夹' })
    .getByRole('button', { name: scope, exact: true })
    .click()
  await page.getByRole('button', { name: '进入 目标', exact: true }).click()
  await expect(page.getByRole('button', { name: '移到这里' })).toBeEnabled()
  await page.screenshot({ path: `test-results/folder-picker-${browserName}.png`, fullPage: true })
  const moveAttempts: string[] = []
  await page.route('**/api/files/move', async (route) => {
    moveAttempts.push(route.request().postDataJSON().from)
    if (moveAttempts.length === 2)
      await route.fulfill({
        status: 503,
        contentType: 'application/json',
        body: JSON.stringify({ error: '测试中的临时中断' }),
      })
    else await route.continue()
  })
  await page.getByRole('button', { name: '移到这里' }).click()
  await expect(page.getByRole('alert')).toContainText('已完成 1 项，剩余 1 项')
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.getByRole('button', { name: '重新读取', exact: true }).click()
  await expect(page.getByRole('button', { name: '移到这里' })).toBeEnabled()
  await page.getByRole('button', { name: '移到这里' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByRole('status')).toHaveText('已移动 2 项')
  expect(moveAttempts).toHaveLength(3)
  expect(moveAttempts[2]).toBe(moveAttempts[1])
  expect(moveAttempts[2]).not.toBe(moveAttempts[0])
  await page.unroute('**/api/files/move')
  await expect(page.locator('.file-row')).toHaveCount(0)
  const url = (folder: string, name: string) =>
    '/engine/files/' + [scope, folder, name].map(encodeURIComponent).join('/') + '?dl'
  expect((await page.request.get(url('来源', '甲.txt'))).status()).toBe(404)
  expect(await (await page.request.get(url('目标', '甲.txt'))).body()).toEqual(a)
  expect(await (await page.request.get(url('目标', '乙.txt'))).body()).toEqual(b)
  await page
    .locator('.file-toolbar .breadcrumbs')
    .getByRole('button', { name: scope, exact: true })
    .click()
  await page.getByRole('button', { name: '打开文件夹 目标', exact: true }).focus()
  await page.keyboard.press('Enter')
  const targetRow = page.locator('.file-row').filter({ hasText: '甲.txt' })
  await targetRow.locator('summary').click()
  await targetRow.getByRole('button', { name: '复制到', exact: true }).click()
  await page
    .getByRole('navigation', { name: '目标文件夹' })
    .getByRole('button', { name: scope, exact: true })
    .click()
  await page.getByRole('button', { name: '进入 来源', exact: true }).click()
  await page.getByRole('button', { name: '复制到这里', exact: true }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByRole('status')).toHaveText('已复制 1 项')
  expect(await (await page.request.get(url('来源', '甲.txt'))).body()).toEqual(a)
  expect(await (await page.request.get(url('目标', '甲.txt'))).body()).toEqual(a)
  await page.screenshot({ path: `test-results/folder-contents-${browserName}.png`, fullPage: true })
})

test('responsive navigation, no overflow, passwords keep case, logout', async ({
  page,
  browserName,
}) => {
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy()
  if (browserName === 'webkit') await page.getByRole('button', { name: '打开导航' }).click()
  await page.getByRole('button', { name: '我的文本', exact: true }).click()
  await expect(page.getByRole('heading', { name: '我的文本' })).toBeVisible()
  if (browserName === 'webkit') await expect(page.locator('.sidebar')).toBeHidden()
  await page.screenshot({ path: `test-results/notes-${browserName}.png`, fullPage: true })
  if (browserName === 'webkit') await page.getByRole('button', { name: '打开导航' }).click()
  await page.getByRole('button', { name: '退出登录' }).click()
  await expect(page.getByLabel('访问密码', { exact: true })).toBeVisible()
  await page.getByLabel('用户名', { exact: true }).fill('admin')
  await page.getByLabel('访问密码', { exact: true }).fill(PASSWORD.toLowerCase())
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page.getByRole('alert')).toHaveText('用户名或密码不正确')
  expect(await page.getByLabel('访问密码', { exact: true }).getAttribute('autocapitalize')).toBe(
    'off',
  )
  await page.getByLabel('访问密码', { exact: true }).fill(PASSWORD)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page.locator('.app-shell')).toBeVisible()
  loginCookies = await page.context().cookies()
})

test('preview images and literal text in place, with a fallback on thumbnail failure', async ({
  page,
}, info) => {
  const stem = '预览-' + Date.now()
  const image = stem + '.png',
    note = stem + '.md'
  const png = Buffer.from(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l9sAAAAASUVORK5CYII=',
    'base64',
  )
  await page.getByLabel('上传文件选择器').setInputFiles([
    { name: image, mimeType: 'image/png', buffer: png },
    { name: note, mimeType: 'text/plain', buffer: Buffer.from('# 标题\n<literal>') },
  ])
  await expect(page.locator('.transfer-capsule')).toContainText('上传完成')
  await expect(page.locator('.section-heading h1')).toContainText('全部文件')
  await page.route('**/api/thumb/**', (route) => route.abort())
  await page.getByLabel('网格视图').click()
  const row = page.locator('.file-row').filter({ hasText: image })
  await expect(row.locator('.file-icon svg')).toBeVisible()
  await expect(row.locator('.file-icon img')).toHaveCount(0)
  await row.getByRole('button', { name: image, exact: true }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.locator('.image-preview img')).toBeVisible()
  await dialog.getByRole('button', { name: '放大' }).click()
  await dialog.getByRole('button', { name: '关闭' }).click()
  await page.getByRole('button', { name: note, exact: true }).click()
  await expect.poll(() => dialog.locator('pre').textContent()).toBe('# 标题\n<literal>')
  await dialog.getByRole('button', { name: '关闭' }).click()
  await page.getByRole('button', { name: '切换外观' }).click()
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark')
  await page.screenshot({ path: info.outputPath('preview-grid-dark.png') })
})

test('large directories window rows, support range shortcuts and restore scroll', async ({
  page,
}) => {
  const rows = Array.from({ length: 2400 }, (_, i) => {
    const name = '目录-' + String(i).padStart(4, '0')
    return { name, path: name, directory: true, size: 0, modified: 1700000000 }
  })
  await page.route('**/api/files?path=*', (route) => {
    const path = new URL(route.request().url()).searchParams.get('path')
    return route.fulfill({ json: { items: path ? [] : rows, path } })
  })
  await page.reload()
  await expect(page.locator('.count-pill').first()).toHaveText('2400')
  expect(await page.locator('.file-row').count()).toBeLessThan(60)
  await page.getByLabel('选择 目录-0001', { exact: true }).click()
  await page.getByLabel('选择 目录-0004', { exact: true }).click({ modifiers: ['Shift'] })
  await expect(page.locator('.selection-bar')).toContainText('已选择 4 项')
  await page.keyboard.press('Control+a')
  await expect(page.locator('.selection-bar')).toContainText('已选择 2400 项')
  await page.keyboard.press('Delete')
  await expect(page.getByRole('dialog')).toContainText('2400 项')
  await page.getByRole('button', { name: '取消', exact: true }).click()
  await page.getByText('取消选择', { exact: true }).click()
  await page.getByLabel('选择 目录-0001', { exact: true }).click()
  await page.keyboard.press('F2')
  await expect(page.getByLabel('名称', { exact: true })).toHaveValue('目录-0001')
  await page.getByRole('button', { name: '取消', exact: true }).click()
  await page.evaluate(() => window.scrollTo(0, 7800))
  const folder = page.getByRole('button', { name: '打开文件夹 目录-0100', exact: true })
  await folder.click()
  await expect(page.locator('.workspace h1')).toContainText('目录-0100')
  await page.keyboard.press('Backspace')
  await expect(page.locator('.workspace h1')).toContainText('全部文件')
  await expect.poll(() => page.evaluate(() => window.scrollY)).toBeGreaterThan(7000)
})
test('another tab follows logout and login in the same browser session', async ({
  page,
  context,
}) => {
  const other = await context.newPage()
  await other.goto('/')
  await expect(other.locator('.app-shell')).toBeVisible()
  if ((page.viewportSize()?.width || 0) <= 740) await page.getByLabel('打开导航').click()
  await page.getByLabel('退出登录').click()
  await expect(other.getByLabel('访问密码', { exact: true })).toBeVisible()
  await page.getByLabel('用户名', { exact: true }).fill('admin')
  await page.getByLabel('访问密码', { exact: true }).fill(PASSWORD)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(other.locator('.app-shell')).toBeVisible()
  loginCookies = await context.cookies()
  await other.close()
})
