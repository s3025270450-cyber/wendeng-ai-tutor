import { writeFileSync } from 'node:fs'

const escape = text => String(text).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
const labels = ['意外结果', '已复现', '通过', '跳过']
const px = value => value == null ? '—' : Math.round(value * 10) / 10

// Playwright counts expected failures as "passed". Keep observed defects visible to reviewers.
export default class Overview {
  rows = []

  onTestEnd(test, result) {
    const known = result.annotations.find(a => a.type === 'fail')?.description
    const state = result.status === 'skipped' ? 3 : result.status !== test.expectedStatus ? 0 :
      result.status === 'failed' ? 1 : 2
    const title = test.titlePath().slice(3).join(' · ')
    const data = result.attachments.find(a => a.name === 'geometry.json')?.body
    const { engine, version, samples = [] } = data ? JSON.parse(data.toString()) : {}
    const browser = engine || test.parent.project().name
    const figures = result.attachments.filter(a => a.contentType === 'image/png' && a.body)
      .map(a => '<figure><figcaption>' + escape(a.name) + '</figcaption><img loading="lazy" alt="' + escape(a.name) + '" src="data:image/png;base64,' +
        a.body.toString('base64') + '"></figure>').join('')
    const table = samples.map(m => '<tr>' + [m.name, m.viewport.width + '×' + m.viewport.height,
      px(m.layout?.top), px(m.layout?.bottom), px(m.scroll?.scrollTop), px(m.answer?.font),
      px(m.input?.font), m.viewport.focus ?? '—',
      m.send ? m.send.inside && m.send.hit ? '可见且命中' : '需核查' : '—',
    ].map(value => '<td>' + escape(value) + '</td>').join('') + '</tr>').join('')
    const message = state === 0 ? result.error?.message || '结果与预期不同，请查看详细报告' : known
    this.rows.push({ state, title, browser, html:
      '<details><summary><b class="s' + state + '">' + labels[state] + '</b><span>' + escape(title) +
      '</span><small>' + escape(browser + ' ' + (version ?? '')) + '</small></summary>' +
      (message ? '<p>' + escape(message) + '</p>' : '') +
      (table ? '<div class="table"><table><thead><tr><th>步骤</th><th>视口</th><th>顶部</th><th>底部</th>' +
        '<th>阅读区滚动</th><th>正文字号</th><th>输入字号</th><th>焦点</th><th>发送中心</th></tr></thead><tbody>' +
        table + '</tbody></table></div>' : '') + '<div class="photos">' + figures + '</div></details>' })
  }

  onEnd() {
    const rows = this.rows.sort((a, b) => a.state - b.state ||
      a.title.localeCompare(b.title, 'zh-CN', { numeric: true }) || a.browser.localeCompare(b.browser))
    const count = i => rows.filter(row => row.state === i).length
    const totals = [2, 1, 0, 3].map(i => labels[i] + ' ' + count(i)).join('　')
    console.log('\n问灯浏览器实测　' + totals + '\n离线报告　ui/.layout-tests/summary.html')
    const build = process.env.WENDENG_LAYOUT_DIST === '1' ? '正式前端产物 ui/dist' : '隔离构建'
    const doc = '<!doctype html><html lang="zh-CN"><meta charset="utf-8">' +
      '<meta name="viewport" content="width=device-width, initial-scale=1">' +
      '<title>问灯 · 跨设备回归报告</title><style>' +
      'body{font:16px/1.6 system-ui,sans-serif;color:#173b33;background:#f4f8f5;margin:3vw auto;padding:0 4vw;max-width:1040px}' +
      'h1{font-size:1.6rem;margin-bottom:0}p{color:#49635c;overflow-wrap:anywhere}strong{color:#0d6a55}' +
      'details{background:white;border:1px solid #dae7df;border-radius:12px;margin:9px 0;padding:14px}' +
      'summary{cursor:pointer}summary span{margin:0 10px}small{color:#526a62;display:inline-block}' +
      '.s0{color:#ac3221}.s1{color:#9c560f}.s2{color:#08735b}.s3{color:#677}' +
      '.photos{display:flex;gap:12px;flex-wrap:wrap}figure{margin:12px 0;max-width:100%}' +
      'img{display:block;max-width:100%;max-height:600px;border:1px solid #eee;box-sizing:border-box}' +
      '.table{overflow:auto}table{width:100%;white-space:nowrap;font-size:.9rem;text-align:left}' +
      'th,td{padding:4px 8px}th{background:#ecf5f0}</style><main><h1>问灯 · 跨设备回归报告</h1>' +
      '<p>' + escape(new Date().toLocaleString('zh-CN')) + '　' + build + ' · 按浏览器和用例分别计数</p><strong>' + totals +
      '</strong><p>展开查看截图和测量值，单位为 CSS 像素。已复现表示已知缺陷仍存在。测试使用虚构课堂。' +
      '窗口变化与字号压力测试无法代替真机键盘、微信内置浏览器和系统大字验证。</p>' +
      rows.map(r => r.html).join('') + '</main></html>'
    writeFileSync(new URL('../../.layout-tests/summary.html', import.meta.url), doc)
  }
}
