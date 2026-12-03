import { test, expect, type BrowserContext, type Page, type Locator } from '@playwright/test'

const headers = { 'X-File-Nest': '1' }
let cookies: Awaited<ReturnType<BrowserContext['cookies']>> = []

test.beforeAll(async ({ request, browserName }) => {
  if (!(await (await request.get('/api/status')).json()).initialized)
    expect(
      (
        await request.post('/api/setup', { headers, data: { password: 'Browser-Test_Aa:9m-Qz' } })
      ).ok(),
    ).toBeTruthy()
  const registered = await request.post('/api/register', {
    headers,
    data: { username: `organize_${browserName}_${Date.now()}`, password: 'Organize-Test_Aa:9m-Qz' },
  })
  expect(registered.ok()).toBeTruthy()
  cookies = (await request.storageState()).cookies
})

test('storage dashboard shows file-only usage, disk status and editable quota', async ({
  page,
  browserName,
}) => {
  if (browserName === 'webkit') await page.getByRole('button', { name: '打开导航' }).click()
  const dashboard = page.getByRole('button', { name: '打开存储空间', exact: true })
  await expect(dashboard).toBeVisible()
  await expect(dashboard).toContainText('文件存储')
  await dashboard.click()
  const dialog = page.getByRole('dialog', { name: '存储空间' })
  await expect(dialog).toBeVisible()
  await expect(dialog).toContainText('文件类型')
  await expect(dialog).toContainText('服务器磁盘')
  await expect(dialog).toContainText('可用')
  const input = dialog.getByLabel('存储上限（GB，0 表示不限额）', { exact: false })
  await input.fill('1')
  await dialog.getByRole('button', { name: '保存上限', exact: true }).click()
  await expect(dialog).toBeVisible()
  await expect(page.getByRole('status')).toHaveText('存储上限已更新')
  await dialog.getByText('关闭', { exact: true }).click()
  await expect(dialog).toHaveCount(0)
  await dashboard.click()
  await expect(page.getByRole('dialog', { name: '存储空间' })).toContainText('1.0 GB')
  await page.getByRole('dialog', { name: '存储空间' }).getByText('关闭', { exact: true }).click()
})
test.beforeEach(async ({ page, context }) => {
  await context.addCookies(cookies)
  await page.goto('/')
  await expect(page.locator('.app-shell')).toBeVisible()
})

test('modal stays open when selecting input text and releasing outside', async ({
  page,
  browserName,
}) => {
  if (browserName === 'webkit') await page.getByRole('button', { name: '打开导航' }).click()
  const dashboard = page.getByRole('button', { name: '打开存储空间', exact: true })
  await dashboard.click()
  const dialog = page.getByRole('dialog', { name: '存储空间' })
  const input = dialog.getByLabel('存储上限（GB，0 表示不限额）', { exact: false })
  await input.fill('12345')
  await input.scrollIntoViewIfNeeded()
  const inputBox = (await input.boundingBox())!
  const dialogBox = (await dialog.boundingBox())!
  const inside = { x: inputBox.x + 45, y: inputBox.y + inputBox.height / 2 }
  const outside = { x: dialogBox.x - 8, y: inside.y }
  await page.mouse.move(inside.x, inside.y)
  await page.mouse.down()
  await page.mouse.move(outside.x, outside.y, { steps: 12 })
  await page.mouse.up()
  await expect(dialog).toBeVisible({ timeout: 1500 })
  await expect(input).toHaveValue('12345')

  // A drag that starts outside and ends inside is not a backdrop click either.
  await page.mouse.down()
  await page.mouse.move(inside.x, inside.y, { steps: 12 })
  await page.mouse.up()
  await expect(dialog).toBeVisible()
  await page.mouse.click(outside.x, outside.y)
  await expect(dialog).toHaveCount(0)

  await dashboard.click()
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await dashboard.click()
  await dialog.getByRole('button', { name: '关闭', exact: true }).first().click()
  await expect(dialog).toHaveCount(0)
})

