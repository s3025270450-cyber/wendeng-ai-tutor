<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import {
  Play,
  Pause,
  Maximize,
  Minimize,
  RotateCcw,
  Minus,
  Plus,
  MessagesSquare,
  Move3d,
  Eye,
  EyeOff,
} from '@lucide/vue'
import { paint, calc, fmt } from './renderer'
import type { Scene, Values, LegendItem } from './renderer'
import { controlProgress, controlValue, guideFor, playback } from './playback'
const props = defineProps<{ scene: Scene; student?: boolean; showGuide?: boolean }>()
const emit = defineEmits<{ discuss: [string] }>()
const panel = ref<HTMLDialogElement>()
const expandButton = ref<HTMLButtonElement>()
const fallback = ref(false)
const placeholder = ref(0)
const legend = ref<LegendItem[]>([])
const fontProbe = ref<HTMLElement>()
const stage = ref<HTMLElement>(),
  canvas = ref<HTMLCanvasElement>(),
  progress = ref(0),
  running = ref(false),
  full = ref(false),
  hide = ref(false),
  rate = ref(1),
  playbackControlId = ref('')
const knobs = ref<Values>({}),
  cam = reactive({ yaw: -0.45, pitch: 0.36, zoom: 1 })
const plan = computed(() => playback(props.scene))
const target = computed(() => plan.value.controls.find((k) => k.id === playbackControlId.value))
const guide = computed(() => guideFor(props.scene))
const finished = ref(false)
const vars = computed(() => ({
  ...knobs.value,
  p: progress.value,
  t: progress.value * props.scene.duration,
  pi: Math.PI,
}))
const readings = computed(() =>
  props.scene.readings.map((r) => {
    const unit = /^[a-zA-Z]/.test(r.unit) ? ' ' + r.unit : r.unit
    return r.label + ' ' + fmt(calc(r.value, vars.value)) + unit
  }),
)
let resizeFrame = 0
let raf = 0,
  then = 0,
  observer: ResizeObserver | undefined
