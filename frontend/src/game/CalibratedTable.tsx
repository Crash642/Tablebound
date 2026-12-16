/**
 * Projector keystone correction for `/table/<pid>`: the rules-v2 board is drawn into a table-sized canvas
 * (aspect of the calibrated table rectangle, in table mm × px/mm) and warped onto the output with the SAME
 * calibration profile and the same renderer pieces as the calibration flow (Settings → Projector:
 * `calibration/geometry`, `renderer/warp`, `outputTransform`). Nothing is re-implemented here.
 *
 * The profile comes from the projector (display) channel of the calibration table session; without one
 * (no session / invalid quad) the page falls back to the plain full-window board and says so.
 * The board is "fit to the table": the true physical cell scale of the old scene placement does not
 * apply to rules-v2 maps (they carry a grid, not a placement), so figures are only true-scale when the
 * table rectangle matches the map aspect — recorded as PARTIAL.
 */
import { useCallback, useEffect, useRef, useState, type ReactNode } from 'react';
import { outputTransform } from '../renderer/ProjectionCanvas';
import { tablePxPerMm } from '../renderer/renderTable';
import { Warp } from '../renderer/warp';
import type { ProjectionProfile } from '../shared/protocol';
import { useSession } from '../state/session';

/**
 * Mounted only when the table setting asks for keystone correction (so the plain table never opens the
 * calibration session channel). Falls back to `flat` while there is no usable profile.
 */
export function ProjectorTable({ renderBoard, flat, onState }: {
  renderBoard: (onDrawn?: (c: HTMLCanvasElement) => void) => ReactNode;
  flat: ReactNode;
  onState?: (s: 'calibrated' | 'no_profile') => void;
}) {
  const { state } = useSession('display');
  const profile = state?.projection ?? null;
  const ok = profileUsable(profile);
  useEffect(() => onState?.(ok ? 'calibrated' : 'no_profile'), [ok, onState]);
  if (!ok) return <>{flat}</>;
  return <CalibratedTable profile={profile} renderBoard={renderBoard} />;
}

export function profileUsable(p: ProjectionProfile | null): p is ProjectionProfile {
  if (!p) return false;
  return !outputTransform(p, p.output_w_px, p.output_h_px).error;
}

/** renderBoard(onDrawn) must render a <Board onDrawn={onDrawn} /> that fills its parent. */
export function CalibratedTable({ profile, renderBoard }: { profile: ProjectionProfile; renderBoard: (onDrawn: (c: HTMLCanvasElement) => void) => ReactNode }) {
  const out = useRef<HTMLCanvasElement>(null);
  const warp = useRef<Warp | null>(null);
  const last = useRef<HTMLCanvasElement | null>(null);
  const [size, setSize] = useState(() => ({ w: Math.round(window.innerWidth * (window.devicePixelRatio || 1)), h: Math.round(window.innerHeight * (window.devicePixelRatio || 1)) }));

  useEffect(() => {
    const onResize = () => setSize({ w: Math.round(window.innerWidth * (window.devicePixelRatio || 1)), h: Math.round(window.innerHeight * (window.devicePixelRatio || 1)) });
    window.addEventListener('resize', onResize);
    return () => window.removeEventListener('resize', onResize);
  }, []);

  const draw = useCallback(() => {
    const c = last.current, w = warp.current;
    if (!c || !w) return;
    const proj = outputTransform(profile, size.w, size.h);
    w.draw(c, proj.projToTable, profile.table_w_mm, profile.table_h_mm, proj.tableToProj);
  }, [profile, size]);

  useEffect(() => {
    const c = out.current;
    if (!c) return;
    const w = new Warp(c, () => draw());
    warp.current = w;
    return () => {
      w.dispose();
      warp.current = null;
    };
    // a new canvas size re-creates nothing: the effect below redraws
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => draw(), [draw]);

  const onDrawn = useCallback((c: HTMLCanvasElement) => {
    last.current = c;
    draw();
  }, [draw]);

  // board texture: the table rectangle at the profile's px/mm (CSS px; Board multiplies by the DPR itself)
  const k = tablePxPerMm(profile) / (window.devicePixelRatio || 1);
  const tw = Math.max(50, Math.round(profile.table_w_mm * k)), th = Math.max(50, Math.round(profile.table_h_mm * k));
  return (
    <>
      <canvas ref={out} width={size.w} height={size.h} className="g-table-warp" data-testid="table-warp"
        data-profile={profile.id} style={{ width: '100vw', height: '100vh' }} />
      <div className="g-table-texture" style={{ width: tw, height: th }} aria-hidden="true">{renderBoard(onDrawn)}</div>
    </>
  );
}
