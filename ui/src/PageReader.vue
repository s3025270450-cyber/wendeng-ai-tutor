<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { ChevronLeft, ChevronRight, ScanText, ZoomIn, ZoomOut } from '@lucide/vue'
import { api, alertUser, fail, type Doc } from './api'

const props = defineProps<{ doc: Doc; start: number; teacher: boolean; personal?: boolean; configured: boolean }>()
const emit = defineEmits<{ ask: [number]; saved: [Doc] }>()
const pages = computed(() => props.doc.pages ?? [])
const page = ref(props.start)
const current = computed(() => pages.value[page.value - 1]!)
const url = computed(() => '/materials/' + props.doc.id + '/pages/' + page.value)
const initial = computed(() => current.value.draft ?? current.value.text)
const draft = ref(initial.value)
const status = ref('')
const zoom = ref(false)
const failed = ref(false)
const result = ref(false)
const dirty = computed(() => result.value || draft.value !== initial.value)
const batch = ref({ running: false, stopping: false, current: 0, errors: {} as Record<string, string> })
const todo = computed(() => pages.value.filter(p => !p.checked && !p.draft).length)
const pending = computed(() => pages.value.filter(p => p.draft).length)
const request = ref(false)
const locked = computed(() => batch.value.running || request.value || !!status.value)
const networkError = ref('')
let mounted = true
let timer: number | undefined
onUnmounted(() => { mounted = false; window.clearTimeout(timer) })
onMounted(() => {
  if (props.teacher && pages.value.length > 1) void syncBatch('read')
})
async function syncBatch(action: 'read' | 'start' | 'stop' | 'confirm') {
  if (!mounted || request.value) return
  window.clearTimeout(timer)
  const revision = props.doc.revision
  const base = '/materials/' + props.doc.id + '/batch'
  const suffix = action === 'read' ? '?revision=' + revision : action === 'start' ? '' : '/' + action
  request.value = true
  try {
    const data = await api(base + suffix, action === 'read' ? 'GET' : 'POST',
      action === 'read' ? undefined : { revision })
    if (!mounted) return
    networkError.value = ''
    batch.value = data
    if (data.file) {
      emit('saved', data.file)
      const item = data.file.pages[page.value - 1]
      draft.value = item.draft ?? item.text
    }
    if (action === 'confirm') alertUser('已保存全部待确认页')
  } catch (e) {
    if (mounted) networkError.value = e instanceof Error ? e.message : '无法同步识别进度'
  } finally {
    request.value = false
    if (mounted && batch.value.running && !networkError.value) {
      timer = window.setTimeout(() => syncBatch('read'), 1500)
    }
  }
}
function beginBatch() {
  if (window.confirm('将依次向 DeepSeek 发送 ' + todo.value + ' 页图片，每页消耗一次调用额度。已校对和已有草稿的页会跳过。请确认原页不含个人信息。继续识别吗？'))
    void syncBatch('start')
}
function approveBatch() {
  if (window.confirm('确认已核对 ' + pending.value + ' 页识别稿？保存后会替换这些页的文字，学生可见资料将用于答疑。'))
    void syncBatch('confirm')
}
watch(page, () => {
  draft.value = initial.value
  zoom.value = failed.value = result.value = false
})
async function process(action: 'recognize' | 'save') {
  if (status.value) return
  const base = url.value
  try {
    if (action === 'recognize') {
      status.value = '正在识别手写、印刷文字与图表…'
      const data = await api(base + '/recognize', 'POST')
      draft.value = data.text
      result.value = true
    } else {
      status.value = '正在保存校对…'
      const updated: Doc = await api(base, 'PUT', { revision: props.doc.revision, text: draft.value })
      draft.value = updated.pages![page.value - 1]!.text
      result.value = false
      emit('saved', updated)
      alertUser('已保存第 ' + page.value + ' 页')
    }
  } catch (e) {
    fail(e)
  } finally {
    status.value = ''
  }
}
function revert() {
  draft.value = initial.value
  result.value = false
}
</script>

