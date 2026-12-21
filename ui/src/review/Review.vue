<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import {
  ArrowLeft,
  ArrowRight,
  BookOpen,
  Check,
  ChevronDown,
  Download,
  FlaskConical,
} from '@lucide/vue'
import { render } from '../markdown'
import ReadingSize from '../ReadingSize.vue'
import Player from '../studio/Player.vue'
import { guideFor } from '../studio/playback'
import type { Scene } from '../studio/renderer'
import './review.css'

type Answer = { text: string; scene: Scene | null }
type Item = {
  lesson: string
  style: string
  preferences: string[]
  history: { role: string; content: string }[]
  excerpts: { text: string }[]
  question: string
  A: Answer
  B: Answer
}
type Mark = { A: string[]; B: string[]; choice: string; note: string }
type Batch = {
  id: string
  preview: boolean
  choices: Record<string, string>
  issues: string[]
  items: Item[]
}
const batch: Batch = JSON.parse(document.querySelector('#batch')!.textContent!)
const sides = ['A', 'B'] as const
const key = 'chem-review-' + batch.id
const saved = ref(false)
const exported = ref(false)
const copied = ref(false)
const copyError = ref(false)
const index = ref(0)
function restore(): Mark[] {
  try {
    const snapshot = JSON.parse(localStorage.getItem(key) || 'null')
    const draft = snapshot?.marks
    if (
      Array.isArray(draft) &&
      draft.length === batch.items.length &&
      draft.every(
        (m) =>
          typeof m?.choice === 'string' &&
          typeof m.note === 'string' &&
          sides.every(
            (side) =>
              Array.isArray(m[side]) && m[side].every((v: string) => batch.issues.includes(v)),
          ),
      )
    ) {
      if (Number.isInteger(snapshot.index) && batch.items[snapshot.index])
        index.value = snapshot.index
      return draft
    }
  } catch {
    /* Some browsers disable storage for local files. */
  }
  return batch.items.map(() => ({ A: [], B: [], choice: '', note: '' }))
}
const marks = ref(restore())
const complete = (m: Mark) =>
  Boolean(m.A.length && m.B.length && Object.hasOwn(batch.choices, m.choice))
const firstOpen = computed(() => marks.value.findIndex((m) => !complete(m)))
const item = computed(() => batch.items[index.value]!)
const current = computed(() => marks.value[index.value]!)
const done = computed(() => marks.value.filter(complete).length)
const total = batch.items.length
const ready = computed(() => done.value === total)
watch(
  marks,
  () => {
    exported.value = false
    copied.value = false
    copyError.value = false
  },
  { deep: true },
)
watch(
  [marks, index],
  () => {
    try {
      localStorage.setItem(key, JSON.stringify({ marks: marks.value, index: index.value }))
      saved.value = true
    } catch {
      saved.value = false
    }
  },
  { deep: true, immediate: true },
)

function toggle(side: 'A' | 'B', issue: string) {
  const list = current.value[side]
  const ok = batch.issues[0]!
  current.value[side] = list.includes(issue)
    ? list.filter((v) => v !== issue)
    : issue === ok
      ? [ok]
      : [...list.filter((v) => v !== ok), issue]
}

function move(n: number) {
  index.value = n
  window.scrollTo(0, 0)
}

function feedback() {
  return JSON.stringify({ id: batch.id, marks: marks.value })
}

async function copyFeedback() {
  try {
    await navigator.clipboard.writeText(feedback())
    copied.value = true
  } catch {
    copyError.value = true
  }
}

function download() {
  if (!ready.value) return
  const content = feedback()
  const url = URL.createObjectURL(new Blob([content], { type: 'application/json' }))
  const a = document.createElement('a')
  a.href = url
  a.download = (batch.preview ? '练习反馈-' : '化学评审反馈-') + batch.id + '.json'
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 3000)
  exported.value = true
}
function answerText(a: Answer) {
  return render(a.scene ? guideFor(a.scene, a.text) : a.text)
}
</script>

