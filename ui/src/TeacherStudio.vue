<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { Presentation, ArrowUp, Plus, Trash2, Shapes, BookMarked, LoaderCircle } from '@lucide/vue'
import { api, fail } from './api'
import type { Lesson } from './api'
import Player from './studio/Player.vue'
import type { Demo } from './studio/renderer'
const props = defineProps<{ lesson: Lesson; configured: boolean }>()
// The parent keys the studio by lesson. Late replies belong to that lesson only.
let disposed = false
onBeforeUnmount(() => { disposed = true })
const loading = ref(true)
const expanded = ref(false),
  busy = ref(false),
  prompt = ref(''),
  examples = ref<Demo[]>([]),
  saved = ref<Demo[]>([]),
  selected = ref<Demo>(),
  modify = ref(false),
  confirm = ref(false)
const url = '/lessons/' + props.lesson.id + '/demos'
function choose(item?: Demo) {
  selected.value = item
  modify.value = false
  confirm.value = false
}
async function load() {
  const data = await api(url).finally(() => { loading.value = false })
  if (disposed) return
  examples.value = data.examples
  saved.value = data.saved
  const match = examples.value.find((x) => x.id === props.lesson.id)
  choose(saved.value[0] || match || examples.value[0])
}
async function create() {
  if (!prompt.value.trim() || loading.value || busy.value) return
  busy.value = true
  try {
    const data = await api(url, 'POST', {
      text: prompt.value,
      previous: modify.value ? selected.value?.id : null,
    })
    if (disposed) return
    if (data.engine !== '内置示例') saved.value.unshift(data)
    choose(data)
    prompt.value = ''
  } catch (e) {
    if (!disposed) fail(e)
  } finally {
    busy.value = false
  }
}
async function remove() {
  if (!selected.value || busy.value) return
  const id = selected.value.id
  busy.value = true
  try {
    await api(url + '/' + id, 'DELETE')
  } finally {
    busy.value = false
  }
  if (disposed) return
  saved.value = saved.value.filter((x) => x.id !== id)
  if (selected.value?.id === id) choose(saved.value[0] || examples.value[0])
}
onMounted(load)
</script>
<template>
  <div class="studio">
    <button class="door" @click="expanded = !expanded" :aria-expanded="expanded">
      <i><Presentation /></i
      ><span
        ><strong>教学演示</strong
        ><small>{{ expanded ? '收起备课区' : '制作动画与空间模型 · 支持全屏投影' }}</small></span
      ><Plus :class="{ tilt: expanded }" />
    </button>
    <div v-if="expanded" class="bench">
      <form @submit.prevent="create">
        <textarea
          v-model="prompt"
          aria-label="演示需求"
          rows="2"
          maxlength="1400"
          :disabled="busy"
          :placeholder="
            modify
              ? '描述想对当前演示做的修改，例如增加一个角度滑块'
              : '想演示什么？例如，把单摆画出来，让我能改变摆长，对比周期。'
          "
        />
        <div class="rowline">
          <label
            ><input type="checkbox" :disabled="busy || !selected" v-model="modify" />
            在当前演示上修改</label
          >
          <button class="primary" :disabled="loading || busy || !prompt.trim()">
            <LoaderCircle v-if="busy" class="spin" /><ArrowUp v-else />{{
              busy ? '正在制作…' : modify ? '生成新版本' : '生成演示'
            }}
          </button>
        </div>
      </form>
      <p class="hint">
        {{
          configured
            ? '生成后自动保存在本课。投影前请核对公式、读数与简化条件。'
            : '可离线制作甲烷构型、一维碰撞和割线趋近切线演示。其他新内容需要连接 DeepSeek。'
        }}
      </p>
      <div class="library">
        <Shapes />
        <button
          v-for="item in examples"
          :disabled="busy"
          :key="item.id"
          :class="{ chosen: item.id === selected?.id }"
          @click="choose(item)"
        >
          {{ item.scene.title }}
        </button>
      </div>
      <div class="library" v-if="saved.length">
        <BookMarked />
        <select
          aria-label="本课已保存演示"
          :disabled="busy"
          :value="saved.some((x) => x.id === selected?.id) ? selected?.id : ''"
          @change="choose(saved.find((x) => x.id === ($event.target as HTMLSelectElement).value))"
        >
          <option disabled value="">本课已保存 · {{ saved.length }}</option>
          <option v-for="(d, i) in saved" :key="d.id" :value="d.id">
            {{ saved.length - i }} · {{ d.scene.title }}
          </option>
        </select>
        <template v-if="selected && saved.some((x) => x.id === selected?.id)">
          <button v-if="!confirm" :disabled="busy" aria-label="删除演示" @click="confirm = true">
            <Trash2 />
          </button>
          <template v-else
            ><button @click="confirm = false">取消</button
            ><button class="delete" :disabled="busy" @click="remove">确认删除</button></template
          >
        </template>
      </div>
      <Player v-if="selected" :key="selected.id" :scene="selected.scene" show-guide />
    </div>
  </div>
