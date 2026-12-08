import { defineConfig, devices } from '@playwright/test';

const port = process.env.HANDBOOK_TEST_PORT ?? '4322';
const baseURL = `http://127.0.0.1:${port}`;

export default defineConfig({
  testDir: './tests',
  fullyParallel: true,
  workers: 2,
  use: { baseURL, trace: 'retain-on-failure' },
  projects: [
    { name: 'desktop', use: { ...devices['Desktop Chrome'], viewport: { width: 1440, height: 1000 } } },
    { name: 'mobile', use: { ...devices['iPhone 13'], defaultBrowserType: 'chromium' } },
  ],
  webServer: {
    // Keep Astro attached to Playwright when running inside an agent environment.
    command: `node node_modules/astro/bin/astro.mjs preview --ignore-lock --host 127.0.0.1 --port ${Number(port)}`,
    url: baseURL,
    reuseExistingServer: false,
    timeout: 60000,
  },
});
