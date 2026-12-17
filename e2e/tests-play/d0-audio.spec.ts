import { expect, test, type Page } from '@playwright/test';

/**
 * D0-10: the menu track follows mute / master / music LIVE while Settings is open over the menu; raising the volume
 * from 0 starts it, 0 or mute pauses it. The track is a test tone generated here (a local, legal sample served
 * only to this browser through a route) — no file ships with the app. Without a file nothing plays and the menu
 * never claims it does. On b6ba843 the volumes were read once: 0 then up never started, changes were ignored.
 */

function tone(seconds = 2, rate = 8000): Buffer {
  const n = seconds * rate;
  const b = Buffer.alloc(44 + n * 2);
  b.write('RIFF', 0); b.writeUInt32LE(36 + n * 2, 4); b.write('WAVE', 8); b.write('fmt ', 12);
  b.writeUInt32LE(16, 16); b.writeUInt16LE(1, 20); b.writeUInt16LE(1, 22); b.writeUInt32LE(rate, 24);
  b.writeUInt32LE(rate * 2, 28); b.writeUInt16LE(2, 32); b.writeUInt16LE(16, 34); b.write('data', 36); b.writeUInt32LE(n * 2, 40);
  for (let i = 0; i < n; i++) b.writeInt16LE(Math.round(Math.sin((2 * Math.PI * 440 * i) / rate) * 3000), 44 + i * 2);
  return b;
}

/** Every Audio the page creates, to read its real volume / paused state. */
async function spyAudio(page: Page) {
  await page.addInitScript(() => {
    const list: HTMLAudioElement[] = [];
    (window as unknown as { __tbAudio: HTMLAudioElement[] }).__tbAudio = list;
    const Orig = window.Audio;
    window.Audio = function (src?: string) { const a = new Orig(src); list.push(a); return a; } as unknown as typeof Audio;
  });
}
const audioState = (page: Page) => page.evaluate(() => (window as unknown as { __tbAudio: HTMLAudioElement[] }).__tbAudio
  .map((a) => ({ volume: Math.round(a.volume * 100) / 100, paused: a.paused })));

async function setAudio(page: Page, audio: Record<string, unknown>) {
  const s = await (await page.request.get('/api/settings')).json();
  s.audio = { ...s.audio, ...audio };
  expect((await page.request.put('/api/settings', { data: s })).status()).toBe(200);
}

async function slide(page: Page, id: string, value: number) {
  await page.getByTestId(id).evaluate((el: HTMLInputElement, v) => {
    const set = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value')!.set!;
    set.call(el, String(v));
    el.dispatchEvent(new Event('input', { bubbles: true }));
  }, value);
}

test('D0-10: menu track — live volume, 0 then up starts, mute pauses', async ({ page, browserName }) => {
  // Playwright's WebKit for Windows has no media backend: every play() rejects with NotSupportedError, so it
  // cannot say anything about Safari's autoplay rule. That part is on the manual iPhone checklist.
  test.skip(browserName === 'webkit' && process.platform === 'win32', 'WebKit on Windows cannot play audio');
  await setAudio(page, { master: 0.8, music: 0, muted: false });
  await page.route('**/audio/menu-ambient.ogg', (r) => r.fulfill({ status: 200, contentType: 'audio/wav', body: tone() }));
  await spyAudio(page);
  await page.goto('/settings?tab=sound');
  const menu = page.getByTestId('main-menu');
  await expect(menu).toHaveAttribute('data-menu-audio', 'silent');           // music 0: nothing plays
  await page.getByTestId('settings-modal').click({ position: { x: 5, y: 5 } }); // a user gesture (autoplay rule)

  await slide(page, 'vol-music', 50);                                        // raised from 0 while open
  await expect(menu).toHaveAttribute('data-menu-audio', 'playing');
  await expect.poll(() => audioState(page)).toEqual([{ volume: 0.4, paused: false }]);   // 0.8 × 0.5
  await slide(page, 'vol-master', 50);
  await expect.poll(() => audioState(page)).toEqual([{ volume: 0.25, paused: false }]);  // live, no reload

  await page.getByTestId('audio-muted').check();
  await expect(menu).toHaveAttribute('data-menu-audio', 'silent');
  await expect.poll(() => audioState(page)).toEqual([{ volume: 0.25, paused: true }]);
  await page.getByTestId('audio-muted').uncheck();
  await expect(menu).toHaveAttribute('data-menu-audio', 'playing');
  await expect.poll(() => audioState(page)).toEqual([{ volume: 0.25, paused: false }]);   // the same element resumes
  await setAudio(page, { master: 0.8, music: 0.6, muted: false });
});

test('D0-10: no file — nothing plays, no false indicator, one local probe only', async ({ page }) => {
  await setAudio(page, { master: 0.8, music: 0.6, muted: false });
  const asked: string[] = [];
  page.on('request', (r) => { if (r.url().includes('/audio/')) asked.push(r.url()); });
  await spyAudio(page);
  await page.goto('/');
  await expect(page.getByTestId('main-menu')).toHaveAttribute('data-menu-audio', 'absent');
  await page.mouse.click(5, 5);
  await page.goto('/settings?tab=sound');
  await slide(page, 'vol-music', 90);
  await expect(page.getByTestId('main-menu')).toHaveAttribute('data-menu-audio', 'absent');
  expect(await audioState(page)).toEqual([]);                                 // no Audio element was ever made
  expect(asked.every((u) => new URL(u).origin === new URL(page.url()).origin)).toBe(true);   // never external
  await expect(page.getByTestId('menu-audio-slot')).toBeVisible();
});
