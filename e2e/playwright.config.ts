import { rmSync } from 'node:fs';
import { defineConfig } from '@playwright/test';

// Runs against the production build served by the backend (run `npm run build` in frontend/ first).
// Each run gets a fresh throw-away data dir; the real campaign in /data is never touched.
const PORT = 8010;
const RUN_DIR = `.tmp-data/run-${process.env.E2E_RUN_ID ?? (process.env.E2E_RUN_ID = String(Date.now()))}`;
if (!process.env.TEST_WORKER_INDEX) {
  try {
    rmSync('.tmp-data', { recursive: true, force: true });
  } catch {
    /* a previous server may still hold a file; a fresh RUN_DIR is used anyway */
  }
}

export default defineConfig({
  testDir: './tests',
  workers: 1,
  timeout: 30_000,
  use: { baseURL: `http://127.0.0.1:${PORT}` },
  webServer: {
    command: `..\\backend\\.venv\\Scripts\\python -m uvicorn app.main:create_app --factory --app-dir ../backend --host 127.0.0.1 --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/health`,
    env: { TABLETOP_DATA_DIR: RUN_DIR },
    reuseExistingServer: false,
  },
});
