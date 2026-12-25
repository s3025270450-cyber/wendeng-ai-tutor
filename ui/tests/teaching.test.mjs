// Full-stack smoke test for the production UI. Always use a new local database and no model key.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { createInterface } from 'node:readline'
import { once } from 'node:events'
import { fileURLToPath } from 'node:url'
import { existsSync } from 'node:fs'
import { join } from 'node:path'
import { chromium, webkit } from 'playwright'

const root = fileURLToPath(new URL('../../', import.meta.url))
const exe = join(root, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const key = 'test-only-teaching-record-access-0.4'
const start = [
  'import os,socket,uvicorn,llm,sys,threading,tempfile,pathlib',
  'temp=tempfile.TemporaryDirectory(prefix="wendeng-test-")',
  'os.environ["WENDENG_DATABASE_URL"]="sqlite:///"+(pathlib.Path(temp.name)/"test.db").as_posix()',
  'llm.settings = lambda: ("",llm.MODEL)',
  'from app import app',
  'sock=socket.socket()',
  'sock.bind(("127.0.0.1",0))',
  'class TestServer(uvicorn.Server):',
  '    async def startup(self, sockets=None):',
  '        await super().startup(sockets=sockets)',
  '        if self.started: print(sock.getsockname()[1],flush=True)',
  'server=TestServer(uvicorn.Config(app,log_level="error"))',
  'threading.Thread(target=lambda: (sys.stdin.read(),setattr(server,"should_exit",True)),daemon=True).start()',
  'server.run(sockets=[sock])',
  'import storage',
  'storage.engine.dispose()',
  'temp.cleanup()',
].join('\n')

test('0.4 专用计算、手机触控、分支复盘和读数联动', { timeout: 90000 }, async t => {
  const server = spawn(process.env.WENDENG_PYTHON || (existsSync(exe) ? exe : 'python'),
    ['-X', 'utf8', '-c', start], {
      cwd: root, stdio: ['pipe', 'pipe', 'inherit'],
      env: { ...process.env, DEEPSEEK_API_KEY: '', WENDENG_DIAGNOSTICS_KEY: key },
    })
  const exited = once(server, 'exit')
  t.after(async () => {
    server.stdin.end()
    const [exitCode] = await exited
    assert.equal(exitCode, 0)
  })
  const lines = createInterface({ input: server.stdout })
  const [port] = await Promise.race([once(lines, 'line'), exited.then(() => { throw Error('测试服务启动失败') })])
  const url = 'http://127.0.0.1:' + Number(port)
  for (const [engine, width, height] of [[chromium, 1280, 900], [webkit, 375, 812]]) {
    await t.test(engine.name(), async () => {
      const browser = await engine.launch()
      try {
        const page = await browser.newPage({ viewport: { width, height }, hasTouch: width < 600 })
        page.setDefaultTimeout(6000)
        const errors = []
        page.on('pageerror', error => errors.push(error.message))
        const button = name => page.getByRole('button', { name, exact: true })
        await page.goto(url)
        const input = page.getByLabel('输入问题')
        await input.waitFor()
        if (width < 600) await button('打开侧栏').click()
        await page.locator('aside .lesson').filter({ hasText: '甲烷' }).click()
        if (width < 600) await button('打开侧栏').click()
        await page.locator('aside').getByText('新建会话', { exact: true }).first().click()
        await page.getByLabel('本轮讲解方式').selectOption('guided')
        await input.fill('为什么甲烷是正四面体？')
        await button('发送').click()
        const player = page.locator('.player').last()
        await player.waitFor()
        assert.match(await player.innerText(), /读数已隐藏/)
        assert.equal(await player.locator('.timeline').count(), 0)
        assert.equal(await button('查看教学决策').count(), 0)
        const canvas = player.locator('canvas')
        const drawing = () => canvas.evaluate(el => el.toDataURL())
        await page.screenshot({ path: '.layout-tests/teaching-' + engine.name() + '.png' })
        const initial = await drawing()
        await canvas.press('ArrowRight')
        assert.notEqual(await drawing(), initial)
        await button('复位').click()
        await button('显示读数').click()
        const readings = player.locator('.readings')
        assert.match(await readings.innerText(), /109\.471/)
        if (width < 600) await button('平面假设').tap()
        else await button('平面假设').click()
        const flat = await drawing()
        assert.notEqual(flat, initial)
        if (width < 600) await player.getByRole('combobox', { name: '选择两根键' }).selectOption('1')
        else await button('1 与 3').click()
        assert.notEqual(await drawing(), flat)
        assert.match(await readings.innerText(), /所选夹角 180°/)
        assert.equal(await player.evaluate(el => el.scrollWidth <= el.clientWidth + 1), true)
        await button('带着参数提问').click()
        assert.match(await input.inputValue(), /平面假设.*1 与 3.*180°/)
        await button('取消附带演示').click()
        await button('复位').click()
        assert.match(await readings.innerText(), /已隐藏/)
        await button('本地演示').click()
        await page.getByLabel('开发者口令').fill(key)
        await button('开启教学决策复盘').click()
        await button('查看教学决策').click()
        assert.match(await page.getByRole('dialog').innerText(), /学科计算与控件校验通过/)
        assert.equal(await page.evaluate(() => JSON.stringify(localStorage)).then(v => v.includes(key)), false)
        await button('关闭').click()
        await page.reload()
        await input.waitFor()
        assert.equal(await button('查看教学决策').count(), 0)
        for (const [title, question, knob, setting, expected] of [
          ['动量守恒定律', '两辆小车碰撞后动量为什么守恒？', '恢复系数', '0', 'A 速度 0.5 m/s'],
          ['导数的几何意义', '导数的几何意义是什么？', 'P 的横坐标', '1', '切线斜率 2'],
        ]) {
          if (width < 600) await button('打开侧栏').click()
          await page.locator('aside .lesson').filter({ hasText: title }).click()
          if (width < 600) await button('打开侧栏').click()
          await page.locator('aside').getByText('新建会话', { exact: true }).first().click()
          await input.fill(question)
          await button('发送').click()
          await player.waitFor()
          const before = await drawing()
          if (knob === '恢复系数') {
            await page.getByLabel(knob, { exact: true }).fill('0.5')
            assert.notEqual(before, await drawing())
            await button('复位').click()
          }
          await page.getByLabel('播放进度').fill('1')
          const after = await drawing()
          assert.notEqual(before, after)
          await page.getByLabel(knob, { exact: true }).fill(setting)
          assert.notEqual(after, await drawing())
          const actual = await readings.innerText()
          assert.ok(actual.includes(expected), actual)
        }
        assert.deepEqual(errors, [])
      } finally {
        await browser.close()
      }
    })
  }
})
