// The projection table session (calibration / blackout / test pattern), mirroring backend/app/domain/state.py.
// Field suffix = coordinate space: *_mm table space, corners_px projector device space. The game itself has its
// own types (src/game/types.ts, src/api/types.ts).
import type { Vec2 } from '../calibration/geometry';

export interface ProjectionProfile {
  id: string;
  name: string;
  table_w_mm: number;
  table_h_mm: number;
  output_w_px: number;
  output_h_px: number;
  corners_px: Vec2[];
  physically_verified: boolean;
}

/** GM-trusted snapshot (this computer only). */
export interface SessionState {
  name: string;
  revision: number;
  blackout: boolean;
  test_pattern: boolean;
  projection: ProjectionProfile;
}

/** What the projector window receives. */
export interface PublicState {
  revision: number;
  blackout: boolean;
  test_pattern: boolean;
  projection: ProjectionProfile;
}

export interface DisplayInfo {
  width: number;
  height: number;
  dpr: number;
  label?: string;
}

export interface CommandResult {
  command_id: string;
  status: 'committed' | 'rejected';
  revision: number;
  error?: { code: string; message: string } | null;
  data?: Record<string, unknown> | null;
}

/** The public view as the Settings preview must show it — computed exactly like backend public_view(). */
export function publicFromSession(s: SessionState): PublicState {
  return { revision: s.revision, blackout: s.blackout, test_pattern: s.test_pattern && !s.blackout, projection: s.projection };
}
