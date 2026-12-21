import {
  test, expect, resize, settle, input, send, chat, create, switchTo, assertComposer,
} from './fixture.mjs'

for (const [width, height] of [[390, 320], [844, 265]]) {
  test('T01 短屏可滚动进入体验班 ' + width + '×' + height, async ({ room, page }) => {
    await resize(page, width, height)
    await room.open(null)
    await room.capture('打开体验码页')
    await page.getByPlaceholder('输入体验码').fill('DEMO-ONLY')
    const submit = page.getByRole('button', { name: '进入体验班' })
    await submit.scrollIntoViewIfNeeded()
    expect((await room.capture('滚动到提交')).entry).toMatchObject({ inside: true, hit: true })
    await submit.click()
    await expect(page.locator('.studio')).toBeVisible()
    expect(room.count('POST /api/enter')).toBe(1)
  })
}

for (const [width, height] of [[320, 568], [375, 667], [390, 844], [430, 932], [844, 390],
  [768, 1024], [1024, 768], [1280, 800]]) {
  test.describe('T02 ' + width + '×' + height, () => {
    test.use({ viewport: { width, height }, hasTouch: width < 1024 })
    test('体验码、切学生、首次提问和追问', async ({ room, page }) => {
      await room.open(null)
      await page.getByPlaceholder('输入体验码').fill('DEMO-ONLY')
      await page.getByRole('button', { name: '进入体验班' }).click()
      await expect(page.locator('.studio')).toBeVisible()
      await room.capture('教师首页')
      await switchTo(page, '小禾')
      const prompt = page.locator('.idea').first()
      await prompt.click()
      await expect(input(page)).toHaveValue('为什么甲烷不是平面的？')
      await input(page).blur()
      await input(page).focus()
      assertComposer(await room.capture('学生提问'))
      await send(page).click()
      await expect(page.locator('.assistant .rich')).toHaveText(room.reply)
      await expect(input(page)).toBeEnabled()
      await input(page).fill('我想再换一个方向看。')
      assertComposer(await room.capture('追问前'))
      await send(page).click()
      await expect(input(page)).toBeEnabled()
      await expect(page.locator('.assistant .rich')).toHaveCount(2)
      await expect(page.locator('.bubble').last()).toHaveText('我想再换一个方向看。')
      expect(room.count(create)).toBe(1)
      expect(room.count(chat)).toBe(2)
      expect(room.question.head).toBe('a1')
    })
  })
}

test.describe('触屏', () => {
  test.use({ hasTouch: true })
  test('T03 多行输入、模拟短视口与高度恢复', async ({ page, room }) => {
    await room.open()
    const text = '我想把四个原子画在平面上，\n为什么这里不能画成正方形？'
    await input(page).fill(text)
    const before = await room.capture('输入前')
    await resize(page, 390, 320)
    assertComposer(await room.capture('可用高度缩小'))
    await expect(input(page)).toHaveValue(text)
    await send(page).tap()
    await expect(input(page)).toBeEnabled()
    await resize(page, 390, 844)
    const after = await room.capture('恢复高度')
    assertComposer(after)
    expect(Math.abs(after.layout.top - before.layout.top)).toBeLessThanOrEqual(1)
    expect(Math.abs(after.layout.bottom - before.layout.bottom)).toBeLessThanOrEqual(1)
    expect(room.question.text).toBe(text)
    expect(room.count(chat)).toBe(1)
  })
})

test('T03 中文选词的回车不提前发送', async ({ page, room }) => {
  await room.open()
  await input(page).fill('这个角度')
  await input(page).dispatchEvent('keydown', { key: 'Enter', isComposing: true, bubbles: true })
  await settle(page)
  await expect(input(page)).toHaveValue('这个角度')
  expect(room.count(create)).toBe(0)
  await input(page).press('Enter')
  await expect(page.locator('.bubble')).toHaveText('这个角度')
  await expect(input(page)).toBeEnabled()
  expect(room.count(chat)).toBe(1)
})

