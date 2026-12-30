/** The teller's words at the lower edge of the shared screens, and the plane they lie in on a calibrated table. */
import { describe, expect, it } from 'vitest';
import { apply, projectionMatrices } from '../src/calibration/geometry';
import { planeTransform } from '../src/game/CalibratedTable';
import { needed, EVERY, WAIT, type Heard } from '../src/game/spoken';
import { eventText, LINES, paceOf, pageMs, pagesOf, stripPlace, wordsOf, type StripPlace } from '../src/game/Subtitles';
import type { GameView } from '../src/game/types';

const t = (k: string, p?: Record<string, string | number>) => k + (p ? JSON.stringify(p) : '');
const view = (o: Record<string, unknown>) => ({ pause: null, outcome: null, world: {}, ...o }) as unknown as GameView;

describe('the words of a big event', () => {
  it('are the narration, the question of a transition or the end, and never a talk', () => {
    expect(eventText(view({ pause: { kind: 'narrative', text: 'Удар.' } }), t)).toBe('Удар.');
    expect(eventText(view({ pause: { kind: 'narrative' }, world: { narrative: { text: 'Точка.' } } }), t)).toBe('Точка.');
    expect(eventText(view({ pause: { kind: 'transition', to_scene_name: 'Мельница' } }), t)).toBe('play.pause.to_scene{"name":"Мельница"}');
    expect(eventText(view({ outcome: 'victory' }), t)).toBe('play.outcome.victory');
    expect(eventText(view({ world: { dialogue: { text: 'Личное слово' } } }), t)).toBeNull();
  });
  it('stay as long as they are read aloud, and no page is a flash', () => {
    expect(pageMs(280, 4, 0)).toBe(10000);
    expect(pageMs(10, 1, 0)).toBe(2600);
  });
  it('go at the pace of the recording that is heard, and a slip in its length is not believed', () => {
    expect(paceOf(170, 10)).toBe(17);
    expect([paceOf(100), paceOf(100, 0), paceOf(100, 1), paceOf(100, 90)]).toEqual([14, 14, 20, 9]);
    expect(pageMs(140, 2, 0, paceOf(140, 8))).toBe(8000);
  });
  it('a page of two lines out of three is given two thirds of the time, and all the pages together the whole', () => {
    expect([0, 1].map((p) => pageMs(420, 3, p))).toEqual([20000, 10000]);
    for (const lines of [2, 3, 5, 8]) expect(Array.from({ length: Math.ceil(lines / 2) }, (_, p) => pageMs(1400, lines, p)).reduce((a, b) => a + b)).toBe(100000);
  });
});

describe('the pages of the words (B5.2)', () => {
  // thirty letters in a line, broken between words
  const lines = (s: string) => s.split('\n').reduce((n, row) => { let own = 1, w = 0; for (const x of row.split(' ')) { if (w && w + 1 + x.length > 30) { own++; w = 0; } w += (w ? 1 : 0) + x.length; } return n + own + Math.floor(Math.max(0, w - 1) / 30); }, 0);
  const cut = (s: string) => pagesOf(s, lines).map((p) => p.text);

  it('end where a sentence ends, as many whole ones on a page as it holds', () => {
    expect(cut('Нить тянется за клинком. Створка садится на петлю. Вода у ивы спадает.')).toEqual(['Нить тянется за клинком. Створка садится на петлю.', 'Вода у ивы спадает.']);
    expect(cut('Коротко. И ещё.')).toEqual(['Коротко. И ещё.']);
  });
  it('do not tear a reply from who says it', () => {
    expect(cut('Ворота скрипят и встают на место, а Фёдор не верит. «Стой!» — кричит он вслед уходящим гостям.')).toEqual(['Ворота скрипят и встают на место, а Фёдор не верит.', '«Стой!» — кричит он вслед уходящим гостям.']);
    expect(cut('Мельник долго смотрит на воду. — Стой! — кричит он. — Не ходи туда.')).toEqual(['Мельник долго смотрит на воду. — Стой! — кричит он.', '— Не ходи туда.']);
  });
  it('let a sentence longer than a page take breath at a comma or a dash, and only a bare one go by its lines', () => {
    const long = 'Старая мельница вздрагивает всем телом, колесо проворачивается, и вода идёт под камень — медленно, как в тот вечер.', bare = 'слово '.repeat(16).trim();
    expect(cut(long).every((p) => lines(p) <= LINES && /[,—.]$/.test(p))).toBe(true);
    expect(cut(long).join(' ')).toBe(long);
    expect(pagesOf(bare, lines).map((p) => [p.shift, p.lines, p.text === bare])).toEqual([[0, 4, true], [1, 4, true]]);
  });
  it('lose no word, begin one after another, and a line of its own stays one', () => {
    const text = 'Раз, два и три.\n— Кто там?\n— Свои… «Открывай!» Дверь отходит, но никого за ней нет, только ветер, снег и старая верёвка на гвозде.';
    const all = pagesOf(text, lines);
    expect(all.map((p) => p.text).join(' ').replace(/\s+/g, ' ')).toBe(text.replace(/\s+/g, ' '));
    for (const [i, p] of all.entries()) expect([text.startsWith(p.text, p.from), i === 0 || p.from > all[i - 1].from]).toEqual([true, true]);
    expect(pagesOf('', lines)).toHaveLength(1);
  });
});