test('storage dashboard circular distribution remains readable across capacity states', async ({
  page,
  browserName,
}, testInfo) => {
  const GB = 1024 ** 3
  const storage = {
    used: 6 * GB,
    files: 42,
    quota: 10 * GB,
    unlimited: false,
    breakdown: [
      { key: 'image', label: '图片', bytes: 2.5 * GB, files: 24 },
      { key: 'video', label: '视频', bytes: 2 * GB, files: 3 },
      { key: 'archive', label: '压缩包', bytes: GB, files: 4 },
      { key: 'document', label: '文档', bytes: 0.5 * GB, files: 11 },
    ],
    disk: { total: 256 * GB, used: 96 * GB, free: 160 * GB, simulated: false },
  }
  await page.route('**/api/storage', (route) => route.fulfill({ json: storage }))
  await page.reload()
  if (browserName === 'webkit') await page.getByRole('button', { name: '打开导航' }).click()
  const dashboard = page.getByRole('button', { name: '打开存储空间', exact: true })
  await expect(dashboard).toContainText('6.0 GB')
  await expect(dashboard).toContainText('上限 10.0 GB')
  if (browserName === 'webkit')
    await expect(page.locator('.sidebar')).toHaveCSS('transform', 'matrix(1, 0, 0, 1, 0, 0)')
  await page.screenshot({ path: testInfo.outputPath('storage-sidebar.png') })
  await dashboard.click()
  const dialog = page.getByRole('dialog', { name: '存储空间' })
  await expect(dialog.getByRole('img', { name: /已使用 6.0 GB.*剩余 4.0 GB/ })).toBeVisible()
  await expect(dialog.locator('.storage-type').filter({ hasText: '图片' })).toContainText('25.0%')
  await expect(dialog.locator('.storage-remaining')).toContainText('40.0%')
  await page.screenshot({ path: testInfo.outputPath('storage-detail.png') })
  await page.evaluate(() => {
    document.documentElement.dataset.theme = 'dark'
  })
  await page.screenshot({ path: testInfo.outputPath('storage-dark.png') })
  if (browserName === 'webkit') {
    await page.setViewportSize({ width: 320, height: 740 })
    expect(await dialog.evaluate((node) => node.scrollWidth <= node.clientWidth)).toBeTruthy()
    await page.screenshot({ path: testInfo.outputPath('storage-narrow.png') })
  }
  await dialog.getByText('关闭', { exact: true }).click()
  storage.quota = 0
  storage.unlimited = true
  await dashboard.click()
  await expect(dialog).toContainText('上限 不限额')
  await expect(dialog.locator('.storage-remaining')).toHaveCount(0)
  await expect(dialog.locator('.storage-type').filter({ hasText: '图片' })).toContainText('41.7%')
  await dialog.getByText('关闭', { exact: true }).click()
  storage.quota = 4 * GB
  storage.unlimited = false
  await dashboard.click()
  await expect(dialog).toContainText('150.0% 已用')
  await expect(dialog).toContainText('已超出上限 2.0 GB')
  await expect(dialog.locator('.storage-remaining')).toContainText('0 B')
})

