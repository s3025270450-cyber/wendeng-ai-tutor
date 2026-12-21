<script setup lang="ts">
import { ref } from 'vue'
import { Type, X, Check } from '@lucide/vue'
import { readingSizes, useReadingSize } from './reading'
const { size, stored, choose } = useReadingSize()
const labels = ['标准', '较大', '大', '特大']
const panel = ref<HTMLDialogElement>()
</script>

<template>
  <button class="size-trigger" type="button" aria-label="阅读字号" title="阅读字号"
    aria-haspopup="dialog" @click="panel?.showModal()"><Type /><span>字号</span></button>
  <dialog ref="panel" class="size-panel" aria-label="阅读字号" @click.self="panel?.close()">
    <div>
      <button type="button" aria-label="关闭字号设置" class="close-size" @click="panel?.close()"><X /></button>
      <h2>阅读字号</h2>
      <p class="preview-size">我想换个角度，看看自己的想法能不能成立。</p>
      <div class="sizes">
        <button v-for="(value, i) in readingSizes" :key="value" type="button"
          :aria-pressed="size === value" @click="choose(value)">
          <Check v-if="size === value" />{{ labels[i] }} {{ value }}%
        </button>
      </div>
      <p class="save-hint" role="status">{{ stored ? '仅保存在当前浏览器，选择标准可恢复默认字号。' : '浏览器无法保存设置，本次调整仍有效。' }}</p>
      <button type="button" class="finish" @click="panel?.close()">完成</button>
    </div>
  </dialog>
</template>

<style scoped>
.size-trigger, .size-panel button {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 44px;
  min-height: 44px;
  gap: 4px;
}
.size-trigger {
  flex: none;
  color: var(--green);
  font-size: .875rem;
}
.size-panel {
  padding: 0;
  border: none;
  border-radius: 18px;
  width: min(26rem, 94vw);
  max-height: 92dvh;
  overflow: auto;
  overscroll-behavior: contain;
  color: var(--ink);
  box-shadow: 0 12px 64px #0e30263d;
  text-align: left;
  font-size: 1rem;
  font-weight: 400;
  line-height: 1.6;
  letter-spacing: normal;
}
.size-panel::backdrop { background: #102c2447 }
.size-panel > div { padding: clamp(14px, 4vw, 24px) }
.size-panel h2 { font-size: 1.125rem; margin: 0; min-height: 44px; display: flex; align-items: center }
.close-size { float: right }
.preview-size {
  font-size: 1rem;
  background: #f0f7f3;
  margin: 12px 0;
  padding: 14px;
  border-radius: 12px;
}
.sizes { display: grid; gap: 8px; grid-template-columns: repeat(auto-fit, minmax(min(9rem,100%), 1fr)) }
.sizes button { padding: 8px; border: 1px solid #d6e6de; font-size: .875rem }
.sizes button[aria-pressed=true] { background: #e4f4eb; color: #13664f; border-color: currentColor }
.save-hint { margin: 14px 0; font-size: .8125rem; color: #506a61 }
.finish { background: #156b56; color: white; width: 100%; font-size: 1rem }
@media (max-width: 640px) { .size-trigger span { display: none } }
</style>
