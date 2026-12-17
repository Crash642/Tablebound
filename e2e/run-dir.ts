import { readdirSync, rmdirSync, unlinkSync } from 'node:fs';
import { join } from 'node:path';

/**
 * Remove a folder tree file by file. Node 25's `rmSync(dir, { recursive: true })` on Windows silently leaves
 * everything in place when the path has non-ASCII characters (this repository lives under a Cyrillic folder),
 * while `unlinkSync` / `rmdirSync` work. A file a process still holds stays, the rest goes.
 */
function removeTree(dir: string): void {
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const p = join(dir, e.name);
    try {
      if (e.isDirectory()) removeTree(p);
      else unlinkSync(p);
    } catch { /* held by a running process: left for the next run */ }
  }
  try { rmdirSync(dir); } catch { /* not empty: a held file stayed */ }
}

/**
 * A fresh throw-away data folder for one Playwright run of one config: `.tmp-data/<kind>-<run id>`. The main
 * process removes the folders of earlier runs of the same kind first, so the e2e data never piles up; the real
 * data folder is never touched. Workers reuse the run id the main process put into the environment.
 */
export function runDir(kind: string): string {
  if (!process.env.TEST_WORKER_INDEX) {
    let old: string[] = [];
    try { old = readdirSync('.tmp-data').filter((d) => d.startsWith(`${kind}-`)); } catch { /* no folder yet */ }
    for (const d of old) removeTree(join('.tmp-data', d));
  }
  return `.tmp-data/${kind}-${process.env.E2E_RUN_ID ?? (process.env.E2E_RUN_ID = String(Date.now()))}`;
}
