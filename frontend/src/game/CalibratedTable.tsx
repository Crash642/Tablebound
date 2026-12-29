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
import type { Mat3 } from '../calibration/geometry';
import { outputTransform } from '../renderer/ProjectionCanvas';
import { tablePxPerMm } from '../renderer/renderTable';
import { Warp } from '../renderer/warp';
import type { ProjectionProfile } from '../shared/protocol';
import { useSession } from '../state/session';

/**
 * Mounted only when the table setting asks for keystone correction (so the plain table never opens the
 * calibration session channel). Falls back to `flat` while there is no usable profile.
 */
export function ProjectorTable({ renderBoard, flat, over, marks, onState }: {
  renderBoard: (onDrawn?: (c: HTMLCanvasElement) => void) => ReactNode;
  flat: ReactNode;
  /** what lies on the table over the board (the subtitles, the dice): in the same plane, turned and straightened with it */
  over?: ReactNode;
  /** what an ordinary board carries itself and a calibrated one, painted off the screen, cannot show (the marks of a roll) */
  marks?: ReactNode;
  onState?: (s: 'calibrated' | 'no_profile') => void;
}) {
  const { state } = useSession('display');
  const profile = state?.projection ?? null;
  const ok = profileUsable(profile);
  useEffect(() => onState?.(ok ? 'calibrated' : 'no_profile'), [ok, onState]);
  if (!ok) return <>{flat}{over}</>;
  return <CalibratedTable profile={profile} renderBoard={renderBoard} over={<>{marks}{over}</>} />;
}

export function profileUsable(p: ProjectionProfile | null): p is ProjectionProfile {
  if (!p) return false;
  return !outputTransform(p, p.output_w_px, p.output_h_px).error;
}

/** The CSS transform that lays a `w`×`h` px box (origin at its top left corner) onto the table rectangle of the output:
 * the same matrix the picture of the board is warped with, in CSS pixels. */
export function planeTransform(tableToProj: Mat3, table: { w: number; h: number }, box: { w: number; h: number }, dpr: number): string {
  const sx = table.w / box.w, sy = table.h / box.h, [a, b, c, d, e, f, g, h, i] = tableToProj;
  return `matrix3d(${[a * sx / dpr, d * sx / dpr, 0, g * sx, b * sy / dpr, e * sy / dpr, 0, h * sy, 0, 0, 1, 0, c / dpr, f / dpr, 0, i].map((v) => +(v / i).toPrecision(12)).join(',')})`;
}

/** renderBoard(onDrawn) must render a <Board onDrawn={onDrawn} /> that fills its parent. */
export function CalibratedTable({ profile, renderBoard, over }: { profile: ProjectionProfile; renderBoard: (onDrawn: (c: HTMLCanvasElement) => void) => ReactNode; over?: ReactNode }) {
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
  const to = over ? outputTransform(profile, size.w, size.h).tableToProj : null;
  return (
    <>
      <canvas ref={out} width={size.w} height={size.h} className="g-table-warp" data-testid="table-warp"
        data-profile={profile.id} style={{ width: '100vw', height: '100vh' }} />
      <div className="g-table-texture" style={{ width: tw, height: th }} aria-hidden="true">{renderBoard(onDrawn)}</div>
      {to && <div className="g-table-plane" data-testid="table-plane"
        style={{ width: tw, height: th, transform: planeTransform(to, { w: profile.table_w_mm, h: profile.table_h_mm }, { w: tw, h: th }, window.devicePixelRatio || 1) }}>{over}</div>}
    </>
  );
}
