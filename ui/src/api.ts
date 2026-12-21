import type { Scene } from './studio/renderer'
import { ref } from 'vue'

export type Lesson = {
  id: string
  title: string
  day: string
  subject: string
  teacher: string
  topics: string
  prompts: string
  theme: string
}
export type Branch = {
  id: string
  title: string
  parent_branch: string | null
  forked_from: string | null
  head: string | null
  read_memory: boolean
  write_memory: boolean
}
export type Turn = {
  scene?: Scene
  id: string
  role: string
  content: string
  engine: string
  status: string
  sources: string
  shared: boolean
  note: string
  vote: number
}
export type Doc = { id: string; title: string; content: string }
export type Pref = { id: string; value: string; scope: string; revision: number }
export type RecordQA = {
  scene?: Scene
  id: string
  question: string
  answer: string
  note: string
  topic: string
}
export type Report = {
  questions: number
  students: number
  topics: { name: string; count: number }[]
  shared: RecordQA[]
}
export type Home = {
  version: string
  invited: boolean
  review_available?: boolean
  people: Record<string, { name: string; initial: string; role: string }>
  me: string
  configured: boolean
  model: string
  lessons: Lesson[]
}
export const locked = ref(false)
export const notice = ref('')
let timer: number
export function alertUser(s: string) {
  notice.value = s
  clearTimeout(timer)
  timer = window.setTimeout(() => {
    notice.value = ''
  }, 4200)
}
export function fail(e: unknown) {
  alertUser(e instanceof Error ? e.message : '操作未完成，请重试')
}
async function request(url: string, method: string, data?: unknown) {
  const upload = data instanceof FormData
  const res = await fetch('/api' + url, {
    method,
    headers: upload ? {} : { 'Content-Type': 'application/json' },
    body: upload ? data : JSON.stringify(data),
  })
  if (!res.ok) {
    if (res.status === 401) locked.value = true
    const err = await res.json().catch(() => ({}))
    throw Error(typeof err.detail === 'string' ? err.detail : '无法完成操作，请检查输入或刷新重试')
  }
  return res
}
export async function api(url: string, method = 'GET', data?: unknown) {
  return (await request(url, method, data)).json()
}
export async function ask(id: string, data: unknown, onPart: (event: any) => void) {
  const response = await request('/branches/' + id + '/chat', 'POST', data)
  if (response.headers.get('content-type')?.includes('application/json')) {
    const events = await response.json()
    for (const item of events) {
      if (item.type === 'error') throw Error(item.detail)
      onPart(item)
    }
    if (events.at(-1)?.type !== 'done') throw Error('连接中断，请刷新后查看结果')
    return
  }
  const stream = response.body!.getReader()
  const decoder = new TextDecoder()
  let text = '',
    finished = false
  while (true) {
    const { value, done } = await stream.read()
    if (done) break
    text += decoder.decode(value, { stream: true })
    const lines = text.split('\n\n')
    text = lines.pop() || ''
    for (const line of lines) {
      if (!line.startsWith('data: ')) continue
      const event = JSON.parse(line.slice(6))
      if (event.type === 'error') throw Error(event.detail)
      if (event.type === 'done') finished = true
      onPart(event)
    }
  }
  if (!finished) throw Error('连接中断，已保存的消息可以在会话里找到')
}
