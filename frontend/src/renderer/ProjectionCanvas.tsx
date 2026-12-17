/**
 * The projector renderer of the calibration table session, used by /display and the Settings → Projector
 * preview. Backing store = output device pixels (outW × outH); CSS size is the caller's business and never
 * affects table or calibration math. It draws the table layer (black, or the calibration test pattern) in
 * table mm and warps it onto the projector pixels. The game board reaches the table through
 * game/CalibratedTable.tsx (same outputTransform and Warp).
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { invert, projectionMatrices, rescaleForOutput, type Mat3 } from '../calibration/geometry';
import type { ProjectionProfile, PublicState } from '../shared/protocol';
import { renderTable, tablePxPerMm } from './renderTable';
import { Warp } from './warp';

export interface ProjectionInfo {
  /** The real output differs from the profile resolution: geometry rescaled, physical scale unverified. */
  mismatch: boolean;
  geometryError: string | null;
  mode: 'webgl2' | 'canvas2d' | null;
}

export interface OutputTransform {
  tableToProj: Mat3 | null;
  projToTable: Mat3 | null;
  mismatch: boolean;
  error: string | null;
}

/**
 * Table mm → actual output device px. `outW/outH` are DEVICE pixels (CSS px × devicePixelRatio),
 * so the same physical output gives the same matrix at any dpr.
 */
export function outputTransform(p: ProjectionProfile, outW: number, outH: number): OutputTransform {
  const m = projectionMatrices(p);
  if ('error' in m) return { tableToProj: null, projToTable: null, mismatch: false, error: m.error };
  const mismatch = outW !== p.output_w_px || outH !== p.output_h_px;
  const H: Mat3 = mismatch ? rescaleForOutput(m.tableToProjector, p, { w: outW, h: outH }) : m.tableToProjector;
  return { tableToProj: H, projToTable: invert(H), mismatch, error: null };
}

export function useProjection(state: PublicState | null, outW: number, outH: number): OutputTransform {
  return useMemo(
    () => (state ? outputTransform(state.projection, outW, outH) : { tableToProj: null, projToTable: null, mismatch: false, error: null }),
    [state, outW, outH],
  );
}

export function ProjectionCanvas(props: {
  state: PublicState | null;
  outW: number;
  outH: number;
  style?: React.CSSProperties;
  onInfo?: (i: ProjectionInfo) => void;
}) {
  const { state, outW, outH } = props;
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const warpRef = useRef<Warp | null>(null);
  const tableRef = useRef<HTMLCanvasElement | null>(null);
  const infoRef = useRef<ProjectionInfo | null>(null);
  const proj = useProjection(state, outW, outH);
  const [glEpoch, setGlEpoch] = useState(0); // bumped when a lost WebGL context is restored (audit А-10)

  useEffect(() => () => {
    warpRef.current?.dispose();
    warpRef.current = null;
  }, []);

  useEffect(() => {
    const canvas = canvasRef.current!;
    if (!warpRef.current) warpRef.current = new Warp(canvas, () => setGlEpoch((n) => n + 1));
    if (!tableRef.current) tableRef.current = document.createElement('canvas');
    const warp = warpRef.current, table = tableRef.current;
    if (state) {
      const k = tablePxPerMm(state.projection);
      const tw = Math.round(state.projection.table_w_mm * k), th = Math.round(state.projection.table_h_mm * k);
      if (table.width !== tw || table.height !== th) {
        table.width = tw;
        table.height = th;
      }
    }
    renderTable(table, state);
    // No snapshot yet or blackout: an explicit black frame, never a stale picture.
    const visible = !!state && !state.blackout;
    if (state) {
      warp.draw(table, visible ? proj.projToTable : null, state.projection.table_w_mm, state.projection.table_h_mm,
        visible ? proj.tableToProj : null);
    } else {
      warp.draw(table, null, 1, 1, null);
    }
    const info: ProjectionInfo = { mismatch: proj.mismatch, geometryError: proj.error, mode: warp.mode };
    const last = infoRef.current;
    // Report only on change: a fresh object every render would re-render the parent in a loop.
    if (!last || last.mismatch !== info.mismatch || last.geometryError !== info.geometryError || last.mode !== info.mode) {
      infoRef.current = info;
      props.onInfo?.(info);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state, proj, outW, outH, glEpoch]);

  return <canvas ref={canvasRef} width={outW} height={outH} style={props.style} data-testid="projection-canvas" />;
}
