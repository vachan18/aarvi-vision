import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

import { defineConfig, devices } from '@playwright/test';

import { E2E_PASSCODE } from './e2e/constants';

/**
 * End-to-end tests against the real Flask app serving the production build
 * (run `npm run build` first). Flask runs with a throwaway DATA_DIR, so tests
 * never touch real people or photos, and with an admin passcode so the
 * sign-in flow is exercised for real.
 */
const PORT = Number(process.env.E2E_PORT ?? 5398);
const dataDir = process.env.E2E_DATA_DIR ?? mkdtempSync(join(tmpdir(), 'aarvi-e2e-'));
const repoRoot = resolve(import.meta.dirname, '..');
const python = process.env.AARVI_PYTHON ?? 'python';

// Chrome's fake camera plays an MJPEG file: the sample face (tests/data) repeated, so
// Live Vision tests see a real face without a webcam.
const fakeCamera = join(dataDir, 'fake-camera.mjpeg');
const face = readFileSync(join(repoRoot, 'tests', 'data', 'sample_face.jpg'));
writeFileSync(fakeCamera, Buffer.concat(Array.from({ length: 30 }, () => face)));

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [['list'], ['html', { open: 'never' }]] : 'list',
  timeout: 30_000,
  use: {
    baseURL: `http://127.0.0.1:${PORT}`,
    // Locally, set PW_CHANNEL=chrome to use the installed Chrome instead of a downloaded Chromium.
    ...(process.env.PW_CHANNEL && { channel: process.env.PW_CHANNEL }),
    trace: 'retain-on-failure',
    permissions: ['camera'],
    launchOptions: {
      args: [
        '--use-fake-ui-for-media-stream',
        '--use-fake-device-for-media-stream',
        `--use-file-for-fake-video-capture=${fakeCamera}`,
      ],
    },
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `"${python}" run.py`,
    cwd: repoRoot,
    url: `http://127.0.0.1:${PORT}/api/health`,
    reuseExistingServer: false,
    timeout: 60_000,
    env: {
      APP_ENV: 'development',
      HOST: '127.0.0.1',
      PORT: String(PORT),
      DATA_DIR: dataDir,
      ADMIN_PASSCODE: E2E_PASSCODE,
      FLASK_DEBUG: '0',
    },
  },
});
