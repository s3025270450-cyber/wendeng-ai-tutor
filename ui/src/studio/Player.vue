<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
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
import type { Scene, Values } from './renderer'
import { controlProgress, controlValue, guideFor, playback } from './playback'
const props = defineProps<{ scene: Scene; student?: boolean; showGuide?: boolean }>()
const emit = defineEmits<{ discuss: [string] }>()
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
  props.scene.readings.map((r) => r.label + ' ' + fmt(calc(r.value, vars.value)) + r.unit),
)
let raf = 0,
  then = 0,
  observer: ResizeObserver | undefined
let drag: { x: number; y: number } | null = null
function draw() {
  if (canvas.value) paint(canvas.value, props.scene, { ...vars.value }, cam)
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
  hide.value = false
  Object.assign(cam, { yaw: -0.26, pitch: 0.3, zoom: 1 })
  knobs.value = Object.fromEntries(props.scene.controls.map((k) => [k.id, k.value]))
  selectTarget(plan.value.preferred?.id ?? '')
}
function discuss() {
  halt()
  const data = props.scene.controls.map((k) => k.label + ' ' + fmt(knobs.value[k.id]!))
  if (plan.value.timed) data.unshift('时刻 ' + fmt(vars.value.t) + ' s')
  if (!hide.value) data.push(...readings.value)
  emit(
    'discuss',
    '关于《' + props.scene.title + '》' + (data.length ? '（' + data.join('，') + '）' : '') + '，',
  )
}
function sync() {
  full.value = document.fullscreenElement === stage.value
}
async function expand() {
  if (document.fullscreenElement === stage.value) {
    await document.exitFullscreen()
    return
  }
  if (full.value) {
    full.value = false
    return
  }
  try {
    if (!stage.value!.requestFullscreen) {
      full.value = true
      return
    }
    await stage.value!.requestFullscreen()
  } catch {
    full.value = true
  }
}
function esc(e: KeyboardEvent) {
  if (e.key === 'Escape' && !document.fullscreenElement) full.value = false
}
watch(() => props.scene, reset, { immediate: true })
watch([vars, cam], draw, { deep: true, flush: 'post' })
onMounted(() => {
  observer = new ResizeObserver(draw)
  observer.observe(canvas.value!)
  document.addEventListener('fullscreenchange', sync)
  window.addEventListener('keydown', esc)
  draw()
})
onBeforeUnmount(() => {
  observer?.disconnect()
  halt()
  window.removeEventListener('keydown', esc)
  document.removeEventListener('fullscreenchange', sync)
})
</script>
<template>
  <div class="player" ref="stage" :class="{ expanded: full }">
    <div class="player-top">
      <div>
        <strong>{{ scene.title }}</strong><small>{{ scene.dimension === 3 ? '3D' : '2D' }}</small>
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
      <span v-if="scene.dimension === 3" class="drag"><Move3d /> 拖动旋转</span>
      <div class="zoom">
        <button title="缩小" aria-label="缩小" @click="zoom(0.84)"><Minus /></button
        ><button title="放大" aria-label="放大" @click="zoom(1.19)"><Plus /></button>
      </div>
    </div>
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
    <div v-if="scene.controls.length" class="knobs">
      <label v-for="k in scene.controls" :key="k.id"
        ><span
          >{{ k.label }}<b>{{ fmt(knobs[k.id]!) }}</b></span
        >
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
    </div>
    <div v-if="readings.length" class="readings">
      <template v-if="!hide"
        ><span v-for="(r, i) in readings" :key="i">{{ r }}</span></template
      ><span v-else>读数已隐藏，先观察变化</span>
    </div>
    <div class="notes">
      <p v-if="showGuide || full">{{ guide }}</p>
      <small>{{ scene.note }}</small>
      <button v-if="student && !full" @click="discuss"><MessagesSquare />带着参数提问</button>
    </div>
  </div>
