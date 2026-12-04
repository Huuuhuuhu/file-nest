import { test, expect } from '@playwright/test'
import { mkdtemp, mkdir, writeFile, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve, sep } from 'node:path'
const PASSWORD = 'Accounts-UI_Aa:9m-Qz'
const headers = { 'X-File-Nest': '1' }
const png = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+/l9sAAAAASUVORK5CYII=',
  'base64',
)

test.beforeAll(async ({ request }) => {
  if (!(await (await request.get('/api/status')).json()).initialized)
    expect(
      (
        await request.post('/api/setup', { headers, data: { password: 'Browser-Test_Aa:9m-Qz' } })
      ).ok(),
    ).toBeTruthy()
})

test('registration, profile, password and per-account history work on desktop and mobile', async ({
  page,
  browser,
  browserName,
}) => {
  test.setTimeout(90000)
  const name = `user_${browserName}_${Date.now()}`
  await page.goto('/')
  await page.getByRole('button', { name: '注册账号', exact: true }).click()
  await page
    .getByLabel('头像选择器')
    .setInputFiles({ name: 'avatar.png', mimeType: 'image/png', buffer: png })
  await page.getByLabel('用户名', { exact: true }).fill(name)
  await page.getByLabel('访问密码', { exact: true }).fill(PASSWORD)
  await page.getByLabel('再次输入密码', { exact: true }).fill(PASSWORD)
  await page.screenshot({ path: `test-results/signup-${browserName}.png`, fullPage: true })
  await page.getByRole('button', { name: '注册', exact: true }).click()
  await expect(page.locator('.app-shell')).toBeVisible()
  await expect(page.getByRole('button', { name: '编辑账号' }).locator('img')).toBeVisible()
  expect(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth)).toBeTruthy()
  for (const width of browserName === 'chromium' ? [1874, 1024, 768] : [390, 320]) {
    await page.setViewportSize({ width, height: 900 })
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
    ).toBeTruthy()
    const search = await page.locator('.search-box').boundingBox()
    const avatar = await page.getByRole('button', { name: '编辑账号' }).boundingBox()
    expect(search!.x + search!.width).toBeLessThan(avatar!.x)
    await page.screenshot({
      path: `test-results/account-layout-${browserName}-${width}.png`,
      fullPage: true,
    })
  }
  await page.setViewportSize({ width: browserName === 'chromium' ? 1440 : 390, height: 900 })
  await page
    .getByLabel('上传文件选择器')
    .setInputFiles({ name: 'mine.txt', mimeType: 'text/plain', buffer: Buffer.from(name) })
  await page.getByRole('button', { name: '查看传输记录' }).click()
  await expect(page.locator('.transfer-state.done')).toHaveCount(1)
  await page.getByRole('button', { name: '编辑账号' }).click()
  await expect(page.getByRole('dialog')).toBeVisible()
  await page.getByLabel('用户名', { exact: true }).fill(name + 'x')
  await page.screenshot({ path: `test-results/profile-${browserName}.png`, fullPage: true })
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await page.reload()
  const stale = await browser.newContext({ storageState: await page.context().storageState() })
  await page.getByRole('button', { name: '编辑账号' }).click()
  await page.getByRole('button', { name: '修改密码', exact: true }).click()
  await page.getByLabel('当前密码', { exact: true }).fill(PASSWORD)
  await page.getByLabel('新密码', { exact: true }).fill(PASSWORD + '2')
  await page.getByLabel('再次输入密码', { exact: true }).fill(PASSWORD + '2')
  await page.getByRole('button', { name: '保存', exact: true }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  expect((await stale.request.get('http://127.0.0.1:8766/api/files')).status()).toBe(401)
  await stale.close()
  if (browserName === 'webkit') await page.getByRole('button', { name: '打开导航' }).click()
  await page.getByRole('button', { name: '退出登录' }).click()
  await page.getByRole('button', { name: '注册账号', exact: true }).click()
  await page.getByLabel('用户名', { exact: true }).fill(name + 'other')
  await page.getByLabel('访问密码', { exact: true }).fill(PASSWORD)
  await page.getByLabel('再次输入密码', { exact: true }).fill(PASSWORD)
  await page.getByRole('button', { name: '注册', exact: true }).click()
  await expect(page.locator('.app-shell')).toBeVisible()
  expect((await (await page.request.get('/api/files')).json()).items).toEqual([])
  await page.goto('/?tab=transfers')
  await expect(page.locator('.transfer-item')).toHaveCount(0)
  if (browserName === 'webkit') await page.getByRole('button', { name: '打开导航' }).click()
  await page.getByRole('button', { name: '退出登录' }).click()
  await page.getByLabel('用户名', { exact: true }).fill(name + 'x')
  await page.getByLabel('访问密码', { exact: true }).fill(PASSWORD + '2')
  await page.getByRole('button', { name: '登录', exact: true }).click()
  await expect(page.locator('.transfer-state.done')).toHaveCount(1)
  expect(await (await page.request.get('/engine/files/mine.txt?dl')).text()).toBe(name)
})

