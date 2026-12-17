/** Decorative motif of a generated campaign cover, guessed from words of its name/id (RU and EN). */
export type Motif = 'tower' | 'pines' | 'castle' | 'cave' | 'sea' | 'village' | 'stones';

export function motifOf(text: string): Motif {
  const s = text.toLocaleLowerCase();
  if (/башн|tower|шпил/.test(s)) return 'tower';
  if (/крепост|замок|castle|fort|цитадел/.test(s)) return 'castle';
  if (/пещер|подзем|cave|dungeon|шахт|склеп|крипт/.test(s)) return 'cave';
  if (/мор|берег|залив|sea|shore|coast|порт/.test(s)) return 'sea';
  if (/деревн|селен|village|хутор|town|город/.test(s)) return 'village';
  if (/троп|лес|север|trail|forest|north|чащ/.test(s)) return 'pines';
  return 'stones';
}

