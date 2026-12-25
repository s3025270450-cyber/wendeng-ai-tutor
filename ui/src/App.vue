<script setup lang="ts">
import { ref, computed, nextTick, onMounted, watch, useTemplateRef } from 'vue'
import {
  Lightbulb,
  BookOpen,
  Plus,
  GitBranch,
  MessageCircle,
  Library,
  Heart,
  ChevronsUpDown,
  ChevronRight,
  Menu,
  X,
  FileText,
  ArrowUp,
  ArrowUpRight,
  ThumbsUp,
  ThumbsDown,
  Pencil,
  Trash2,
  Sparkles,
  Settings2,
  Check,
  MessageSquareShare,
  Upload,
  RefreshCw,
  GraduationCap,
  ChartNoAxesColumn,
  Copy,
  FlaskConical,
  Atom,
  ChartSpline,
  NotebookPen,
} from '@lucide/vue'
import PhotoBatch from './PhotoBatch.vue'
import Shelf from './Shelf.vue'
import Journal from './Journal.vue'
import { History } from '@lucide/vue'
import Access from './Access.vue'
import Account from './Account.vue'
import { platform, locked, notice, alertUser, invalidateRequests, api, ask, fail } from './api'
import ModalShell from './ModalShell.vue'
import { diagnostics, type TeachingRecord } from './api'
import DecisionView from './DecisionView.vue'
import { useLayers, cycleFocus } from './layers'
import PageReader from './PageReader.vue'
import RichText from './RichText.vue'
import type { Home, Lesson, Doc, Branch, Turn, Pref, Report, RecordQA } from './api'
import Art from './Art.vue'
import TeacherStudio from './TeacherStudio.vue'
import Player from './studio/Player.vue'
import { guideFor } from './studio/playback'
import { KeyRound, LogOut } from '@lucide/vue'
import ReadingSize from './ReadingSize.vue'
import { useConversationScroll } from './conversationScroll'
import { useMobileViewport } from './mobile'
useMobileViewport()
const hasTeacherReview = import.meta.env.MODE === 'teacher'
const relay = location.hostname.endsWith('.lhr.life')
  ? 'localhost.run'
  : location.hostname.endsWith('.trycloudflare.com')
    ? 'Cloudflare'
    : ''
const code = ref(''),
  intent = ref('auto'),
  progress = ref(''),
  demoMessage = ref(''),
  signing = ref(false)
const demoPrefix = ref('')
function detachDemo() {
  if (draft.value.startsWith(demoPrefix.value)) draft.value = draft.value.slice(demoPrefix.value.length)
  demoMessage.value = demoPrefix.value = ''
}
function resetComposer() {
  demoPrefix.value = ''
  draft.value = ''
  demoMessage.value = ''
  intent.value = 'auto'
}
function discuss(id: string, text: string) {
  if (busy.value || loading.value) return
  const question = draft.value.startsWith(demoPrefix.value) ? draft.value.slice(demoPrefix.value.length) : draft.value
  if (text.length + question.length > 4000) return alertUser('请先缩短问题，再附上演示参数')
  demoMessage.value = id
  demoPrefix.value = text
  draft.value = text + question
  intent.value = 'auto'
  input.value?.focus()
}
async function enter() {
  if (!code.value.trim() || signing.value) return
  signing.value = true
  try {
    await api('/enter', 'POST', { code: code.value })
    code.value = ''
    locked.value = false
    notice.value = ''
    await start()
    if (home.value?.guest && !home.value?.account) alertUser('临时空间 · 退出或满 2 小时后清空')
  } catch (e) {
    fail(e)
  } finally {
    signing.value = false
  }
}
async function leave() {
  await api('/leave', 'POST')
  location.reload()
}

const home = ref<Home>(),
  course = ref<Lesson>(),
  files = ref<Doc[]>([]),
  branches = ref<Branch[]>([]),
  active = ref<Branch>(),
  turns = ref<Turn[]>([])
const personal = computed(()=> !!home.value?.account && !home.value.account.admin)
const teacher = computed(() => home.value?.me === 'teacher')
const reviewURL = computed(() =>
  home.value?.review_available
    ? '/api/review/index.html'
    : hasTeacherReview && !home.value?.invited
      ? '/assets/review.html'
      : '',
)
const person = computed(() => home.value?.people[home.value?.me])
const report = ref<Report>(),
  memory = ref<Pref[]>([])
const modal = ref(''),
  menu = ref(false),
  busy = ref(false),
  loading = ref(false),
  draft = ref(''),
  stream = ref(''),
  engine = ref('')
const input = ref<HTMLTextAreaElement>(),
  modalTitle = ref(''),
  name = ref(''),
  target = ref(''),
  source = ref(''),
  sourcePage = ref<number>(),
  startPage = ref(1),
  privateUpload = ref(true),
  doc = ref<Doc>()
const segment=ref<{part:number;revision:number}>()
const readingStart=ref<{id:string;part:number;page?:number;revision?:number}>()
const journalAvailable=computed(()=>personal.value && !home.value?.guest)
watch(source, () => { sourcePage.value=undefined;segment.value=undefined }, { flush: 'sync' })
const sharing = ref<Turn>(),
  selected = ref<RecordQA>(),
  note = ref(''),
  picker = ref<HTMLInputElement>()
const scope = ref('全部学科'),
  content = ref(''),
  edit = ref<Pref>(),
  from = ref('')
const scopes = computed(() => [
  ...new Set(['全部学科', ...(home.value?.lessons.map((l) => l.subject) || [])]),
])
const today = () =>
  new Date(Date.now() - new Date().getTimezoneOffset() * 60000).toISOString().slice(0, 10)