test('the upload menu selects a directory and dragging preserves nested and empty directories', async ({
  page,
  browserName,
}) => {
  test.setTimeout(90000)
  const login = await page.request.post('/api/login', {
    headers,
    data: { password: 'Browser-Test_Aa:9m-Qz' },
  })
  expect(login.ok()).toBeTruthy()
  const directory = await mkdtemp(join(tmpdir(), 'file-nest-folder-'))
  const folderName = directory.split(/[\\/]/).pop()!
  try {
    await mkdir(join(directory, '子目录'))
    await writeFile(join(directory, '子目录', '原文.md'), '## literal ' + browserName)
    await page.goto('/')
    await page
      .locator('.heading-actions')
      .getByRole('button', { name: '上传文件', exact: true })
      .click()
    const chooser = page.waitForEvent('filechooser')
    await page
      .locator('.heading-actions')
      .getByRole('button', { name: '选择文件夹', exact: true })
      .click()
    await (await chooser).setFiles(directory)
    await expect(page.locator('.transfer-capsule')).toContainText('上传完成')
    await page.getByRole('button', { name: '查看传输记录' }).click()
    await expect(page.locator('.transfer-state.done')).toHaveCount(1)
    expect(
      await (
        await page.request.get(
          '/engine/files/' + encodeURIComponent(folderName) + '/子目录/原文.md?dl',
        )
      ).text(),
    ).toBe('## literal ' + browserName)
    await page.goto('/')
    const root = '拖放-' + browserName + '-' + Date.now()
    await page.locator('.app-shell').evaluate((el, root) => {
      const file = new File(['drop contents'], 'a.txt', { type: 'text/plain' })
      const leaf = {
        name: 'a.txt',
        isFile: true,
        isDirectory: false,
        file: (resolve: (file: File) => void) => resolve(file),
      }
      function dir(name: string, children: any[]) {
        return {
          name,
          isFile: false,
          isDirectory: true,
          createReader: () => {
            let done = false
            return {
              readEntries: (resolve: (entries: any[]) => void) => {
                resolve(done ? [] : children)
                done = true
              },
            }
          },
        }
      }
      const data = new DataTransfer()
      data.items.add(file)
      const original = Object.getOwnPropertyDescriptor(
        DataTransferItem.prototype,
        'webkitGetAsEntry',
      )
      Object.defineProperty(DataTransferItem.prototype, 'webkitGetAsEntry', {
        configurable: true,
        value: () => dir(root, [dir('内容', [leaf]), dir('空文件夹', [])]),
      })
      el.dispatchEvent(
        new DragEvent('drop', { dataTransfer: data, bubbles: true, cancelable: true }),
      )
      if (original) Object.defineProperty(DataTransferItem.prototype, 'webkitGetAsEntry', original)
    }, root)
    await page.getByRole('button', { name: '查看传输记录' }).click()
    await expect(page.locator('.transfer-state.done')).toHaveCount(2)
    const result = await (
      await page.request.get('/api/files?path=' + encodeURIComponent(root))
    ).json()
    expect(result, JSON.stringify(result)).toHaveProperty('items')
    expect(result.items.map((item: any) => item.name).sort()).toEqual(['内容', '空文件夹'])
    expect(
      await (
        await page.request.get('/engine/files/' + encodeURIComponent(root) + '/内容/a.txt?dl')
      ).text(),
    ).toBe('drop contents')
  } finally {
    // This is the exact temporary test fixture created above, not user data.
    if (!resolve(directory).startsWith(resolve(tmpdir()) + sep + 'file-nest-folder-'))
      throw new Error('Unexpected fixture path')
    await rm(directory, { recursive: true, force: true })
  }
})
