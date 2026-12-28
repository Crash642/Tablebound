/**
 * 0.3.0 rework §8 — light scene atmosphere over the map: mist, smoke, embers, dust, wind, rain or snow, only where the
 * campaign's scene asks for it (`scene.ambience`, public and purely cosmetic). One small canvas laid over the board:
 * it never takes a click, never moves the camera and never changes the map's geometry or what is visible.
 * Cheap on purpose (the gift runs on weak computers): at most ~30 frames a second, a particle budget scaled by area,
 * nothing while the tab is hidden, nothing at all with reduced motion. The projector output (a warped copy of the
 * map canvas) does not include it, so the projected field keeps its contrast. With B4 on (`scene/`) the same air is a
 * layer of the common picture and reaches the projector as well.
 */
import { useEffect, useRef } from 'react';

export type Ambience = 'mist' | 'smoke' | 'embers' | 'dust' | 'wind' | 'rain' | 'snow';

interface P { x: number; y: number; vx: number; vy: number; r: number; a: number; life: number; age: number; k: Ambience }

const PER_100K: Record<Ambience, number> = { mist: 1.2, smoke: 2.5, embers: 6, dust: 7, wind: 4, rain: 22, snow: 12 };
const CAP: Record<Ambience, number> = { mist: 9, smoke: 18, embers: 45, dust: 55, wind: 30, rain: 160, snow: 90 };
const FRAME_MS = 33;

export function reducedMotion(): boolean {
  return typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
}

function spawn(k: Ambience, w: number, h: number, anywhere: boolean): P {
  const rnd = Math.random;
  const y0 = anywhere ? rnd() * h : h + 10;
  switch (k) {
    case 'mist': return { k, x: rnd() * w, y: rnd() * h, vx: 4 + rnd() * 6, vy: 0, r: 120 + rnd() * 160, a: 0.05 + rnd() * 0.05, life: 30 + rnd() * 20, age: anywhere ? rnd() * 20 : 0 };
    case 'smoke': return { k, x: rnd() * w, y: y0, vx: -3 + rnd() * 6, vy: -(10 + rnd() * 14), r: 30 + rnd() * 40, a: 0.1 + rnd() * 0.08, life: 12 + rnd() * 8, age: anywhere ? rnd() * 10 : 0 };
    case 'embers': return { k, x: rnd() * w, y: y0, vx: -6 + rnd() * 12, vy: -(25 + rnd() * 35), r: 1.2 + rnd() * 1.8, a: 0.7 + rnd() * 0.3, life: 4 + rnd() * 4, age: anywhere ? rnd() * 4 : 0 };
    case 'dust': return { k, x: rnd() * w, y: rnd() * h, vx: -4 + rnd() * 8, vy: -3 + rnd() * 6, r: 0.8 + rnd() * 1.4, a: 0.25 + rnd() * 0.3, life: 8 + rnd() * 10, age: anywhere ? rnd() * 8 : 0 };
    case 'wind': return { k, x: anywhere ? rnd() * w : -20, y: rnd() * h, vx: 90 + rnd() * 80, vy: -8 + rnd() * 16, r: 2 + rnd() * 2.5, a: 0.35 + rnd() * 0.3, life: 9, age: 0 };
    case 'rain': return { k, x: rnd() * (w + 80) - 40, y: anywhere ? rnd() * h : -20, vx: -60, vy: 520 + rnd() * 180, r: 10 + rnd() * 8, a: 0.22 + rnd() * 0.15, life: 3, age: 0 };
    case 'snow': return { k, x: rnd() * w, y: anywhere ? rnd() * h : -10, vx: -6 + rnd() * 12, vy: 18 + rnd() * 22, r: 1.2 + rnd() * 2, a: 0.55 + rnd() * 0.35, life: 30, age: rnd() * 6 };
  }
}

