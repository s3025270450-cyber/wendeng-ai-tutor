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
  citations?: { document: string; title: string; page: number|null; image?: boolean; part?:number; revision?:number; heading?:string }[]
  sources: string
  shared: boolean
  note: string
  vote: number
}
export type Doc = {
  id: string; title: string; content: string; lesson_id?:string
  private?: boolean; kind?: 'text' | 'pdf' | 'photo' | 'album'; revision?: number
  pages?: { text: string; checked: boolean; draft?: string }[]
}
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
  guest?: boolean
  account?: { username:string|null;nickname:string;admin:boolean;unlimited:boolean;limit:number|null;used:number }
  diagnostics_available?: boolean
  review_available?: boolean
  people: Record<string, { name: string; initial: string; role: string }>
  me: string
  configured: boolean
  model: string
  lessons: Lesson[]
}
export const platform=ref(false)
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
  if (e instanceof Error && e.name === 'AbortError') return
  alertUser(e instanceof Error ? e.message : '操作未完成，请重试')
}
// The previous identity may still have a pending report or studio request.
let requests = new AbortController()
export function invalidateRequests() {
  requests.abort()
  requests = new AbortController()
}
async function request(url: string, method: string, data?: unknown, reviewKey?: string) {
  const upload = data instanceof FormData
  const { signal } = requests
  const res = await fetch('/api' + url, {
    signal,
    method,
    headers: reviewKey ? { 'X-Wendeng-Diagnostics': reviewKey } : upload ? {} : { 'Content-Type': 'application/json' },
    body: upload ? data : JSON.stringify(data),
  })
  signal.throwIfAborted()
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    signal.throwIfAborted()
    if (res.status === 401) { platform.value = !!err.platform; locked.value = true }
    throw Error(typeof err.detail === 'string' ? err.detail : '无法完成操作，请检查输入或刷新重试')
  }
  return res
}
export async function api(url: string, method = 'GET', data?: unknown) {
  const { signal } = requests
  const value = await (await request(url, method, data)).json()
  signal.throwIfAborted()
  return value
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

type Reference = { title: string; part: number; page?: number; score: number; reason?: string }
type Call = { stage: string; model: string; status: string; elapsed_ms: number; total_tokens?: number; reasoning_tokens?: number }
export type TeachingRecord = {
  version: string; status: string; intent: string; engine: string; elapsed_ms: number
  focus: { goal: string; attempts: number; listen: boolean; scaffold: boolean }
  retrieval: { image?: { title: string; page: number }; used: Reference[]; excluded: Reference[]; selected: boolean }
  planner?: string; plan?: {
    teaching_goal: string; teaching_strategy: string; response_depth: string; confusion_point: string
    stop_at: string; demo_goal: string
  }
  trigger?: string; scene_title?: string; scene_status?: string; scene_retry?: boolean
  refocused?: boolean; unresolved: number; effort: 'max' | 'default' | null; calls: Call[]
}
export async function diagnostics(key: string, id?: string) {
  const { signal } = requests
  const response = await request(id ? '/messages/' + id + '/decision' : '/diagnostics', 'GET', undefined, key)
  const result = await response.json()
  signal.throwIfAborted()
  return result
}
