import path from 'node:path';
import { defineConfig } from '@playwright/test';
import { runDir } from './run-dir';

// P0-LAN: the phone joins through a REAL private address of this computer (192.168.x / 10.x, never 127.0.0.1 or
// localhost) — the LAN listener bound to 0.0.0.0 as in the installed app, the address and QR link the lobby
// shows, pairing, seat, hero, ready, play, reconnect over HTTP + REST + WebSocket. The phone context runs on the
// same computer: Windows Firewall does not filter that traffic, so this does NOT prove a phone on Wi-Fi gets
// through (see the firewall diagnosis and the manual device protocol). Throw-away data dir, own ports.
const PORT = 8070;
const PYTHON = process.env.TABLETOP_PYTHON
  ?? (process.platform === 'win32' ? '..\\backend\\.venv\\Scripts\\python' : '../backend/.venv/bin/python');
// the regression campaigns (Чёрная башня and others) are test fixtures, installed only for the suites
const FIXTURES = path.resolve(import.meta.dirname, '../backend/tests/fixtures/campaigns');
const LEGACY_CORE = path.resolve(import.meta.dirname, '../backend/tests/fixtures/library/core');
const RUN_DIR = runDir('lan');

export default defineConfig({
  testDir: './tests-lan',
  workers: 1,
  timeout: 120_000,
  expect: { timeout: 10_000 },
  use: { baseURL: `http://127.0.0.1:${PORT}`, viewport: { width: 1440, height: 900 } },
  webServer: {
    command: `${PYTHON} -m uvicorn app.main:create_app --factory --app-dir ../backend --host 127.0.0.1 --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/health`,
    env: { TABLETOP_DATA_DIR: RUN_DIR, TABLETOP_EXTRA_CAMPAIGNS: FIXTURES, TABLETOP_EXTRA_CORE: LEGACY_CORE, TABLETOP_LAN_HOST: '0.0.0.0', TABLETOP_LAN_PORT: String(PORT + 1) },
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
