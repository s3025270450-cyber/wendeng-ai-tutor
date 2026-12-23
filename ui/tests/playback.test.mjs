import assert from 'node:assert/strict'
import { test } from 'node:test'
import { controlProgress, controlValue, guideFor, playback } from '../src/studio/playback.ts'

const angle = { id: 'a', label: '旋转视角', min: 0, max: 6.28, value: 3.35, step: 0.01 }
const spread = { id: 's', label: '展开程度', min: 0, max: 1, value: 0, step: 0.01 }
const size = { id: 'r', label: '半径', min: 1, max: 5, value: 3, step: 0.1 }
const ball = {
  kind: 'ball',
  points: [[['*', 's', ['cos', 'a']], 0, 's']],
  radius: 1,
  visible: 1,
  opacity: 1,
}
const scene = {
  dimension: 3,
  guide: '先按播放，观察变化。',
  controls: [angle, spread],
  shapes: [ball],
  readings: [{ label: '夹角', value: ['*', 's', 90] }],
}

test('slider-only scene can play without driving the camera', () => {
  const plan = playback(scene)
  assert.equal(plan.timed, false)
  assert.deepEqual(plan.controls, [spread])
  assert.equal(plan.preferred, spread)
  assert.equal(guideFor(scene), scene.guide)
})
test('prefers progress over a size parameter, retains the chosen starting position', () => {
  const plan = playback({
    ...scene,
    controls: [size, angle, spread],
    shapes: [{ ...ball, radius: 'r' }],
  })
  assert.deepEqual(plan.controls, [size, spread])
  assert.equal(plan.preferred, spread)
  assert.equal(controlProgress(size, size.value), 0.5)
  assert.equal(controlValue(size, 0.5), 3)
  assert.equal(controlValue(size, 0.275), 2.1)
  assert.equal(controlValue(size, 1), 5)
  assert.equal(controlValue({ ...size, step: 1 }, 0.31), 2)
})
test('native time and progress formulas take priority over manual controls', () => {
  for (const shape of [
    { ...ball, points: [[['*', 't', 's'], 2, 1]] },
    { ...ball, radius: ['+', 1, 'p'] },
    { ...ball, visible: ['-', 1, 'p'] },
    { ...ball, kind: 'curve', end: ['*', 'p', 3] },
  ]) {
    const plan = playback({ ...scene, shapes: [shape] })
    assert.equal(plan.timed, true)
    assert.deepEqual(plan.controls, [])
  }
})
test('time-based numerical scenes keep their clock without stealing slider playback', () => {
  const readings = [{ label: '读数', value: ['*', 't', 3] }]
  assert.equal(playback({ ...scene, readings, shapes: [] }).timed, true)
  assert.equal(playback({ ...scene, readings }).preferred, spread)
})
test('static graphics or camera-only changes never suggest a play button', () => {
  const fixed = { ...ball, points: [[0, 0, 0]] }
  for (const shape of [
    { ...fixed, text: 'p', start: 't' },
    { ...fixed, points: [['a', 0, 0]] },
    { ...ball, visible: 0 },
    { ...ball, opacity: 0 },
  ]) {
    const still = { ...scene, shapes: [shape] }
    assert.equal(playback(still).preferred, undefined)
    assert.equal(playback(still).timed, false)
    assert.doesNotMatch(guideFor(still), /播放/)
    assert.equal(guideFor(still, '其他讲解'), '其他讲解')
  }
  assert.match(guideFor({ ...scene, controls: [], shapes: [fixed] }), /旋转/)
  assert.match(guideFor({ ...scene, dimension: 2, controls: [], shapes: [fixed] }), /静态/)
})

test('a discrete choice never becomes a playback timeline', () => {
  const choice = { ...spread, options: ['正四面体', '平面假设'], step: 1 }
  const plan = playback({ ...scene, controls: [choice] })
  assert.equal(plan.preferred, undefined)
  assert.equal(plan.timed, false)
})

test('legacy sliders need a live graphics or reading formula', () => {
  const plan = playback({
    ...scene, controls: [angle, spread, size], shapes: [{ ...ball, points: [[0, 0, 0]] }],
    readings: [{ label: '大小', value: ['*', 'r', 2] }],
  })
  assert.deepEqual(plan.connected, [size])
})
