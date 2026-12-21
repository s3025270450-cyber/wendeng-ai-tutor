import { mkdirSync } from 'node:fs'
import { fileURLToPath } from 'node:url'
import { execFileSync } from 'node:child_process'
import { build } from 'vite'
import { batch } from './examples.mjs'

// Review data always goes into an isolated directory, including production smoke tests.
export default async function buildTestSite() {
  const root = fileURLToPath(new URL('../../', import.meta.url))
  const output = fileURLToPath(new URL('../../.layout-tests/site/', import.meta.url))
  if (process.env.WENDENG_LAYOUT_DIST === '1') mkdirSync(output, { recursive: true })
  else await build({
    root,
    envDir: false,
    logLevel: 'warn',
    build: { outDir: '.layout-tests/site' },
  })
  execFileSync(process.execPath, ['build-review.mjs', output + 'offline.html', output], {
    cwd: root, input: JSON.stringify(batch), stdio: ['pipe', 'inherit', 'inherit'],
  })
}
