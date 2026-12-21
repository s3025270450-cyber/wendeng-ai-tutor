import { readFile } from 'node:fs/promises'
import { test, expect, resize, settle, input, send } from './fixture.mjs'
import { spatial, batch } from './examples.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })
async function noOverflow(page) {
  await settle(page)
  const widths = await page.evaluate(() => [
    document.documentElement, ...document.querySelectorAll(
      'main, .scroll, .studio, .player, .view-tools, .timeline, .knobs, .notes, article, .actions, .verdict',
    ),
  ].filter(el => el.scrollWidth > el.clientWidth + 1).map(el => [el.className || el.tagName, el.scrollWidth, el.clientWidth]))
  expect(widths).toEqual([])
}
async function enlarge(page) {
  await button(page, '阅读字号').click()
  await button(page, '特大 150%').click()
  await button(page, '完成').click()
  await settle(page)
}

test('T07 三维模型的镜头、缩放、长标签及参数在转屏和网页全屏后保留', async ({ page, room }) => {
  // Capture the actual canvas projection, independent of the viewport and pixel ratio.
  await page.addInitScript(() => {
    Object.defineProperty(HTMLElement.prototype, 'requestFullscreen', { value: undefined })
    const proto = CanvasRenderingContext2D.prototype
    const arc = proto.arc
    const fillText = proto.fillText
    proto.arc = function (x, y, r, ...args) {
      const { clientWidth: w, clientHeight: h } = this.canvas
      const scale = Math.min(w, h)
      this.canvas.projection = [(x - w / 2) / scale, (y - h / 2) / scale, r / scale]
      return arc.call(this, x, y, r, ...args)
    }
    proto.fillText = function (label, ...args) {
      this.canvas.labelSize = parseFloat(this.font.match(/[.\d]+px/)?.[0] || '0')
      return fillText.call(this, label, ...args)
    }
  })
  room.spatial = spatial
  room.withScene = true
  await room.open()
  await input(page).fill('换个角度看')
  await send(page).click()
  const canvas = page.locator('canvas')
  await expect(canvas).toBeVisible()
  await expect(input(page)).toBeEditable()
  const read = async () => {
    await settle(page)
    return canvas.evaluate(el => ({ projection: el.projection, text: el.labelSize }))
  }
  const initial = await read()
  await button(page, '播放').click()
  await expect(button(page, '暂停')).toBeVisible()
  await button(page, '暂停').click()
  await page.getByLabel('播放速度').selectOption('1.5')
  await page.getByLabel('播放参数').selectOption('h')
  await page.getByLabel(spatial.controls[1].label, { exact: true }).fill('1.5')
  await expect(page.getByLabel('播放进度')).toHaveValue('0.75')
  const before = await read()
  await canvas.press('ArrowRight')
  await button(page, '向上旋转').click()
  await button(page, '放大').click()
  const rotated = await read()
  expect(rotated.projection[2]).toBeGreaterThan(before.projection[2])
  expect(rotated.projection[0]).not.toBeCloseTo(before.projection[0], 3)
  await enlarge(page)
  await resize(page, 320, 568)
  expect((await read()).text).toBeGreaterThan(initial.text * 1.3)
  await expect(page.locator('.legend')).toContainText(spatial.shapes[1].text)
  await expect(page.locator('.readings')).toContainText('高度 1.5 cm')
  await noOverflow(page)
  await button(page, '全屏演示').click()
  await expect(page.locator('.full-panel[open] .player')).toBeVisible()
  await resize(page, 844, 390)
  await page.locator('.player .readings').scrollIntoViewIfNeeded()
  await room.capture('横屏全屏读数')
  await noOverflow(page)
  await resize(page, 320, 568)
  await page.locator('.player canvas').scrollIntoViewIfNeeded()
  await room.capture('大字三维演示')
  await button(page, '退出全屏').click()
  await expect(page.locator('.full-panel')).not.toHaveAttribute('open', '')
  const after = await read()
  for (const [i, value] of rotated.projection.entries()) expect(after.projection[i]).toBeCloseTo(value, 4)
  await expect(page.getByLabel('播放速度')).toHaveValue('1.5')
  await expect(page.getByLabel('播放参数')).toHaveValue('h')
  await expect(page.getByLabel('播放进度')).toHaveValue('0.75')
  await input(page).fill('我写到一半的问题')
  await button(page, '带着参数提问').click()
  await expect(input(page)).toHaveValue(/高度 1.5 cm/)
  await button(page, '取消附带演示').click()
  await expect(input(page)).toHaveValue('我写到一半的问题')
})

