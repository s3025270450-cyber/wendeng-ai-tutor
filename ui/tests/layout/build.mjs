import { fileURLToPath } from 'node:url'
import { build } from 'vite'

// Use the production Vue build, never the tracked ui/dist or a developer's running server.
export default async function buildTestSite() {
  await build({
    root: fileURLToPath(new URL('../../', import.meta.url)),
    envDir: false,
    logLevel: 'warn',
    build: { outDir: '.layout-tests/site' },
  })
}