test('T04 回看首条消息时，流式回复不应拉回底部', async ({ page, room }) => {
  room.history(14)
  const resume = room.hold()
  await room.open()
  await input(page).fill('我的新问题')
  await send(page).click()
  const reply = page.locator('.assistant .rich').last()
  await expect(reply).toHaveText(room.reply.slice(0, 4))
  await expect(page.locator('.rich p').first()).toBeVisible()
  const first = page.locator('.bubble').first()
  await first.scrollIntoViewIfNeeded()
  await expect(first).toBeInViewport()
  const before = await room.capture('回看第一问')
  expect(before.scroll.scrollHeight).toBeGreaterThan(2 * before.scroll.height)
  resume()
  await expect(reply).toHaveText(room.reply)
  await expect(input(page)).toBeEnabled()
  const after = await room.capture('回复结束时')
  expect(room.count(chat)).toBe(1)
  expect(room.errors).toEqual([])
  expect(Math.abs(after.scroll.scrollTop - before.scroll.scrollTop), '阅读位置不应被拉走').toBeLessThan(24)
  await expect(first).toBeInViewport()
  await page.getByRole('button', { name: '有新回复' }).click()
  await expect(reply).toBeInViewport()
  await expect(page.getByRole('button', { name: '有新回复' })).toHaveCount(0)
})

test('T05 窄屏长标题、化学式与长数学公式可局部查看', async ({ page, room }) => {
  await resize(page, 320, 568)
  room.lesson.title = '空间结构与有机化合物反应原理综合复习课（含拓展问题和课后思考）'
  room.reply = '先看反应式 $\\ce{CH4 + 2O2 -> CO2 + 2H2O}$。\n\n再看展开式：\n\n$$' +
    'S=' + Array.from({ length: 20 }, (_, i) => 'a_{' + (i + 1) + '}').join('+') + '$$'
  await room.open()
  await room.capture('长标题')
  await input(page).fill('能展示两个式子吗？')
  await send(page).click()
  await expect(page.locator('.katex')).toHaveCount(2)
  await expect(page.locator('.katex-error')).toHaveCount(0)
  await expect(input(page)).toBeEnabled()
  const eq = page.locator('.katex-display')
  await eq.scrollIntoViewIfNeeded()
  const m = await room.capture('长公式左端')
  assertComposer(m)
  expect(m.scroll.scrollWidth).toBeLessThanOrEqual(m.scroll.width + 1)
  const moved = await eq.evaluate(el => {
    for (let box = el; box && !box.matches('.scroll'); box = box.parentElement) {
      if (box.scrollWidth <= box.clientWidth || !/auto|scroll/.test(getComputedStyle(box).overflowX)) continue
      box.scrollLeft = box.scrollWidth
      return box.scrollLeft > 0 && Math.abs(box.scrollLeft + box.clientWidth - box.scrollWidth) <= 1
    }
    return el.scrollWidth <= el.clientWidth && el.querySelector('.katex').scrollWidth <= el.clientWidth
  })
  expect(moved, '公式末端可到达').toBe(true)
  await room.capture('长公式右端')
})

test('T05 根字号调大时，正文和输入文字应同步增长', async ({ page, room }) => {
  await resize(page, 320, 568)
  room.history(1)
  await room.open()
  await expect(page.locator('.rich p')).toBeVisible()
  await input(page).fill('我觉得还可以这样推导。')
  const base = await room.capture('字号100%')
  const root = await page.evaluate(() => parseFloat(getComputedStyle(document.documentElement).fontSize))
  const results = []
  for (const scale of [1.15, 1.3, 1.5, 2]) {
    const actual = await page.evaluate(size => {
      document.documentElement.style.fontSize = size + 'px'
      return parseFloat(getComputedStyle(document.documentElement).fontSize)
    }, root * scale)
    expect(actual).toBeCloseTo(root * scale, 1)
    const m = await room.capture('根字号' + Math.round(scale * 100) + '%')
    assertComposer(m)
    results.push({ scale, answer: m.answer.font / base.answer.font, input: m.input.font / base.input.font })
  }
  expect(room.errors).toEqual([])
  expect(results.filter(r => r.answer < r.scale - 0.05 || r.input < r.scale - 0.05)).toEqual([])
})

test('T05 四档字号、刷新和恢复默认，窄屏与横屏均可操作', async ({ room, page }) => {
  await resize(page, 320, 568)
  await room.open()
  const trigger = page.getByRole('button', { name: '阅读字号' })
  const panel = page.getByRole('dialog', { name: '阅读字号' })
  const font = () => input(page).evaluate(el => parseFloat(getComputedStyle(el).fontSize))
  const base = await font()
  await trigger.click()
  for (const percent of [100, 115, 130, 150]) {
    const option = panel.getByRole('button', { name: new RegExp(percent + '%') })
    await option.click()
    await expect(option).toHaveAttribute('aria-pressed', 'true')
    expect(await font()).toBeCloseTo(base * percent / 100, 1)
  }
  await resize(page, 844, 265)
  await panel.getByRole('button', { name: '完成' }).click()
  await page.reload()
  await expect(input(page)).toBeEnabled()
  expect(await font()).toBeCloseTo(base * 1.5, 1)
  await resize(page, 320, 568)
  assertComposer(await room.capture('特大字号'))
  await trigger.click()
  await panel.getByRole('button', { name: '标准 100%' }).click()
  await panel.getByRole('button', { name: '完成' }).click()
  expect(await font()).toBe(base)
})