<template>
  <section class="reader" :aria-label="doc.title">
    <section v-if="teacher && pages.length > 1" class="batch" aria-label="整份识别">
      <strong>整份识别</strong>
      <div role="status">
        {{ pages.length - todo - pending }} 页已校对 · {{ pending }} 页待确认 · {{ todo }} 页未识别
        <template v-if="batch.running">
          <progress :value="pages.length - todo" :max="pages.length" />
          {{ batch.stopping ? '本页处理结束后停止' : batch.current ? '正在识别第 ' + batch.current + ' 页，关闭窗口后继续' : '准备识别…' }}
        </template>
      </div>
      <div class="review-actions">
        <button v-if="batch.running" :disabled="batch.stopping || request" @click="syncBatch('stop')">停止识别</button>
        <button v-else-if="todo" class="primary" :disabled="locked || dirty || !configured || !!networkError" @click="beginBatch">
          <ScanText />一键识别全部（{{ todo }} 页）
        </button>
        <button v-if="pending && !batch.running" :disabled="locked || dirty || !!networkError" @click="approveBatch">确认并保存全部（{{ pending }} 页）</button>
      </div>
      <div v-if="networkError" role="alert">{{ networkError }} <button :disabled="request || dirty" @click="syncBatch('read')">刷新进度</button></div>
      <template v-if="!batch.running">
        <div v-for="(error, n) in batch.errors" :key="n">
          <button :disabled="dirty || locked" @click="page = Number(n)">第 {{ n }} 页</button> {{ error }}
        </div>
      </template>
      <small>自动跳过已校对页和已识别稿。识别稿确认保存后才用于答疑。</small>
    </section>
    <div class="tools">
      <button aria-label="上一页" :disabled="page === 1 || dirty || !!status" @click="page--"><ChevronLeft /></button>
      <select v-model="page" aria-label="跳转原页" :disabled="dirty || !!status">
        <option v-for="n in pages.length" :key="n" :value="n">第 {{ n }} / {{ pages.length }} 页{{ pages[n - 1]?.draft ? " · 待确认" : "" }}</option>
      </select>
      <button aria-label="下一页" :disabled="page === pages.length || dirty || !!status" @click="page++"><ChevronRight /></button>
      <button aria-label="放大或还原原页" :aria-pressed="zoom" @click="zoom = !zoom">
        <ZoomOut v-if="zoom" /><ZoomIn v-else />
      </button>
    </div>
    <div :key="url" class="sheet" tabindex="0">
      <p v-if="failed" class="hint">原页无法显示，请重新打开资料或检查文件。</p>
      <img v-else :src="'/api' + url" :class="{ zoom }" :alt="doc.title + ' 第 ' + page + ' 页'" @error="failed = true" />
    </div>
    <template v-if="teacher">
      <p class="hint">{{ current.draft ? '整份识别稿 · 待确认' : current.checked ? (personal?'已校对':'教师已校对') : current.text ? '已提取文字，可补充图表和手写内容' : '尚无文字，可手动录入或识别原页' }}</p>
      <p class="hint" v-if="configured">识别会把当前页图片发送给 DeepSeek，按次消耗额度。请先遮去个人信息。</p>
      <p class="hint" v-else>配置 DeepSeek 后可识别手写与图表。</p>
      <div class="review-actions">
        <button :disabled="!configured || locked || dirty || failed" @click="process('recognize')"><ScanText />识别本页</button>
        <span role="status" class="hint">{{ status }}</span>
      </div>
      <textarea v-model="draft" :disabled="locked" rows="6" maxlength="160000" aria-label="本页校对文字" placeholder="核对原页，补充公式、单位和图形关系"></textarea>
      <p class="hint" v-if="dirty">未保存。请核对手写符号和公式，切换资料或关闭窗口会丢弃草稿。</p>
      <div class="review-actions">
        <button v-if="dirty" :disabled="!!status" @click="revert">放弃草稿</button>
        <button class="primary" :disabled="locked || !draft.trim() || (!dirty && current.checked)" @click="process('save')">确认并保存</button>
      </div>
    </template>
    <template v-if="!teacher || personal">
      <details v-if="current.text && !teacher">
        <summary>{{ current.checked ? '查看校对文字' : '查看提取文字' }}</summary>
        <div class="paper" tabindex="0">{{ current.text }}</div>
      </details>
      <p class="hint">{{ configured ? '带原页提问时，发送问题会将本页图片一并发给 DeepSeek，仅本轮有效。' : '原页提问需要 DeepSeek，当前可查看原页。' }}</p>
      <button class="primary" :disabled="!configured || failed || dirty" @click="emit('ask', page)">带第 {{ page }} 页提问</button>
    </template>
  </section>
</template>

<style scoped>
.batch { padding: .85rem; background: var(--off); border-radius: .75rem; font-size: var(--label); line-height: 1.65; overflow-wrap: anywhere }
.batch progress { display: block; width: 100%; accent-color: var(--green); margin: .45rem 0 }
.batch small { display: block; color: #526962 }
.reader { margin: 1rem 0; min-width: 0; }
.tools, .review-actions { display: flex; align-items: center; flex-wrap: wrap; gap: .45rem; margin: .65rem 0 }
.tools { justify-content: center }
.tools select { width: auto; max-width: 100%; font: inherit; color: inherit; padding: .4rem; border-radius: .55rem; background: var(--off); border: 1px solid #d5dfdb }
.sheet { overflow: auto; max-height: 48dvh; border: 1px solid #d5dfdb; border-radius: .75rem; background: white; }
.sheet img { display: block; width: 100%; max-width: none }
.sheet img.zoom { width: 220% }
textarea { display: block; width: 100%; min-height: 8rem; resize: vertical; font: inherit }
summary { margin: .8rem 0; cursor: pointer }
.paper { white-space: pre-wrap; overflow-wrap: anywhere }
</style>