test('T07 生成中切换课堂，迟到回复不覆盖当前课和需求', async ({ page, room }) => {
  room.extraLessons.push({ ...room.lesson, id: 'math', title: '函数图像' })
  room.spatial = spatial
  await resize(page, 1280, 800)
  await room.open('teacher')
  await page.locator('.door').click()
  await button(page, spatial.title).click()
  await page.getByLabel('在当前演示上修改').check()
  await page.getByLabel('演示需求').fill('为模型添加新的标记')
  const resume = room.hold()
  await button(page, '生成新版本').click()
  await expect.poll(() => room.demoRequest?.previous).toBe('spatial')
  await resize(page, 320, 568)
  await enlarge(page)
  await noOverflow(page)
  await button(page, '打开侧栏').click()
  await page.locator('aside .lesson').filter({ hasText: '函数图像' }).click()
  await expect(page.locator('.teacher h1')).toHaveText('函数图像')
  await page.locator('.door').click()
  await page.getByLabel('演示需求').fill('画出二次函数')
  const done = page.waitForResponse(r => r.request().method() === 'POST' && r.url().endsWith('/methane/demos'))
  resume()
  await (await done).finished()
  await settle(page)
  await expect(page.locator('.player-top')).toContainText('观察坐标轴上的动点')
  await expect(page.getByLabel('演示需求')).toHaveValue('画出二次函数')
  expect(room.count('POST /api/lessons/methane/demos')).toBe(1)
  expect(room.count('POST /api/lessons/math/demos')).toBe(0)
})

for (const pageName of ['offline', 'review']) {
  test('T07 独立化学评审、双栏重排、草稿恢复和导出反馈 ' + pageName, async ({ page, room }) => {
    await resize(page, 1280, 800)
    await page.goto(room.url + '/' + pageName + '.html')
    await expect(page.locator('article')).toHaveCount(2)
    const stacked = () => page.locator('article').evaluateAll(([a, b]) =>
      a.getBoundingClientRect().bottom <= b.getBoundingClientRect().top)
    expect(await stacked()).toBe(false)
    await enlarge(page)
    await resize(page, 320, 568)
    expect(await stacked()).toBe(true)
    await noOverflow(page)
    await expect(page.locator('.legend')).toContainText(spatial.shapes[1].text)
    await button(page, '全屏演示').click()
    await button(page, '退出全屏').click()
    await page.locator('.legend').scrollIntoViewIfNeeded()
    await room.capture('窄屏评审图例')
    const note = page.getByLabel('修改建议')
    await note.fill('对照两个球心的高度')
    await resize(page, 844, 265)
    await expect(note).toHaveValue('对照两个球心的高度')
    await page.reload()
    await expect(note).toHaveValue('对照两个球心的高度')
    await expect(note).toHaveCSS('font-size', '24px')
    for (const index of [0, 1]) {
      await page.locator('article').first().getByText('可以使用').click()
      await page.locator('article').last().getByText('需要补充解释').click()
      await button(page, '回复 A 更好').click()
      if (index === 0) await button(page, '下一组').click()
    }
    await resize(page, 320, 568)
    await noOverflow(page)
    await button(page, '导出反馈').scrollIntoViewIfNeeded()
    await room.capture('评审完成')
    const download = page.waitForEvent('download')
    await button(page, '导出反馈').click()
    const file = await download
    const data = JSON.parse(await readFile(await file.path(), 'utf8'))
    expect(data).toEqual({ id: batch.id, marks: ['对照两个球心的高度', ''].map(note => ({
      A: ['可以使用'], B: ['需要补充解释'], choice: 'a', note,
    })) })
    expect(room.requests).toEqual([])
  })
}
