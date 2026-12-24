import { createServer } from 'node:http'
import { once } from 'node:events'
import { readFileSync, readdirSync } from 'node:fs'
import { extname } from 'node:path'

// Only the dedicated build is served. There is no fallback to FastAPI or to a proxy.
const review = new URL('../../.layout-tests/site/', import.meta.url)
const site = process.env.WENDENG_LAYOUT_DIST === '1' ? new URL('../../dist/', import.meta.url) : review
let files
const types = {
  '.html': 'text/html', '.js': 'text/javascript', '.css': 'text/css',
  '.woff2': 'font/woff2', '.woff': 'font/woff', '.ttf': 'font/ttf', '.svg': 'image/svg+xml',
}
const people = {
  teacher: { name: '林老师', initial: '林', role: 'teacher' },
  student: { name: '小禾', initial: '禾', role: 'student' },
  peer: { name: '小雨', initial: '雨', role: 'student' },
}
const lesson = {
  id: 'methane', title: '甲烷的空间结构', day: '2026-12-15', subject: '化学',
  teacher: '林老师', topics: '正四面体', theme: 'chem',
  prompts: '为什么甲烷不是平面的？\n怎样验证我画的结构？\n能从另一个角度解释吗？',
}
const material = {
  id: 'book', title: '有机化学必修课课堂笔记与空间结构课后练习（讨论稿）.pdf',
  content: '请从不同视角观察四个氢原子的位置。\n'.repeat(30) + '资料末尾',
}
const scene = {
  title: '观察坐标轴上的动点', guide: '改变横坐标，观察点的位置。', note: '示意图',
  dimension: 2, axes: true, span: 10, duration: 8,
  controls: [{ id: 'x', label: '横坐标', min: 0, max: 4, value: 1, step: 1 }],
  readings: [{ label: '横坐标', value: 'x', unit: ' cm' }],
  shapes: [{ kind: 'point', points: [['x', 0]], radius: 0.15, color: 'blue', width: 1,
    visible: 1, opacity: 1, dashed: false }],
}
const example = { id: 'axis', engine: '内置示例', scene }
const branch = () => ({
  id: 'thread', lesson_id: lesson.id, head: null, title: '从结构图开始',
  parent_branch: null, forked_from: null, read_memory: true, write_memory: true,
})
const turn = (id, role, content) => ({
  id, role, content, status: 'done', engine: '模拟回答', vote: 0, note: '', sources: '', shared: false,
})

