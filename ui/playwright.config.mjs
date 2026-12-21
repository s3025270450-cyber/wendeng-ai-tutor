import { defineConfig } from '@playwright/test'

export default defineConfig({
  testDir: './tests/layout',
  testMatch: '**/*.spec.mjs',
  globalSetup: './tests/layout/build.mjs',
  fullyParallel: true,
  workers: 3,
  forbidOnly: true,
  timeout: 30_000,
  outputDir: '.layout-tests/results',
  reporter: [
    ['list'],
    ['./tests/layout/summary.mjs'],
    ['html', { outputFolder: '.layout-tests/report', open: 'never' }],
    ['json', { outputFile: '.layout-tests/results.json' }],
  ],
  use: {
    locale: 'zh-CN',
    viewport: { width: 390, height: 844 },
    serviceWorkers: 'block',
    actionTimeout: 5_000,
    screenshot: 'only-on-failure',
    trace: 'retain-on-failure',
  },
  projects: ['chromium', 'webkit', 'firefox'].map(browserName => ({
    name: browserName,
    use: {
      browserName,
      channel: browserName === 'chromium' && process.env.WENDENG_CHROME === '1' ? 'chrome' : undefined,
    },
  })),
})
