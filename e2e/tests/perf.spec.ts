import { expect, test } from '@playwright/test';
import { freshCampaign } from './helpers';

/**
 * INDICATIVE measurements (headless Chromium, software WebGL on the dev machine). They guard
 * against gross regressions only; real FPS/latency must be measured on the target PC+projector (AC-15).
 */
test('command → display latency and dice animation frame rate', async ({ browser }, info) => {
  const ctx = await browser.newContext({ viewport: { width: 1280, height: 720 } });
  const sid = await freshCampaign(ctx.request);
  const display = await ctx.newPage();
  await display.goto('/display');
  await display.waitForTimeout(500);

  const stats = await display.evaluate(async (sid) => {
    const ws = new WebSocket(`ws://${location.host}/ws/sessions/${sid}?role=display`);
    const seen = new Map<number, number>();
    ws.onmessage = (e) => {
      const m = JSON.parse(e.data);
      if (m.type === 'state') seen.set(m.state.revision, performance.now());
    };
    await new Promise((r) => (ws.onopen = r));
    const lat: number[] = [];
    for (let i = 0; i < 40; i++) {
      const t0 = performance.now();
      const r = await fetch(`/api/sessions/${sid}/commands`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ command_id: crypto.randomUUID().replaceAll('-', ''), type: 'test_pattern.set', payload: { on: i % 2 === 0 } }),
      }).then((x) => x.json());
      while (!seen.has(r.revision)) await new Promise((res) => setTimeout(res, 1));
      lat.push(seen.get(r.revision)! - t0);
    }
    ws.close();
    lat.sort((a, b) => a - b);
    return { p50: lat[20], p95: lat[38], max: lat[39] };
  }, sid);

  // lift blackout, roll, count frames for 1 s during the tumble
  const post = (type: string, payload: object) => ctx.request.post(`/api/sessions/${sid}/commands`, {
    data: { command_id: crypto.randomUUID().replaceAll('-', ''), type, payload },
  });
  await post('blackout.set', { on: false });
  await post('test_pattern.set', { on: false });
  await display.waitForTimeout(300);
  const fpsP = display.evaluate(() => new Promise<number>((resolve) => {
    let n = 0;
    const t0 = performance.now();
    const tick = () => (performance.now() - t0 < 1000 ? (n++, requestAnimationFrame(tick)) : resolve(n));
    requestAnimationFrame(tick);
  }));
  await post('dice.roll', { sides: 20, count: 5 });
  const fps = await fpsP;

  const summary = `latency p50=${stats.p50.toFixed(1)}ms p95=${stats.p95.toFixed(1)}ms max=${stats.max.toFixed(1)}ms; rAF during dice=${fps}/s`;
  console.log(summary);
  info.annotations.push({ type: 'measure', description: summary });
  expect(stats.p95).toBeLessThan(250);
  expect(fps).toBeGreaterThan(10);
  await ctx.close();
});
