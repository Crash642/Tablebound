import type { APIRequestContext, BrowserContext, Page } from '@playwright/test';

/** Test isolation: each test runs in its own new demo campaign (made active through the public API). */
export async function freshCampaign(request: APIRequestContext): Promise<string> {
  const r = await request.post('/api/campaigns', { data: { name: `e2e ${Date.now()}`, template: 'demo' } });
  const { id } = await r.json();
  await request.post(`/api/campaigns/${id}/activate`);
  return id;
}

// Demo placement: true scale, 70 px cells = 25.4 mm, map anchor (1050,700) at table centre (450,250);
// default profile 900×500 mm → 1920×1080; display window 1280×720 → uniform factor 2/3.
export function mapToDisplayPx(x: number, y: number) {
  const mm = { x: 450 + (x - 1050) * (25.4 / 70), y: 250 + (y - 700) * (25.4 / 70) };
  return { x: Math.round(((mm.x * 1920) / 900) * (2 / 3)), y: Math.round(((mm.y * 1080) / 500) * (2 / 3)) };
}

/** One pixel of the projector canvas (WebGL2, preserveDrawingBuffer). */
export async function pixel(page: Page, x: number, y: number): Promise<number[]> {
  return page.evaluate(([px, py]) => {
    const c = document.querySelector('[data-testid=projection-canvas]') as HTMLCanvasElement;
    const gl = c.getContext('webgl2')!;
    const out = new Uint8Array(4);
    gl.readPixels(px, c.height - 1 - py, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, out);
    return [...out];
  }, [x, y]);
}
export const lum = (p: number[]) => p[0] + p[1] + p[2];
export const mapLum = (page: Page, x: number, y: number) => {
  const d = mapToDisplayPx(x, y);
  return pixel(page, d.x, d.y).then(lum);
};

/** Any request to a host outside `allowed` is recorded and aborted (offline guarantee). */
export async function offlineGuard(ctx: BrowserContext, external: string[], allowed: string[] = []) {
  await ctx.route('**/*', (route) => {
    const host = new URL(route.request().url()).hostname;
    if (host === '127.0.0.1' || host === 'localhost' || allowed.includes(host)) return route.continue();
    external.push(route.request().url());
    return route.abort();
  });
}