const fresh = () => ({ title: '', subject: '化学', day: today(), topics: '', notes: '' })
const form = ref(fresh())
const { remember } = useLayers(menu, modal, useTemplateRef<HTMLButtonElement>('opener'))
const saving = ref(false)
async function submit(action: () => Promise<void>) {
  if (saving.value) return
  saving.value = true
  try {
    await action()
  } finally {
    saving.value = false
  }
}
const prompts = computed(() =>
  course.value?.prompts
    ? course.value.prompts.split('\n')
    : [
        '这一节最重要的概念是什么？',
        '我好像没听懂，可以帮我找找困惑在哪吗？',
        '我有个不一样的想法，想跟你讨论一下。',
      ],
)
const themes: Record<string, typeof Atom> = { chem: FlaskConical, math: ChartSpline, physics: Atom }
const open = (s: string) => {
  modal.value = s
  menu.value = false
}
const close = () => {
  modal.value = ''
}
// Only keep developer access in memory. No key is attached to ordinary chat requests.
const developerKey = ref('')
const keyInput = ref('')
const decision = ref<TeachingRecord>()
watch(modal, () => {
  keyInput.value = ''
  if (modal.value !== 'decision') decision.value = undefined
})
async function unlock() {
  const key = keyInput.value.trim()
  if (!key) return
  await diagnostics(key)
  developerKey.value = key
  close()
  alertUser('已开启教学决策复盘，切换身份或刷新后关闭')
}
async function inspect(id: string) {
  const key = developerKey.value
  const record = await diagnostics(key, id)
  if (key !== developerKey.value || !turns.value.some(t => t.id === id)) return
  decision.value = record
  open('decision')
}
const preview = (s: string) => s.replace(/\s+/g, ' ').slice(0, 50)
const { scroller, unread, bottom, appended, showScene } = useConversationScroll()
async function identity() {
  home.value = await api('/home')
  memory.value = teacher.value ? [] : await api('/preferences')
}
async function start() {
  await identity()
  if (!home.value?.version || home.value.version.startsWith('0.2.'))
    alertUser('本机服务仍是旧版，请在原窗口按 Ctrl+C，再双击 start.bat 后刷新')
  let key: string | null = null
  try {
    key = localStorage.getItem('lesson-' + home.value!.me)
  } catch {
    /* Optional on mobile. */
  }
  const first = home.value!.lessons.find((l) => l.id === key) || home.value!.lessons[0]
  if (first) await choose(first)
}
let refreshId = 0
function resetSession() {
  developerKey.value = keyInput.value = ''
  decision.value = undefined
  invalidateRequests()
  navigation++
  refreshId++
  close()
  menu.value = false
  loading.value = busy.value = false
  home.value = course.value = report.value = active.value = undefined
  turns.value = []
  files.value = []
  branches.value = []
  memory.value = []
  doc.value = sharing.value = selected.value = edit.value = undefined
  name.value = target.value = source.value = note.value = content.value = from.value = ''
  stream.value = progress.value = engine.value = modalTitle.value = notice.value = ''
  scope.value = '全部学科'
  form.value = fresh()
  resetComposer()
}
watch(locked, value => { if (value) resetSession() }, { flush: 'sync' })
async function changeUser(id: string) {
  if (busy.value || loading.value) return
  await api('/demo/' + id, 'POST')
  resetSession()
  await start()
}
async function refreshList() {
  const id = ++refreshId
  const url = '/lessons/' + course.value!.id
  const list = await api(url)
  if (id !== refreshId) return
  files.value = list.materials
  branches.value = list.branches
  if (teacher.value) {
    const result = await api(url + '/report')
    if (id === refreshId) report.value = result
  }
}
async function choose(l: Lesson) {
  if (busy.value || loading.value) return
  loading.value = true
  void bottom()
  try {
    menu.value = false
    course.value = l
    doc.value = undefined
    files.value = []
    branches.value = []
    source.value = ''
    sourcePage.value = undefined
    turns.value = []
    active.value = undefined
    resetComposer()
    report.value = undefined
    try {
      localStorage.setItem('lesson-' + home.value!.me, l.id)
    } catch {
      /* Private browsing. */
    }
    await refreshList()
    if (branches.value[0]) await view(branches.value[0])
    else if (scroller.value) scroller.value.scrollTop = 0
  } finally {
    loading.value = false
  }
}
let navigation = 0
async function view(b: Branch) {
  if (busy.value) return
  if (!loading.value) menu.value = false
  const n = ++navigation
  loading.value = true
  try {
    const d = await api('/branches/' + b.id)
    if (n !== navigation || d.branch.lesson_id !== course.value?.id) return
    active.value = d.branch
    turns.value = d.messages
    resetComposer()
    source.value = ''
    await bottom()
    if (turns.value.at(-1)?.scene) showScene()
  } finally {
    if (n === navigation) loading.value = false
  }
}
async function createChat(focus = true) {
  if (loading.value || !course.value) return
  loading.value = true
  let b: Branch
  try {
    b = await api('/lessons/' + course.value.id + '/branches', 'POST')
  } finally {
    loading.value = false
  }
  branches.value.unshift(b)
  active.value = b
  turns.value = []
  resetComposer()
  menu.value = false
  await bottom()
  if (focus) input.value?.focus({ preventScroll: true })
}
function titleBox(m?: Turn) {
  name.value = m ? '新思路 · ' + preview(m.content).slice(0, 14) : active.value!.title
  target.value = m?.id || ''
  modalTitle.value = m ? '从这里创建分支' : '修改会话名称'
  open('name')
}
async function commitTitle() {
  if (!name.value.trim()) return
  if (target.value) {
    const b = await api('/branches/' + active.value!.id + '/fork', 'POST', {
      message: target.value,
      title: name.value,
    })
    branches.value.unshift(b)
    await view(b)
    alertUser('已保留分叉点之前的消息，原会话不受影响')
  } else await options({ title: name.value })
  close()
}
async function options(data: Partial<Branch>) {
  const b = await api('/branches/' + active.value!.id, 'PATCH', data)
  if (active.value?.id !== b.id) return
  active.value = b
  branches.value = branches.value.map((x) => (x.id === b.id ? b : x))
}
// Recommend a page locally. The student always sees the preview before sending any image.
function suggestedPage(file: Doc, question: string) {
  const pages = file.pages!
  const explicit = question.match(/第\s*(\d+)\s*页/)
  const tokens = question.toLowerCase().match(/[a-z0-9]{2,}/g)
  const terms = new Set([...(tokens ?? []).filter(Boolean),
    ...Array.from(question.matchAll(/(?=([\u4e00-\u9fff]{2}))/g), x => x[1]!)])
  const scores = pages.map((p, i) => {
    if (explicit && Number(explicit[1]) !== i + 1) return -1
    const text = p.text.toLowerCase()
    let score = 0
    for (const term of terms) if (text.includes(term)) score++
    if (/【图表|图\s*\d|示意图|插图/.test(text)) score += 2
    if (/模型|3d|三维/i.test(question) && /【图表[^】\n]*模型|3d\s*模型/i.test(text)) score += 5
    return score
  })
  const score = Math.max(...scores)
  return { file, page: scores.indexOf(score) + 1, score }
}
function sendWithPage() {
  if (!doc.value) return
  segment.value=undefined
  source.value = doc.value.id
  sourcePage.value = startPage.value
  close()
  void send()
}
async function send(textOnly = false) {
  if (busy.value || loading.value) return
  if (!draft.value.trim()) return
  if (!textOnly && !segment.value && !sourcePage.value && home.value?.configured &&
      /图片|这张图|这个图|图中|图上|图里|示意图|图表|手写|板书|插图|配图|截图|(?:ppt|课件|原页|资料|课上|课堂|这节课|上课|看到|看过|教材|书上|讲义).{0,36}模型/i.test(draft.value) &&
      !/不要发图|不附图|纯文字|只[用发看]文字|(?:画|做|生成)(?:一?[张幅个份])?(?:图|示意图)/.test(draft.value)) {
    const candidates = files.value.filter(f => (!source.value || f.id === source.value) && f.pages?.length && f.kind !== 'text')
    if (candidates.length) {
      const best = candidates.map(file => suggestedPage(file, draft.value))
        .reduce((a, b) => b.score > a.score ? b : a)
      doc.value = best.file
      startPage.value = best.page
      open('attach-page')
      return
    }
  }
  busy.value = true
  void bottom()
  if (matchMedia('(pointer: coarse)').matches) input.value?.blur()
  const text = draft.value.trim()
  const mode = intent.value,
    related = demoMessage.value,
    prefix = demoPrefix.value,
    page = sourcePage.value,
    part = segment.value,
    material = source.value || null
  progress.value = '正在整理思路…'
  let sent = false
  try {
    if (!active.value) await createChat(false)
    resetComposer()
    if (page || part) source.value = ''
    stream.value = ''
    engine.value = ''
    await ask(
      active.value!.id,
      { text, head: active.value!.head, material, material_page: page, material_part:part?.part, material_revision:part?.revision, intent: mode, demo_message: related || null },
      (event) => {
        if (event.type === 'question') {
          sent = true
          turns.value.push(event.item)
          active.value!.head = event.item.id
        }
        if (event.type === 'model') {
          engine.value = event.engine
        }
        if (event.type === 'progress') progress.value = event.text
        if (event.type === 'text') stream.value += event.text
        if (event.type === 'done') {
          turns.value.push(event.item)
          active.value!.head = event.item.id
          stream.value = ''
        }
        void appended()
      },
    )
    await refreshList()
    active.value = branches.value.find((x) => x.id === active.value?.id)
  } catch (e) {
    busy.value = false
    if (locked.value) return
    // A second network failure while recovering must not prevent draft recovery.
    if (sent && active.value) {
      try {
        await view(active.value)
      } catch {
        // The confirmed question is still in the current transcript.
      }
    }
    if (!sent) {
      draft.value = text
      intent.value = mode
      demoMessage.value = related
      demoPrefix.value = prefix
      source.value = material || ''
      sourcePage.value = page
      segment.value=part
    }
    fail(e)
  } finally {
    busy.value = false
    await nextTick()
    if (turns.value.at(-1)?.scene) showScene()
    if (matchMedia('(pointer: fine)').matches && !unread.value && document.activeElement === document.body)
      input.value?.focus({ preventScroll: true })
  }
}
function onKey(e: KeyboardEvent) {
  if (matchMedia('(pointer: coarse)').matches) return
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing && e.keyCode !== 229) {
    e.preventDefault()
    void send()
  }
}
async function mark(t: Turn, data: Partial<Turn>) {
  Object.assign(t, await api('/messages/' + t.id, 'PATCH', data))
  if (sharing.value?.id === t.id && data.shared !== undefined) close()
}
function memoryForm(p?: Pref, msg?: Turn) {
  edit.value = p
  scope.value = p?.scope || course.value?.subject || '全部学科'
  content.value =
    p?.value || msg?.content.replace(/^(请)?(帮我)?记住[，,：: ]*/, '').slice(0, 240) || ''
  from.value = msg?.id || ''
  open('edit')
}
async function save() {
  if (!content.value.trim()) return
  const p = edit.value
  await api('/preferences' + (p ? '/' + p.id : ''), p ? 'PUT' : 'POST', {
    scope: scope.value,
    value: content.value,
    revision: p?.revision || 0,
    source: from.value || null,
    branch: from.value ? active.value?.id : null,
  })
  memory.value = await api('/preferences')
  open('memory')
  alertUser('学习记忆已保存')
}
async function erase() {
  await api('/preferences/' + edit.value!.id, 'DELETE')
  memory.value = await api('/preferences')
  open('memory')
  alertUser('已删除，后续不再注入这条记忆')
}
async function newLesson() {
  const l = await api('/lessons', 'POST', {
    ...form.value,
    topics: form.value.topics.split(/[、,，|]/).filter(Boolean),
  })
  await identity()
  await choose(l)
  close()
  form.value = fresh()
  alertUser(personal.value?'主题已创建，可继续添加资料':'课堂已创建，可继续添加资料')
}
type Album={id:string;title:string;n:number;revision:number}
const album=ref<Album>(), photos=ref<File[]>([]), fromShelf=ref(false)
function preparePhotos(initial:File[],existing?:Album){
  fromShelf.value=modal.value==='shelf'
  album.value=existing
  photos.value=initial
  open('pictures')
}
watch(modal,where=>{if(where!=='pictures'){photos.value=[];album.value=undefined}})
async function storePhotos(title:string,images:File[]){
  const fd=new FormData()
  images.forEach(f=>fd.append('files',f))
  fd.append('title',title)
  const target=album.value
  if(target){
    fd.append('key',target.id)
    fd.append('revision',String(target.revision))
  }else fd.append('lesson',course.value!.id)
  const result=await api('/study/materials','POST',fd)
  await refreshList()
  const updated=files.value.find(f=>f.id===result.id)
  if(updated){
    doc.value=updated
    startPage.value=result.first
    open('materials')
  }else shelf(result.id,1,result.first)
  alertUser('已保存《'+title+'》，共 '+result.pages+' 页')
}
async function upload(e: Event) {
  const el = e.target as HTMLInputElement,
    f = el.files?.[0]
  if (!f) return
  const picked=Array.from(el.files||[])
  el.value=''
  if(personal.value && (picked.length>1 || /\.(jpe?g|png|webp)$/i.test(f.name))){
    preparePhotos(picked)
    return
  }
  const fd = new FormData()
  fd.append('file', f)
  fd.append('private', String(privateUpload.value))
  const uploaded = await api('/lessons/' + course.value!.id + '/materials', 'POST', fd)
  await refreshList()
  startPage.value = 1
  doc.value = files.value.find(x => x.id === uploaded?.id) || files.value.at(-1)
  privateUpload.value = true
  open('materials')
  alertUser('已添加资料 ' + f.name)
}
async function annotate() {
  await api('/messages/' + selected.value!.id + '/note', 'PUT', { text: note.value })
  await refreshList()
  close()
  alertUser('批注已保存到学生原对话')
}
async function copyText(text: string) {
  await navigator.clipboard.writeText(text)
  alertUser('已复制')
}
async function removeFile(file: Doc) {
  if (!window.confirm('确认删除《' + file.title + '》？原件、文字和识别稿将被删除，'+(personal.value?'所有主题引用和书签将一并移除，':'')+'历史问答仍保留。此操作无法撤销。')) return
  await api('/lessons/' + course.value!.id + '/materials/' + file.id, 'DELETE')
  deleted(file.id)
  alertUser('已删除资料 ' + file.title)
}
function deleted(id:string){
  files.value = files.value.filter(f => f.id !== id)
  if (source.value === id) source.value = ''
  startPage.value = 1
  doc.value = files.value[0]
}
function pageSaved(file: Doc) {
  file.lesson_id=files.value.find(f=>f.id===file.id)?.lesson_id
  files.value = files.value.map(f => f.id === file.id ? file : f)
  if (doc.value?.id === file.id) doc.value = file
}
function selectPage(page: number) {
  segment.value=undefined
  source.value = doc.value!.id
  sourcePage.value = page
  close()
  void nextTick(() => input.value?.focus())
}
function shelf(id?:string,part=1,page?:number|null,revision?:number){
 readingStart.value=id?{id,part,page:page??undefined,revision}:undefined
 open('shelf')
}
function usePassage(id:string,part:number,revision:number,page?:number){
 source.value=id
 sourcePage.value=page
 segment.value=page?undefined:{part,revision}
 close()
 void nextTick(()=>input.value?.focus())
}
async function unlink(file:Doc){
 await api('/study/links/'+course.value!.id+'/'+file.id,'DELETE')
 if(source.value===file.id)source.value=''
 await refreshList()
 doc.value=files.value[0];startPage.value=1
 alertUser('已移除当前主题的引用，原件保留在资料库中')
}
type Past={lesson_id:string;branch:string;id:string;topic:string}
const past=ref<Past[]>([])
let recallEpoch=0
async function related(){
 const epoch=++recallEpoch
 past.value=[]
 if(!journalAvailable.value||!active.value?.read_memory)return
 const rows=await api('/study/related/'+active.value.id)
 if(epoch===recallEpoch)past.value=rows
}
watch([()=>active.value?.id,()=>active.value?.read_memory, journalAvailable],related)
const reminder=computed(()=>{
 if(busy.value||!draft.value.trim()||!past.value.length)return
 const terms=new Set(draft.value.slice(0,160).toLowerCase().match(/[a-z0-9]{3,}/g) || [])
 for(const m of draft.value.slice(0,160).matchAll(/(?=([\u4e00-\u9fff]{2}))/g)){
   if(!/什么|怎么|为什|一下|解释|可以|知道|这个|讲讲|时候|一个|如何|问题|请问|告诉|的是|帮我|理解|意思|这节|节课|概念|模型/.test(m[1]!))terms.add(m[1]!)
 }
 let score=0,best:Past|undefined
 for(const r of past.value){
   const weight=[...terms].filter(t=>r.topic.toLowerCase().includes(t)).length
   if(weight>score){score=weight;best=r}
 }
 return best
})
async function resume(row:Omit<Past,'topic'>){
 const lesson=home.value?.lessons.find(l=>l.id===row.lesson_id)
 if(!lesson)return
 if(draft.value && !window.confirm('回到原问题将离开当前会话，未发送的文字会清空。继续吗？'))return
 close()
 if(course.value?.id!==lesson.id)await choose(lesson)
 const b=branches.value.find(b=>b.id===row.branch)
 if(!b)return alertUser('没有找到原会话，请刷新')
 await view(b)
 await nextTick()
 requestAnimationFrame(()=>requestAnimationFrame(()=>{
   const el=document.querySelector('[data-turn="'+CSS.escape(row.id)+'"]')
   if(el){el.scrollIntoView({block:'center'});el.animate([{background:'#dcefe5'},{background:'transparent'}],{duration:1800})}
 }))
}
async function reviewPages(id:string,origin:string,page:number){
  if(!files.value.some(f=>f.id===id)){
    const target=home.value?.lessons.find(l=>l.id===origin)
    if(!target)return alertUser('找不到来源主题，请刷新')
    if(draft.value && !window.confirm('前往「'+target.title+'」校对会清空未发送的文字。继续吗？'))return
    await choose(target)
  }
  openPage(id,page)
}
function openPage(id: string, page: number) {
  const file = files.value.find(f => f.id === id)
  if (!file?.pages?.[page - 1]) return alertUser('找不到原页，请刷新课堂资料')
  doc.value = file
  startPage.value = page
  open('materials')
}
function reference() {
  startPage.value = sourcePage.value || 1
  privateUpload.value = true
  doc.value = files.value.find((x) => x.id === source.value) || files.value[0]
  open('materials')
}
function showSources(m: Turn) {
  startPage.value = 1
  doc.value = files.value.find((x) => x.title === m.sources.split(' | ')[0])
  if (!doc.value) return alertUser('这份参考资料已删除或不可用')
  open('materials')
}
onMounted(async () => {
  try {
    await start()
    if (home.value?.guest && !home.value?.account) alertUser('临时空间 · 退出或满 2 小时后清空')
  } catch (e) {
    if (!locked.value) fail(e)
  }
})
</script>
<template>
  <div v-if="locked && platform" class="entry"><div class="entry-card"><Access /></div></div>
  <div v-else-if="locked" class="entry">
    <form class="entry-card" @submit.prevent="enter">
      <div class="brand">
        <i><Lightbulb /></i>问灯 <small>教师体验</small><ReadingSize />
      </div>
      <h1>欢迎试用问灯</h1>
      <p>输入邀请人单独发给你的体验码。可以切换师生视角，试试答疑、备课和课堂演示。</p>
      <label
        >体验码<input
          v-model="code"
          required
          type="password"
          placeholder="输入体验码"
          maxlength="80"
          autocomplete="off"
          autocapitalize="characters"
          spellcheck="false"
          enterkeyhint="go"
      /></label>
      <button class="primary" :disabled="!code.trim() || signing"><KeyRound />进入体验班</button>
      <small
        >请只使用虚构资料。<template v-if="relay"
          >体验记录保存在邀请人的电脑上，网络由 {{ relay }} 中转。</template
        >
        <template v-else>普通体验记录保存在服务器上，短码访客使用独立临时课堂。</template
        >使用在线模型时，相关提问、资料片段和选择识别或附带的原页会发送给 DeepSeek。</small
      >
    </form>
  </div>
  <div v-else class="layout" :inert="!!modal" @click.capture="remember">
    <div v-if="menu" class="screen" @click="menu = false"></div>
    <aside :class="{ reveal: menu }" v-if="home" :role="menu ? 'dialog' : undefined"
      aria-label="课堂导航" :aria-modal="menu || undefined" @keydown.esc="menu = false"
      @keydown.tab="menu && cycleFocus($event)">
      <div class="brand">
        <i><Lightbulb /></i>问灯 <small>课堂助手</small
        ><button class="mobile" aria-label="关闭侧栏" @click="menu = false"><X /></button>
      </div>
      <div class="side-scroll">
        <div class="study-tools" v-if="personal">
          <button :disabled="busy||loading" @click="shelf()"><Library/>资料库</button>
          <button v-if="journalAvailable" :disabled="busy||loading" @click="open('journal')"><History/>学习回顾</button>
        </div>
        <div class="label">
          {{personal?'我的学习':'我的课堂'}} <button v-if="teacher || personal" :title="personal?'新建主题':'新建课堂'" @click="open('lesson')"><Plus /></button>
        </div>
        <button
          class="row lesson"
          v-for="l in home.lessons"
          :key="l.id"
          :disabled="busy || loading"
          :class="{ on: l.id === course?.id }"
          @click="choose(l)"
        >
          <i :class="l.theme"><component :is="themes[l.theme] || BookOpen" /></i
          ><span
            ><b>{{ l.title }}</b
            ><small>{{ l.subject }}　{{ l.day.slice(5).replace('-', ' / ') }}</small></span
          >
        </button>
        <template v-if="!teacher">
          <div class="label lined">
            本课会话 <span>{{ branches.length }}</span>
          </div>
          <button class="new" :disabled="busy || loading" @click="createChat()">
            <Plus />新建会话
          </button>
          <div v-if="active" class="branch-tools">
            <button :disabled="busy || loading" @click="titleBox()"><Pencil />重命名</button>
            <button :disabled="busy || loading" @click="open('options')"><Settings2 />会话设置</button>
          </div>
          <p class="side-note" v-if="!branches.length">发出第一个问题后，会话将保存在这里。</p>
          <button
            v-for="b in branches"
            :key="b.id"
            class="row thread"
            :class="{ on: b.id === active?.id }"
            :disabled="busy || loading"
            @click="view(b)"
          >
            <GitBranch v-if="b.parent_branch" /><MessageCircle v-else /><b :title="b.title">{{
              b.title
            }}</b>
          </button>
        </template>
      </div>
      <a
        v-if="reviewURL"
        class="row review-link"
        :href="reviewURL"
        target="_blank"
        rel="noopener noreferrer"
        title="在新标签页评阅化学答疑，不调用模型"
      >
        <NotebookPen />化学答疑评测<ArrowUpRight />
      </a>
      <button class="row mem" v-if="!teacher" :disabled="busy || loading" @click="open('memory')">
        <Heart />学习记忆<small>{{ memory.length }} 条</small>
      </button>
      <button class="row profile" :disabled="busy || loading" @click="open(personal && !home?.guest ? 'account' : 'profile')">
        <i>{{ person?.initial }}</i><span
          ><b>{{ person?.name }}</b
          ><small>{{home?.account ? (home.guest?'登录 / 注册':home.account.admin?'管理后台':'账号设置') : (home?.guest ? '临时访客' : '体验班') + (teacher ? ' · 教师' : ' · 学生')}}</small></span
        ><ChevronsUpDown />
      </button>
    </aside>
    <main v-if="home && course" :inert="menu">
      <header>
        <button ref="opener" class="mobile" :aria-expanded="menu" aria-label="打开侧栏" @click="menu = true"><Menu /></button>
        <div class="crumb">
          <span>{{personal?'我的学习':teacher ? '教师空间' : '我的课堂'}}</span><ChevronRight /><b>{{
            course.title
          }}</b>
        </div>
        <button
          class="mode"
          :aria-label="home.configured ? 'DeepSeek' : '本地演示'"
          :class="{ ok: home.configured }"
          @click="open('model')"
        >
          <i /><span>{{ home.configured ? 'DeepSeek' : '本地演示' }}</span>
        </button>
        <ReadingSize />
        <button class="pill" :disabled="loading" aria-label="课堂资料" @click="reference">
          <Library /><span>课堂资料</span> <small>{{ files.length }}</small>
        </button>
        <button
          class="quick-role" :class="{'my-account':home.account}"
          :aria-label="home.account?'账号与设置':'切换体验身份'"
          :disabled="busy || loading"
          @click="open(personal && !home?.guest ? 'account' : 'profile')"
        >
          <span>{{home.account?(home.guest?'登录':home.account.admin?'管理':'账号'):teacher ? '教师' : '学生'}}</span><ChevronsUpDown />
        </button>
      </header>
      <template v-if="!teacher">
        <section v-if="active" class="sub">
          <GitBranch v-if="active.parent_branch" /><MessageCircle v-else />
          <b>{{ active.title }}</b><button title="重命名" :disabled="busy || loading" @click="titleBox()">
            <Pencil />
          </button>
          <button :disabled="busy || loading" class="right" @click="open('options')">
            <Settings2 />会话设置
          </button>
        </section>
        <div class="scroll" ref="scroller" :aria-busy="loading">
          <p v-if="loading && !turns.length" class="empty" role="status">正在读取会话…</p>
          <div class="intro wrap" v-else-if="!turns.length && !busy">
            <div class="cover">
              <div>
                <div class="tag">
                  <span>{{ course.subject }}</span>{{ course.day.replaceAll('-', ' . ') }}
                </div>
                <h1>{{ course.title }}</h1>
                <p>{{ course.teacher }}　·　{{ files.length }} 份课堂资料</p>
              </div>
              <Art
                :theme="
                  course.id === 'methane'
                    ? 'chem'
                    : course.theme === 'chem'
                      ? 'general'
                      : course.theme
                "
              />
            </div>
            <h2><Sparkles />想从哪里开始？</h2>
            <button
              class="idea"
              :disabled="loading"
              v-for="(q, i) in prompts"
              :key="q"
              @click="
                () => {
                  draft = q
                  input?.focus()
                }
              "
            >
              <small>0{{ i + 1 }}</small
              ><span>{{ q }}</span
              ><ArrowUpRight />
            </button>
          </div>
          <div v-else ref="messageList" class="chat wrap">
            <template v-for="(m, i) in turns" :key="m.id">
              <section :class="m.role" :data-turn="m.id">
                <div v-if="m.role === 'assistant'" class="by">
                  <i><Lightbulb /></i>问灯 <small>{{ m.engine }}</small>
                </div>
                <p v-if="m.role === 'user'" class="bubble">{{ m.content }}</p>
                <div v-else-if="m.status === 'error'" class="warn">
                  {{ m.content }}
                  <button
                    @click="
                      () => {
                        draft = turns[i - 1]?.content || ''
                        input?.focus()
                      }
                    "
                  >
                    重新编辑
                  </button>
                </div>
                <RichText v-else :text="m.scene ? guideFor(m.scene, m.content) : m.content" />
                <Player v-if="m.scene" :scene="m.scene" student @discuss="discuss(m.id, $event)" />
                <div v-if="m.note" class="callout">
                  <b>老师批注</b>
                  <p>{{ m.note }}</p>
                </div>
                <div class="actions" :inert="busy">
                  <template v-if="m.role === 'assistant' && m.status === 'done'">
                    <button
                      :class="{ active: m.vote === 1 }"
                      title="有帮助"
                      @click="mark(m, { vote: m.vote === 1 ? 0 : 1 })"
                    >
                      <ThumbsUp />
                    </button>
                    <button
                      :class="{ active: m.vote === -1 }"
                      title="没解决"
                      @click="mark(m, { vote: m.vote === -1 ? 0 : -1 })"
                    >
                      <ThumbsDown />
                    </button>
                    <button title="复制" @click="copyText(m.content)"><Copy /></button>
                    <button v-for="c in m.citations" :key="c.document + ':' + c.page + ':' + c.part" :title="c.title"
                      :disabled="!files.some(f => f.id === c.document)"
                      :aria-label="c.title + ' 第 ' + (c.page||c.part) + (c.page?' 页':' 段')" @click="personal && c.part ? shelf(c.document,c.part,c.page,c.revision) : openPage(c.document,c.page||1)">
                      <FileText />{{ files.some(f => f.id === c.document) ? (c.image ? '附图' : '文字') + (c.page?' · 第 ' + c.page + ' 页':' · 第 '+c.part+' 段') : '原页已移除' }}
                    </button>
                    <button v-if="m.sources && !m.citations?.length" :title="m.sources" @click="showSources(m)">
                      <FileText />参考资料
                    </button>
                    <button
                      v-if="!personal" :class="{ active: m.shared }"
                      @click="
                        () => {
                          sharing = m
                          open('share')
                        }
                      "
                    >
                      <MessageSquareShare />{{ m.shared ? '已分享 · 撤回' : '分享给老师' }}
                    </button>
                  </template>
                  <button
                    v-else-if="m.role === 'user' && active?.write_memory"
                    @click="memoryForm(undefined, m)"
                  >
                    <Heart />记为偏好
                  </button>
                  <button v-if="developerKey && m.role === 'assistant'" @click="inspect(m.id)">
                    <NotebookPen />查看教学决策
                  </button>
                  <button :disabled="loading" @click="titleBox(m)"><GitBranch />从这里分支</button>
                </div>
              </section>
              <div v-if="m.id === active?.forked_from" class="forkline">
                <GitBranch />从这里开始新分支
              </div>
            </template>
            <section v-if="busy" class="assistant">
              <div class="by">
                <i><Lightbulb /></i>问灯 <small>{{ engine }}</small>
              </div>
              <RichText v-if="stream" :text="stream" />
              <p v-else class="waiting">{{ progress }}</p>
            </section>
          </div>
        </div>
        <div class="bottom wrap">
          <button v-if="unread" class="new-reply" type="button" @click="bottom">有新回复 ↓</button>
          <button v-if="reminder" class="recall-link" @click="resume(reminder)"><History/><span>以前问过 · {{reminder.topic}}</span><ArrowUpRight/></button>
          <div class="composer">
            <div class="context-chips" v-if="source || intent !== 'auto'">
              <button v-if="source" type="button" :disabled="busy" @click="source = ''" aria-label="取消指定资料">
                <FileText /><span>{{ files.find(f => f.id === source)?.title }}{{ sourcePage ? ' · 第 ' + sourcePage + ' 页' : segment?' · 第 '+segment.part+' 段':'' }}</span><X />
              </button>
              <button v-if="intent !== 'auto'" type="button" :disabled="busy" @click="intent = 'auto'" aria-label="恢复自动讲解">
                {{ intent === 'guided' ? '引导我思考' : intent === 'explain' ? '直接讲解' : '只提示一步' }}<X />
              </button>
            </div>
            <div v-if="demoMessage" class="related">
              附上当前演示参数
              <button aria-label="取消附带演示" @click="detachDemo"><X /></button>
            </div>
            <textarea
              ref="input"
              v-model="draft"
              maxlength="4000"
              rows="2"
              :disabled="busy || loading"
              aria-label="输入问题"
              enterkeyhint="enter"
              :placeholder="
                intent === 'guided'
                  ? '说说你想到哪一步了，我们一起往下推…'
                  : intent === 'hint'
                    ? '只提示一步，保留结论给你自己想…'
                    : '哪一步没想通？想到什么都可以说…'
              "
              @keydown="onKey"
            ></textarea>
            <div class="bar">
              <button :disabled="busy || loading" aria-label="本课资料" :aria-pressed="!!source" :class="{ selected: source }"
                :title="files.find(f => f.id === source)?.title || '本课资料'" @click="reference">
                <BookOpen /><b>{{ files.find((f) => f.id === source)?.title || '本课资料' }}</b>
              </button>
              <button
                :disabled="busy"
                aria-label="学习记忆"
                :class="{ muted: active && !active.read_memory }"
                @click="open('memory')"
              >
                <Heart /><span>{{ active && !active.read_memory ? '记忆已关' : '学习记忆' }}</span>
              </button>
              <select
                aria-label="本轮讲解方式"
                :value="intent"
                @change="intent = ($event.target as HTMLSelectElement).value"
                :disabled="busy || loading"
                :class="{ chosen: intent !== 'auto' }"
              >
                <option value="auto">自动</option>
                <option value="hint">只提示一步</option>
                <option value="explain">直接讲解</option>
                <option value="guided">引导我思考</option>
              </select>
              <small>Enter 发送</small
              ><button
                aria-label="发送"
                class="send"
                :disabled="!draft.trim() || busy || loading"
                @click="send()"
              >
                <ArrowUp />
              </button>
            </div>
          </div>
          <div class="foot">
            {{
              home.configured
                ? 'AI 回答仅供参考，重要结论请与教材或老师核对'
                : home.invited
                  ? '当前使用内置示例，在线答疑由邀请人开启'
                  : '本地演示仅提供预设回答 · 配置 DeepSeek 后可自由提问'
            }}
          </div>
        </div>
      </template>
      <div v-else class="scroll">
        <div class="wrap teacher" v-if="report">
          <div class="flex">
            <div>
              <small>{{ course.day }}　·　{{ course.subject }}</small>
              <h1>{{ course.title }}</h1>
            </div>
            <button class="primary" @click="open('lesson')"><Plus />新建课堂</button>
          </div>
          <TeacherStudio :key="course.id" :lesson="course" :configured="home.configured" />
          <a
            v-if="home.review_available"
            :href="reviewURL"
            class="row review-link in-class"
            target="_blank"
            rel="noopener noreferrer"
          >
            <NotebookPen />化学答疑评测<ArrowUpRight />
          </a>
          <div class="stats">
            <div>
              <small>提问人数</small><strong>{{ report.students }}</strong>
            </div>
            <div>
              <small>问题条数</small><strong>{{ report.questions }}</strong>
            </div>
            <div>
              <small>主动分享</small><strong>{{ report.shared.length }}</strong>
            </div>
          </div>
          <div class="flex">
            <h2><ChartNoAxesColumn />本课共性困惑</h2>
            <button @click="refreshList"><RefreshCw />刷新</button>
          </div>
          <p class="hint">按课堂关键词归类，每个主题按学生去重。仅反映提问情况。</p>
          <div class="meter" v-for="t in report.topics" :key="t.name">
            <b>{{ t.name }}</b><span
              ><i :style="{ width: (t.count * 100) / report.students + '%' }"></i></span
            >{{ t.count }} 人
          </div>
          <div v-if="!report.topics.length" class="empty">
            学生开始提问后，这里会显示各主题的提问人数。
          </div>
          <h2><MessageSquareShare />学生分享的问答</h2>
          <p class="hint">仅显示主动分享的问答，隐藏姓名。学生能在原回答下看到批注。</p>
          <div v-if="!report.shared.length" class="empty">本节课还没有学生分享问答。</div>
          <div class="card" v-for="item in report.shared" :key="item.id">
            <b>{{ item.question }}</b>
            <RichText :text="item.scene ? guideFor(item.scene, item.answer) : item.answer" />
            <Player v-if="item.scene" :scene="item.scene" />
            <div v-if="item.note" class="callout">{{ item.note }}</div>
            <button
              class="plain"
              @click="
                () => {
                  selected = item
                  note = item.note
                  open('note')
                }
              "
            >
              <NotebookPen />{{ item.note ? '编辑批注' : '添加批注' }}
            </button>
          </div>
        </div>
      </div>
    </main>
  </div>
  <ModalShell v-if="modal && !locked" :step="modal" :saving="saving" @dismiss="close">
      <input v-if="(modal==='materials'||modal==='shelf') && (teacher||personal)" hidden ref="picker" type="file" :multiple="personal" accept=".pdf,.jpg,.jpeg,.png,.webp,.txt,.md" @change="(e) => submit(() => upload(e))" />
      <PhotoBatch v-if="modal==='pictures' && course" :initial="photos" :existing="album" :guest="!!home?.guest" :topic="course.title"
        @save="(title,images)=>submit(()=>storePhotos(title,images))" @cancel="fromShelf?shelf():open('materials')"/>
      <Shelf v-if="modal==='shelf' && personal && course" :course="course" :files="files" :start="readingStart" :guest="!!home?.guest" @changed="refreshList" @deleted="deleted" @review="(id,origin,page)=>submit(()=>reviewPages(id,origin,page))" @append="target=>preparePhotos([],target)" @upload="picker?.click()" @choose="usePassage" />
      <Journal v-if="modal==='journal' && journalAvailable" @resume="resume" @changed="related" />
      <Account v-if="modal==='account'" :admin="home?.account?.admin" @leave="leave" />
      <template v-if="modal === 'profile' && home">
        <h2 v-if="home.account && !home.guest"><Settings2/>账号与身份</h2>
        <template v-if="home.account">
          <Access v-if="home.guest" guest />
          <button class="choice" v-else @click="open('account')"><Settings2/>{{home.account.admin?'管理后台与账号设置':'账号设置与额度'}}</button>
          <p class="hint" v-if="home.guest">退出后清空临时记录。访客每日 {{home.account.limit}} 问，同网络共享。</p>
        </template>
        <template v-if="!personal">
        <h2 v-if="!home.account"><GraduationCap />切换体验身份</h2>
        <h3 v-else>切换体验身份</h3>
        <p v-if="home.guest" class="hint">独立访客课堂，退出、满 2 小时或服务重启后清空。单个文件限 2 MB。</p>
        <p class="hint">体验班的三个虚拟身份可以自由切换，请勿输入真实学生信息。</p>
        <button
          v-for="(p, id) in home.people"
          :key="id"
          class="choice"
          @click="submit(() => changeUser(String(id)))"
        >
          <i>{{ p.initial }}</i>{{ p.name }} · {{ p.role === 'teacher' ? '教师' : '学生'
          }}<Check v-if="id === home.me" />
        </button>
        </template>
        <button v-if="home.invited" class="choice" @click="leave"><LogOut />{{home.account && !home.guest?'退出登录':'退出体验'}}</button>
      </template>
      <DecisionView v-if="modal === 'decision' && decision && developerKey" :record="decision" />
      <template v-if="modal === 'model'">
        <h2><Lightbulb />{{ home?.model }}</h2>
        <p v-if="home?.configured" class="hint">已开启深度思考。通常使用默认强度，同一问题连续两次未解决后使用 Max。</p>
        <p>自动模式会先听你说，问题明确后再选择讲解、引导或演示。你也可以指定这一次的回答方式。</p>
        <template v-if="home?.diagnostics_available">
          <button v-if="developerKey" class="choice" @click="developerKey = ''">关闭教学决策复盘</button>
          <form v-else @submit.prevent="submit(unlock)">
            <input type="password" autocomplete="off" v-model="keyInput" aria-label="开发者口令" placeholder="开发者口令" />
            <button class="choice" :disabled="!keyInput.trim()"><KeyRound />开启教学决策复盘</button>
          </form>
        </template>
        <p v-if="home?.account">公测期间请使用非敏感资料，勿输入真实学生信息。</p>
        <p v-else-if="home?.invited">本次模型调用由邀请人提供。请勿输入私人信息或真实学生资料。</p>
        <p v-else>
          本地演示使用内置问答。将密钥填入项目根目录 .env 的 DEEPSEEK_API_KEY
          后保存，下一次提问自动读取。
        </p>
        <p class="hint">
          启用后，当前问题、相关资料、主动附带的原页、当前分支的对话和允许读取的偏好将发往
          DeepSeek。请勿填写私密信息。
        </p>
        <button
          class="primary"
          @click="
            () => {
              identity()
              close()
            }
          "
        >
          刷新配置
        </button>
      </template>
      <form v-if="modal === 'name'" @submit.prevent="submit(commitTitle)">
        <h2>{{ modalTitle }}</h2>
        <p v-if="target" class="hint">新分支保留所选消息及之前的内容，你仍能回到原来的会话。</p>
        <input aria-label="会话名称" v-model="name" maxlength="50" required /><button
          class="primary"
          :disabled="!name.trim()"
        >
          确定
        </button>
      </form>
      <template v-if="modal === 'options' && active"
        ><h2>会话设置</h2>
        <p class="hint">仅作用于当前分支，原始聊天记录仍会保留。</p>
        <label class="toggle"
          ><input
            type="checkbox"
            :checked="active.read_memory"
            @change="options({ read_memory: !active.read_memory })"
          />回答时使用已保存的偏好</label
        >
        <label class="toggle"
          ><input
            type="checkbox"
            :checked="active.write_memory"
            @change="options({ write_memory: !active.write_memory })"
          />允许从本分支添加学习记忆</label
        >
        <p class="hint">{{journalAvailable?'开启学习回顾后，关闭写入会停止记录本分支的新问题。关闭读取后，本分支不提示相关旧问题。':'不会自动生成记忆。你仍然可以独立管理个人偏好。'}}</p>
      </template>
      <template v-if="modal === 'memory'">
        <h2><Heart />学习记忆</h2>
        <button class="choice" v-if="journalAvailable" @click="open('journal')"><History/>学习回顾 · 查找以前的问题</button>
        <p class="hint">点击「添加记忆」，或在自己发出的问题下点「记为偏好」。保存后，同一学生在适用学科的新会话中也能使用。</p>
        <p v-if="home?.guest" class="hint">访客记忆仅本次体验有效。</p>
        <div class="empty" v-if="!memory.length">
          还没有学习记忆，系统不会自动记录错题或阅读进度。<br />例如「讲公式时，先解释它是怎么推导出来的」。
        </div>
        <div class="card" v-for="p in memory" :key="p.id">
          <small>{{ p.scope }}</small>
          <p>{{ p.value }}</p>
          <div class="actions">
            <button @click="memoryForm(p)"><Pencil />编辑</button
            ><button
              @click="
                () => {
                  edit = p
                  open('remove')
                }
              "
            >
              <Trash2 />删除
            </button>
          </div>
        </div>
        <div class="flex">
          <small>{{ memory.length }} / 10 条</small
          ><button class="primary" :disabled="memory.length >= 10" @click="memoryForm()">
            <Plus />添加记忆
          </button>
        </div>
      </template>
      <form v-if="modal === 'edit'" @submit.prevent="submit(save)">
        <h2>{{ edit ? '修改记忆' : '添加记忆' }}</h2>
        <label
          >适用范围<select v-model="scope">
            <option v-for="s in scopes" :key="s">{{ s }}</option>
          </select></label
        ><label
          >学习偏好<textarea
            rows="4"
            maxlength="240"
            v-model="content"
            required
            placeholder="如，先给我一个提示，让我自己尝试。"
          ></textarea></label
        ><button class="primary" :disabled="!content.trim()">保存记忆</button>
      </form>
      <template v-if="modal === 'remove'"
        ><h2>删除这条记忆？</h2>
        <p>{{ edit?.value }}</p>
        <p class="hint">删除后不能恢复。此前会话里写过的原话仍保留。</p>
        <div class="flex">
          <button @click="open('memory')">取消</button
          ><button class="danger" @click="submit(erase)">确认删除</button>
        </div></template
      >
      <template v-if="modal === 'share' && sharing"
        ><h2>{{ sharing.shared ? '撤回这条分享？' : '分享这条问答给老师？' }}</h2>
        <p>
          {{
            sharing.shared
              ? '教师将无法再从报告中查看这条问答。已有的批注仍会留在你的会话中。'
              : '老师可以看到这条问题、回答和附带的演示并添加批注。系统隐藏姓名，原文仍可能包含个人信息。其他会话内容不会一起发送。'
          }}
        </p>
        <div class="flex">
          <button @click="close">取消</button
          ><button class="primary" @click="submit(() => mark(sharing!, { shared: !sharing!.shared }))">
            {{ sharing.shared ? '确认撤回' : '确认分享' }}
          </button>
        </div>
      </template>
      <template v-if="modal === 'attach-page' && doc?.pages">
        <h2><FileText />确认要问的图片</h2>
        <p class="hint">请核对资料和页码。确认后仅本轮会把这张原图发给 DeepSeek。</p>
        <label>课堂资料
          <select :value="doc.id" @change="e => {
            doc = files.find(f => f.id === (e.target as HTMLSelectElement).value)
            startPage = suggestedPage(doc!, draft).page
          }">
            <option v-for="file in files.filter(f => (!source || source === f.id) && f.pages?.length && f.kind !== 'text')" :key="file.id" :value="file.id">{{ file.title }}</option>
          </select>
        </label>
        <label>选择原页
          <select v-model="startPage">
            <option v-for="n in doc.pages.length" :key="n" :value="n">第 {{ n }} 页</option>
          </select>
        </label>
        <div class="paper" :key="doc.id + startPage"><img :alt="doc.title + ' 第 ' + startPage + ' 页'" style="display:block;width:100%" :src="'/api/materials/' + doc.id + '/pages/' + startPage" /></div>
        <div class="flex">
          <button @click="close(); send(true)">仅发文字</button>
          <button class="primary" @click="sendWithPage">带第 {{ startPage }} 页发送</button>
        </div>
      </template>
      <template v-if="modal === 'materials'">
        <h2><Library />{{personal?'本主题资料':'课堂资料'}}</h2>
        <button v-if="personal" class="choice" @click="shelf()"><BookOpen/>打开资料库 · 搜索、引用与书签</button>
        <p class="hint">
          {{ course?.title }} ·
          {{
            teacher
              ? '支持 PDF（含扫描件）、JPG、PNG、WebP、TXT 和 MD。限 ' + (home?.guest ? '2' : '8') + ' MB、80 页。PPT 请先导出为 PDF。'
              : '默认参考文字。询问图片时可确认附带原页，也可提前选好页码。'
          }}
        </p>
        <template v-if="teacher || personal">
          <label v-if="teacher">新资料可见范围
            <select v-model="privateUpload">
              <option :value="true">教师私有 · 不参与学生答疑</option>
              <option :value="false">学生可见 · 开放原页和文字</option>
            </select>
          </label>
          <p v-if="personal" class="hint">支持 PDF、图片、TXT 和 MD。多选图片可合为一份，之后可继续补页。每批限 {{home?.guest?2:8}} MB。</p>
          <p v-else class="hint">上传后范围固定。体验身份可自由切换，仅用虚构资料。</p>
          <button class="primary" @click="picker?.click()"><Upload />添加资料</button>

        </template>
        <p class="empty" v-if="!files.length">{{ personal ? '上传资料后可在这里查看和提问。' : teacher ? '这节课还没有上传资料。' : '这节课暂无学生可见的资料。可请教师上传时选择「学生可见」。' }}</p>
        <button
          class="choice"
          v-for="file in files"
          :key="file.id"
          :aria-label="file.title"
          :aria-description="teacher ? (file.private ? '教师私有' : '学生可见') : undefined"
          @click="doc = file; startPage = 1"
          :class="{ selected: doc?.id === file.id }"
        >
          <FileText /><b>{{ file.title }}<small v-if="teacher"> · {{ file.private ? '教师私有' : '学生可见' }}</small></b>
          <ChevronRight />
        </button>
        <button v-if="personal && doc && (doc.kind==='photo'||doc.kind==='album')" class="choice append-images"
          @click="preparePhotos([],{id:doc.id,title:doc.title,n:doc.pages!.length,revision:doc.revision!})"><Plus/>补充图片 · 已有 {{doc.pages?.length}} 页</button>
        <button v-if="personal && doc" class="choice" @click="shelf(doc.id)"><BookOpen/>章节、原文与书签</button>
        <button v-if="personal && doc && doc.lesson_id && doc.lesson_id!==course?.id" class="choice" @click="submit(()=>unlink(doc!))">从本主题移除引用</button>
        <button v-else-if="(teacher || personal) && doc" class="danger" style="margin-top:.7rem;overflow-wrap:anywhere"
          @click="submit(() => removeFile(doc!))"><Trash2 />删除所选资料</button>
        <div class="flex" v-if="!teacher && doc">
          <button
            @click="
              () => {
                source = ''
                close()
              }
            "
          >
            使用全部资料</button
          ><button
            class="primary"
            @click="
              () => {
                sourcePage = undefined
                segment = undefined
                source = doc!.id
                close()
              }
            "
          >
            只参考这份
          </button>
        </div>
        <PageReader v-if="doc?.pages && doc.kind !== 'text'" :key="doc.id + ':' + startPage"
          :doc="doc" :start="startPage" :teacher="teacher || personal" :personal="personal" :configured="!!home?.configured"
          @ask="selectPage" @saved="pageSaved" />
        <div v-else-if="doc" :key="doc.id" class="paper" tabindex="0" :aria-label="doc.title">{{ doc.pages?.[0]?.text ?? doc.content }}</div>
      </template>
      <form v-if="modal === 'lesson'" @submit.prevent="submit(newLesson)">
        <h2>{{personal?'新建主题':'新建课堂'}}</h2>
        <label
          >{{personal?'主题名称':'课堂名称'}}<input
            v-model="form.title"
            maxlength="80"
            required
            placeholder="如，化学平衡常数"
        /></label>
        <div class="duo">
          <label>学科<input v-model="form.subject" maxlength="15" required /></label
          ><label>{{personal?'创建日期':'上课日期'}}<input type="date" v-model="form.day" required /></label>
        </div>
        <label
          >关键词（可选）<input
            v-model="form.topics"
            placeholder="用逗号分隔，用于共性困惑归类" /></label
        ><label
          >课堂笔记（可选）<textarea
            v-model="form.notes"
            rows="4"
            placeholder="也可以在创建后上传资料"
          ></textarea></label
        ><button class="primary" :disabled="!form.title.trim() || !form.subject.trim()">
          {{personal?'创建个人主题':'发布到体验班'}}
        </button>
      </form>
      <form v-if="modal === 'note'" @submit.prevent="submit(annotate)">
        <h2>教师批注</h2>
        <p>{{ selected?.question }}</p>
        <textarea
          aria-label="批注内容"
          v-model="note"
          maxlength="1200"
          rows="5"
          placeholder="补充学生提出的问题，或纠正回答中的错误"
        ></textarea
        ><button class="primary">保存批注</button>
      </form>
  </ModalShell>
  <div class="notice" v-if="notice" role="status">
    {{ notice }} <button @click="notice = ''"><X /></button>
  </div>
</template>
