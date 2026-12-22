import { readFileSync } from 'node:fs';
import { describe, expect, it } from 'vitest';
import type { LaunchItem, SaveSummary } from '../src/api/v2';
import { _resetMenuData, claimMenu, menuDataSnapshot as peek, menuShown, refreshMenuData, releaseMenu } from '../src/app/menu/menuData';

/**
 * 0.3.2 owner's remark 2: the menu's data store (src/app/menu/menuData.ts). A refresh replaces the shown pair only when
 * both answers are in, a late answer of an older request never brings an old record back, a failure keeps the last
 * good data (never «no saves»), and the book stays claimed while one route hands over to the next.
 */
type Gate<T> = { promise: Promise<T>; resolve: (v: T) => void; reject: (e: unknown) => void };
function gate<T>(): Gate<T> {
  let resolve!: (v: T) => void, reject!: (e: unknown) => void;
  const promise = new Promise<T>((res, rej) => { resolve = res; reject = rej; });
  return { promise, resolve, reject };
}
const save = (id: string, at: string) => ({ playthrough_id: id, campaign_id: 'c', campaign_name: id, saved_at: at }) as SaveSummary;
const item = (id: string): LaunchItem => ({ campaign_id: id, version: 1, name: id });
function wire(saves: Gate<SaveSummary[]>[], catalogs: Gate<LaunchItem[]>[]) {
  let si = 0, ci = 0;
  _resetMenuData({ saves: () => saves[si++].promise, catalog: () => catalogs[ci++].promise });
}
const ids = () => peek().saves?.map((x) => x.playthrough_id);

describe('menu data store', () => {
  it('commits saves and catalog together, only when both answered', async () => {
    const s = gate<SaveSummary[]>(), c = gate<LaunchItem[]>();
    wire([s], [c]);
    const done = refreshMenuData();
    expect(peek().status).toBe('initial');
    s.resolve([save('a', '2026-12-20T10:00:00Z')]);
    await new Promise((r) => setTimeout(r, 0));
    expect(peek().saves).toBeUndefined();              // the saves alone are not shown before the catalog is in
    c.resolve([item('c')]);
    await done;
    expect(peek()).toMatchObject({ status: 'ready', refreshing: false });
    expect(ids()).toEqual(['a']);
    expect(peek().catalog?.map((x) => x.campaign_id)).toEqual(['c']);
  });

  it('drops the late answer of an older request', async () => {
    const s1 = gate<SaveSummary[]>(), s2 = gate<SaveSummary[]>(), c1 = gate<LaunchItem[]>(), c2 = gate<LaunchItem[]>();
    wire([s1, s2], [c1, c2]);
    const first = refreshMenuData();
    const second = refreshMenuData();
    s2.resolve([save('new', '2026-12-20T12:00:00Z')]);
    c2.resolve([item('c')]);
    await second;
    s1.resolve([save('old', '2026-12-19T12:00:00Z')]);   // released last: must not win
    c1.resolve([item('c')]);
    await first;
    expect(ids()).toEqual(['new']);
  });

  it('a failed refresh keeps the last good data; a failed first load is an error, not «no saves»', async () => {
    const s1 = gate<SaveSummary[]>(), s2 = gate<SaveSummary[]>(), c1 = gate<LaunchItem[]>(), c2 = gate<LaunchItem[]>();
    wire([s1, s2], [c1, c2]);
    let p = refreshMenuData();
    s1.resolve([save('a', '2026-12-20T10:00:00Z')]);
    c1.resolve([item('c')]);
    await p;
    p = refreshMenuData();
    s2.reject(new Error('500'));
    c2.reject(new Error('500'));
    await p;
    expect(peek().status).toBe('ready');
    expect(ids()).toEqual(['a']);
    expect(peek().error).toBeInstanceOf(Error);
    expect(peek().catalog?.map((x) => x.campaign_id)).toEqual(['c']);

    const s3 = gate<SaveSummary[]>(), c3 = gate<LaunchItem[]>();
    wire([s3], [c3]);
    p = refreshMenuData();
    s3.reject(new Error('500'));
    c3.resolve([]);
    await p;
    expect(peek().status).toBe('error');
    expect(peek().saves).toBeUndefined();
  });

  it('the book stays claimed while one route hands over to the next', () => {
    const a = {}, b = {};
    claimMenu(a, false);
    expect(menuShown()).toBe(true);
    releaseMenu(a);                                      // the old route's release and the new route's claim
    claimMenu(b, true);                                  // arrive in the same commit
    expect(menuShown()).toBe(true);
    releaseMenu(b);
    expect(menuShown()).toBe(false);
  });
});

describe('menu window styles stay scoped (0.3.2 owner\'s remark 3)', () => {
  it('every rule of menu.css, book.css and light.css names a menu class (or the reduced-motion root switch), never a bare element', () => {
    for (const f of ['menu.css', 'book.css', 'light.css']) {
      const css = readFileSync(new URL(`../src/app/menu/${f}`, import.meta.url), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '');
      const selectors = [...css.matchAll(/([^{}@;]+)\{/g)].map((m) => m[1].trim())
        .filter((s) => s && !/^(from|to|\d+%)/.test(s) && !s.startsWith('@'));
      for (const group of selectors) for (const sel of group.split(',').map((x) => x.trim())) {
        if (/^(@|\(|prefers|max-|min-|keyframes|media|container|supports)/.test(sel) || /^(from|to|\d)/.test(sel)) continue;
        expect(/\.tb-|:root\[data-motion/.test(sel), `${f}: «${sel}» is not scoped to the menu`).toBe(true);
      }
    }
  });
});
