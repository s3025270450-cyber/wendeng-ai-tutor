import { test, expect, resize, input, send } from './fixture.mjs'

const button = (page, name) => page.getByRole('button', { name, exact: true })
async function pages(page, room) {
  room.handouts = [{
    id: 'scan', title: '板书.pdf', kind: 'pdf', revision: 1, content: '',
    pages: [{ text: '第一页', checked: false }, { text: '', checked: false }],
  }]
  await page.route('**/api/materials/scan/batch**', route => route.fulfill({
    json: { running: false, current: 0, stopping: false, errors: {} },
  }))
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

test('T09 询问课件模型时先预览推荐页，确认后才发送', async ({ room, page }) => {
  await pages(page, room)
  room.handouts[0].pages[0].text = '【图表：左侧 3D 模型与参数控制面板】'
  room.handouts[0].pages[1].text = '第三方模型服务，ppt 里的模型'
  await room.open()
  await page.getByLabel('本课资料', { exact: true }).click()
  await button(page, '只参考这份').click()
  await input(page).fill('ppt中这个模型图片你能看到吗？是什么？')
  await send(page).click()
  await expect(page.getByLabel('选择原页')).toHaveValue('1')
  expect(room.question).toBeUndefined()
  await button(page, '带第 1 页发送').click()
  await expect.poll(() => room.question?.material_page).toBe(1)
  expect(room.question.material).toBe('scan')
})

test('T09 看到的 3D 甲烷模型在第二份资料，附图前需确认', async ({ room, page }) => {
  await pages(page, room)
  room.handouts[0].pages[1].text = '【图表：左侧 3D 模型与参数控制面板】甲烷'
  room.handouts.unshift({ ...room.handouts[0], id: 'other', title: '其他.pdf', pages: [{text: '绪论', checked: true}] })
  await room.open()
  await input(page).fill('这节课我们看到有一个3D甲烷模型，你给我讲一下')
  await send(page).click()
  await expect(page.getByAltText('板书.pdf 第 2 页')).toBeVisible()
  expect(room.question).toBeUndefined()
  await button(page, '带第 2 页发送').click()
  await expect.poll(() => room.question?.material_page).toBe(2)
  expect(room.question.material).toBe('scan')
})

test('T09 教师批量确认、取消删除和确认删除', async ({ room, page }) => {
  await pages(page, room)
  const doc = room.handouts[0]
  doc.pages[0].checked = true
  await page.route('**/api/materials/scan/batch**', route => {
    if (route.request().method() === 'POST') {
      doc.pages[1] = route.request().url().endsWith('confirm')
        ? { text: '识别结果', checked: true }
        : { text: '', draft: '识别结果', checked: false }
      doc.revision++
    }
    return route.fulfill({ json: { running: false, current: 0, stopping: false, errors: {}, file: doc } })
  })
  let removed = false
  await page.route('**/api/lessons/methane/materials/scan', route => {
    removed = route.request().method() === 'DELETE'
    return route.fulfill({ json: { ok: true } })
  })
  await room.open('teacher')
  await resize(page, 320, 568)
  await button(page, '课堂资料').click()
  page.once('dialog', d => d.accept())
  await button(page, '一键识别全部（1 页）').click()
  await button(page, '下一页').click()
  await expect(page.getByLabel('本页校对文字')).toHaveValue('识别结果')
  page.once('dialog', d => d.accept())
  await button(page, '确认并保存全部（1 页）').click()
  await expect(page.getByText('教师已校对', { exact: true })).toBeVisible()
  page.once('dialog', d => d.dismiss())
  await button(page, '删除所选资料').click()
  expect(removed).toBeFalsy()
  page.once('dialog', d => d.accept())
  await button(page, '删除所选资料').click()
  await expect(page.getByText('这节课还没有上传资料。')).toBeVisible()
  expect(removed).toBeTruthy()
})
