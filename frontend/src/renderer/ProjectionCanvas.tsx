/**
 * The single projector renderer, used by both /display and the GM split preview.
 * Backing store = output device pixels (outW × outH); CSS size is the caller's
 * business and never affects table or calibration math.
 *
 * Layers (all in table mm, then warped): map → grid → fog → tokens → test pattern → dice.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { invert, projectionMatrices, rescaleForOutput, type Mat3 } from '../calibration/geometry';
import type { ProjectionProfile, PublicState } from '../shared/protocol';
import { drawDice, rollAlpha, type ActiveRoll } from './dice';
import { renderTable, tablePxPerMm } from './renderTable';
import { chooseFog, fogKey, fogRetryDelay, fogTag, FOG_STALE_MS, frameKnown, type CachedFog } from './fogChoice';
import { Warp } from './warp';

const imageCache = new Map<string, Promise<HTMLImageElement>>();

/** Map images are immutable per URL (content-addressed assets / demo files): cache them. */
export function loadImage(url: string, cache = true): Promise<HTMLImageElement> {
  let p = cache ? imageCache.get(url) : undefined;
  if (!p) {
    p = new Promise((resolve, reject) => {
      const img = new Image();
      img.onload = () => resolve(img);
      img.onerror = () => reject(new Error(`image ${url}`));
      img.src = url;
    });
    if (cache) {
      imageCache.set(url, p);
      // A failed load is not cached forever (audit M1-12): the next request tries again.
      p.catch(() => {
        if (imageCache.get(url) === p) imageCache.delete(url);
      });
    }
  }
  return p;
}

export function fogUrl(sessionId: string, sceneId: string, rev: number): string {
  return `/api/sessions/${sessionId}/scenes/${sceneId}/fog.png?rev=${rev}`;
}

/**
 * Fog mask for the scene, fail-closed (see fogChoice.ts, audit А-06). Keyed by campaign +
 * scene + monotonic `rev` (the mask `version` goes back on undo). A failed load is retried
 * with backoff; until the current mask arrives the table shows no map.
 */
