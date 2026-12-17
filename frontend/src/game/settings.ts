/**
 * Per-playthrough display settings chosen in the lobby (projector, virtual/physical figures, how long the
 * table highlights an accepted destination). They are technical/display settings of this computer, not
 * game rules: the rules (dice, death mode) are fixed by the server at start and read from the view.
 */
export interface TableSettings {
  projector: boolean;
  figures: 'virtual' | 'physical';
  highlight_s: number;
  heroes: number;
  dice_mode: 'digital' | 'physical';
  death_mode: 'permadeath' | 'lenient';
  launch_mode?: string;
  blackout?: boolean;
  /** warp the table display with the projector calibration profile (Settings → Projector) */
  calibrated?: boolean;
  /** D1: per-campaign voiceover choice without a GM; text is always shown */
  voice?: 'voice' | 'text';
  /** D1: physical figures — the table asks to place them after the real map opens (per scene); a nonce re-runs the highlight */
  placed_scene?: string | null;
  place_nonce?: number;
}

const key = (pid: string) => `tb.v2.table.${pid}`;

export const DEFAULT_SETTINGS: TableSettings = { projector: false, figures: 'virtual', highlight_s: 4, heroes: 1, dice_mode: 'digital', death_mode: 'permadeath' };

export function loadTableSettings(pid: string): TableSettings {
  try {
    const raw = localStorage.getItem(key(pid));
    return raw ? { ...DEFAULT_SETTINGS, ...(JSON.parse(raw) as Partial<TableSettings>) } : { ...DEFAULT_SETTINGS };
  } catch {
    return { ...DEFAULT_SETTINGS };
  }
}

export function saveTableSettings(pid: string, s: TableSettings): void {
  localStorage.setItem(key(pid), JSON.stringify(s));
  // same-browser table window (projector) listens to `storage` events
}

export function patchTableSettings(pid: string, patch: Partial<TableSettings>): TableSettings {
  const next = { ...loadTableSettings(pid), ...patch };
  saveTableSettings(pid, next);
  return next;
}
