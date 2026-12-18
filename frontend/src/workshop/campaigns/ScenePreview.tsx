/**
 * Read-only preview of a scene: the pinned map snapshot (image, mask, points, base objects) plus the
 * campaign placements. Clicking a cell places the selected placement there (placement by pointing,
 * not by typing coordinates). Blocked cells are refused here as well as by the server.
 */
import { useEffect, useRef, useState } from 'react';
import type { Cell, MapDef, NarrativePoint, Placement } from '../../api/types';
import { useT } from '../../i18n';
import { imageSrc } from '../../game/api';

export function ScenePreview({ map, placements, selected, onCell, points = [], armed, hint, focus }: {
  map: MapDef; placements: Placement[]; selected: string | null; onCell: (c: Cell) => void;
  /** Story points drawn as amber frames; `focus` is the one being edited. */
  points?: NarrativePoint[]; focus?: string | null;
  /** Clicks place something even without a selected placement (the story-point tool). */
  armed?: boolean; hint?: string;
}) {
  const t = useT();
  const ref = useRef<HTMLCanvasElement>(null);
  const [img, setImg] = useState<HTMLImageElement | null>(null);
  const g = map.grid;
  useEffect(() => {
    if (!map.image) return;
    const i = new Image();
    i.onload = () => setImg(i);
    i.src = imageSrc(map.image);
  }, [map.image]);
  const W = 560;
  const cell = g ? Math.min(W / g.cols, 360 / g.rows) : 0;
  useEffect(() => {
    const cv = ref.current;
    if (!cv || !g) return;
    const dpr = window.devicePixelRatio || 1;
    cv.width = g.cols * cell * dpr;
    cv.height = g.rows * cell * dpr;
    const ctx = cv.getContext('2d')!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = '#0d0e11';
    ctx.fillRect(0, 0, g.cols * cell, g.rows * cell);
    if (img) {
      const k = cell / g.cell_px;
      ctx.drawImage(img, -(g.origin_x_px ?? 0) * k, -(g.origin_y_px ?? 0) * k, img.naturalWidth * k, img.naturalHeight * k);
    }
    ctx.fillStyle = 'rgba(229,83,75,0.5)';
    (map.blocked ?? []).forEach((row, y) => [...row].forEach((ch, x) => ch === '#' && ctx.fillRect(x * cell, y * cell, cell, cell)));
    ctx.strokeStyle = 'rgba(255,255,255,0.18)';
    ctx.beginPath();
    for (let x = 0; x <= g.cols; x++) { ctx.moveTo(x * cell, 0); ctx.lineTo(x * cell, g.rows * cell); }
    for (let y = 0; y <= g.rows; y++) { ctx.moveTo(0, y * cell); ctx.lineTo(g.cols * cell, y * cell); }
    ctx.stroke();
    const dot = (c: Cell, color: string, r: number) => {
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc((c.x + 0.5) * cell, (c.y + 0.5) * cell, cell * r, 0, Math.PI * 2);
      ctx.fill();
    };
    for (const p of map.points ?? []) if (p.cell) dot(p.cell, p.kind === 'exit' ? '#e0a83a' : p.kind === 'entry' ? '#3fb67a' : '#5b9bff', 0.25);
    for (const o of map.objects ?? []) if (o.cell) { ctx.fillStyle = '#8a8f9c'; ctx.fillRect((o.cell.x + 0.25) * cell, (o.cell.y + 0.25) * cell, cell * 0.5, cell * 0.5); }
    for (const p of placements) {
      if (!p.cell) continue;
      ctx.fillStyle = p.id === selected ? '#ffffff' : '#c792ea';
      ctx.fillRect((p.cell.x + 0.2) * cell, (p.cell.y + 0.2) * cell, cell * 0.6, cell * 0.6);
      if (p.pinned) {
        ctx.strokeStyle = '#ffffff';
        ctx.lineWidth = 2;
        ctx.strokeRect((p.cell.x + 0.15) * cell, (p.cell.y + 0.15) * cell, cell * 0.7, cell * 0.7);
      }
    }
    for (const n of points) {
      for (const q of n.area ?? []) {
        ctx.fillStyle = 'rgba(255,196,77,0.22)';
        ctx.fillRect(q.x * cell, q.y * cell, q.w * cell, q.h * cell);
        ctx.strokeStyle = n.id === focus ? '#ffffff' : '#ffc44d';
        ctx.lineWidth = n.id === focus ? 3 : 2;
        ctx.strokeRect(q.x * cell + 1, q.y * cell + 1, q.w * cell - 2, q.h * cell - 2);
        ctx.fillStyle = '#ffc44d';
        ctx.font = `${Math.max(9, cell * 0.4)}px system-ui`;
        ctx.fillText('✦', q.x * cell + 3, q.y * cell + cell * 0.45);
      }
    }
  }, [map, placements, selected, img, g, cell, points, focus]);
  if (!g) return <p className="muted">{t('ws.map.no_grid_hint')}</p>;
  return (
    <div className="scene-preview">
      <canvas ref={ref} style={{ width: g.cols * cell, height: g.rows * cell, cursor: selected || armed ? 'crosshair' : 'default' }} data-testid="scene-preview"
        aria-label={t('campaign.preview')} onClick={(e) => {
          if (!selected && !armed) return;
          const r = e.currentTarget.getBoundingClientRect();
          const c = { x: Math.floor((e.clientX - r.left) / cell), y: Math.floor((e.clientY - r.top) / cell) };
          if (c.x < 0 || c.y < 0 || c.x >= g.cols || c.y >= g.rows || map.blocked?.[c.y]?.[c.x] === '#') return;
          onCell(c);
        }} />
      <p className="hint">{hint ?? (selected ? t('campaign.preview_place', { id: selected }) : t('campaign.preview_hint'))}</p>
    </div>
  );
}