async function post(page: Page, endpoint: string, data: unknown) {
  const response = await page.request.post('/api/files/' + endpoint, { headers, data })
  expect(response.ok(), await response.text()).toBeTruthy()
}
async function mkdir(page: Page, path: string, name: string) {
  await post(page, 'mkdir', { path, name })
}
async function open(page: Page, path: string) {
  await page.goto('/?tab=files&path=' + encodeURIComponent(path))
  await expect(page.locator('.app-shell')).toBeVisible()
  await expect(page.locator('.workspace > .file-toolbar .breadcrumbs button').last()).toHaveText(
    path.split('/').pop() || '全部文件',
  )
  await expect(page.getByText('正在读取文件…', { exact: true })).toHaveCount(0)
}
async function upload(page: Page, path: string, names: string[]) {
  await open(page, path)
  await page.getByLabel('上传文件选择器').setInputFiles(
    names.map((name) => ({
      name,
      mimeType: 'text/plain',
      buffer: Buffer.from(`${path}/${name}`),
    })),
  )
  await page.getByRole('button', { name: '查看传输记录' }).click()
  for (const name of names)
    await expect(page.locator('.transfer-item').filter({ hasText: name }).last()).toContainText(
      '上传完成',
      { timeout: 30000 },
    )
}
function row(page: Page, path: string) {
  return page.locator(`.file-row[data-file-path=${JSON.stringify(path)}]`)
}
async function listing(page: Page, path: string) {
  return (await (await page.request.get('/api/files?path=' + encodeURIComponent(path))).json())
    .items as { name: string; directory: boolean }[]
}
// Chromium exercises native mouse dragging. The mobile WebKit project exercises
// the same DOM drag handlers; touch-device native drag support is not implied.
async function drag(page: Page, source: Locator, target: Locator, browserName: string) {
  if (browserName === 'chromium') {
    const from = (await source.locator('.file-icon').boundingBox())!
    const to = (await target.boundingBox())!
    await page.mouse.move(from.x + from.width / 2, from.y + from.height / 2)
    await page.mouse.down()
    await page.mouse.move(from.x + from.width / 2 + 10, from.y + from.height / 2, { steps: 3 })
    await page.mouse.move(to.x + to.width / 2, to.y + to.height / 2, { steps: 8 })
    // A small target may receive dragenter on the last step; the next movement
    // delivers dragover before releasing, as a native pointer gesture does.
    await page.mouse.move(to.x + to.width / 2 + 1, to.y + to.height / 2)
    await expect(target).toHaveClass(/drop-target/)
    await expect(page.locator('.drop-overlay')).toHaveCount(0)
    await page.mouse.up()
  } else {
    const transfer = await page.evaluateHandle(() => new DataTransfer())
    await source.dispatchEvent('dragstart', { dataTransfer: transfer })
    await target.dispatchEvent('dragover', { dataTransfer: transfer })
    await expect(target).toHaveClass(/drop-target/)
    await target.dispatchEvent('drop', { dataTransfer: transfer })
    await page.evaluate(() => window.dispatchEvent(new DragEvent('dragend')))
    await transfer.dispose()
  }
}

test('sidebar, count tooltip and upload menu stay aligned at desktop and mobile widths', async ({
  page,
  browserName,
}) => {
  await mkdir(page, '', '布局')
  await mkdir(page, '布局', '文件夹甲')
  await mkdir(page, '布局', '文件夹乙')
  await upload(page, '布局', ['文件.txt'])
  await open(page, '布局')
  await expect(page.locator('aside .upload-menu')).toHaveCount(0)
  await expect(page.locator('.list-footnote')).toHaveCount(0)
  await expect(page.locator('.section-heading .count-pill')).toHaveText('3')
  await page.locator('.count-summary').focus()
  await expect(page.getByRole('tooltip')).toHaveText('2 个文件夹 · 1 个文件')
  await expect(page.getByRole('tooltip')).toBeVisible()
  await page.getByRole('button', { name: '上传文件', exact: true }).click()
  const menu = page.locator('.upload-options')
  await expect(menu).toBeVisible()
  for (const width of browserName === 'chromium' ? [1874, 1024, 768] : [390, 320]) {
    await page.setViewportSize({ width, height: 900 })
    // Measure within a single animation frame and wait for resize transitions.
    await expect
      .poll(() =>
        menu.evaluate((el) => {
          const x = (selector: string) => el.querySelector(selector)!.getBoundingClientRect().x
          return Math.max(
            Math.abs(x('button:first-child svg') - x('button:last-child svg')),
            Math.abs(x('button:first-child span') - x('button:last-child span')),
          )
        }),
      )
      .toBeLessThan(1)
    if (width > 740) {
      await expect
        .poll(() =>
          page
            .locator('.upload-menu')
            .evaluate((el) =>
              Math.abs(
                el.querySelector('summary > svg')!.getBoundingClientRect().x -
                  el.querySelector('.upload-options svg')!.getBoundingClientRect().x,
              ),
            ),
        )
        .toBeLessThan(1)
      const avatar = (await page.locator('.account-profile .avatar').boundingBox())!
      const brand = (await page.locator('.brand-mark').boundingBox())!
      expect(Math.abs(avatar.x - brand.x)).toBeLessThan(1)
    }
    const bounds = (await menu.boundingBox())!
    expect(bounds.x).toBeGreaterThanOrEqual(0)
    expect(bounds.x + bounds.width).toBeLessThanOrEqual(width)
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
    ).toBeTruthy()
    await page.screenshot({
      path: `test-results/organized-layout-${browserName}-${width}.png`,
      fullPage: true,
    })
  }
})

