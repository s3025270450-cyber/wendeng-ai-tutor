import { test, expect, resize, input, send } from './fixture.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })
async function pages(page, room) {
  room.handouts = [{
    id: 'scan', title: '板书.pdf', kind: 'pdf', revision: 1, content: '',
    pages: [{ text: '第一页', checked: false }, { text: '', checked: false }],
  }]
  await page.route('**/api/materials/scan/pages/*', async route => {
    if (route.request().method() === 'PUT') {
      const { text, revision } = route.request().postDataJSON()
      expect(revision).toBe(1)
      const doc = room.handouts[0]
      doc.pages[1] = { text, checked: true }
      return route.fulfill({ json: { ...doc, revision: 2 } })
    }
    await route.fulfill({ contentType: 'image/svg+xml',
      body: '<svg xmlns="http://www.w3.org/2000/svg" width="420" height="540"><text x="20" y="45">p = mv</text></svg>' })
  })
}
test('T09 学生附第二页提问、定位引用、下一问不重发图片', async ({ room, page }) => {
  await pages(page, room)
  await resize(page, 320, 568)
  await room.open()
  await page.getByLabel('本课资料', { exact: true }).click()
  await button(page, '下一页').click()
  await expect(page.getByAltText('板书.pdf 第 2 页')).toBeVisible()
  await button(page, '带第 2 页提问').click()
  await input(page).fill('这个公式什么意思')
  await send(page).click()
  await button(page, '板书.pdf 第 2 页').click()
  expect(room.question.material_page).toBe(2)
  await expect(page.getByLabel('跳转原页')).toHaveValue('2')
  await button(page, '关闭').click()
  await input(page).fill('能再讲讲吗')
  await send(page).click()
  await expect.poll(() => room.question.text).toBe('能再讲讲吗')
  expect(room.question.material_page).toBeUndefined()
})
test('T09 教师识别草稿需手动确认，窄屏可校对', async ({ room, page }) => {
  await pages(page, room)
  await page.route('**/api/materials/scan/pages/2/recognize', route => route.fulfill({ json: { text: '【看不清】' } }))
  await room.open('teacher')
  await resize(page, 320, 568)
  await button(page, '课堂资料').click()
  await button(page, '下一页').click()
  await button(page, '识别本页').click()
  const draft = page.getByLabel('本页校对文字')
  await expect(draft).toHaveValue('【看不清】')
  await expect(button(page, '上一页')).toBeDisabled()
  expect(room.handouts[0].pages[1].text).toBe('')
  await draft.fill('动量 p = mv')
  await button(page, '确认并保存').click()
  await expect(page.getByText('教师已校对', { exact: true })).toBeVisible()
  expect(room.handouts[0].pages[1].text).toBe('动量 p = mv')
  expect(await page.getByRole('dialog').evaluate(el => el.scrollWidth - el.clientWidth)).toBeLessThanOrEqual(1)
})
