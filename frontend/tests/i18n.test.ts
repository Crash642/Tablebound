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
  'gm/DiceTab.tsx',
  'gm/GmPage.tsx',
  'gm/MapEditor.tsx',
  'gm/MapTab.tsx',
  'gm/PhoneTab.tsx',
  'gm/StoryTab.tsx',
  'gm/ui.tsx',
  'play/PlayPage.tsx',
  'remote/RemotePage.tsx',
  'shared/DiceRoller.tsx',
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
