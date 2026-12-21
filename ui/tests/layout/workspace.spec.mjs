import {
  test, expect, resize, input, send, chat, create, switchTo, assertComposer,
} from './fixture.mjs'

test('T06 跨布局边界，课堂入口、资料、草稿和进行中的提问保留', async ({ page, room }) => {
  await resize(page, 1280, 800)
  await room.open()
  await page.getByLabel('本课资料', { exact: true }).click()
  await page.getByRole('button', { name: '只参考这份' }).click()
  const intent = page.getByLabel('本轮讲解方式')
  await intent.selectOption('hint')
  const draft = '先不要告诉我结论。'
  await input(page).fill(draft)
  for (const width of [1280, 932, 913, 912, 911, 901, 900, 899, 880, 861, 860, 859, 721, 720, 719,
    601, 600, 599, 480, 479, 401, 400, 399, 371, 370, 369, 320, 390, 1280]) {
    await resize(page, width, width === 932 ? 430 : 800)
    const m = await room.capture('宽度' + width, [932, 901, 880, 390, 1280].includes(width))
    assertComposer(m)
    expect([m.menu, m.side].some(x => x?.inside && x.hit), width + 'px 宽的课堂入口').toBe(true)
    await expect(input(page)).toHaveValue(draft)
    await expect(intent).toHaveValue('hint')
    if (width === 880 || width === 390) {
      if (m.menu?.hit) await page.getByLabel('打开侧栏').click()
      await expect(page.locator('aside .lesson')).toBeInViewport()
      if (m.menu?.hit) await page.getByLabel('关闭侧栏').click()
    }
  }
  const resume = room.hold()
  await send(page).click()
  await expect(page.locator('.assistant .rich')).toHaveText(room.reply.slice(0, 4))
  await resize(page, 390, 844)
  await resize(page, 1280, 800)
  resume()
  await expect(input(page)).toBeEnabled()
  await expect(page.locator('.assistant .rich')).toHaveText(room.reply)
  expect(room.question).toMatchObject({ text: draft, intent: 'hint', material: 'book' })
  expect(room.count(create)).toBe(1)
  expect(room.count(chat)).toBe(1)
})

test('T07 教师制作演示时转屏，参数及播放进度保留', async ({ room, page }) => {
  await room.open('teacher')
  await page.getByRole('button', { name: /教学演示/ }).click()
  const prompt = page.getByLabel('演示需求')
  await prompt.fill('让动点沿横轴移动')
  await page.getByLabel('在当前演示上修改').check()
  await resize(page, 844, 390)
  await expect(prompt).toHaveValue('让动点沿横轴移动')
  const resume = room.hold()
  await page.getByRole('button', { name: '生成新版本' }).click()
  await expect.poll(() => room.demoRequest?.previous).toBe('axis')
  await resize(page, 390, 844)
  await expect(prompt).toBeDisabled()
  resume()
  await expect(page.locator('.player-top')).toContainText('修改后的动点')
  const knob = page.getByLabel('横坐标', { exact: true })
  await knob.fill('3')
  const progress = page.getByLabel('播放进度')
  await expect(progress).toHaveValue('0.75')
  await page.getByLabel('全屏演示').click()
  await page.getByLabel('退出全屏').click()
  await resize(page, 844, 390)
  await expect(knob).toHaveValue('3')
  await expect(progress).toHaveValue('0.75')
  await page.locator('canvas').scrollIntoViewIfNeeded()
  await room.capture('转屏后演示')
  expect(room.count('POST /api/lessons/methane/demos')).toBe(1)
})

test('T07 学生改变演示参数后继续追问', async ({ room, page }) => {
  room.withScene = true
  await room.open()
  await input(page).fill('能画出来吗？')
  await send(page).click()
  await expect(page.locator('canvas')).toBeVisible()
  await expect(input(page)).toBeEnabled()
  await page.getByLabel('横坐标', { exact: true }).fill('2')
  await resize(page, 844, 390)
  await resize(page, 390, 844)
  await page.getByRole('button', { name: '带着参数提问' }).click()
  await expect(input(page)).toHaveValue(/横坐标 2 cm/)
  assertComposer(await room.capture('附带演示参数'))
  room.withScene = false
  await send(page).click()
  await expect(input(page)).toBeEnabled()
  expect(room.question.demo_message).toBe('a1')
  expect(room.question.text).toContain('横坐标 2 cm')
  expect(room.count(chat)).toBe(2)
})