export function useFogImage(sessionId: string | null, sceneId: string | null, rev: number, enabled: boolean,
  closedRev = rev) {
  const key = fogKey(sessionId, sceneId);
  const [fog, setFog] = useState<CachedFog<HTMLImageElement> | null>(null);
  const [closed, setClosed] = useState<string | null>(null); // tag whose previous mask may no longer show
  useEffect(() => {
    if (!key || !sessionId || !sceneId || !enabled) return;
    const tag = fogTag(key, rev);
    let live = true;
    let retry: number | undefined;
    let attempt = 0;
    const expire = window.setTimeout(() => live && setClosed(tag), FOG_STALE_MS);
    const load = () => {
      loadImage(fogUrl(sessionId, sceneId, rev), false).then(
        (el) => {
          if (live) setFog((cur) => (cur && cur.key === key && cur.rev > rev ? cur : { key, rev, el }));
        },
        () => {
          if (!live) return;
          setClosed(tag); // fail closed at once, keep retrying in the background
          retry = window.setTimeout(load, fogRetryDelay(attempt++));
        },
      );
    };
    load();
    return () => {
      live = false;
      window.clearTimeout(retry);
      window.clearTimeout(expire);
    };
  }, [key, sessionId, sceneId, rev, enabled]);
  return chooseFog(fog, key, rev, closed !== fogTag(key, rev), closedRev);
}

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
  sessionId: string | null;
  outW: number;
  outH: number;
  rolls?: ActiveRoll[];
  style?: React.CSSProperties;
  onInfo?: (i: ProjectionInfo) => void;
}) {
  const { state, outW, outH, rolls } = props;
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const warpRef = useRef<Warp | null>(null);
  const tableRef = useRef<HTMLCanvasElement | null>(null);
  const composeRef = useRef<HTMLCanvasElement | null>(null);
  const infoRef = useRef<ProjectionInfo | null>(null);
  const [img, setImg] = useState<{ url: string; el: HTMLImageElement } | null>(null);
  const proj = useProjection(state, outW, outH);
  const scene = state?.scene ?? null;
  const mapUrl = scene?.map_url ?? null;
  const fog = useFogImage(props.sessionId, scene?.id ?? null, scene?.fog.rev ?? 0, !!scene?.fog.enabled,
    scene?.fog.closed_rev ?? scene?.fog.rev ?? 0);
  const [staticVersion, setStaticVersion] = useState(0);
  const [glEpoch, setGlEpoch] = useState(0); // bumped when a lost WebGL context is restored (audit А-10)

  useEffect(() => () => {
    warpRef.current?.dispose();
    warpRef.current = null;
  }, []);

  useEffect(() => {
    if (!mapUrl) return;
    let live = true;
    let retry: number | undefined;
    let attempt = 0;
    const load = () => loadImage(mapUrl).then(
      (el) => live && setImg({ url: mapUrl, el }),
      () => { // temporary failure: retry with backoff while this map is still the current one
        if (live) retry = window.setTimeout(load, fogRetryDelay(attempt++));
      },
    );
    load();
    return () => {
      live = false;
      window.clearTimeout(retry);
    };
  }, [mapUrl]);

  const mapReady = !!img && img.url === mapUrl;
  // Unknown frame (map/fog not loaded, blackout, no state): explicit black output (audit А-06).
  const visible = frameKnown(state, mapReady, fog !== null);

  // Static layer: only when something it depends on changes.
  useEffect(() => {
    const canvas = canvasRef.current!;
    if (!warpRef.current) warpRef.current = new Warp(canvas, () => setGlEpoch((n) => n + 1));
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
    renderTable(table, state, { map: mapReady && img ? img.el : null, fog });
    setStaticVersion((v) => v + 1);
    const info: ProjectionInfo = { mismatch: proj.mismatch, geometryError: proj.error, mode: warpRef.current.mode };
    const last = infoRef.current;
    // Report only on change: a fresh object every frame would re-render the parent in a loop.
    if (!last || last.mismatch !== info.mismatch || last.geometryError !== info.geometryError || last.mode !== info.mode) {
      infoRef.current = info;
      props.onInfo?.(info);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state, proj, img, mapReady, fog, outW, outH, glEpoch]);

  // Present: static layer alone, or static + dice in a frame loop while dice are on the table.
  useEffect(() => {
    const warp = warpRef.current, table = tableRef.current;
    if (!warp || !table) return;
    if (!state) {
      warp.draw(table, null, 1, 1, null); // black until the first snapshot
      return;
    }
    const present = (src: HTMLCanvasElement) =>
      warp.draw(src, visible ? proj.projToTable : null, state.projection.table_w_mm, state.projection.table_h_mm,
        visible ? proj.tableToProj : null);
    const active = visible ? (rolls ?? []) : [];
    if (!active.some((r) => rollAlpha(r, performance.now()) > 0)) {
      present(table);
      return;
    }
    if (!composeRef.current) composeRef.current = document.createElement('canvas');
    const comp = composeRef.current;
    let raf = 0;
    let last = 0;
    const frame = (now: number) => {
      if (now - last >= 33) { // ~30 fps is plenty for a table and halves texture uploads
        last = now;
        if (comp.width !== table.width || comp.height !== table.height) {
          comp.width = table.width;
          comp.height = table.height;
        }
        const ctx = comp.getContext('2d')!;
        ctx.setTransform(1, 0, 0, 1, 0, 0);
        ctx.drawImage(table, 0, 0);
        const k = table.width / state.projection.table_w_mm;
        ctx.setTransform(k, 0, 0, k, 0, 0);
        const any = drawDice(ctx, active, now, state.projection.table_w_mm, state.projection.table_h_mm);
        present(comp);
        if (!any) {
          present(table);
          return;
        }
      }
      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  }, [staticVersion, rolls, visible, proj, state]);

  return <canvas ref={canvasRef} width={outW} height={outH} style={props.style} data-testid="projection-canvas" />;
}
