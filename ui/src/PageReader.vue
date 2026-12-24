<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { ChevronLeft, ChevronRight, ScanText, ZoomIn, ZoomOut } from '@lucide/vue'
import { api, alertUser, fail, type Doc } from './api'

const props = defineProps<{ doc: Doc; start: number; teacher: boolean; configured: boolean }>()
const emit = defineEmits<{ ask: [number]; saved: [Doc] }>()
const pages = computed(() => props.doc.pages ?? [])
const page = ref(props.start)
const current = computed(() => pages.value[page.value - 1]!)
const url = computed(() => '/materials/' + props.doc.id + '/pages/' + page.value)
const draft = ref(current.value.text)
const status = ref('')
const zoom = ref(false)
const failed = ref(false)
const result = ref(false)
const dirty = computed(() => result.value || draft.value !== current.value.text)
watch(page, () => {
  draft.value = current.value.text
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
  draft.value = current.value.text
  result.value = false
}
</script>

<template>
  <section class="reader" :aria-label="doc.title">
    <div class="tools">
      <button aria-label="上一页" :disabled="page === 1 || dirty || !!status" @click="page--"><ChevronLeft /></button>
      <select v-model="page" aria-label="跳转原页" :disabled="dirty || !!status">
        <option v-for="n in pages.length" :key="n" :value="n">第 {{ n }} / {{ pages.length }} 页</option>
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
      <p class="hint">{{ current.checked ? '教师已校对' : current.text ? '已提取文字，可补充图表和手写内容' : '尚无文字，可手动录入或识别原页' }}</p>
      <p class="hint" v-if="configured">识别会把当前页图片发送给 DeepSeek，按次消耗额度。请先遮去个人信息。</p>
      <p class="hint" v-else>配置 DeepSeek 后可识别手写与图表。</p>
      <div class="review-actions">
        <button :disabled="!configured || !!status || dirty || failed" @click="process('recognize')"><ScanText />识别本页</button>
        <span role="status" class="hint">{{ status }}</span>
      </div>
      <textarea v-model="draft" :disabled="!!status" rows="6" maxlength="160000" aria-label="本页校对文字" placeholder="核对原页，补充公式、单位和图形关系"></textarea>
      <p class="hint" v-if="dirty">未保存。请核对手写符号和公式，切换资料或关闭窗口会丢弃草稿。</p>
      <div class="review-actions">
        <button v-if="dirty" :disabled="!!status" @click="revert">放弃草稿</button>
        <button class="primary" :disabled="!!status || !draft.trim() || (!dirty && current.checked)" @click="process('save')">确认并保存</button>
      </div>
    </template>
    <template v-else>
      <details v-if="current.text">
        <summary>{{ current.checked ? '查看校对文字' : '查看提取文字' }}</summary>
        <div class="paper" tabindex="0">{{ current.text }}</div>
      </details>
      <p class="hint">{{ configured ? '带原页提问时，发送问题会将本页图片一并发给 DeepSeek，仅本轮有效。' : '原页提问需要 DeepSeek，当前可查看原页。' }}</p>
      <button class="primary" :disabled="!configured || failed" @click="emit('ask', page)">带第 {{ page }} 页提问</button>
    </template>
  </section>
</template>

<style scoped>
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
