import path from 'node:path';
import { defineConfig } from '@playwright/test';
import { runDir } from './run-dir';

// Runs against the production build served by the backend (run `npm run build` in frontend/ first).
// Each run gets a fresh throw-away data dir; the real campaign in /data is never touched.
const PORT = 8010;
// The backend venv interpreter; TABLETOP_PYTHON overrides it (e.g. in CI).
const PYTHON = process.env.TABLETOP_PYTHON
  ?? (process.platform === 'win32' ? '..\\backend\\.venv\\Scripts\\python' : '../backend/.venv/bin/python');
// the regression campaigns (Чёрная башня and others) are test fixtures, installed only for the suites
const FIXTURES = path.resolve(import.meta.dirname, '../backend/tests/fixtures/campaigns');
const LEGACY_CORE = path.resolve(import.meta.dirname, '../backend/tests/fixtures/library/core');
const RUN_DIR = runDir('run');

export default defineConfig({
  testDir: './tests',
  workers: 1,
  timeout: 30_000,
  use: { baseURL: `http://127.0.0.1:${PORT}` },
  webServer: {
    command: `${PYTHON} -m uvicorn app.main:create_app --factory --app-dir ../backend --host 127.0.0.1 --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/health`,
    // LAN listener on loopback only: tests exercise the real second listener without exposing this machine.
    env: { TABLETOP_DATA_DIR: RUN_DIR, TABLETOP_EXTRA_CAMPAIGNS: FIXTURES, TABLETOP_EXTRA_CORE: LEGACY_CORE, TABLETOP_LAN_HOST: '127.0.0.1', TABLETOP_LAN_PORT: String(PORT + 1) },
    reuseExistingServer: false,
  },
});
