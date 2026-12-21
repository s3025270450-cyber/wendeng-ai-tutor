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