<template>
  <header>
    <div class="bar">
      <div class="brand">
        <span><FlaskConical /></span>化学答疑评审
      </div>
      <ReadingSize />
      <div class="steps">
        <span>已评 {{ done }} / {{ total }}</span>
        <nav aria-label="题目导航">
          <button
            v-for="(m, i) in marks"
            :key="i"
            :aria-label="'第 ' + (i + 1) + ' 组'"
            :aria-current="i === index ? 'step' : undefined"
            :class="{ done: complete(m) }"
            @click="move(i)"
          >
            <Check v-if="complete(m) && i !== index" /> <template v-else>{{ i + 1 }}</template>
          </button>
        </nav>
      </div>
    </div>
  </header>
  <main>
    <p v-if="batch.preview" class="message">离线练习 · 这两条回复是手写样例，仅供熟悉操作。</p>
    <section class="prompt" :key="index">
      <div class="meta">
        <b>第 {{ index + 1 }} 组</b><span>{{ item.lesson }}</span>
        <span class="style">本轮选择 · {{ item.style }}</span>
      </div>
      <div v-if="item.history.length" class="history">
        <p v-for="(h, i) in item.history" :key="i">
          <strong>{{ h.role === 'user' ? '学生' : '老师' }}</strong>{{ h.content }}
        </p>
      </div>
      <h1>{{ item.question }}</h1>
      <div class="context">
        <span v-if="item.preferences.length"
          >学生平时的偏好　{{ item.preferences.join('　') }}</span
        >
        <details>
          <summary><BookOpen /> 查看课堂笔记 <ChevronDown /></summary>
          <p v-for="(part, i) in item.excerpts" :key="i">{{ part.text }}</p>
        </details>
      </div>
    </section>
    <div class="instruction">
      请分别标记两条回复，再判断哪条更适合这位学生。各组的 A、B 不固定对应同一个来源。
    </div>
    <div class="pair" :key="'pair' + index">
      <article v-for="side in sides" :key="side">
        <h2>
          <span>{{ side }}</span>回复 {{ side }}
        </h2>
        <div class="rich" v-html="answerText(item[side])"></div>
        <Player v-if="item[side].scene" :scene="item[side].scene!" />
        <fieldset>
          <legend>回复 {{ side }} 的判断 <small>可多选</small></legend>
          <div class="tags">
            <button
              v-for="issue in batch.issues"
              :key="issue"
              :aria-pressed="current[side].includes(issue)"
              @click="toggle(side, issue)"
            >
              {{ issue }}
            </button>
          </div>
        </fieldset>
      </article>
    </div>
    <section class="verdict">
      <div class="vote">
        <h2>您更愿意把哪条回复给学生看？</h2>
        <div class="choices">
          <button
            v-for="(label, value) in batch.choices"
            :key="value"
            :aria-pressed="current.choice === value"
            @click="current.choice = value"
          >
            {{ label }}
          </button>
        </div>
      </div>
      <textarea
        v-model="current.note"
        rows="2"
        maxlength="600"
        aria-label="修改建议"
        placeholder="选填 · 如果只改一句，您会怎么改？请勿填写真实学生信息。"
      ></textarea>
    </section>
    <div class="actions">
      <button v-if="index" class="prev" @click="move(index - 1)"><ArrowLeft /> 上一组</button>
      <span role="status">
        {{
          ready
            ? '已评完，可以导出'
            : !current.A.length || !current.B.length
              ? '请为 A 和 B 各选至少一个标签'
              : !current.choice
                ? '请选择本组更适合的回复'
                : '本组已评完'
        }}
      </span>
      <button v-if="ready" class="primary" @click="download"><Download /> 导出反馈</button>
      <button
        v-else
        class="primary"
        :disabled="!complete(current)"
        @click="move(index + 1 < total ? index + 1 : firstOpen)"
      >
        {{ index + 1 < total ? '下一组' : '继续评阅' }} <ArrowRight />
      </button>
    </div>
    <div v-if="ready" class="copy-actions">
      <button @click="copyFeedback">
        {{ copied ? '已复制，请粘贴给邀请人' : '复制反馈文字' }}
      </button>
      <small>手机上不方便下载时，可以直接复制并发回。</small>
      <textarea
        v-if="copyError"
        readonly
        aria-label="反馈文字，请全选复制"
        :value="feedback()"
        @focus="($event.target as HTMLTextAreaElement).select()"
      />
    </div>
    <p v-if="exported" class="message" role="status">
      请在浏览器下载记录中找到刚导出的 JSON 文件，发回给邀请人。谢谢您！
    </p>
    <footer>
      全部题目均为虚构。{{
        saved ? '草稿保留在当前浏览器。' : '浏览器无法保存草稿，请在关闭前完成导出。'
      }}反馈只在本机生成，请手动发回。
    </footer>
  </main>
</template>
