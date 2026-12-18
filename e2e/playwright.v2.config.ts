import path from 'node:path';
import { defineConfig } from '@playwright/test';
import { runDir } from './run-dir';

// Rules v2 desktop shell + Workshop (UI-1). Production build served by the backend (run `npm run build`
// in frontend/ first). Own port and a fresh throw-away data dir: the real data folder is never touched.
const PORT = Number(process.env.V2_PORT) || 8040; // override when another run holds the port
const PYTHON = process.env.TABLETOP_PYTHON
  ?? (process.platform === 'win32' ? '..\\backend\\.venv\\Scripts\\python' : '../backend/.venv/bin/python');
// the regression campaigns (Чёрная башня and others) are test fixtures, installed only for the suites
const FIXTURES = path.resolve(import.meta.dirname, '../backend/tests/fixtures/campaigns');
const LEGACY_CORE = path.resolve(import.meta.dirname, '../backend/tests/fixtures/library/core');
const RUN_DIR = runDir('v2');

export default defineConfig({
  testDir: './tests-v2',
  workers: 1,
  timeout: 60_000,
  use: { baseURL: `http://127.0.0.1:${PORT}`, viewport: { width: 1366, height: 768 } },
  webServer: {
    command: `${PYTHON} -m uvicorn app.main:create_app --factory --app-dir ../backend --host 127.0.0.1 --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/health`,
    env: { TABLETOP_DATA_DIR: RUN_DIR, TABLETOP_EXTRA_CAMPAIGNS: FIXTURES, TABLETOP_EXTRA_CORE: LEGACY_CORE, TABLETOP_LAN_HOST: '127.0.0.1', TABLETOP_LAN_PORT: String(PORT + 1) },
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
