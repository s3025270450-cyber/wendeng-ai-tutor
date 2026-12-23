import type { Scene } from './renderer'

type Control = Scene['controls'][number]

// The scene compiler emits expression trees. Only inspect inputs used by paint(),
// never captions or arbitrary JSON text that happens to contain a variable name.
export function playback(scene: Scene) {
  const names = new Set<string>()
  function visit(value: unknown) {
    if (typeof value === 'string') names.add(value)
    else if (Array.isArray(value)) value.forEach(visit)
  }
  for (const shape of scene.shapes) {
    if (shape.opacity === 0 || (typeof shape.visible === 'number' && shape.visible <= 0)) continue
    for (const point of shape.points) visit(point.slice(0, scene.dimension))
    visit(shape.visible)
    if (['ball', 'point', 'ring'].includes(shape.kind)) visit(shape.radius)
    if (shape.kind === 'curve') {
      visit(shape.start)
      visit(shape.end)
    }
  }
  const timeInShapes = names.has('p') || names.has('t')
  const controls = timeInShapes
    ? []
    : scene.controls.filter(
        (k) =>
          !k.options && names.has(k.id) &&
          !/视角|观察角度|镜头|相机|缩放|camera|view angle|zoom/i.test(k.label) &&
          !/^(yaw|pitch|zoom|camera)$/i.test(k.id),
      )
  const preferred =
    controls.find((k) => /进度|展开|过程|演化|时间|阶段|progress|time/i.test(k.label)) ??
    controls[0]
  // Preserve older numeric demonstrations when only the readings use a clock.
  if (!timeInShapes && !preferred) {
    for (const reading of scene.readings) visit(reading.value)
  }
  const timed = names.has('p') || names.has('t')
  // Legacy scenes can declare inputs that no formula ever reads. Do not show dead sliders.
  for (const reading of scene.readings) visit(reading.value)
  const connected = scene.controls.filter((k) => names.has(k.id))
  return { timed, controls, preferred, connected }
}

export function controlProgress(k: Control, value: number) {
  return (value - k.min) / (k.max - k.min)
}

export function controlValue(k: Control, fraction: number) {
  if (fraction <= 0) return k.min
  if (fraction >= 1) return k.max
  // Keep stepped controls (e.g. a number of faces) discrete while playing.
  const steps = Math.round((fraction * (k.max - k.min)) / k.step)
  return Math.min(k.max, Number((k.min + steps * k.step).toPrecision(13)))
}

// Old conversations can include an instruction that the scene cannot support.
export function guideFor(scene: Scene, message = scene.guide) {
  if (message.trim() !== scene.guide || !/播放|暂停|重播|进度条|▶/.test(scene.guide)) return message
  const { timed, preferred } = playback(scene)
  if (timed || preferred) return scene.guide
  if (scene.dimension === 3) return '拖动旋转模型，从不同角度观察它的结构。'
  return '这是一张静态示意图，可以放大查看细节。'
}
