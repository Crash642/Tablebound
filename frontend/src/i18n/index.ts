/**
 * Localization (G0.1, ADR-0010 clarification 3). Russian is the main language; English is wired
 * in from the start. Keys look like `menu.continue`; a value is a string with `{param}` holes or,
 * for counts, an object of Intl.PluralRules categories (`one`, `few`, `many`, `other`).
 *
 * A missing English text falls back to Russian; a missing key shows the key itself, so it is
 * visible in development instead of silently disappearing. New JSX must not carry literal
 * user-facing text: tests/i18n.test.ts scans the .tsx files.
 */
import { useSyncExternalStore } from 'react';
import en from './en.json';
import ru from './ru.json';
// the Workshop's own texts (0.3.0 D4 rework) live in their own files, merged into the same flat catalogs
import wsEn from './workshop.en.json';
import wsRu from './workshop.ru.json';

export type Lang = 'ru' | 'en';
type Entry = string | Partial<Record<Intl.LDMLPluralRule, string>>;
type Catalog = Record<string, Entry>;

export const CATALOGS: Record<Lang, Catalog> = { ru: { ...ru, ...wsRu }, en: { ...en, ...wsEn } };

let lang: Lang = 'ru';
const listeners = new Set<() => void>();

export function getLanguage(): Lang {
  return lang;
}

export function setLanguage(next: string | undefined): void {
  const l: Lang = next === 'en' ? 'en' : 'ru';
  if (l === lang) return;
  lang = l;
  if (typeof document !== 'undefined') document.documentElement.lang = l;
  listeners.forEach((fn) => fn());
}

type Params = Record<string, string | number>;

function fill(text: string, params?: Params): string {
  return params ? text.replace(/\{(\w+)\}/g, (m, k: string) => (k in params ? String(params[k]) : m)) : text;
}

export function translate(l: Lang, key: string, params?: Params): string {
  const entry = CATALOGS[l][key] ?? CATALOGS.ru[key];
  if (entry === undefined) return key;
  if (typeof entry === 'string') return fill(entry, params);
  const count = Number(params?.count ?? 0);
  const form = new Intl.PluralRules(l).select(count);
  return fill(entry[form] ?? entry.other ?? Object.values(entry)[0] ?? key, params);
}

export function t(key: string, params?: Params): string {
  return translate(lang, key, params);
}

/** Re-renders the component when the language changes. */
export function useT(): typeof t {
  useSyncExternalStore((fn) => (listeners.add(fn), () => listeners.delete(fn)), getLanguage);
  return t;
}

/** A server error {code, message, params}: the client's own text when it has one, else the server's Russian message. */
export function errorText(err: { code?: string; message?: string; params?: Params } | null | undefined): string {
  if (!err) return t('errors.unknown', { code: '?' });
  const key = `errors.${err.code}`;
  if (err.code && (key in CATALOGS[lang] || key in CATALOGS.ru)) return t(key, err.params);
  return err.message ?? t('errors.unknown', { code: err.code ?? '?' });
}

/** Reduced motion from the computer's settings: `on` stops decorative animation, `system` follows the OS;
 * `dice` false keeps the dice still (they show the real faces at once). */
export function applyMotion(mode: string | undefined, dice?: boolean): void {
  if (typeof document === 'undefined') return;
  if (mode === 'on') document.documentElement.dataset.motion = 'reduce';
  else delete document.documentElement.dataset.motion;
  if (dice === false) document.documentElement.dataset.dice = 'still';
  else delete document.documentElement.dataset.dice;
}

/** Language (and reduced motion) from the computer's settings (loopback screens). A phone cannot read them: it starts
 * in its browser's language and follows the computer's language from the play view (C-FTS-17, PhonePage). */
export async function loadLanguage(): Promise<void> {
  try {
    const r = await fetch('/api/settings');
    if (r.ok) {
      const s = await r.json();
      setLanguage(s.language);
      applyMotion(s.motion?.reduced_motion, s.motion?.dice_animation);
    }
  } catch {
    /* offline or not allowed: Russian */
  }
}
