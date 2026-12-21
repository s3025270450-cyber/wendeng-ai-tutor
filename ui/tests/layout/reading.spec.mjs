import {
  test, expect, resize, settle, input, send, chat, create, switchTo, assertComposer, knownDefect,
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
  knownDefect('追加回复会强制滚到底部，见两个截图和 scroll.scrollTop')
  expect(Math.abs(after.scroll.scrollTop - before.scroll.scrollTop), '阅读位置不应被拉走').toBeLessThan(24)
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
  knownDefect('现有正文和输入框使用固定像素字号，修改根字号不能放大这两处文字')
  expect(results.filter(r => r.answer < r.scale - 0.05 || r.input < r.scale - 0.05)).toEqual([])
})
