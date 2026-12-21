// Only the public evaluation payload is piped here. This build never writes to ui/dist.
import { readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import { build } from 'vite'
import vue from '@vitejs/plugin-vue'

const data = JSON.stringify(JSON.parse(readFileSync(0, 'utf8'))).replaceAll('<', '\\u003c')
const result = await build({
  configFile: false,
  plugins: [vue()],
  envDir: false,
  logLevel: 'error',
  define: { 'process.env.NODE_ENV': JSON.stringify('production') },
  build: {
    write: false,
    lib: { entry: 'src/review/main.ts', name: 'Review', formats: ['iife'] },
    cssCodeSplit: false,
  },
})
const { output } = Array.isArray(result) ? result[0] : result
const script = output.find((part) => part.type === 'chunk')
const css = output.find((part) => part.fileName.endsWith('.css'))
if (output.length !== 2 || !script || !css) throw Error('评审页包含未打包的外部资源')
// The classroom CSP requires a separate, same-origin script. File mode stays self-contained.
const page = (embedded) => [
  '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
  '<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">',
  "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src " +
    (embedded ? "'self'" : "'unsafe-inline'") +
    "; style-src 'unsafe-inline'; font-src data:; img-src data:; base-uri 'none'; form-action 'none'\">",
  '<title>化学答疑评审 · 教师阅览</title><style>',
  css.source,
  '</style></head>',
  '<body><div id="app">正在加载评审页，请使用系统浏览器打开。</div>',
  '<script type="application/json" id="batch">',
  data,
  '</script>',
  embedded
    ? '<script src="./review.js"></script>'
    : '<script>' + script.code.replace(/<\/script/gi, '<\\/script') + '</script>',
  '</body></html>',
].join('')
writeFileSync(process.argv[2], page(false), 'utf8')
if (process.argv[3]) {
  writeFileSync(join(process.argv[3], 'review.js'), script.code, 'utf8')
  writeFileSync(join(process.argv[3], 'review.html'), page(true), 'utf8')
}
