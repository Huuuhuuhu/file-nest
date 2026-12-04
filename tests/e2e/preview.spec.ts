import { test, expect } from '@playwright/test'

const headers = { 'X-File-Nest': '1' }
test('private and password-shared files open interactive HTML, images, PDF and source', async ({
  page,
  browser,
  browserName,
}) => {
  const status = await (await page.request.get('/api/status')).json()
  if (!status.initialized)
    await page.request.post('/api/setup', { headers, data: { password: 'Browser-Test_Aa:9m-Qz' } })
  const account = await page.request.post('/api/register', {
    headers,
    data: {
      username: 'preview_' + browserName + '_' + Date.now(),
      password: 'Preview-Test_account',
    },
  })
  expect(account.ok()).toBeTruthy()
  await page.request.post('/api/files/mkdir', { headers, data: { name: '分享目录' } })
  await page.request.post('/api/files/mkdir', {
    headers,
    data: { path: '分享目录', name: '子目录' },
  })
  await page.goto('/?tab=files&path=' + encodeURIComponent('分享目录/子目录'))
  const svg = Buffer.from(
    '<svg xmlns="http://www.w3.org/2000/svg" width="50" height="32"><rect width="50" height="32" fill="navy"/></svg>',
  )
  const plain = '# Markdown\n<literal>'
  const html = `<!doctype html><html><body>
    <label><input type="checkbox"> 已准备</label>
    <button onclick="document.querySelector('output').textContent='路线 B'">切换路线</button>
    <output>路线 A</output><script>
      const box = document.querySelector('input');
      box.checked = localStorage.getItem('packed') === 'yes';
      box.onchange = () => localStorage.setItem('packed', box.checked ? 'yes' : 'no');
    </script></body></html>`
  const pdf = Buffer.from(
    '%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R]/Count 1>>endobj\n3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 100 100]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF',
  )
  await page.getByLabel('上传文件选择器').setInputFiles([
    { name: '2.svg', mimeType: 'image/svg+xml', buffer: svg },
    { name: '10.svg', mimeType: 'image/svg+xml', buffer: svg },
    { name: 'note.md', mimeType: 'text/plain', buffer: Buffer.from(plain) },
    { name: 'guide.HTM', mimeType: 'text/html', buffer: Buffer.from(html) },
    { name: 'document.pdf', mimeType: 'application/pdf', buffer: pdf },
  ])
  await expect(page.locator('.transfer-capsule')).toContainText('上传完成')
  const openGuide = () => page.getByRole('button', { name: 'guide.HTM', exact: true }).click()
  const frame = page.frameLocator('iframe[title="guide.HTM"]')
  let reads = 0
  page.on('request', (req) => {
    if (req.url().includes('guide.HTM?preview')) reads++
  })
  await openGuide()
  await frame.getByRole('button', { name: '切换路线' }).click()
  await expect(frame.locator('output')).toHaveText('路线 B')
  expect(await frame.locator('body').evaluate(() => [self.origin, document.compatMode])).toEqual([
    'null',
    'CSS1Compat',
  ])
  await frame.getByLabel('已准备').check()
  await page.getByRole('button', { name: '源码', exact: true }).click()
  await expect(page.locator('.text-preview')).toHaveText(html, { useInnerText: true })
  await page.getByRole('button', { name: '网页', exact: true }).click()
  await expect(frame.locator('output')).toHaveText('路线 B')
  expect(reads).toBe(1)
  await page.getByRole('dialog').getByLabel('关闭').click()
  await openGuide()
  await expect(frame.getByLabel('已准备')).toBeChecked()
  await page.getByRole('dialog').getByLabel('关闭').click()
  const { id } = await (
    await page.request.post('/api/shares', {
      headers,
      data: { kind: 'files', paths: ['分享目录/'], password: 'Public-preview' },
    })
  ).json()
  const guest = await browser.newContext({
    baseURL: new URL(page.url()).origin,
    viewport: page.viewportSize(),
    storageState: { cookies: [], origins: (await page.context().storageState()).origins },
  })
  try {
    const shared = await guest.newPage()
    await shared.goto('/s/' + id)
    const raw = '/shared/' + id + '/子目录/guide.HTM?preview'
    expect((await shared.request.get(raw)).status()).toBe(401)
    await expect(shared.getByRole('heading', { name: '加密文件分享' })).toBeVisible()
    await shared.getByLabel('分享密码').fill('Public-preview')
    await shared.getByRole('button', { name: '打开分享' }).click()
    await shared.getByRole('button', { name: '子目录', exact: true }).click()
    await expect(shared.getByRole('navigation', { name: '分享目录' })).toContainText('子目录')
    await expect(shared.locator('.public-file')).toHaveCount(5)
    expect((await shared.locator('.public-file .file-name').allTextContents()).slice(0, 2)).toEqual(
      ['2.svg', '10.svg'],
    )
    await shared.getByRole('button', { name: '2.svg', exact: true }).click()
    await expect(shared.getByRole('dialog', { name: '2.svg' })).toBeVisible()
    await shared.keyboard.press('ArrowRight')
    await expect(shared.getByRole('dialog', { name: '10.svg' })).toBeVisible()
    await shared.getByRole('dialog').getByLabel('关闭').click()
    await shared.getByRole('button', { name: 'guide.HTM', exact: true }).click()
    const sharedFrame = shared.frameLocator('iframe[title="guide.HTM"]')
    await expect(sharedFrame.getByLabel('已准备')).not.toBeChecked()
    await sharedFrame.getByRole('button', { name: '切换路线' }).click()
    await expect(sharedFrame.locator('output')).toHaveText('路线 B')
    await shared.getByRole('dialog').getByLabel('关闭').click()
    await shared.getByRole('button', { name: 'note.md', exact: true }).click()
    await expect(shared.locator('.text-preview')).toHaveText(plain)
    await shared.getByRole('dialog').getByLabel('关闭').click()
    const resource = shared.waitForResponse((r) => r.url().includes('document.pdf?preview'))
    await shared.getByRole('button', { name: 'document.pdf', exact: true }).click()
    expect((await resource).headers()['content-type']).toBe('application/pdf')
    await expect(shared.getByTitle('document.pdf')).toBeVisible()
    await shared.getByRole('dialog').getByLabel('关闭').click()
    await shared.goBack()
    await expect(shared.getByRole('button', { name: '子目录', exact: true })).toBeVisible()
    expect((await page.request.delete('/api/shares/' + id, { headers })).ok()).toBeTruthy()
    expect((await shared.request.get(raw)).status()).toBe(404)
  } finally {
    await guest.close()
  }
})
