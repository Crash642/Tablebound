import path from 'node:path';
import { defineConfig } from '@playwright/test';
import { runDir } from './run-dir';

// Rules v2 play screens (PLAY-UI): solo PC, GM desktop, no-GM group with two emulated phones and the table
// display. Production build served by the backend (run `npm run build` in frontend/ first). Own port and a
// fresh throw-away data dir: the real data folder is never touched. Phones are Playwright device EMULATION
// (viewport/touch/user agent), not real Android/iOS hardware.
const PORT = Number(process.env.E2E_PORT ?? 8050);   // another free port for a parallel run
const PYTHON = process.env.TABLETOP_PYTHON
  ?? (process.platform === 'win32' ? '..\\backend\\.venv\\Scripts\\python' : '../backend/.venv/bin/python');
// the regression campaigns (Чёрная башня and others) are test fixtures, installed only for the suites
const FIXTURES = path.resolve(import.meta.dirname, '../backend/tests/fixtures/campaigns');
const LEGACY_CORE = path.resolve(import.meta.dirname, '../backend/tests/fixtures/library/core');
const RUN_DIR = runDir('play');

export default defineConfig({
  testDir: './tests-play',
  workers: 1,
  timeout: 120_000,
  expect: { timeout: 10_000 },
  use: { baseURL: `http://127.0.0.1:${PORT}`, viewport: { width: 1366, height: 768 } },
  webServer: {
    command: `${PYTHON} -m uvicorn app.main:create_app --factory --app-dir ../backend --host 127.0.0.1 --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/health`,
    env: { TABLETOP_DATA_DIR: RUN_DIR, TABLETOP_EXTRA_CAMPAIGNS: FIXTURES, TABLETOP_EXTRA_CORE: LEGACY_CORE, TABLETOP_LAN_HOST: '127.0.0.1', TABLETOP_LAN_PORT: String(PORT + 1) },
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