function draw(g: CanvasRenderingContext2D, p: P): void {
  const fade = Math.min(1, p.age / 1.5, Math.max(0, (p.life - p.age) / 2));
  const a = p.a * fade;
  if (a <= 0.003) return;
  if (p.k === 'mist' || p.k === 'smoke') {
    const r = p.k === 'smoke' ? p.r * (1 + p.age / p.life) : p.r;
    const gr = g.createRadialGradient(p.x, p.y, 0, p.x, p.y, r);
    const c = p.k === 'mist' ? '214, 224, 230' : '150, 150, 150';
    gr.addColorStop(0, `rgba(${c}, ${a})`);
    gr.addColorStop(1, `rgba(${c}, 0)`);
    g.fillStyle = gr;
    g.fillRect(p.x - r, p.y - r, r * 2, r * 2);
  } else if (p.k === 'rain') {
    g.strokeStyle = `rgba(190, 210, 235, ${a})`;
    g.lineWidth = 1;
    g.beginPath();
    g.moveTo(p.x, p.y);
    g.lineTo(p.x + p.vx * 0.02, p.y + p.r);
    g.stroke();
  } else if (p.k === 'wind') {
    g.strokeStyle = `rgba(200, 220, 170, ${a})`;
    g.lineWidth = p.r * 0.6;
    g.beginPath();
    g.moveTo(p.x, p.y);
    g.lineTo(p.x - 14 - p.r * 3, p.y + Math.sin(p.age * 3) * 3);
    g.stroke();
  } else {
    const col = p.k === 'embers' ? `rgba(255, ${140 + Math.round(60 * Math.sin(p.age * 9))}, 60, ${a})`
      : p.k === 'snow' ? `rgba(245, 248, 255, ${a})` : `rgba(236, 222, 190, ${a})`;
    g.fillStyle = col;
    g.beginPath();
    g.arc(p.x, p.y, p.r, 0, Math.PI * 2);
    g.fill();
  }
}

/** The air over a field of `w`×`h` CSS pixels: `step` moves it by `dt` seconds, `draw` puts it down. */
export function airOver(list: Ambience[], w: number, h: number): { step(dt: number): void; draw(g: CanvasRenderingContext2D): void } {
  const budget = (k: Ambience) => Math.min(CAP[k], Math.max(2, Math.round((PER_100K[k] * w * h) / 100_000)));
  let parts: P[] = list.flatMap((k) => Array.from({ length: budget(k) }, () => spawn(k, w, h, true)));
  return {
    step(dt) {
      parts = parts.map((p) => {
        p.age += dt;
        p.x += p.vx * dt;
        p.y += p.vy * dt;
        if (p.k === 'snow' || p.k === 'embers') p.x += Math.sin(p.age * 2 + p.r) * 12 * dt;
        const gone = p.age > p.life || p.y < -60 || p.y > h + 60 || p.x < -320 || p.x > w + 320;
        return gone ? spawn(p.k, w, h, false) : p;
      });
    },
    draw(g) { for (const p of parts) draw(g, p); },
  };
}

/** The atmosphere canvas for a board of `w`×`h` CSS pixels; `kinds` from the scene (empty = nothing at all). */
export function AtmosphereLayer({ kinds, w, h, testId }: { kinds: Ambience[]; w: number; h: number; testId?: string }) {
  const ref = useRef<HTMLCanvasElement>(null);
  const key = kinds.join(',');
  useEffect(() => {
    const c = ref.current;
    if (!c || !key || reducedMotion() || w < 10 || h < 10) return undefined;
    const g = c.getContext('2d');
    if (!g) return undefined;
    c.width = Math.round(w);
    c.height = Math.round(h);
    const air = airOver(key.split(',') as Ambience[], w, h);
    let last = performance.now();
    let raf = 0;
    let frames = 0;
    const tick = (now: number) => {
      raf = requestAnimationFrame(tick);
      if (document.hidden || now - last < FRAME_MS) return;
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      frames += 1;
      c.dataset.frames = String(frames);
      g.clearRect(0, 0, w, h);
      air.step(dt);
      air.draw(g);
    };
    raf = requestAnimationFrame(tick);
    return () => {
      cancelAnimationFrame(raf);
      g.clearRect(0, 0, c.width, c.height);
    };
  }, [key, w, h]);
  if (!kinds.length) return null;
  return <canvas ref={ref} className="atmo-layer" aria-hidden="true" data-testid={testId ?? 'atmosphere'} data-kinds={key}
    style={{ width: w, height: h }} />;
}