describe('the place of the words', () => {
  // the table of 900 × 600 mm with the hill (14 × 10) on it: the numbers of the stand
  const w = 1350, h = 900, em = 22.5, cell = 88.4, box = { w, h, em }, at = (x: number, y: number) => ({ x: (w - 14 * cell) / 2 + x * cell, y: (h - 10 * cell) / 2 + y * cell, w: cell, h: cell });
  const hides = (p: StripPlace, f: { x: number; y: number; w: number; h: number }) => f.x < p.x1 * w && f.x + f.w > p.x0 * w && (p.edge === 'bottom' ? f.y + f.h > h - 9 - 3.4 * em : f.y < 9 + 3.4 * em);
  const wide = (p: StripPlace) => (p.x1 - p.x0) * w / em;
  const usual = stripPlace(box, [at(5, 7), at(6, 8)]);

  it('is the middle of the lower edge while nobody stands there', () => {
    expect([usual.edge, +((usual.x0 + usual.x1) / 2).toFixed(6), Math.round(wide(usual))]).toEqual(['bottom', .5, 46]);
  });

  it('gives way to a figure in the lowest row and stays at the same edge, wherever it stands', () => {
    for (let x = 0; x < 14; x++) {
      const p = stripPlace(box, [at(x, 9), at(5, 8)]);
      expect([x, p.edge, hides(p, at(x, 9)), wide(p) >= 20, p.x0 >= 0 && p.x1 <= 1]).toEqual([x, 'bottom', false, true, true]);
    }
    const both = stripPlace(box, [at(5, 9), at(6, 9), at(7, 9)]);
    expect([both.edge, both.x0 * w > at(7, 9).x + cell, wide(both) > 20]).toEqual(['bottom', true, true]);
  });

  it('goes to the upper edge only when the lower one is full', () => {
    const row = [2, 5, 8, 11].map((x) => at(x, 9)), p = stripPlace(box, row);
    expect([p.edge, Math.round(wide(p))]).toEqual(['top', 46]);
    const crowd = [...row, ...[2, 5, 8, 11].map((x) => at(x, 0))], q = stripPlace(box, crowd);
    expect([q, stripPlace(box, crowd)]).toEqual([usual, usual]);        // nowhere to go: the usual place, over somebody
  });

  it('is kept for the next telling while it is free, and left when somebody has come there', () => {
    const p = stripPlace(box, [at(6, 9)]);
    expect(stripPlace(box, [], p)).toEqual(p);
    expect(stripPlace(box, [at(10, 9)], p)).not.toEqual(p);
  });
});

