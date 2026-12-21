import { test, expect, resize, input, send, chat, assertComposer } from './fixture.mjs'

// Passive measurements only. Never serialize input values, markup, identity or key events.
test('T03 窄屏聚焦、横屏、收起、回到竖屏的视口事件', async ({ room, page }, info) => {
  await page.addInitScript(() => {
    const events = window.testViewportEvents = []
    const record = source => {
      const area = document.querySelector('.layout')?.getBoundingClientRect()
      const v = window.visualViewport
      events.push({ source, time: Math.round(performance.now()), focus: document.activeElement?.tagName,
        width: innerWidth, height: innerHeight, scrollY, visibleHeight: v?.height,
        offsetTop: v?.offsetTop, scale: v?.scale, top: area?.top, bottom: area?.bottom })
    }
    for (const type of ['focusin', 'focusout', 'resize', 'pageshow', 'scroll', 'visibilitychange']) {
      window.addEventListener(type, () => record(type), true)
    }
    for (const type of ['resize', 'scroll']) {
      window.visualViewport?.addEventListener(type, () => record('visualViewport.' + type))
    }
  })
  await room.open()
  try {
    await page.locator('.idea').first().click()
    await expect(input(page)).toBeFocused()
    for (const [w, h] of [[390, 360], [844, 265], [844, 390], [390, 844]]) {
      if (h === 390) await input(page).blur()
      await resize(page, w, h)
      const m = await room.capture(w + '×' + h)
      assertComposer(m)
      expect(Math.abs(m.layout.top - m.viewport.top)).toBeLessThanOrEqual(1)
      expect(Math.abs(m.layout.bottom - (m.viewport.top + m.viewport.visibleHeight))).toBeLessThanOrEqual(1)
    }
    await expect(input(page)).toHaveValue('为什么甲烷不是平面的？')
  } finally {
    const events = await page.evaluate(() => window.testViewportEvents)
    await info.attach('viewport-events.json', {
      body: Buffer.from(JSON.stringify(events, null, 2)), contentType: 'application/json',
    })
  }
})

// A separate stress test from root-font inheritance. Enlarge existing text boxes directly.
// This does not simulate an OS setting or imply a functioning font preference in the app.
for (const [width, height, scale] of [[390, 320, 1.5], [320, 568, 2]]) {
  test('T05 局部文字放大 ' + scale * 100 + '% 后可发送 ' + width + '×' + height, async ({ room, page }) => {
    await resize(page, width, height)
    room.history(1)
    await room.open()
    await expect(page.locator('.rich p')).toBeVisible()
    await input(page).fill('我还想再推导一步，\n这里可不可以反过来想？')
    const before = await room.capture('原始字号', false)
    await page.evaluate(factor => {
      const targets = document.querySelectorAll(
        '.rich, .bubble, .by, .composer textarea, .bar select, .bar button, .foot, .sub, header button, .crumb',
      )
      const changes = Array.from(targets, el => [el, parseFloat(getComputedStyle(el).fontSize) * factor])
      for (const [el, size] of changes) el.style.fontSize = size + 'px'
    }, scale)
    const after = await room.capture('局部文字放大')
    expect(after.answer.font).toBeCloseTo(before.answer.font * scale)
    expect(after.input.font).toBeCloseTo(before.input.font * scale)
    assertComposer(after)
    await send(page).click()
    await expect(page.locator('.bubble').last()).toHaveText('我还想再推导一步，\n这里可不可以反过来想？')
    await expect(input(page)).toBeEnabled()
    expect(room.count(chat)).toBe(1)
  })
}

test('T05 带资料和讲解方式的工作区，500 组容器宽高与根字号组合', async ({ page, room }, info) => {
  await resize(page, 1600, 980)
  room.history(1)
  await room.open()
  await input(page).fill('这是我准备提出的问题')
  await page.getByLabel('本课资料', { exact: true }).click()
  await page.getByText('只参考这份').click()
  await page.locator('.bar select').selectOption('guided')
  // Resize the component itself. This covers desktop split panes independently
  // of viewport media queries, without emulating a device or changing browser zoom.
  const result = await page.evaluate(() => {
    const errors = []
    const layout = document.querySelector('.layout')
    const primary = document.querySelector('.send')
    const nodes = document.querySelectorAll('header,.bar,.context-chips,main,.composer,.scroll,.sub,.bottom')
    const widths = [320, 340, 360, 375, 390, 405, 430, 460, 500, 550, 600, 640, 720,
      760, 844, 880, 912, 913, 932, 1000, 1100, 1200, 1280, 1400, 1500]
    const sizes = [16, 18.4, 20.8, 24, 32]
    const heights = [265, 390, 568, 844]
    let total = 0
    for (const size of sizes) {
      document.documentElement.style.fontSize = size + 'px'
      for (const width of widths) {
        for (const height of heights) {
          layout.style.width = width + 'px'
          layout.style.height = height + 'px'
          total++
          const overflow = Array.from(nodes).filter(el => el.scrollWidth > el.clientWidth + 1)
            .map(el => el.className || el.tagName)
          const box = primary.getBoundingClientRect()
          if (overflow.length || box.bottom > height + 1 || box.right > width + 1 || box.width < 44 ||
              !primary.contains(document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2)))
            errors.push({ size, width, height, overflow, bottom: box.bottom, right: box.right })
        }
      }
    }
    layout.style.removeProperty('width')
    layout.style.removeProperty('height')
    document.documentElement.style.removeProperty('font-size')
    return { widths, heights, sizes, total, errors }
  })
  await info.attach('containers.json', { body: Buffer.from(JSON.stringify(result)), contentType: 'application/json' })
  expect(result.total).toBe(500)
  expect(result.errors).toEqual([])
  await expect(input(page)).toHaveValue('这是我准备提出的问题')
  await expect(page.locator('.bar select')).toHaveValue('guided')
  await expect(page.getByLabel('取消指定资料')).toBeVisible()
  expect(room.count(chat)).toBe(0)
})

test('T03 无可视区接口时，带安全边距的横屏仍能输入和发送', async ({ page, room }) => {
  await page.addInitScript(() => Object.defineProperty(window, 'visualViewport', { value: null }))
  await resize(page, 844, 320)
  await room.open()
  await page.evaluate(() => {
    const style = document.documentElement.style
    style.setProperty('--safe-start', '44px')
    style.setProperty('--safe-end', '44px')
    style.setProperty('--safe-bottom', '21px')
    style.setProperty('--reading-scale', '150%')
  })
  await input(page).fill('横屏模拟输入')
  const m = await room.capture('横屏安全区域')
  assertComposer(m)
  expect(m.send.right).toBeLessThanOrEqual(800)
  expect(m.send.bottom).toBeLessThanOrEqual(299)
  expect(m.input.left).toBeGreaterThanOrEqual(44)
  await send(page).click()
  await expect(input(page)).toBeEditable()
  expect(room.count(chat)).toBe(1)
})