</template>
<style scoped>
.studio {
  margin: 20px 0;
  border: 1px solid #d9e8e0;
  border-radius: 15px;
  container: studio / inline-size;
  overflow-wrap: anywhere;
}
.door {
  width: 100%;
  padding: 14px 17px;
  color: #155d4e;
  text-align: left;
  background: linear-gradient(112deg, #e8f6ee, #f6fbf9);
  gap: 12px;
  border-radius: 14px;
}
.door span {
  flex: 1;
}
.door strong {
  display: block;
  font-size: 1rem;
}
.door i {
  background: white;
  border-radius: 12px;
  width: 40px;
  height: 40px;
}
.door i svg {
  transform: scale(1.24);
}
.tilt {
  transform: rotate(45deg);
}
.bench {
  padding: 16px;
}
form {
  border: 1px solid #cbded4;
  border-radius: 13px;
  padding: 11px 13px;
}
textarea {
  width: 100%;
  border: 0;
  display: block;
  font-size: max(1rem, 16px);
  min-height: 63px;
  padding: 4px;
}
.rowline,
.library {
  display: flex;
  align-items: center;
  gap: 6px;
  flex-wrap: wrap;
}
.rowline {
  justify-content: space-between;
  font-size: .875rem;
}
input {
  accent-color: var(--green);
}
.rowline button {
  font-size: .875rem;
  padding: 7px 13px;
}
.library {
  font-size: .8125rem;
  margin: 10px 0;
  color: #367563;
}
.library button,
.library select {
  font-size: .8125rem;
  padding: 6px 9px;
  border: 1px solid #e2eee8;
  border-radius: 8px;
  background: #f9fcfa;
  color: #395950;
  max-width: 100%;
}
.library .chosen {
  border-color: #77b39f;
  background: #eaf7f1;
  color: #0d6452;
  font-weight: 600;
}
.library .delete {
  color: #b24036;
}
.spin {
  animation: rotate 1.6s linear infinite;
}
@keyframes rotate {
  to {
    transform: rotate(360deg);
  }
}
.library select { min-width: 0; flex: 1 1 12rem; font-size: max(1rem, 16px) }
.library button, .library select, .rowline button, .rowline label { min-height: 44px }
.library button { min-width: 44px; text-align: left }
.rowline label { display: flex; align-items: center; gap: 6px }
.rowline input { width: 18px; height: 18px; flex: none }
.door span { min-width: 0 }
.door small { display: block; line-height: 1.5 }
@container studio (max-width: 31rem) {
  .bench { padding: 10px }
  .door { padding: 13px 12px; gap: 8px }
  .rowline button { margin-left: auto }
  form { padding: 9px }
}
@container studio (max-width: 18rem) {
  .door i { display: none }
  .library select { flex-basis: 100% }
  .rowline button { width: 100% }
}
</style>
