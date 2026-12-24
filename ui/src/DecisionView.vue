<script setup lang="ts">
import type { TeachingRecord } from './api'
defineProps<{ record: TeachingRecord }>()
const names: Record<string, string> = {
  auto: '自动', clarify: '倾听与澄清', guided: '引导思考', hint: '只提示一步', explain: '直接讲解',
  explore: '讨论想法', plan: '教学计划', scene: '演示生成', done: '完成', length: '长度超限', error: '失败',
}
</script>

<template>
  <h2>教学决策</h2>
  <div class="trace">
    <p class="hint">问灯 {{ record.version }} · {{ names[record.status] }} · {{ record.elapsed_ms }} ms</p>
    <h3>学生的学习目标</h3>
    <p>{{ record.focus.goal }}</p>
    <p v-if="record.focus.listen">{{ record.focus.scaffold ? '仍说不清，用简单例子帮助开口' : '先听学生的想法，暂不推断困惑' }}</p>
    <template v-if="record.plan">
      <h3>{{ names[record.intent] }} → {{ names[record.plan.response_depth] }}</h3>
      <p>{{ record.plan.teaching_goal }}</p>
      <p>{{ names[record.plan.teaching_strategy] || record.plan.teaching_strategy }}</p>
      <p v-if="record.plan.confusion_point">困惑点 · {{ record.plan.confusion_point }}</p>
      <p v-if="record.plan.stop_at">留白 · {{ record.plan.stop_at }}</p>
      <p v-if="record.refocused">系统已将偏离目标的计划或回答拉回当前问题。</p>
      <p v-if="record.planner === 'fallback'">计划未通过校验，使用保守的文字策略。</p>
    </template>
    <p v-else>未取得完整的教学计划。</p>
    <h3>课堂资料 · 采用 {{ record.retrieval.used.length }} 段</h3>
    <p v-if="record.retrieval.image">本轮附图 · {{ record.retrieval.image.title }} · 第 {{ record.retrieval.image.page }} 页</p>
    <p v-if="record.retrieval.selected">已限定学生所选文件</p>
    <p v-for="(ref, i) in [...record.retrieval.used, ...record.retrieval.excluded]" :key="i">
      {{ ref.title }} · <template v-if="ref.page">第 {{ ref.page }} 页 · </template>第 {{ ref.part }} 段 ·
      {{ ref.reason ? '排除，' + ref.reason : '匹配分 ' + ref.score }}
    </p>
    <h3>互动演示</h3>
    <p>{{ record.trigger || '未进入演示环节' }} {{ record.scene_title }}</p>
    <p v-if="record.plan?.demo_goal">{{ record.plan.demo_goal }}</p>
    <p>{{ record.scene_retry ? '已尝试修复 · ' : '' }}{{ record.scene_status }}</p>
    <h3>{{ record.effort ? '深度思考 · ' + (record.effort === 'max' ? 'Max' : '默认') : '未调用模型' }}</h3>
    <p>此前有效回答 {{ record.focus.attempts }} 次，连续未解决 {{ record.unresolved }} 次</p>
    <p v-for="(call, i) in record.calls" :key="i">
      {{ names[call.stage] }} · {{ call.model }} · {{ names[call.status] }} · {{ call.elapsed_ms }} ms
      <template v-if="call.total_tokens != null"> · {{ call.total_tokens }} tokens</template>
      <template v-if="call.reasoning_tokens != null">（思考 {{ call.reasoning_tokens }}）</template>
    </p>
    <p class="hint">仅供开发者复盘。记录实际采用的教学策略，不保存模型的原始思维链。</p>
  </div>
</template>

<style scoped>
.trace { overflow-wrap: anywhere; font-size: .9375rem; line-height: 1.6 }
.trace h3 { border-top: 1px solid #dce9e3; padding-top: .8rem; margin: 1rem 0 .35rem; font-size: 1rem; color: var(--green) }
.trace p { margin: .35rem 0 }
</style>
