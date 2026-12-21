import { test as base, expect } from '@playwright/test'
import { classroom } from './classroom.mjs'

export { expect }

export const test = base.extend({
  room: async ({ page, context, browser }, use, info) => {
    const room = await classroom()
    const samples = []
    try {
      await context.route('**/*', route => {
        const url = new URL(route.request().url())
        if (url.origin === room.url) return route.continue()
        room.errors.push('页面发起非测试地址请求，已阻止 ' + url.origin)
        return route.abort()
      })
      page.on('pageerror', error => room.errors.push(error.message))
      room.open = async (me = 'student', waitForLesson = true) => {
        room.me = me
        await page.goto(room.url)
        const marker = { student: '.composer', teacher: '.studio' }[me] ?? '.entry-card'
        await expect(page.locator(marker)).toBeVisible()
        if (me && waitForLesson) await expect(page.locator('aside .profile')).toBeEnabled()
      }
      room.capture = async (name, screenshot = true) => {
        await settle(page)
        const sizes = await measure(page)
        samples.push({ name, ...sizes })
        if (screenshot) await info.attach(name, {
          body: await page.screenshot({ animations: 'disabled' }), contentType: 'image/png',
        })
        return sizes
      }
      room.count = key => room.requests.filter(r => r === key).length
      await use(room)
    } finally {
      await room.close()
      const report = { engine: info.project.name, version: browser.version(),
        samples, requests: room.requests, errors: room.errors }
      await info.attach('geometry.json', {
        contentType: 'application/json', body: Buffer.from(JSON.stringify(report, null, 2)),
      })
      expect(room.errors, '页面异常或未模拟的请求').toEqual([])
    }
  },
})

export async function settle(page) {
  await page.evaluate(async () => {
    await document.fonts.ready
    await new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))
  })
}

export async function resize(page, width, height) {
  await page.setViewportSize({ width, height })
  await settle(page)
}

// Check the visible box and real hit target. Hidden overflow must not make the test pass.
export function measure(page) {
  return page.evaluate(() => {
    const v = window.visualViewport
    const viewport = {
      width: innerWidth, height: innerHeight, visibleWidth: v?.width ?? innerWidth,
      visibleHeight: v?.height ?? innerHeight, left: v?.offsetLeft ?? 0, top: v?.offsetTop ?? 0,
      scale: v?.scale ?? 1, scrollX, scrollY, pageWidth: document.documentElement.scrollWidth,
      focus: document.activeElement?.tagName, touch: matchMedia('(pointer: coarse)').matches,
    }
    function box(selector) {
      const el = document.querySelector(selector)
      if (!el || !el.getClientRects().length || getComputedStyle(el).visibility !== 'visible') return null
      const { left, top, right, bottom, width, height } = el.getBoundingClientRect()
      const inside = left >= viewport.left - 1 && top >= viewport.top - 1 &&
        bottom <= viewport.top + viewport.visibleHeight + 1 &&
        right <= viewport.left + viewport.visibleWidth + 1
      const hit = (x, y) => el.contains(document.elementFromPoint(x, y))
      return { left, top, right, bottom, width, height, inside,
        hit: hit(left + width / 2, top + height / 2),
        scrollTop: el.scrollTop, scrollHeight: el.scrollHeight, scrollWidth: el.scrollWidth,
        font: parseFloat(getComputedStyle(el).fontSize) }
    }
    return { viewport, layout: box('.layout'), header: box('header'), side: box('aside .lesson'),
      menu: box('[aria-label="打开侧栏"]'), scroll: box('main .scroll'), entry: box('.entry-card .primary'),
      input: box('.composer textarea'), send: box('.send'), formula: box('.katex-display'),
      answer: box('.rich'), player: box('.player'), modal: box('.dialog') }
  })
}

export function assertComposer(m) {
  expect(m.viewport.pageWidth).toBeLessThanOrEqual(m.viewport.width + 1)
  expect(m.send, '发送按钮必须完整可点').toMatchObject({ inside: true, hit: true })
  expect(m.input, '输入框必须完整可点').toMatchObject({ inside: true, hit: true })
  expect(m.scroll.height, '至少保留一行可读内容').toBeGreaterThanOrEqual(24)
}

export async function switchTo(page, name) {
  const quick = page.getByLabel('切换体验身份')
  await (await quick.isVisible() ? quick : page.locator('aside .profile')).click()
  await page.getByRole('dialog').getByRole('button', { name: new RegExp(name) }).click()
  await expect(page.locator(name === '林老师' ? '.studio' : '.composer')).toBeVisible()
}

export const input = page => page.getByLabel('输入问题')
export const send = page => page.getByRole('button', { name: '发送', exact: true })
export const chat = 'POST /api/branches/thread/chat'
export const create = 'POST /api/lessons/methane/branches'

// Mark only the final, targeted assertion. Setup errors and unrelated failures must stay red.
export function knownDefect(reason) {
  if (process.env.WENDENG_STRICT !== '1') test.fail(true, reason)
}
