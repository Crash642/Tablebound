/**
 * The single projector renderer, used by both /display and the GM split preview.
 * Backing store = output device pixels (outW × outH); CSS size is the caller's
 * business and never affects table or calibration math.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { invert, projectionMatrices, rescaleForOutput, type Mat3 } from '../calibration/geometry';
import type { PublicState } from '../shared/protocol';
import { renderTable, tablePxPerMm } from './renderTable';
import { Warp } from './warp';

const imageCache = new Map<string, Promise<HTMLImageElement>>();
function loadImage(url: string): Promise<HTMLImageElement> {
  let p = imageCache.get(url);
  if (!p) {
    p = new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error(`image ${url}`));
      img.src = url;
    });
    imageCache.set(url, p);
  }
  return p;
}

export interface ProjectionInfo {
  /** The real output differs from the profile resolution: geometry rescaled, physical scale unverified. */
  mismatch: boolean;
  geometryError: string | null;
  mode: 'webgl2' | 'canvas2d' | null;
}

export function useProjection(state: PublicState | null, outW: number, outH: number) {
  return useMemo(() => {
    if (!state) return { tableToProj: null, projToTable: null, mismatch: false, error: null as string | null };
    const p = state.projection;
    const m = projectionMatrices(p);
    if ('error' in m) return { tableToProj: null, projToTable: null, mismatch: false, error: m.error };
    const mismatch = outW !== p.output_w_px || outH !== p.output_h_px;
    const H: Mat3 = mismatch ? rescaleForOutput(m.tableToProjector, p, { w: outW, h: outH }) : m.tableToProjector;
    return { tableToProj: H, projToTable: invert(H), mismatch, error: null };
  }, [state, outW, outH]);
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
  const [img, setImg] = useState<{ url: string; el: HTMLImageElement } | null>(null);
  const proj = useProjection(state, outW, outH);
  const mapUrl = state?.scene?.map_url ?? null;

  useEffect(() => {
    if (!mapUrl) return;
    let live = true;
    loadImage(mapUrl).then((el) => live && setImg({ url: mapUrl, el }), () => {});
    return () => {
      live = false;
    };
  }, [mapUrl]);

  useEffect(() => {
    const canvas = canvasRef.current!;
    if (!warpRef.current) warpRef.current = new Warp(canvas);
    if (!tableRef.current) tableRef.current = document.createElement('canvas');
    const table = tableRef.current;
    if (state) {
      const k = tablePxPerMm(state.projection);
      const tw = Math.round(state.projection.table_w_mm * k), th = Math.round(state.projection.table_h_mm * k);
      if (table.width !== tw || table.height !== th) {
        table.width = tw;
        table.height = th;
      }
    }
    const image = img && img.url === mapUrl ? img.el : null;
    renderTable(table, state, image);
    warpRef.current.draw(
      table,
      state && !state.blackout ? proj.projToTable : null,
      state?.projection.table_w_mm ?? 1,
      state?.projection.table_h_mm ?? 1,
      state && !state.blackout ? proj.tableToProj : null,
    );
    // Report only on change: a fresh object every frame would re-render the parent in a loop.
    const info: ProjectionInfo = { mismatch: proj.mismatch, geometryError: proj.error, mode: warpRef.current.mode };
    const last = infoRef.current;
    if (!last || last.mismatch !== info.mismatch || last.geometryError !== info.geometryError || last.mode !== info.mode) {
      infoRef.current = info;
      props.onInfo?.(info);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state, proj, img, mapUrl, outW, outH]);

  return <canvas ref={canvasRef} width={outW} height={outH} style={props.style} data-testid="projection-canvas" />;
}