test('T05 本地存储不可用时，登录前设置的字号仍能带入课堂', async ({ room, page }) => {
  await page.addInitScript(() => Object.defineProperty(window, 'localStorage', {
    get() { throw new Error('模拟禁用存储') },
  }))
  await room.open(null)
  await page.getByRole('button', { name: '阅读字号' }).click()
  await page.getByRole('button', { name: '特大 150%' }).click()
  await expect(page.getByText(/本次调整仍有效/)).toBeVisible()
  await page.getByRole('button', { name: '完成' }).click()
  await page.getByPlaceholder('输入体验码').fill('DEMO-ONLY')
  await page.getByRole('button', { name: '进入体验班' }).click()
  await expect(page.locator('.studio')).toBeVisible()
  await switchTo(page, '小禾')
  await expect(input(page)).toHaveCSS('font-size', '24px')
})

test('T03 模拟可视区上移、键盘遮挡、缩放及恢复，工作区不残留偏移', async ({ room, page }) => {
  await page.addInitScript(() => {
    const viewport = Object.assign(new EventTarget(), { height: 844, width: 390, scale: 1, offsetTop: 0, offsetLeft: 0 })
    Object.defineProperty(window, 'visualViewport', { value: viewport })
  })
  room.history(3)
  await room.open()
  await page.getByRole('button', { name: '阅读字号' }).click()
  await page.getByRole('button', { name: '特大 150%' }).click()
  await page.getByRole('button', { name: '完成' }).click()
  await input(page).fill('还没写完')
  const simulate = async (height, offsetTop, scale = 1) => {
    await page.evaluate(data => {
      Object.assign(visualViewport, data)
      visualViewport.dispatchEvent(new Event('resize'))
    }, { height, offsetTop, scale })
    await settle(page)
  }
  const layout = page.locator('.layout')
  for (const top of [0, 66, 210]) {
    await simulate(265, top)
    const m = await room.capture('可视区偏移' + top, false)
    assertComposer(m)
    expect(m.layout.top).toBe(0)
    expect(m.layout.bottom).toBe(844)
  }
  const target = (await send(page).boundingBox())
  await page.mouse.move(target.x + target.width / 2, target.y + target.height / 2)
  await page.mouse.down()
  await settle(page)
  expect((await send(page).boundingBox()).y).toBeCloseTo(target.y, 0)
  await page.mouse.up()
  await expect(input(page)).toBeEditable()
  expect(room.count(chat)).toBe(1)
  await input(page).fill('还没写完')
  await simulate(265, 66, 1.8)
  expect(await layout.evaluate(el => el.style.getPropertyValue('--covered-bottom'))).toBe('')
  await simulate(350, 0)
  await input(page).blur()
  await settle(page)
  expect(await layout.evaluate(el => el.style.getPropertyValue('--covered-bottom'))).toBe('')
  await simulate(844, 0)
  await page.evaluate(() => window.dispatchEvent(new Event('pageshow')))
  assertComposer(await room.capture('收起并恢复前台'))
  await expect(input(page)).toHaveValue('还没写完')
})

test('T04 回看中段时重排和上方内容增高，阅读段留在屏内', async ({ room, page }) => {
  room.history(12)
  await room.open()
  const reading = page.locator('[data-turn=a6] .rich p')
  await reading.evaluate(el => el.scrollIntoView({ block: 'start' }))
  await settle(page)
  await page.locator('[data-turn=a2] .rich').evaluate(el => el.style.paddingTop = '650px')
  await settle(page)
  await expect(reading).toBeInViewport()
  await resize(page, 844, 390)
  await expect(reading).toBeInViewport()
  await page.getByRole('button', { name: '阅读字号' }).click()
  await page.getByRole('button', { name: '特大 150%' }).click()
  await page.getByRole('button', { name: '完成' }).click()
  await resize(page, 390, 844)
  await expect(reading).toBeInViewport()
})
