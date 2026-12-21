// Fictitious content shared by the isolated classroom and both review builds.
const ball = {
  kind: 'ball', points: [[1, 1, 1]], radius: .35, width: 1, color: 'blue',
  dashed: false, visible: 1, opacity: 1, text: 'A',
}
export const spatial = {
  title: '空间观察练习与很长的反应坐标标签对照', guide: '转动模型，比较两个球心的位置。', note: '比例仅供演示。',
  dimension: 3, span: 10, duration: 12, axes: false,
  controls: [
    { id: 'x', label: '水平位移', min: 0, max: 4, value: 1, step: .25 },
    { id: 'h', label: '第二个球心相对参考平面的竖直高度', min: 0, max: 2, value: 1, step: .25 },
  ],
  readings: [{ label: '水平位移', value: 'x', unit: ' cm' }, { label: '高度', value: 'h', unit: ' cm' }],
  shapes: [ball, { ...ball, color: 'green', points: [[['-', 0, 'x'], 'h', -1]],
    text: '第二个球心到水平参考平面的距离（高度）' }],
}
const item = {
  lesson: '结构与空间', style: '引导我思考', preferences: ['先观察'], history: [],
  excerpts: [{ text: '课堂笔记样例。' }], question: '这两个球心到水平面的距离相同吗？',
  A: { text: spatial.guide, scene: spatial },
  B: { text: '先找到参考面。\n\n$$S=' + 'a_1+'.repeat(28) + 'a_n$$', scene: null },
}
export const batch = {
  id: 'layout-only', preview: true,
  choices: { a: '回复 A 更好', b: '回复 B 更好', tie: '两者相当' },
  issues: ['可以使用', '需要补充解释'], items: [item, { ...item, question: '改变高度再观察呢？' }],
}