let drag: { x: number; y: number } | null = null
function draw() {
  if (!canvas.value) return
  const next = paint(canvas.value, props.scene, { ...vars.value }, cam)
  if (next.length !== legend.value.length ||
      next.some((item, i) => legend.value[i]?.id !== item.id || legend.value[i]?.text !== item.text))
    legend.value = next
}
function zoom(by: number) {
  cam.zoom = Math.min(3, Math.max(0.45, cam.zoom * by))
}
function spin(e: PointerEvent) {
  if (!drag) return
  cam.yaw += (e.clientX - drag.x) * 0.012
  cam.pitch += (e.clientY - drag.y) * 0.012
  drag = { x: e.clientX, y: e.clientY }
}
function begin(e: PointerEvent) {
  if (props.scene.dimension !== 3) return
  drag = { x: e.clientX, y: e.clientY }
  canvas.value?.setPointerCapture(e.pointerId)
}
function halt() {
  running.value = false
  cancelAnimationFrame(raf)
}
function setProgress(value: number) {
  progress.value = value
  finished.value = value >= 1
  const k = target.value
  if (k) knobs.value[k.id] = controlValue(k, value)
}
function tick(now: number) {
  if (!running.value) return
  const elapsed = (Math.max(0, now - then) * rate.value) / 1000
  setProgress(Math.min(1, progress.value + elapsed / props.scene.duration))
  then = now
  if (finished.value) halt()
  else raf = requestAnimationFrame(tick)
}
function seek(event: Event) {
  halt()
  setProgress((event.target as HTMLInputElement).valueAsNumber)
}
function changeControl(id: string, event: Event) {
  const value = (event.target as HTMLInputElement).valueAsNumber
  knobs.value[id] = value
  if (props.scene.lab === 'collision' && !running.value && progress.value < .6) {
    // Before impact the coefficient has no effect. Preview the post-impact state.
    setProgress(.85)
  }
  const k = target.value
  if (k?.id === id) {
    halt()
    progress.value = controlProgress(k, value)
    finished.value = progress.value >= 1
  }
}
function selectTarget(id: string) {
  halt()
  playbackControlId.value = id
  const k = target.value
  progress.value = k ? controlProgress(k, knobs.value[k.id]!) : 0
  finished.value = false
}
function toggle() {
  if (running.value) {
    halt()
    return
  }
  if (progress.value >= 1) setProgress(0)
  then = performance.now()
  running.value = true
  raf = requestAnimationFrame(tick)
}
function reset() {
  rate.value = 1
  hide.value = !!props.scene.conceal
  Object.assign(cam, { yaw: -0.26, pitch: 0.3, zoom: 1 })
  knobs.value = Object.fromEntries(props.scene.controls.map((k) => [k.id, k.value]))
  selectTarget(plan.value.preferred?.id ?? '')
}
function discuss() {
  halt()
  const data = plan.value.connected.map((k) => {
    const n = knobs.value[k.id]!
    return k.label + ' ' + (k.options?.[n] ?? fmt(n))
  })
  if (plan.value.timed) data.unshift('时刻 ' + fmt(vars.value.t) + ' s')
  if (!hide.value) data.push(...readings.value)
  emit(
    'discuss',
    '关于《' + props.scene.title + '》' + (data.length ? '（' + data.join('，') + '）' : '') + '，',
  )
}
function sync() {
  if (!fallback.value) full.value = document.fullscreenElement === stage.value
}
function exitPanel() {
  fallback.value = false
  full.value = false
  panel.value?.close()
  void nextTick(() => expandButton.value?.focus({ preventScroll: true }))
}
async function expand() {
  if (fallback.value) return exitPanel()
  if (document.fullscreenElement === stage.value) {
    await document.exitFullscreen()
    return
  }
  if (!stage.value || !panel.value) return
  try {
    await stage.value.requestFullscreen()
    sync()
    return
  } catch {
    // Embedded browsers may refuse native fullscreen. Put the same player in
    // a modal top layer so scrolling ancestors cannot clip it or steal focus.
    if (!stage.value || !panel.value) return
    placeholder.value = stage.value.getBoundingClientRect().height
    fallback.value = full.value = true
    await nextTick()
    panel.value?.showModal()
    expandButton.value?.focus({ preventScroll: true })
  }
}
watch(() => props.scene, reset, { immediate: true })
watch([vars, cam], draw, { deep: true, flush: 'post' })
onMounted(() => {
  observer = new ResizeObserver(() => {
    cancelAnimationFrame(resizeFrame)
    resizeFrame = requestAnimationFrame(draw)
  })
  observer.observe(canvas.value!)
  document.addEventListener('fullscreenchange', sync)
  observer.observe(fontProbe.value!)
  void document.fonts.ready.then(draw)
  draw()
})
onBeforeUnmount(() => {
  observer?.disconnect()
  cancelAnimationFrame(resizeFrame)
  halt()
  panel.value?.close()
  document.removeEventListener('fullscreenchange', sync)
})
</script>
<template>
  <div class="player-slot" :style="fallback ? { height: placeholder + 'px' } : {}">
    <dialog ref="panel" class="full-panel" :aria-label="scene.title" @cancel.prevent="exitPanel" />
    <Teleport :to="panel || 'body'" :disabled="!fallback">
      <div class="player" ref="stage" :class="{
        expanded: full, lab: !!scene.lab, molecule: scene.lab === 'methane' || scene.lab === 'evidence',
      }">
        <span class="font-probe" aria-hidden="true" ref="fontProbe"></span>
        <div class="player-top">
          <div>
            <strong>{{ scene.title }}</strong><small v-if="scene.lab">学科计算</small><small>{{ scene.dimension === 3 ? '3D' : '2D' }}</small>
          </div>
          <button
            v-if="scene.readings.length"
            :title="hide ? '显示读数' : '隐藏读数'"
            :aria-label="hide ? '显示读数' : '隐藏读数'"
            @click="hide = !hide"
          >
            <EyeOff v-if="hide" /><Eye v-else />
          </button>
          <button title="复位" aria-label="复位" @click="reset"><RotateCcw /></button>
          <button
            ref="expandButton"
            :aria-label="full ? '退出全屏' : '全屏演示'"
            :title="full ? '退出全屏' : '全屏演示'"
            @click="expand"
          >
            <Minimize v-if="full" /><Maximize v-else />
          </button>
        </div>
        <div class="viewport">
          <canvas
            ref="canvas"
            :aria-label="scene.title + '。' + guide"
            :class="{ space: scene.dimension === 3 }"
            @pointerdown="begin"
            @pointermove="spin"
            @lostpointercapture="drag = null"
            @pointerup="drag = null"
            @pointercancel="drag = null"
            tabindex="0"
            @keydown.left.prevent="cam.yaw -= 0.12"
            @keydown.right.prevent="cam.yaw += 0.12"
            @keydown.up.prevent="cam.pitch -= 0.12"
            @keydown.down.prevent="cam.pitch += 0.12"
          ></canvas>
        </div>
        <div class="view-tools">
          <span v-if="scene.dimension === 3" class="drag"><Move3d /> 拖动旋转</span>
          <div v-if="scene.dimension === 3" class="orbit">
            <button aria-label="向上旋转" @click="cam.pitch -= .15">↑</button>
            <button aria-label="向下旋转" @click="cam.pitch += .15">↓</button>
          </div>
          <div class="zoom">
            <button title="缩小" aria-label="缩小" @click="zoom(0.84)"><Minus /></button
            ><button title="放大" aria-label="放大" @click="zoom(1.19)"><Plus /></button>
          </div>
        </div>
        <ul v-if="legend.length" class="legend" aria-label="图中标注">
          <li v-for="item in legend" :key="item.id"><b>[{{ item.id }}]</b> {{ item.text }}</li>
        </ul>
        <div v-if="plan.timed || target" class="timeline">
          <button class="run" @click="toggle">
            <Pause v-if="running" /><RotateCcw v-else-if="finished" /><Play v-else />
            {{ running ? '暂停' : finished ? '重播' : '播放' }}
          </button>
          <input
            aria-label="播放进度"
            type="range"
            min="0"
            max="1"
            step=".001"
            :value="progress"
            @input="seek"
          />
          <span v-if="plan.timed">{{ vars.t.toFixed(1) }} / {{ scene.duration }} s</span>
          <span v-else>{{ Math.round(progress * 100) }}%</span>
          <select aria-label="播放速度" v-model.number="rate">
            <option v-for="n in [0.25, 0.5, 1, 1.5, 2]" :key="n" :value="n">{{ n }}×</option>
          </select>
        </div>
        <label v-if="plan.controls.length > 1" class="playback-select">
          播放参数
          <select
            aria-label="播放参数"
            :value="playbackControlId"
            @change="selectTarget(($event.target as HTMLSelectElement).value)"
          >
            <option v-for="k in plan.controls" :key="k.id" :value="k.id">{{ k.label }}</option>
          </select>
        </label>
        <div v-if="plan.connected.length" class="knobs">
          <template v-for="k in plan.connected" :key="k.id">
            <div v-if="k.options" class="choices" role="group" :aria-label="k.label">
              <span>{{ k.label }}</span>
              <select v-if="k.options.length > 3" v-model.number="knobs[k.id]" :aria-label="k.label">
                <option v-for="(option, i) in k.options" :key="i" :value="i">{{ option }}</option>
              </select>
              <button v-for="(option, i) in k.options" :key="i" type="button"
                :aria-pressed="knobs[k.id] === i" @click="knobs[k.id] = i">{{ option }}</button>
            </div>
            <label v-else>
              <span>{{ k.label }}<b>{{ fmt(knobs[k.id]!) }}</b></span>
              <input
                :aria-label="k.label"
                type="range"
                :value="knobs[k.id]"
                @input="changeControl(k.id, $event)"
                :min="k.min"
                :max="k.max"
                :step="k.step"
              />
            </label>
          </template>
        </div>
        <div v-if="readings.length" class="readings">
          <template v-if="!hide"
            ><span v-for="(r, i) in readings" :key="i">{{ r }}</span></template
          ><span v-else>读数已隐藏，先观察变化</span>
        </div>
        <div class="notes">
          <p v-if="showGuide || full">{{ guide }}</p>
          <small>{{ scene.note }}</small>
          <small v-if="plan.connected.length < scene.controls.length">原演示有未关联图形或读数的参数，已隐藏。</small>
          <button v-if="student && !full" @click="discuss"><MessagesSquare />带着参数提问</button>
        </div>
      </div>
    </Teleport>
  </div>
