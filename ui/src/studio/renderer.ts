export type Formula = number | string | readonly unknown[]
export type Values = Record<string, number>
type Shape = {
  kind: string
  points: Formula[][]
  color: string
  text: string
  radius: Formula
  width: number
  opacity: number
  dashed: boolean
  start: Formula
  end: Formula
  visible: Formula
}
export type Scene = {
  title: string
  guide: string
  note: string
  dimension: number
  duration: number
  span: number
  axes: boolean
  controls: { id: string; label: string; min: number; max: number; step: number; value: number }[]
  readings: { label: string; value: Formula; unit: string }[]
  shapes: Shape[]
}
export type Demo = { id: string; engine: string; scene: Scene }
const ops: Record<string, (a: number, b: number) => number> = {
  '+': (a, b) => a + b,
  '-': (a, b) => a - b,
  '*': (a, b) => a * b,
  '/': (a, b) => a / b,
  '^': (a, b) => a ** b,
  '%': (a, b) => a % b,
  sin: Math.sin,
  cos: Math.cos,
  tan: Math.tan,
  abs: Math.abs,
  sqrt: Math.sqrt,
  exp: Math.exp,
  log: Math.log,
  acos: Math.acos,
  asin: Math.asin,
  atan2: Math.atan2,
  min: Math.min,
  max: Math.max,
  floor: Math.floor,
  ceil: Math.ceil,
}
export function calc(f: Formula, v: Values): number {
  if (typeof f === 'number') return f
  if (typeof f === 'string') return v[f] ?? NaN
  const [op, a, b] = f as readonly [string, Formula, Formula?]
  if (!Object.hasOwn(ops, op)) return NaN
  return ops[op]!(calc(a, v), b === undefined ? 0 : calc(b, v))
}
export const fmt = (n: number) => (Number.isFinite(n) ? String(Number(n.toFixed(3))) : '—')
export const palette: Record<string, string> = {
  green: '#12836c',
  blue: '#3977c4',
  ink: '#193f3c',
  red: '#cb5145',
  gold: '#e29932',
  gray: '#91aaa1',
  violet: '#7b65c1',
  white: '#f0f9f8',
}
type Point = { x: number; y: number; z: number }
export type Camera = { yaw: number; pitch: number; zoom: number }
export function paint(canvas: HTMLCanvasElement, s: Scene, v: Values, cam: Camera) {
  const ctx = canvas.getContext('2d'),
    w = canvas.clientWidth,
    h = canvas.clientHeight
  if (!ctx || !w || !h) return
  const dpr = Math.min(2, window.devicePixelRatio || 1)
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr)
    canvas.height = Math.round(h * dpr)
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, w, h)
  const res = Math.min(w, h),
    unit = (res / s.span) * cam.zoom,
    fs = Math.max(12, Math.min(21, res / 22)),
    cx = w / 2,
    cy = h / 2
  const yaw = s.dimension === 3 ? cam.yaw : 0,
    pitch = s.dimension === 3 ? cam.pitch : 0
  const a = Math.cos(yaw),
    b = Math.sin(yaw),
    c = Math.cos(pitch),
    d = Math.sin(pitch)
  function project(p: Formula[]): Point {
    const x = calc(p[0]!, v),
      y = calc(p[1]!, v),
      z = s.dimension === 3 ? calc(p[2] ?? 0, v) : 0
    const depth = a * z - b * x
    return {
      x: cx + (a * x + b * z) * unit,
      y: cy - (c * y - d * depth) * unit,
      z: c * depth + d * y,
    }
  }
  const stroke = (x: number, y: number, X: number, Y: number) => {
    ctx.beginPath()
    ctx.moveTo(x, y)
    ctx.lineTo(X, Y)
    ctx.stroke()
  }
  ctx.lineCap = 'round'
  ctx.lineJoin = 'round'
  if (s.axes) {
    const step =
      10 ** Math.floor(Math.log10(s.span / 5 / cam.zoom)) *
      (s.span / cam.zoom / 10 ** Math.floor(Math.log10(s.span / 5 / cam.zoom)) > 19 ? 5 : 1)
    ctx.font = '12px system-ui'
    ctx.fillStyle = '#526f69'
    ctx.lineWidth = 1
    const ticks = Math.min(70, Math.ceil(Math.max(w, h) / 2 / unit / step))
    for (let i = -ticks; i <= ticks; i++) {
      const x = cx + i * unit * step,
        y = cy - i * unit * step
      ctx.strokeStyle = i ? '#dfeae6' : '#91aaa1'
      stroke(x, 0, x, h)
      stroke(0, y, w, y)
      if (i && i % Math.max(1, Math.ceil(32 / unit / step)) === 0) {
        if (x > 12 && x < w - 25) ctx.fillText(fmt(i * step), x + 3, cy + 14)
        if (y > 25 && y < h - 8) ctx.fillText(fmt(i * step), cx + 5, y - 3)
      }
    }
    ctx.fillText('x', w - 14, cy - 8)
    if (
      !s.shapes.some(
        (o) =>
          o.kind === 'label' &&
          project(o.points[0]!).y < 34 &&
          Math.abs(project(o.points[0]!).x - cx) < 110,
      )
    )
      ctx.fillText('y', cx - 14, 14)
  }
  const items: { o: Shape; pts: Point[]; z: number }[] = []
  for (const o of s.shapes) {
    if (!(calc(o.visible, v) > 0)) continue
    const pts: Point[] = []
    if (o.kind === 'curve') {
      const start = calc(o.start, v),
        end = calc(o.end, v)
      for (let i = 0; i <= 180; i++) {
        v.u = start + ((end - start) * i) / 180
        pts.push(project(o.points[0]!))
      }
    } else for (const p of o.points) pts.push(project(p))
    items.push({ o, pts, z: pts.reduce((n, x) => n + x.z, 0) / pts.length })
  }
  if (s.dimension === 3)
    items.sort((m, n) => {
      const layer = (x: Shape) => (x.kind === 'ball' || x.kind === 'point' ? 1 : 0)
      return layer(m.o) - layer(n.o) || m.z - n.z
    })
  const labels: { text: string; x: number; y: number; col: string }[] = []
  const valid = (p: Point) =>
    Number.isFinite(p.x) && Number.isFinite(p.y) && Math.max(Math.abs(p.x), Math.abs(p.y)) < 1e6
  for (const { o, pts } of items) {
    const { kind } = o,
      col = palette[o.color] || o.color,
      anchor = pts[pts.length - 1]!
    ctx.save()
    ctx.lineWidth = o.width * Math.max(0.82, fs / 14)
    ctx.setLineDash(o.dashed ? [6, 6] : [])
    ctx.globalAlpha = o.opacity
    ctx.strokeStyle = ctx.fillStyle = col
    const r = Math.min(res * 2, Math.abs(calc(o.radius, v) * unit))
    if (['point', 'ball', 'ring'].includes(kind) && valid(anchor) && Number.isFinite(r) && r > 0) {
      const { x, y } = anchor
      ctx.beginPath()
      ctx.arc(x, y, r, 0, Math.PI * 2)
      if (kind === 'ring') ctx.stroke()
      else {
        if (kind === 'ball') {
          const gradient = ctx.createRadialGradient(x - r * 0.35, y - r * 0.38, 0, x, y, r)
          gradient.addColorStop(0, '#ffffff')
          gradient.addColorStop(0.32, col)
          gradient.addColorStop(0.75, col)
          gradient.addColorStop(1, o.color === 'white' ? '#91b3ae' : '#173e40')
          ctx.shadowOffsetY = r * 0.1
          ctx.shadowBlur = r * 0.3
          ctx.shadowColor = '#174c421f'
          ctx.fillStyle = gradient
        }
        ctx.fill()
      }
    } else if (kind !== 'label') {
      ctx.beginPath()
      let last: Point | undefined
      for (const p of pts) {
        if (!valid(p)) {
          last = undefined
          continue
        }
        if (!last || (kind === 'curve' && Math.hypot(last.x - p.x, last.y - p.y) > res * 0.85))
          ctx.moveTo(p.x, p.y)
        else ctx.lineTo(p.x, p.y)
        last = p
      }
      if (kind === 'polygon') {
        ctx.closePath()
        ctx.globalAlpha = o.opacity * 0.43
        ctx.fill()
        ctx.globalAlpha = o.opacity
      }
      ctx.stroke()
      if (kind === 'arrow' && valid(anchor) && valid(pts[pts.length - 2]!)) {
        const prev = pts[pts.length - 2]!
        ctx.translate(anchor.x, anchor.y)
        ctx.rotate(Math.atan2(anchor.y - prev.y, anchor.x - prev.x))
        ctx.beginPath()
        ctx.moveTo(2, 0)
        ctx.lineTo(-fs * 0.86, fs * 0.42)
        ctx.lineTo(-fs * 0.86, -fs * 0.42)
        ctx.fill()
      }
    }
    ctx.restore()
    if (o.text && valid(anchor)) {
      const inside = kind === 'ball' && r > fs * 0.82 && o.text.length <= 2
      labels.push({
        text: o.text,
        x: anchor.x,
        y:
          anchor.y -
          (kind === 'label' || inside ? 0 : (kind === 'ball' || kind === 'point' ? r : 0) + fs),
        col: inside && o.color !== 'white' ? '#fff' : kind === 'label' ? col : '#21473e',
      })
    }
  }
  ctx.font = '600 ' + fs * 0.93 + 'px "Microsoft YaHei UI",system-ui'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  for (const l of labels) {
    if (s.axes && l.text.length > 3) {
      const ww = Math.min(ctx.measureText(l.text).width + 10, w * 0.96)
      ctx.fillStyle = '#f7fbf7ee'
      ctx.fillRect(l.x - ww / 2, l.y - fs * 0.7, ww, fs * 1.4)
    }
    ctx.fillStyle = l.col
    ctx.fillText(l.text, l.x, l.y, w * 0.94)
  }
}
