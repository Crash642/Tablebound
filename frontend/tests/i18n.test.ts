import { readdirSync, readFileSync } from 'node:fs';
import { join, relative } from 'node:path';
import { describe, expect, it } from 'vitest';
import { CATALOGS, errorText, setLanguage, t, translate } from '../src/i18n';

const SRC = join(__dirname, '..', 'src');
const CYRILLIC = /[А-Яа-яЁё]/;

/**
 * Screens written before G0.1 still carry Russian literals; they move to the catalogs gradually
 * (ADR-0010 clarification 3). The list only shrinks: a new .tsx file must not be added here, and a
 * file that no longer has literals must be removed from it (the test says so).
 */
const LEGACY = new Set([
  'display/DisplayPage.tsx',
  'gm/CalibrationTab.tsx',
  'gm/ui.tsx',
]);

function tsxFiles(dir: string): string[] {
  return readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? tsxFiles(join(dir, e.name)) : e.name.endsWith('.tsx') ? [join(dir, e.name)] : []);
}

/** Code without comments: Russian in comments is fine. */
function code(text: string): string {
  return text.replace(/\/\*[\s\S]*?\*\//g, '').replace(/(^|[^:'"`])\/\/.*$/gm, '$1');
}

describe('localization (G0-15)', () => {
  const files = tsxFiles(SRC).map((f) => ({ rel: relative(SRC, f).replaceAll('\\', '/'), text: code(readFileSync(f, 'utf8')) }));

  it('new screens have no literal Russian text in .tsx', () => {
    const offenders = files.filter((f) => !LEGACY.has(f.rel) && CYRILLIC.test(f.text)).map((f) => f.rel);
    expect(offenders).toEqual([]);
  });

  it('the legacy list only shrinks', () => {
    const clean = files.filter((f) => LEGACY.has(f.rel) && !CYRILLIC.test(f.text)).map((f) => f.rel);
    const gone = [...LEGACY].filter((rel) => !files.some((f) => f.rel === rel));
    expect({ remove_from_LEGACY: [...clean, ...gone] }).toEqual({ remove_from_LEGACY: [] });
  });

  it('ru and en catalogs have the same keys and the same {params}', () => {
    expect(Object.keys(CATALOGS.en).sort()).toEqual(Object.keys(CATALOGS.ru).sort());
    const params = (v: unknown) => [...new Set(JSON.stringify(v).match(/\{\w+\}/g) ?? [])].sort();
    for (const k of Object.keys(CATALOGS.ru)) expect([k, params(CATALOGS.en[k])]).toEqual([k, params(CATALOGS.ru[k])]);
  });

  it('plural forms follow the language rules', () => {
    expect([1, 2, 5, 21, 11].map((count) => translate('ru', 'saves.count', { count }))).toEqual(
      ['1 сохранение', '2 сохранения', '5 сохранений', '21 сохранение', '11 сохранений']);
    expect([1, 2].map((count) => translate('en', 'saves.count', { count }))).toEqual(['1 save', '2 saves']);
  });

  it('switching to English needs no code changes; missing text falls back to Russian, then to the key', () => {
    setLanguage('en');
    expect(t('home.play.button')).toBe('Play');
    expect(t('no.such.key')).toBe('no.such.key');
    setLanguage('ru');
    expect(t('home.play.button')).toBe('Играть');
  });

  it('server errors are shown by code with params, else by the server message', () => {
    expect(errorText({ code: 'invalid_settings', message: 'x', params: { field: 'ui_scale' } })).toBe(
      'Неверное значение настройки ui_scale');
    expect(errorText({ code: 'something_new', message: 'Сообщение сервера' })).toBe('Сообщение сервера');
  });
});

/** Every state a built-in world object can be in (content of the repository) has a player-facing word. */
function contentStates(): Set<string> {
  const out = new Set<string>();
  const walk = (x: unknown): void => {
    if (Array.isArray(x)) { x.forEach(walk); return; }
    if (!x || typeof x !== 'object') return;
    const o = x as Record<string, unknown>;
    if (o.kind === 'world_object') {
      for (const s of (o.states as string[] | undefined) ?? []) out.add(s);
      if (typeof o.initial_state === 'string') out.add(o.initial_state);
    }
    if (typeof o.to_state === 'string') out.add(o.to_state);
    Object.values(o).forEach(walk);
  };
  const files = (dir: string): string[] => readdirSync(dir, { withFileTypes: true }).flatMap((e) =>
    e.isDirectory() ? files(join(dir, e.name)) : e.name.endsWith('.json') ? [join(dir, e.name)] : []);
  for (const f of files(join(__dirname, '..', '..', 'backend', 'content'))) walk(JSON.parse(readFileSync(f, 'utf8')));
  return out;
}

describe('object states (playtest: «play.state.read» on a read journal)', () => {
  it('every built-in object state is named in every language', () => {
    const states = [...contentStates()];
    expect(states.length).toBeGreaterThan(20);
    for (const [lang, cat] of Object.entries(CATALOGS)) {
      const missing = states.filter((s) => !(`play.state.${s}` in (cat as Record<string, string>)));
      expect(missing, lang).toEqual([]);
    }
  });
});
