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
  lab?: 'methane' | 'evidence' | 'slope' | 'collision' | null
  conceal?: boolean
  title: string
  guide: string
  note: string
  dimension: number
  duration: number
  span: number
  axes: boolean
  controls: { id: string; label: string; min: number; max: number; step: number; value: number; options?: string[] | null }[]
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
export type LegendItem = { id: number; text: string }

export function paint(canvas: HTMLCanvasElement, s: Scene, v: Values, cam: Camera): LegendItem[] {
  const legend: LegendItem[] = []
  const ctx = canvas.getContext('2d'),
    w = canvas.clientWidth,
    h = canvas.clientHeight
  if (!ctx || !w || !h) return legend
  const dpr = Math.min(2, window.devicePixelRatio || 1)
  if (canvas.width !== Math.round(w * dpr) || canvas.height !== Math.round(h * dpr)) {
    canvas.width = Math.round(w * dpr)
    canvas.height = Math.round(h * dpr)
  }
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
  ctx.clearRect(0, 0, w, h)
  const res = Math.min(w, h),
    unit = (s.lab === 'collision' ? Math.min(w / s.span, h / 3.6) : res / s.span) * cam.zoom,
    // Geometry is independent of the reading preference. Only text scales with it.
    shapeSize = Math.max(12, Math.min(21, res / 22)),
    fs = Math.max(12, parseFloat(getComputedStyle(canvas).fontSize)) * Math.min(1.3, Math.max(1, res / 340)),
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
    ctx.font = fs + 'px system-ui'
    ctx.textBaseline = 'middle'
    ctx.textAlign = 'left'
    ctx.fillStyle = '#526f69'
    ctx.lineWidth = 1
    const ticks = Math.min(70, Math.ceil(Math.max(w, h) / 2 / unit / step))
    const tickWidth = Math.max(...Array.from({ length: ticks * 2 + 1 },
      (_, index) => ctx.measureText(fmt((index - ticks) * step)).width))
    const stride = Math.max(1, Math.ceil((Math.max(tickWidth, fs * 1.4) + 12) / unit / step))
    for (let i = -ticks; i <= ticks; i++) {
      const x = cx + i * unit * step,
        y = cy - i * unit * step
      ctx.strokeStyle = i ? '#dfeae6' : '#91aaa1'
      stroke(x, 0, x, h)
      stroke(0, y, w, y)
      if (i && i % stride === 0) {
        const value = fmt(i * step)
        const width = ctx.measureText(value).width
        if (x > 4 && x + width + 5 < w && cy + fs * 1.6 < h)
          ctx.fillText(value, x + 3, cy + fs)
        if (y > fs * 1.5 && y < h - fs && cx + width + 6 < w)
          ctx.fillText(value, cx + 5, y - fs * .6)
      }
    }
    ctx.fillText('x', w - ctx.measureText('x').width - 5, cy - fs)
    if (
      !s.shapes.some(
        (o) =>
          o.kind === 'label' &&
          project(o.points[0]!).y < 34 &&
          Math.abs(project(o.points[0]!).x - cx) < 110,
      )
    )
      ctx.fillText('y', cx - ctx.measureText('y').width - 5, fs)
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
  const labels: { id: number; text: string; x: number; y: number; col: string }[] = []
  const valid = (p: Point) =>
    Number.isFinite(p.x) && Number.isFinite(p.y) && Math.max(Math.abs(p.x), Math.abs(p.y)) < 1e6
  for (const { o, pts } of items) {
    const { kind } = o,
      col = palette[o.color] || o.color,
      anchor = pts[pts.length - 1]!
    ctx.save()
    ctx.lineWidth = o.width * Math.max(0.82, shapeSize / 14)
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
        ctx.lineTo(-shapeSize * 0.86, shapeSize * 0.42)
        ctx.lineTo(-shapeSize * 0.86, -shapeSize * 0.42)
        ctx.fill()
      }
    }
    ctx.restore()
    if (o.text && valid(anchor)) {
      const inside = kind === 'ball' && r > fs * 0.82 && o.text.length <= 2
      labels.push({
        id: s.shapes.indexOf(o) + 1,
        text: o.text,
        x: anchor.x,
        y:
          anchor.y -
          (kind === 'label' || inside ? 0 : (kind === 'ball' || kind === 'point' ? r : 0) + fs),
        col: inside && o.color !== 'white' && o.color !== 'gold' ? '#fff' : kind === 'label' ? col : '#21473e',
      })
    }
  }
  ctx.font = '600 ' + fs + 'px "Microsoft YaHei UI",system-ui'
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  const occupied: { x: number; y: number; width: number }[] = []
  for (const l of labels) {
    // A numbered reference remains attached to the point, including while rotating.
    // Use the source shape order so depth sorting never renumbers the legend.
    const indexed = ctx.measureText(l.text).width + 12 > w * .48
    const text = indexed ? '[' + l.id + ']' : l.text
    if (indexed) legend.push({ id: l.id, text: l.text })
    if (l.x < 0 || l.x > w || l.y < -fs * 2 || l.y > h + fs) continue
    const width = ctx.measureText(text).width + 8
    const x = Math.min(w - width / 2, Math.max(width / 2, l.x))
    const y = Math.max(fs * .8, Math.min(h - fs * .8, l.y))
    const gap = fs * 1.45
    const row = [y, y - gap, y + gap, y - 2 * gap, y + 2 * gap].find(candidate =>
      candidate >= fs * .8 && candidate <= h - fs * .8 &&
      !occupied.some(p => Math.abs(p.x - x) < (p.width + width) / 2 && Math.abs(p.y - candidate) < gap - .1))
    if (row === undefined) {
      // Crowded diagrams still expose the text at its natural size below the canvas.
      if (!indexed) legend.push({ id: l.id, text: l.text })
      continue
    }
    occupied.push({ x, y: row, width })
    if (row !== y) {
      ctx.strokeStyle = '#829e94'
      ctx.lineWidth = 1
      stroke(x, y, x, row)
    }
    if (indexed || (s.axes && text.length > 3) || row !== y) {
      ctx.fillStyle = '#f7fbf7ee'
      ctx.fillRect(x - width / 2, row - fs * .7, width, fs * 1.4)
    }
    ctx.fillStyle = indexed || (l.col === '#fff' && row !== y) ? '#21473e' : l.col
    ctx.fillText(text, x, row)
  }
  return legend.sort((a, b) => a.id - b.id)
}
