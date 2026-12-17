import { readdirSync, rmSync } from 'node:fs';

/**
 * A fresh throw-away data folder for one Playwright run of one config: `.tmp-data/<kind>-<run id>`. The main
 * process removes the folders of earlier runs of the same kind first, so the e2e data never piles up; the real
 * data folder is never touched. Workers reuse the run id the main process put into the environment.
 */
export function runDir(kind: string): string {
  if (!process.env.TEST_WORKER_INDEX) {
    let old: string[] = [];
    try { old = readdirSync('.tmp-data').filter((d) => d.startsWith(`${kind}-`)); } catch { /* no folder yet */ }
    for (const d of old) {
      try { rmSync(`.tmp-data/${d}`, { recursive: true, force: true }); } catch { /* a stopped server may still hold a file */ }
    }
  }
  return `.tmp-data/${kind}-${process.env.E2E_RUN_ID ?? (process.env.E2E_RUN_ID = String(Date.now()))}`;
}