describe('the plane of a calibrated table', () => {
  // the browser's own reading of matrix3d: columns, then the division by w
  const css = (m: string, [x, y]: [number, number]) => { const v = m.slice(9, -1).split(',').map(Number), w = v[3] * x + v[7] * y + v[15]; return [(v[0] * x + v[4] * y + v[12]) / w, (v[1] * x + v[5] * y + v[13]) / w]; };
  const corners = [[212, 96], [1748, 138], [1866, 1010], [88, 958]].map(([x, y]) => ({ x, y }));
  for (const [name, c] of [['0°', corners], ['180°', [...corners.slice(2), ...corners.slice(0, 2)]]] as const) for (const dpr of [1, 1.5]) {
    it(`lies on the table exactly like the board: ${name}, ${dpr} px in a CSS pixel`, () => {
      const table = { w: 900, h: 600 }, box = { w: 1333, h: 889 };
      const m = projectionMatrices({ table_w_mm: 900, table_h_mm: 600, output_w_px: 1920, output_h_px: 1080, corners_px: c } as never);
      if ('error' in m) throw new Error(String(m.error));
      const plane = planeTransform(m.tableToProjector, table, box, dpr);
      for (const [u, v] of [[0, 0], [1, 0], [1, 1], [0, 1], [.5, .97]]) {
        const p = apply(m.tableToProjector, { x: u * table.w, y: v * table.h }), [x, y] = css(plane, [u * box.w, v * box.h]);
        expect(Math.hypot(x - p.x / dpr, y - p.y / dpr)).toBeLessThan(.01);
      }
    });
  }
});

describe('the words on the table, as the computer has them (B5.2)', () => {
  const w = 1568, h = 1120, em = 28, box = { w, h, em }, cell = 112, at = (x: number, y: number) => ({ x: x * cell, y: y * cell, w: cell, h: cell });
  const gate = [at(3, 9), at(4, 9), at(5, 9)];

  it('hidden by an earlier build is hidden; anything else begins with «auto»', () => {
    const d = (o: object) => wordsOf({ show_moves: true, projector_correction: false, ...o }).mode;
    expect([d({}), d({ projector_text: true }), d({ projector_text: false }), d({ projector_text: false, projector_text_mode: 'top' }), d({ projector_text: true, projector_text_mode: 'top' })])
      .toEqual(['auto', 'auto', 'hide', 'hide', 'top']);
  });
  it('do not lie on what is played: beside it, or at the other edge', () => {
    const p = stripPlace(box, [], null, { busy: gate });
    expect(p.x0 * w >= 6 * cell || p.x1 * w <= 3 * cell || p.edge === 'top').toBe(true);
    expect(stripPlace(box, [], null, { busy: Array.from({ length: 14 }, (_, x) => at(x, 9)) }).edge).toBe('top');
  });
  it('give up the ground of the show before that of a hero', () => {
    const all = [0, 9].flatMap((y) => Array.from({ length: 14 }, (_, x) => at(x, y))), hero = at(6, 9);
    const p = stripPlace(box, [hero], null, { busy: all });
    expect(p.x0 * w >= 7 * cell || p.x1 * w <= 6 * cell || p.edge === 'top').toBe(true);
  });
  it('stay at the edge that was asked for, whoever stands there, and leave it at once for the other', () => {
    const row = Array.from({ length: 14 }, (_, x) => at(x, 9));
    for (const edge of ['top', 'bottom'] as const) for (const f of [[], row, [at(6, 9)], [at(6, 0)]]) expect(stripPlace(box, f, null, { edge }).edge).toBe(edge);
    const low = stripPlace(box, [], null, { edge: 'bottom' });
    expect(stripPlace(box, [], low, { edge: 'top' }).edge).toBe('top');
  });
  it('are shown when they are not heard, or cannot be read elsewhere', () => {
    const now = 100000, h = (o: Partial<Heard>): Heard => ({ key: 'pause:1:a', since: now - WAIT - 100, voice: 'sounds', text: now - 100, ...o });
    expect(needed(h({}), now)).toBe(false);
    expect(needed(h({ voice: 'said' }), now)).toBe(false);
    expect(needed(h({ voice: 'silent', since: now }), now)).toBe(true);            // muted, no file, refused: at once
    expect(needed(h({ voice: null }), now)).toBe(true);                            // nobody has said that it sounds
    expect(needed(h({ voice: null, since: now - 100 }), now)).toBe(false);         // the voice may still begin
    expect(needed(h({ text: 0 }), now)).toBe(true);                                // no screen of the computer
    expect(needed(h({ text: now - 3 * EVERY }), now)).toBe(true);                  // it was there and is gone
  });
});
