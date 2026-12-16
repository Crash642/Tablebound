import { defineConfig } from '@playwright/test';

// Follow-up T2 (EV-04): real library maps on the existing /gm, /display and /play screens.
// Own port and throw-away data dir; the demo packs are imported through the real importer first.
const PORT = 8020;
const PYTHON = process.env.TABLETOP_PYTHON
  ?? (process.platform === 'win32' ? '..\\backend\\.venv\\Scripts\\python' : '../backend/.venv/bin/python');
const RUN_DIR = `.tmp-data/lib-${process.env.E2E_RUN_ID ?? (process.env.E2E_RUN_ID = String(Date.now()))}`;

export default defineConfig({
  testDir: './tests-library',
  workers: 1,
  timeout: 45_000,
  use: { baseURL: `http://127.0.0.1:${PORT}` },
  webServer: {
    command: `${PYTHON} seed_library.py ${RUN_DIR} && ${PYTHON} -m uvicorn app.main:create_app --factory --app-dir ../backend --host 127.0.0.1 --port ${PORT}`,
    url: `http://127.0.0.1:${PORT}/api/health`,
    env: { TABLETOP_DATA_DIR: RUN_DIR, TABLETOP_LAN_HOST: '127.0.0.1', TABLETOP_LAN_PORT: String(PORT + 1) },
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