test('selected files and folders move by dragging in grid and list, including parent breadcrumbs', async ({
  page,
  browserName,
}) => {
  await mkdir(page, '', '拖动')
  await mkdir(page, '拖动', '资料')
  await mkdir(page, '拖动', '收件箱')
  await mkdir(page, '拖动/资料', '子目录')
  await upload(page, '拖动', ['甲.txt', '乙.txt'])
  await open(page, '拖动')
  await page.getByRole('button', { name: '网格视图' }).click()
  await page.getByRole('checkbox', { name: '选择 甲.txt', exact: true }).check()
  await page.getByRole('checkbox', { name: '选择 资料', exact: true }).check()
  await drag(page, row(page, '拖动/甲.txt'), row(page, '拖动/收件箱'), browserName)
  await expect(page.getByRole('status')).toHaveText('已移动 2 项')
  await expect(row(page, '拖动/甲.txt')).toHaveCount(0)
  expect((await listing(page, '拖动/收件箱')).map((item) => item.name).sort()).toEqual(
    ['甲.txt', '资料'].sort(),
  )
  expect((await listing(page, '拖动/收件箱/资料')).map((item) => item.name)).toEqual(['子目录'])
  expect(
    await (
      await page.request.get(
        '/engine/files/' +
          encodeURIComponent('拖动') +
          '/' +
          encodeURIComponent('收件箱') +
          '/' +
          encodeURIComponent('甲.txt') +
          '?dl',
      )
    ).text(),
  ).toBe('拖动/甲.txt')
  await page.getByRole('button', { name: '列表视图' }).click()
  await page.getByRole('checkbox', { name: '选择 乙.txt', exact: true }).check()
  await drag(page, row(page, '拖动/乙.txt'), row(page, '拖动/收件箱'), browserName)
  await expect(page.getByRole('status')).toHaveText('已移动 1 项')
  await expect(row(page, '拖动/乙.txt')).toHaveCount(0)
  await page.getByRole('button', { name: '打开文件夹 收件箱', exact: true }).click()
  await expect(row(page, '拖动/收件箱/资料')).toBeVisible()
  await page.getByRole('checkbox', { name: '选择 资料', exact: true }).check()
  const parent = page
    .locator('.file-toolbar .breadcrumbs')
    .getByRole('button', { name: '拖动', exact: true })
  await drag(page, row(page, '拖动/收件箱/资料'), parent, browserName)
  await expect(row(page, '拖动/收件箱/资料')).toHaveCount(0)
  expect((await listing(page, '拖动/资料')).map((item) => item.name)).toEqual(['子目录'])
})