test('T08 学生分享、教师写批注并转屏、学生查看原回答', async ({ room, page }) => {
  room.history(1)
  await room.open()
  await page.getByRole('button', { name: '分享给老师' }).click()
  await page.getByRole('button', { name: '确认分享' }).click()
  await expect(page.getByText('已分享 · 撤回')).toBeVisible()
  await switchTo(page, '林老师')
  await page.getByRole('button', { name: '阅读字号' }).click()
  await page.getByRole('button', { name: '特大 150%' }).click()
  await page.getByRole('button', { name: '完成' }).click()
  await page.getByRole('button', { name: '添加批注' }).click()
  const note = '建议从正上方和侧面分别观察，再对比你的草图。'
  const field = page.getByRole('dialog').locator('textarea')
  await field.fill(note)
  await resize(page, 844, 390)
  await expect(field).toHaveValue(note)
  await room.capture('教师横屏批注')
  await page.getByRole('button', { name: '保存批注' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await resize(page, 390, 844)
  await switchTo(page, '小禾')
  await expect(page.locator('.assistant .callout')).toContainText(note)
  await room.capture('学生查看批注')
  expect(room.count('PUT /api/messages/a1/note')).toBe(1)
})

test('T09 短屏长资料、嵌套滚动与返回阅读位置', async ({ room, page }) => {
  room.history(8)
  await room.open()
  await expect(page.locator('.rich p').first()).toBeVisible()
  await page.locator('.bubble').first().scrollIntoViewIfNeeded()
  const before = await room.capture('打开资料前', false)
  const trigger = page.getByLabel('本课资料', { exact: true })
  await trigger.click()
  await resize(page, 390, 320)
  const paper = page.locator('.paper')
  await expect(paper).toContainText('资料末尾')
  const end = await paper.evaluate(el => {
    el.scrollTop = el.scrollHeight
    return el.scrollHeight - el.scrollTop - el.clientHeight
  })
  expect(Math.abs(end)).toBeLessThanOrEqual(1)
  const accept = page.getByRole('button', { name: '只参考这份' })
  await accept.scrollIntoViewIfNeeded()
  await room.capture('短屏资料末尾')
  await accept.click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  await resize(page, 390, 844)
  const after = await room.capture('返回会话', false)
  expect(Math.abs(after.scroll.scrollTop - before.scroll.scrollTop)).toBeLessThan(24)
})

test('T09 键盘关闭资料后，焦点回到触发按钮', async ({ room, page }) => {
  await room.open()
  const trigger = page.getByLabel('本课资料', { exact: true })
  await trigger.focus()
  await trigger.press('Enter')
  const dismiss = page.getByRole('dialog').getByLabel('关闭')
  await dismiss.focus()
  await dismiss.press('Escape')
  await expect(page.getByRole('dialog')).toHaveCount(0)
  const m = await room.capture('关闭弹窗后', false)
  expect(room.errors).toEqual([])
  expect(await trigger.evaluate(el => document.activeElement === el), m.viewport.focus).toBe(true)
})

test('T10 历史消息加载较慢时，提前键入的草稿不能消失', async ({ page, room }) => {
  room.history(2)
  const gate = Promise.withResolvers()
  room.loadingHistory = gate.promise
  await room.open('student', false)
  await expect.poll(() => room.count('GET /api/branches/thread')).toBe(1)
  const text = '我有一个新的想法'
  const editable = await input(page).isEditable()
  if (editable) {
    await input(page).fill(text)
    await expect(input(page)).toHaveValue(text)
  }
  await room.capture('历史消息返回前')
  gate.resolve()
  await expect(page.locator('.bubble')).toHaveCount(2)
  await expect(input(page)).toBeEditable()
  await room.capture('历史消息返回后')
  expect(room.count(chat)).toBe(0)
  expect(room.errors).toEqual([])
  const lost = editable && await input(page).inputValue() !== text
  expect(lost, '可编辑状态下输入的内容应保留').toBe(false)
})

test('T10 流式响应在问题确认前中断，保留草稿并允许手动重试', async ({ page, room }) => {
  room.disconnect = true
  await room.open()
  const draft = '这一段我有点困惑'
  await input(page).fill(draft)
  await send(page).click()
  await expect(page.getByRole('status')).toBeVisible()
  await expect(input(page)).toBeEnabled()
  await expect(input(page)).toHaveValue(draft)
  await room.capture('网络中断')
  await page.getByRole('status').getByRole('button').click()
  room.disconnect = false
  expect(room.count(chat)).toBe(1)
  await send(page).click()
  await expect(page.locator('.assistant .rich')).toHaveText(room.reply)
  await expect(page.locator('.bubble')).toHaveCount(1)
  expect(room.count(chat)).toBe(2)
  expect(room.count(create)).toBe(1)
})

test('T10 体验失效后重新进入，另一身份看不到原草稿', async ({ page, room }) => {
  await room.open()
  await input(page).fill('只属于当前身份的草稿')
  room.me = null
  await send(page).click()
  await expect(page.getByPlaceholder('输入体验码')).toBeVisible()
  await page.getByPlaceholder('输入体验码').fill('DEMO-ONLY')
  await page.getByRole('button', { name: '进入体验班' }).click()
  await expect(page.locator('.studio')).toBeVisible()
  await switchTo(page, '小雨')
  await expect(input(page)).toHaveValue('')
  await expect(page.locator('.bubble')).toHaveCount(0)
  expect(room.count(chat)).toBe(0)
})