// A gate lets the browser finish scrolling or changing orientation between actual SSE chunks.
export async function classroom() {
  files ??= new Map([
    ...['index.html', ...readdirSync(new URL('assets/', site)).map(x => 'assets/' + x)]
      .map(path => ['/' + path, readFileSync(new URL(path, site))]),
    ...['offline.html', 'review.html', 'review.js']
      .map(path => ['/' + path, readFileSync(new URL(path, review))]),
  ])
  const state = {
    me: 'student', prefs: [], extraLessons: [], lesson: { ...lesson }, messages: [], requests: [], errors: [],
    reply: '把平面画法和空间模型比较一下，观察四个方向之间的夹角。',
    hold() {
      const { promise, resolve } = Promise.withResolvers()
      state.wait = promise
      return resolve
    },
    history(count) {
      state.branch = branch()
      for (let i = 1; i <= count; i++) {
        state.messages.push(turn('q' + i, 'user', '第 ' + i + ' 问，怎样理解这个角度？'),
          turn('a' + i, 'assistant', '第 ' + i + ' 次观察。先固定中心原子，分别从正面和侧面观察。\n再比较四条连线的夹角。'))
      }
      state.branch.head = state.messages.at(-1).id
    },
  }

  async function respond(req, res) {
    const path = new URL(req.url, 'http://127.0.0.1').pathname
    const asset = path === '/' ? '/index.html' : path
    if (req.method === 'GET' && files.has(asset)) {
      res.writeHead(200, { 'Content-Type': types[extname(asset)] ?? 'application/octet-stream' })
      return res.end(files.get(asset))
    }
    if (path === '/favicon.ico') return res.writeHead(204).end()
    const json = (value, status = 200) => {
      res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8' })
      res.end(JSON.stringify(value))
    }
    const key = req.method + ' ' + path
    let raw = ''
    req.setEncoding('utf8')
    for await (const chunk of req) raw += chunk
    const upload = req.headers['content-type']?.startsWith('multipart/form-data')
    const data = raw && !upload ? JSON.parse(raw) : {}
    state.requests.push(key)
    if (key === 'POST /api/enter' && data.code === 'DEMO-ONLY') {
      state.me = 'teacher'
      return json({})
    }
    if (!state.me) return json({ detail: '请重新输入体验码' }, 401)
    const student = state.me === 'student'
    const last = state.messages.at(-1)
    switch (key) {
      case 'GET /api/home':
        return json({ version: '0.3.test', invited: true, people, me: state.me,
          configured: true, model: '模拟回答', lessons: [state.lesson, ...state.extraLessons] })
      case 'POST /api/demo/student':
      case 'POST /api/demo/peer':
      case 'POST /api/demo/teacher':
        state.me = path.split('/').at(-1)
        return json({})
      case 'GET /api/preferences':
        return json(student ? state.prefs : [])
      case 'POST /api/preferences':
        state.prefs.push({ ...data, id: 'pref1', revision: 1 })
        return json({})
      case 'PUT /api/preferences/pref1':
        state.prefs = [{ ...data, id: 'pref1', revision: data.revision + 1 }]
        return json({})
      case 'DELETE /api/preferences/pref1':
        state.prefs = []
        return json({})
      case 'POST /api/lessons': {
        const item = { ...lesson, ...data, id: 'math', theme: 'math' }
        state.extraLessons.push(item)
        return json(item)
      }
      case 'GET /api/lessons/math':
        return json({ materials: state.uploaded ? [state.uploaded] : [], branches: [] })
      case 'POST /api/lessons/math/materials':
        if (!upload || !raw.includes('demo.txt')) throw Error('上传内容不匹配')
        state.uploaded = { id: 'demo', title: 'demo.txt', content: '新的演示资料' }
        return json({})
      case 'GET /api/lessons/math/report':
        return json({ students: 0, questions: 0, topics: [], shared: [] })
      case 'GET /api/lessons/math/demos':
        return json({ examples: [example], saved: [] })
      case 'PATCH /api/branches/thread':
        return json(Object.assign(state.branch, data))
      case 'POST /api/branches/thread/fork':
        state.fork = { ...state.branch, id: 'fork', title: data.title, parent_branch: 'thread',
          forked_from: data.message, head: data.message }
        return json(state.fork)
      case 'GET /api/branches/fork':
        return json({ branch: state.fork, messages: state.messages.slice(0,
          state.messages.findIndex(x => x.id === state.fork.head) + 1) })
      case 'GET /api/lessons/methane':
        return json({ materials: state.handouts ?? [material], branches: student && state.branch ? [state.branch, state.fork].filter(Boolean) : [] })
      case 'GET /api/lessons/methane/report':
        return json({ students: last ? 1 : 0, questions: state.messages.length / 2, topics: [],
          shared: last?.shared ? [{ id: last.id, question: state.messages.at(-2).content,
            answer: last.content, note: last.note, topic: '结构' }] : [] })
      case 'GET /api/lessons/methane/demos':
        return json({ examples: [example, ...(state.spatial ? [{ ...example, id: 'spatial', scene: state.spatial }] : [])], saved: [] })
      case 'POST /api/lessons/methane/demos':
        state.demoRequest = data
        await state.wait
        return json({ id: 'created', engine: '模拟回答', scene: { ...scene, title: '修改后的动点' } })
      case 'POST /api/lessons/methane/branches':
        state.branch = branch()
        return json(state.branch)
      case 'GET /api/branches/thread':
        await state.loadingHistory
        return json({ branch: state.branch, messages: state.messages })
      case 'POST /api/branches/thread/chat': {
        if (state.disconnect) {
          // EOF before "question". A TCP reset before headers can trigger browser-level retries.
          res.writeHead(200, { 'Content-Type': 'text/event-stream' })
          return res.end('data: {"type":"progress","text":"正在接收"}\n\n')
        }
        if (data.head !== state.branch.head) throw Error('会话位置与请求不一致')
        const n = state.messages.length / 2 + 1
        const q = turn('q' + n, 'user', data.text)
        const a = turn('a' + n, 'assistant', state.reply)
        if (data.material_page) {
          a.sources = state.handouts[0].title
          a.citations = [{ document: data.material, title: a.sources, page: data.material_page }]
        }
        if (state.withScene) a.scene = state.spatial || scene
        state.question = data
        state.messages.push(q)
        res.writeHead(200, { 'Content-Type': 'text/event-stream; charset=utf-8', 'Cache-Control': 'no-cache' })
        const send = event => res.write('data: ' + JSON.stringify(event) + '\n\n')
        send({ type: 'question', item: q })
        if (state.afterQuestion) {
          state.branch.head = q.id
          return res.end()
        }
        send({ type: 'text', text: a.content.slice(0, 4) })
        await state.wait
        send({ type: 'text', text: a.content.slice(4) })
        state.messages.push(a)
        state.branch.head = a.id
        send({ type: 'done', item: a })
        return res.end()
      }
      case 'PATCH /api/messages/a1':
        last.shared = data.shared
        return json(last)
      case 'PUT /api/messages/a1/note':
        last.note = data.text
        return json({})
      default:
        throw Error('没有模拟此请求 ' + key)
    }
  }
  const server = createServer((req, res) => {
    respond(req, res).catch(error => {
      state.errors.push(error.message)
      if (!res.headersSent) res.writeHead(500)
      res.end()
    })
  })
  server.listen(0, '127.0.0.1')
  await once(server, 'listening')
  state.url = 'http://127.0.0.1:' + server.address().port
  state.close = () => new Promise(resolve => {
    server.close(resolve)
    server.closeAllConnections()
  })
  return state
}
