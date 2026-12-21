<script setup lang="ts">
import { useTemplateRef, watchPostEffect } from 'vue'
import { X } from '@lucide/vue'
import { cycleFocus } from './layers'

const props = defineProps<{ step: string; saving: boolean }>()
const emit = defineEmits<{ dismiss: [] }>()
const panel = useTemplateRef<HTMLElement>('panel')
const dismiss = () => { if (!props.saving) emit('dismiss') }
watchPostEffect(() => {
  const box = panel.value
  if (!box || !props.step) return
  const title = box.querySelector('h2')
  if (title) title.id = 'modal-heading'
  box.scrollTop = 0
  box.querySelector<HTMLElement>('.dismiss')?.focus({ preventScroll: true })
})
</script>

<template>
  <div class="overlay" @click.self="dismiss" @keydown.esc.stop="dismiss">
    <div ref="panel" class="dialog" role="dialog" aria-modal="true" aria-labelledby="modal-heading"
      :aria-busy="saving" @keydown.tab="cycleFocus">
      <button class="dismiss" type="button" aria-label="关闭" :aria-disabled="saving" @click="dismiss"><X /></button>
      <div :inert="saving"><slot /></div>
      <p v-if="saving" class="hint" role="status">正在处理…</p>
    </div>
  </div>
</template>