</template>
<style scoped>
.player {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  border-radius: 17px;
  border: 1px solid #d4e5dd;
  background: white;
  margin: 10px 0;
  line-height: 1.55;
  box-shadow: 0 3px 14px #184d3907;
  font-variant-numeric: tabular-nums;
  min-width: 0;
}
.player-top,
.player-top > div,
.timeline,
.readings,
.drag,
.zoom {
  display: flex;
  align-items: center;
}
.player-top {
  padding: 11px 14px;
  gap: 3px;
}
.player-top > div {
  gap: 9px;
  flex: 1;
  min-width: 0;
  color: var(--ink);
}
.player-top strong {
  overflow-wrap: anywhere;
}
.player-top small {
  font: 600 11px system-ui;
  background: #e0f2eb;
  color: #1a735d;
  border-radius: 5px;
  padding: 3px 6px;
}
.player .viewport {
  position: relative;
  height: clamp(230px, 36vh, 350px);
  background:
    radial-gradient(#dceae4 0.9px, transparent 1px) center/18px 18px,
    linear-gradient(124deg, #f6faf7, #eef6f3);
}
canvas {
  display: block;
  width: 100%;
  height: 100%;
}
.space {
  cursor: grab;
  touch-action: none;
}
.space:active {
  cursor: grabbing;
}
.drag,
.zoom {
  position: absolute;
  bottom: 10px;
  background: #ffffffdb;
  border-radius: 9px;
  color: #45655b;
  gap: 5px;
}
.drag {
  left: 12px;
  pointer-events: none;
  font-size: 12px;
  padding: 5px 8px;
}
.zoom {
  right: 12px;
  gap: 1px;
}
.timeline {
  gap: 12px;
  padding: 11px 16px 0;
  font-size: 12px;
  white-space: nowrap;
}
.playback-select {
  display: flex;
  align-items: center;
  gap: 7px;
  margin: 9px 16px 0;
  font-size: 12px;
  color: #45655b;
}
.playback-select select {
  max-width: 70%;
}
.timeline select,
.playback-select select {
  border: 0;
  background: var(--off);
  padding: 5px;
  border-radius: 6px;
}
.run,
.run:hover:not(:disabled) {
  background: #156c58;
  color: white;
  border-radius: 9px;
  height: 34px;
  padding: 0 12px;
  gap: 5px;
  font-size: 14px;
  font-weight: 600;
  flex: none;
}
.run:hover:not(:disabled) {
  background: #105444;
}
.player input[type='range'] {
  accent-color: #167c64;
  display: block;
  width: 100%;
  min-width: 30px;
  cursor: pointer;
  margin: 5px 0 0;
  padding: 0;
  border: 0;
}
.player .timeline input[type='range'] {
  flex: 1;
  margin: 0;
}
.knobs {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(190px, 100%), 1fr));
  padding: 13px 18px 6px;
  gap: 10px 23px;
}
.knobs label {
  font-size: 13px;
  color: #345b50;
}
.knobs span {
  display: flex;
  justify-content: space-between;
  gap: 6px;
}
.knobs b {
  color: var(--green);
}
.readings {
  gap: 7px 18px;
  flex-wrap: wrap;
  border-radius: 9px;
  background: #edf6f1;
  margin: 8px 15px 0;
  padding: 9px 12px;
  font-size: 13px;
  font-weight: 600;
  color: #1c6656;
}
.notes {
  padding: 11px 17px;
  display: flex;
  gap: 6px 10px;
  align-items: center;
  flex-wrap: wrap;
}
.notes p {
  width: 100%;
  font-size: 14px;
  margin: 0;
}
.notes small {
  flex: 1;
  min-width: 120px;
  color: #506a61;
}
.notes button {
  color: #11654d;
  font-size: 12px;
  background: #f3f8f5;
}
.player.expanded,
.player:fullscreen {
  position: fixed;
  inset: 0;
  z-index: 60;
  height: var(--visible-height, 100dvh);
  padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom)
    env(safe-area-inset-left);
  width: 100vw;
  border-radius: 0;
  margin: 0;
  overflow: auto;
  justify-content: flex-start;
  font-size: 20px;
}
.player:fullscreen {
  height: 100dvh;
}
.expanded > :not(.viewport) {
  flex-shrink: 0;
}
.expanded .viewport {
  flex: 1;
  min-height: 220px;
}
.expanded .knobs label,
.expanded .readings,
.expanded .notes p {
  font-size: 18px;
}
.expanded small {
  font-size: 15px;
}
@media (max-width: 540px) {
  .player-top {
    padding: 9px;
  }
  .knobs {
    padding: 12px 13px 5px;
  }
  .timeline {
    gap: 6px;
    padding: 10px 10px 0;
  }
  .timeline select {
    max-width: 60px;
  }
  .run {
    padding: 0 8px;
    gap: 3px;
  }
  .readings {
    margin: 6px 10px 0;
  }
  .notes {
    padding: 10px 12px;
  }
}
@media (pointer: coarse), (max-width: 900px) {
  .player .timeline,
  .player .playback-select {
    flex-wrap: wrap;
  }
  .player .playback-select select {
    min-width: 0;
  }
  .player button {
    min-height: 40px;
    min-width: 40px;
  }
  .player .run {
    white-space: nowrap;
    padding-inline: 9px;
    min-width: 66px;
  }
  .player input[type='range'] {
    height: 32px;
    margin: 0;
    touch-action: pan-y;
  }
  .player-top {
    padding: 7px 8px;
  }
  .player .viewport {
    height: clamp(200px, 34dvh, 330px);
  }
  .player .timeline input {
    min-width: 48px;
  }
  .player-top strong,
  .notes small,
  .knobs span {
    overflow-wrap: anywhere;
  }
  .player.expanded .viewport {
    min-height: 47dvh;
  }
  .player.expanded .notes {
    padding-bottom: 18px;
  }
}
@media (max-width: 400px) {
  .timeline span {
    order: 4;
    width: 100%;
    text-align: center;
  }
  .timeline {
    gap: 4px;
  }
  .timeline select {
    padding-inline: 1px;
  }
}
@media (max-height: 490px) and (orientation: landscape) {
  .expanded .viewport {
    min-height: 50dvh;
  }
  .expanded .player-top,
  .expanded .timeline {
    padding-block: 3px;
  }
  .expanded .notes {
    padding: 6px 14px;
  }
}
</style>
