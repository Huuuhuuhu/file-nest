import { test, expect, type BrowserContext } from '@playwright/test'
import { randomFillSync } from 'node:crypto'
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

test('literal Markdown and rich HTML survive save/reopen; images stay private', async ({
  page,
  browserName,
}) => {
  await page.goto('/?tab=texts')
  await page.getByRole('button', { name: '新建文本', exact: true }).first().click()
  await expect(page.getByRole('toolbar', { name: '文字格式' })).toBeVisible()
  await expect(page.getByRole('button', { name: '使用格式编辑' })).toHaveCount(0)
  const title = 'Markdown-' + browserName + '-' + Date.now()
  const source = '## Aa:Title\r\n\n\t- 原文  \n```ts\nconst X = 1\n```\n<literal>'
  await page.getByLabel('文本标题').fill(title)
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
  await page.getByRole('button', { name: '保存文本' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByRole('status')).toHaveText('已保存')
  const plainCard = page.locator('.note-card').filter({ hasText: title })
  await expect(plainCard.locator('.literal-preview')).toHaveJSProperty('textContent', source)
  await plainCard.locator('.note-card-main').click()
  await expect(page.locator('.plain-body')).toHaveJSProperty('textContent', source)
  await page.getByRole('button', { name: '关闭', exact: true }).click()
  await page.getByRole('button', { name: '新建文本', exact: true }).first().click()
  await page.getByLabel('文本标题').fill('富文本-' + browserName)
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
  await page.getByRole('button', { name: '保存文本' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByRole('status')).toHaveText('已保存')
  const richCard = page
    .locator('.note-card')
    .filter({ hasText: '富文本-' + browserName })
    .first()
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
      title: '原有文本-' + browserName,
      kind: 'plain',
      text: source,
      html: '',
    },
  })
  expect(created.status()).toBe(201)
  const note = await created.json()
  await page.goto('/?tab=texts')
  const card = page.locator('.note-card').filter({ hasText: note.title })
  await card.locator('.note-card-main').click()
  await page.getByRole('button', { name: '编辑', exact: true }).click()
  await expect(page.getByRole('toolbar', { name: '文字格式' })).toBeVisible()
  await expect(page.locator('.rich-editor h2')).toHaveCount(0)
  await expect(page.locator('.rich-editor')).toContainText('<not-html>')
  await page.getByLabel('文本标题').fill(note.title + '-改名')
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
  const title = '重试保存-' + browserName
  await page.getByLabel('文本标题').fill(title)
  await page.getByLabel('文本正文').fill('## 保留原文')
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
  await expect(page.getByLabel('文本正文')).toHaveText('## 保留原文')
  await page.getByRole('button', { name: '保存文本' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByRole('status')).toHaveText('已保存')
  await expect(page.locator('.note-card').filter({ hasText: title })).toHaveCount(1)
})

test('real browser clipboard write/read roundtrip', async ({ page, context, browserName }) => {
  test.skip(
    browserName !== 'chromium',
    'Windows WebKit lacks HTML clipboard support and clipboard-read permission automation.',
  )
  await context.grantPermissions(['clipboard-read', 'clipboard-write'])
  await page.goto('/?tab=texts')
  await page
    .locator('.note-card')
    .filter({ hasText: '富文本-chromium' })
    .first()
    .getByRole('button')
    .first()
    .click()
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
  await page.getByLabel('访问密码', { exact: true }).fill(PASSWORD.toLowerCase())
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page.getByRole('alert')).toHaveText('密码不正确')
  expect(await page.getByLabel('访问密码', { exact: true }).getAttribute('autocapitalize')).toBe(
    'off',
  )
  await page.getByLabel('访问密码', { exact: true }).fill(PASSWORD)
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page.locator('.app-shell')).toBeVisible()
})