</template>
<style scoped>
.player-slot {
  min-width: 0;
  margin: 10px 0;
  container: slot / inline-size;
}
.player {
  container: player / inline-size;
  display: flex;
  flex-direction: column;
  border-radius: 16px;
  border: 1px solid #d4e5dd;
  background: white;
  color: var(--ink);
  line-height: 1.55;
  font-size: 1rem;
  box-shadow: 0 3px 14px #184d3907;
  font-variant-numeric: tabular-nums;
  min-width: 0;
  overflow-wrap: anywhere;
}
.font-probe { position: absolute; width: 1rem; height: 1rem; pointer-events: none }
.player-top, .player-top > div, .timeline, .readings, .view-tools, .playback-select,
.drag, .zoom, .orbit, .notes, .knobs span {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
}
.player :is(button, input, select) { min-height: 44px; max-width: 100%; touch-action: manipulation }
.player button { min-width: 44px; padding: 6px; white-space: normal }
.player-top { padding: 6px 12px; gap: 2px; justify-content: flex-end }
.player-top > div { flex: 1 1 11em; min-width: 0; gap: 8px }
.player-top small {
  font: 600 .75rem system-ui;
  background: #e0f2eb;
  color: #1a735d;
  border-radius: 5px;
  padding: 3px 6px;
  margin: 0;
}
.viewport {
  position: relative;
  height: clamp(200px, 36vh, 350px);
  height: clamp(200px, 36dvh, 350px);
  background:
    radial-gradient(#dceae4 0.9px, transparent 1px) center/18px 18px,
    linear-gradient(124deg, #f6faf7, #eef6f3);
}
canvas { display: block; width: 100%; height: 100%; font-size: .8125rem }
.space { cursor: grab; touch-action: pan-y pinch-zoom }
.space:active { cursor: grabbing }
.expanded .space { touch-action: none }
.view-tools {
  padding: 0 10px;
  color: #45655b;
  background: #f6faf7;
  font-size: .8125rem;
  border-top: 1px solid #e3eee8;
}
.zoom { margin-left: auto }
.zoom, .orbit { gap: 0 }
.orbit { font-size: 1rem }
.legend {
  padding: 0 14px;
  margin: 8px 0;
  list-style: none;
  font-size: .875rem;
  color: #385b50;
}
.legend b { display: inline; color: var(--green) }
.timeline, .playback-select { gap: 10px; margin: 10px 14px 0; font-size: .875rem }
.player select {
  border: 1px solid #dfebe5;
  background: var(--off);
  padding: 5px;
  border-radius: 8px;
  min-width: 0;
  font-size: max(16px, 1rem);
}
.playback-select select { flex: 1 1 9em }
.player .run, .player .run:hover:not(:disabled) {
  background: #156c58;
  color: white;
  border-radius: 9px;
  padding: 4px 12px;
  gap: 5px;
  font-size: .9375rem;
  font-weight: 600;
}
.player .run:hover:not(:disabled) { background: #105444 }
.player input[type='range'] {
  accent-color: #167c64;
  display: block;
  width: 100%;
  min-width: 0;
  cursor: pointer;
  margin: 0;
  padding: 0;
  border: 0;
  touch-action: pan-y pinch-zoom;
}
.timeline input { flex: 1 1 7rem }
.knobs {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(12rem, 100%), 1fr));
  padding: 10px 14px 0;
  gap: 8px 22px;
}
.choices { display: flex; gap: 5px; flex-wrap: wrap; align-items: center; grid-column: 1 / -1 }
.choices select { display: none }
.choices span { color: #345b50; padding-right: 5px }
.choices button { font-size: inherit; color: #315c51; padding: 5px 10px; border: 1px solid #d4e5dd; border-radius: 9px }
.choices button[aria-pressed="true"] { background: #156c58; color: white; border-color: #156c58 }
.knobs label, .choices { min-width: 0; font-size: .875rem; color: #345b50 }
.knobs span { justify-content: space-between }
.knobs b { color: var(--green); margin: 0 }
.readings {
  gap: 7px 18px;
  border-radius: 9px;
  background: #edf6f1;
  margin: 6px 12px 0;
  padding: 9px 12px;
  font-size: .875rem;
  font-weight: 600;
  color: #1c6656;
}
.notes { padding: 10px 14px; gap: 6px 10px }
.notes p { width: 100%; font-size: .9375rem; margin: 0 }
.notes small { flex: 1 1 9em; min-width: 0; color: #506a61; font-size: .8125rem; margin: 0 }
.notes button { color: #11654d; font-size: .875rem; background: #f3f8f5 }
.full-panel {
  border: 0;
  margin: 0;
  padding: 0;
  max-width: none;
  max-height: none;
  width: 100%;
  height: 100%;
  overscroll-behavior: contain;
}
.player.expanded, .player:fullscreen {
  position: fixed;
  inset: 0;
  height: 100vh;
  height: 100dvh;
  width: 100%;
  border-radius: 0;
  border: 0;
  padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom)
    env(safe-area-inset-left);
  overflow: auto;
  overscroll-behavior: contain;
  font-size: 1.125rem;
}
.expanded > :not(.viewport) { flex-shrink: 0 }
.expanded .viewport { flex: 1 0 auto; min-height: max(220px, 46dvh) }
.expanded canvas { font-size: 1rem }
.expanded .choices { font-size: 1rem }
.expanded :is(.knobs label, .readings, .notes p, .legend) { font-size: 1rem }
@container slot (min-width: 40rem) {
  .molecule:not(.expanded) {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(16rem, 36%);
    grid-template-rows: auto auto 1fr auto auto;
    grid-template-areas: "top top" "image knobs" "image readings" "camera readings" "legend legend" "notes notes";
  }
  .molecule .player-top { grid-area: top }
  .molecule .viewport { grid-area: image; height: auto; min-height: clamp(255px, 36dvh, 390px) }
  .molecule .viewport canvas { position: absolute; inset: 0 }
  .molecule .view-tools { grid-area: camera }
  .molecule .knobs { grid-area: knobs; display: block; padding-top: 0 }
  .molecule .choices { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); margin-bottom: .65rem }
  .molecule .choices:has(select) { grid-template-columns: repeat(3, minmax(0, 1fr)) }
  .molecule .choices span { grid-column: 1 / -1; font-weight: 600 }
  .molecule .choices button { padding-inline: 3px }
  .molecule .readings { grid-area: readings; align-self: start; display: grid; gap: 4px }
  .molecule .legend { grid-area: legend }
  .molecule .notes { grid-area: notes }
}
@container player (max-width: 27rem) {
  .timeline, .playback-select { margin-inline: 9px; gap: 5px }
  .player-top { padding-inline: 8px }
  .player-top > div { flex-basis: 100% }
  .timeline input { order: 3; flex-basis: 100% }
  .timeline select { margin-left: auto }
  .notes, .knobs { padding-inline: 10px }
  .choices { display: grid; grid-template-columns: repeat(auto-fit, minmax(min(4.2rem, 100%), 1fr)) }
  .choices:has(select) button { display: none }
  .choices select { display: block; width: 100% }
  .molecule .choices { display: flex }
  .molecule .choices span { flex: 0 1 6em }
  .molecule .choices button { flex: 1 1 5em }
  .molecule .choices select { flex: 1 1 7em }
  .lab .player-top > div { flex-basis: 8em; gap: 4px }
  .lab .player-top small:first-of-type { display: none }
  .lab:not(.expanded) .viewport { height: clamp(180px, 29dvh, 280px) }
  .molecule .knobs { padding-top: 5px; row-gap: 5px }
  .choices span { grid-column: 1 / -1 }
  .choices button { min-width: 0; padding: 4px }
  .readings { margin-inline: 9px }
}
@container player (max-width: 18rem) {
  .timeline span { order: 4; width: 100%; text-align: center }
  .drag { flex-basis: 100%; padding-top: 6px }
}
</style>
