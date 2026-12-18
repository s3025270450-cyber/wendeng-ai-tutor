<script setup lang="ts">
import { shallowRef } from 'vue'

defineProps<{ text: string }>()
// The invite page and teacher's studio don't need Markdown or math fonts.
// Vue escapes the original text until the optional formatter arrives.
const render = shallowRef<(s: string) => string>()
import('./markdown').then(
  (mod) => (render.value = mod.render),
  () => { /* Keep readable plain text if a temporary relay drops the download. */ },
)
</script>
<template>
  <div v-if="render" class="rich" v-html="render(text)"></div>
  <div v-else class="rich" style="white-space: pre-wrap">{{ text }}</div>
</template>