test('drag rejects invalid targets and name conflicts; partial retries move only the remainder', async ({
  page,
  browserName,
}) => {
  await mkdir(page, '', '中断')
  await mkdir(page, '中断', '目标')
  await upload(page, '中断', ['甲.txt', '乙.txt'])
  await open(page, '中断')
  // A drop onto itself and an untrusted drop with no local gesture cannot move files.
  const transfer = await page.evaluateHandle(() => new DataTransfer())
  await row(page, '中断/目标').dispatchEvent('dragstart', { dataTransfer: transfer })
  await row(page, '中断/目标').dispatchEvent('dragover', { dataTransfer: transfer })
  await expect(row(page, '中断/目标')).not.toHaveClass(/drop-target/)
  await row(page, '中断/目标').dispatchEvent('drop', { dataTransfer: transfer })
  await row(page, '中断/目标').dispatchEvent('drop', { dataTransfer: transfer })
  await transfer.dispose()
  await page.getByRole('button', { name: '取消选择', exact: true }).click()
  await page.getByRole('checkbox', { name: '选择 甲.txt', exact: true }).check()
  await page.getByRole('checkbox', { name: '选择 乙.txt', exact: true }).check()
  const attempts: string[] = []
  await page.route('**/api/files/move', async (route) => {
    attempts.push(route.request().postDataJSON().from)
    if (attempts.length === 2)
      await route.fulfill({ status: 503, json: { error: '测试中的临时中断' } })
    else await route.continue()
  })
  await drag(page, row(page, '中断/甲.txt'), row(page, '中断/目标'), browserName)
  await expect(page.getByRole('dialog').getByRole('alert')).toContainText(
    '已移动 1 项，剩余 1 项。测试中的临时中断',
  )
  await page.getByRole('button', { name: '重试', exact: true }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await expect(page.getByRole('status')).toHaveText('已移动 2 项')
  expect(attempts).toHaveLength(3)
  expect(attempts[2]).toBe(attempts[1])
  expect(attempts[2]).not.toBe(attempts[0])
  await upload(page, '中断', ['甲.txt'])
  await open(page, '中断')
  await page.getByRole('checkbox', { name: '选择 甲.txt', exact: true }).check()
  await drag(page, row(page, '中断/甲.txt'), row(page, '中断/目标'), browserName)
  await expect(page.getByRole('dialog').getByRole('alert')).toContainText(
    '目标位置有重名内容“甲.txt”',
  )
  expect(attempts).toHaveLength(3)
  expect((await listing(page, '中断')).map((item) => item.name)).toContain('甲.txt')
})

test('transfer record counts persist and missing or moved files show a modal without navigation', async ({
  page,
  browserName,
}) => {
  await page.goto('/?tab=transfers')
  await expect(page.locator('.section-heading h1')).toContainText('传输记录')
  await expect(page.locator('.section-heading .count-pill')).toHaveText('0')
  await mkdir(page, '', '记录')
  await mkdir(page, '记录', '目标')
  await upload(page, '记录', ['保留.txt', '删除.txt', '移动.txt'])
  await expect(page.locator('.section-heading .count-pill')).toHaveText('3')
  await page.reload()
  await expect(page.locator('.section-heading .count-pill')).toHaveText('3')
  const task = (name: string) => page.locator('.transfer-item').filter({ hasText: name })
  await task('保留.txt').getByRole('button', { name: '打开所在文件夹' }).click()
  await expect(row(page, '记录/保留.txt')).toBeVisible()
  await post(page, 'delete', { paths: ['记录/删除.txt'] })
  await post(page, 'move', { from: '记录/移动.txt', to: '记录/目标/移动.txt' })
  await page.goto('/?tab=transfers')
  for (const name of ['删除.txt', '移动.txt']) {
    await task(name).getByRole('button', { name: '打开所在文件夹' }).click()
    await expect(page.getByRole('dialog').getByRole('alert')).toHaveText('该文件可能已移动/已删除')
    expect(new URL(page.url()).searchParams.get('tab')).toBe('transfers')
    if (name === '删除.txt')
      await page.screenshot({
        path: `test-results/missing-transfer-${browserName}.png`,
        fullPage: true,
      })
    await page.getByRole('button', { name: '知道了', exact: true }).click()
  }
  await page.route('**/api/files?*', (route) =>
    route.fulfill({ status: 503, json: { error: '服务暂时不可用' } }),
  )
  await task('保留.txt').getByRole('button', { name: '打开所在文件夹' }).click()
  await expect(page.getByRole('dialog').getByRole('alert')).toHaveText('服务暂时不可用')
  await page.getByRole('button', { name: '知道了', exact: true }).click()
  await page.unroute('**/api/files?*')
  await post(page, 'delete', { paths: ['记录'] })
  await task('保留.txt').getByRole('button', { name: '打开所在文件夹' }).click()
  await expect(page.getByRole('dialog').getByRole('alert')).toHaveText('该文件可能已移动/已删除')
  await page.getByRole('button', { name: '知道了', exact: true }).click()
  await expect(page.locator('.section-heading .count-pill')).toHaveText('3')
  await page.getByRole('button', { name: '清除已完成', exact: true }).click()
  await page.reload()
  await expect(page.locator('.section-heading .count-pill')).toHaveText('0')
})
