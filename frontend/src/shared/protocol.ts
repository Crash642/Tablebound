// Mirrors backend/app/domain/state.py (protocol version 1). Field suffix = coordinate space.
import type { Vec2 } from '../calibration/geometry';

export const PROTOCOL_VERSION = 1;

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

export interface Grid {
  kind: 'square' | 'none';
  map_cell_px: number;
  origin_map_px: Vec2;
  opacity: number;
}

export interface Placement {
  scale_mode: 'true' | 'fit';
  cell_mm: number;
  rotation: 0 | 90 | 180 | 270;
  center_mm: Vec2;
  anchor_map_px: Vec2;
}

export interface Scene {
  id: string;
  name: string;
  map_url: string | null;
  map_w_px: number;
  map_h_px: number;
  grid: Grid;
  placement: Placement;
}

/** What the projector receives. */
export interface PublicState {
  revision: number;
  blackout: boolean;
  test_pattern: boolean;
  projection: ProjectionProfile;
  scene: Scene | null;
}

/** GM-trusted snapshot. */
export interface SessionState {
  revision: number;
  blackout: boolean;
  test_pattern: boolean;
  projection: ProjectionProfile;
  scenes: Record<string, Scene>;
  working_scene_id: string | null;
  published_scene_id: string | null;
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
}

/** The public view as the GM preview must show it — computed exactly like backend public_view(). */
export function publicFromSession(s: SessionState): PublicState {
  const scene = !s.blackout && s.published_scene_id ? s.scenes[s.published_scene_id] ?? null : null;
  return {
    revision: s.revision,
    blackout: s.blackout,
    test_pattern: s.test_pattern && !s.blackout,
    projection: s.projection,
    scene,
  };
}
