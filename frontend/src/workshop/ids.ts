/**
 * Stable ids for new entities (DEF_ID / LOCAL_ID patterns). The id is separate from the unique
 * human name: renaming never changes it. Cyrillic is transliterated so ids stay readable in reports.
 */
const TR: Record<string, string> = {
  а: 'a', б: 'b', в: 'v', г: 'g', д: 'd', е: 'e', ё: 'e', ж: 'zh', з: 'z', и: 'i', й: 'y', к: 'k', л: 'l', м: 'm', н: 'n',
  о: 'o', п: 'p', р: 'r', с: 's', т: 't', у: 'u', ф: 'f', х: 'h', ц: 'c', ч: 'ch', ш: 'sh', щ: 'sch', ъ: '', ы: 'y', ь: '',
  э: 'e', ю: 'yu', я: 'ya',
};

export function slug(text: string, max = 40): string {
  const s = [...text.toLowerCase()].map((c) => TR[c] ?? c).join('')
    .replace(/[^a-z0-9]+/g, '_').replace(/^_+|_+$/g, '');
  return s.slice(0, max).replace(/_+$/, '');
}

export function rand(n = 4): string {
  const a = new Uint8Array(n);
  crypto.getRandomValues(a);
  return [...a].map((b) => (b % 36).toString(36)).join('');
}

/** `<prefix>.<slug>.<random>` within the 96-char DEF_ID limit. */
export function newId(prefix: string, name: string): string {
  const s = slug(name);
  return `${prefix}.${s ? `${s}.` : ''}${rand()}`.slice(0, 96);
}

/** Short local id (scene, point, region, placement) unique among `taken`. */
export function localId(prefix: string, taken: Iterable<string>): string {
  const used = new Set(taken);
  for (let i = 1; ; i++) {
    const id = `${prefix}${i}`;
    if (!used.has(id)) return id;
  }
}
