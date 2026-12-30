/**
 * B5.2: what a blow, a shot, a spell and a help look like on the board, read from the log the server has sent (nothing is
 * guessed from a changed health). Pure: the same log gives the same strikes, a packet that comes twice gives nothing new.
 *
 * - An attack is shown when its dice have landed (`cut`, rollStage.ts): it lands or it goes past, never the other way round.
 * - Who strikes and whom is taken from the VIEW: a figure this screen does not show gives neither a place nor a direction.
 * - The words at the cell are short: a miss, a state that has come, held or gone. Health has its own mark (BoardFx).
 */
import type { CharView, GameView, LogEntry } from './types';

export type Way = 'blade' | 'maul' | 'claws' | 'bash' | 'sweep' | 'arrow' | 'knife' | 'sparks' | 'fire' | 'frost' | 'storm' | 'seal' | 'roots'
  | 'roar' | 'mock' | 'song' | 'herbs' | 'gold' | 'rage' | 'ward' | 'cleanse' | 'feather' | 'flame';
export interface Spot { x: number; y: number }
export interface Strike {
  /** the entry it stands for: played once */
  seq: number; way: Way; from: Spot | null; to: Spot; hit: boolean; crit: boolean; holy: boolean; pin: boolean;
}
export type WordKind = 'miss' | 'good' | 'ill' | 'gone' | 'held';
export interface Word { seq: number; at: Spot; kind: WordKind; effect?: string; /** its name, as the server wrote it down when it happened */ name?: string }
/** B5.4: whose deed it was and with what, and what the journal says has come of it (deeds.ts makes the sound of it). */
export interface Act { kind: 'ability' | 'attack' | 'item'; id: string; user: string; aim: string; /** dice decided */ rolls: boolean }
export interface Fact { kind: 'damage' | 'heal' | 'buff_applied' | 'debuff_applied' | 'status_resisted' | 'status_ended' | 'death'; target: string; amount?: number; effect: string; cause: string; reason: string }
/** One action: its strikes together, then its words when they arrive. */
export interface Deed { seq: number; strikes: Strike[]; words: Word[]; act?: Act; facts?: Fact[]; /** in the ring of a training bout */ ring?: boolean }

const ABILITY: Record<string, Way> = {
  'warrior.power_strike': 'blade', 'warrior.battle_cry': 'gold', 'guardian.shield_bash': 'bash', 'guardian.stance': 'ward', 'guardian.cover': 'ward',
  'paladin.smite': 'blade', 'paladin.banish': 'seal', 'paladin.consecrate': 'gold', 'berserker.rage': 'rage', 'berserker.crush': 'maul', 'berserker.roar': 'roar',
  'ranger.aimed_shot': 'arrow', 'ranger.pinning_shot': 'arrow', 'ranger.keen_eye': 'feather', 'wanderer.second_wind': 'herbs', 'wanderer.quick_wits': 'feather',
  'wanderer.precise_hit': 'blade', 'mage.fire_bolt': 'fire', 'mage.frost_chains': 'frost', 'mage.lightning': 'storm', 'healer.prayer': 'herbs', 'healer.blessing': 'gold',
  'healer.lift_curse': 'cleanse', 'envoy.inspire': 'song', 'envoy.mock': 'mock', 'envoy.rest_song': 'song', 'scout.flurry': 'knife', 'scout.sweep': 'sweep', 'scout.inner_calm': 'feather',
};
/** The attack of an enemy has a name for people only, so its look goes by who it is. */
const FOE: Record<string, Way> = { mate: 'blade', leshy: 'roots', roots: 'roots', wolves: 'claws', wolf: 'claws', mara: 'roar', para: 'sparks', para1: 'sparks', dun: 'blade', dun1: 'blade', fiend: 'maul', shade: 'claws', black: 'claws', black1: 'claws', servant: 'maul' };
const HOLY = new Set(['paladin.smite']), PIN = new Set(['ranger.pinning_shot']);

export function wayOfWeapon(id: string): Way {
  if (/bow|javelin|sling/.test(id)) return 'arrow';
  if (/knives/.test(id)) return 'knife';
  if (/frost/.test(id)) return 'frost';
  if (/staff|wand|grimoire/.test(id)) return 'storm';
  return /sword|sabre|axe|dagger|rapier|spear/.test(id) ? 'blade' : 'maul';
}
export function wayOfAbility(id: string, attack: boolean): Way {
  return ABILITY[id.replace(/^ability\./, '')] ?? (attack ? 'maul' : 'gold');
}
const wayOfFoe = (c: CharView | undefined, weapon: string): Way => FOE[c?.ref.replace(/^.*enemy\./, '') ?? ''] ?? wayOfWeapon(weapon);
const wayOf = (c: CharView | undefined, id: string, rolls: boolean): Way => /^ability\./.test(id) ? wayOfAbility(id, rolls) : c?.side === 'enemy' ? wayOfFoe(c, id)
  : /^consumable\.|\.item\./.test(id) ? 'fire' : wayOfWeapon(id);

const str = (v: unknown): string => (typeof v === 'string' ? v : '');
const HARM = new Set(['damage', 'heal', 'buff_applied', 'debuff_applied', 'status_resisted', 'status_ended', 'death']);
interface Doing extends Act { way: Way; origin: string }
/** B5.4: does this entry come of that deed? What names its giver (`source`) or its means (`cause`) has to name this deed; what names
 * neither (an old log) has to stand right behind it (`next`). A blow is proved only upon the one it was aimed at. */
function comesOf(e: LogEntry, a: Doing, next: boolean): boolean {
  const d = e.data, source = str(d.source), cause = str(d.cause);
  if (e.kind === 'status_ended') return next && d.reason === 'cleansed' && str(d.target) === (a.aim || a.user);      // a state that has run out proves nothing
  if (str(d.target) !== (a.aim || a.user) && !(e.kind === 'heal' && !a.aim)) return false;
  return (!source || source === a.user) && (!cause || cause === a.origin || (e.kind === 'heal' && /^effect\./.test(cause))) && (!!source || !!cause || next);
}
/** What proves of a deed without dice that it has worked (a log written before the server said `rolls`). */
const GIVES = new Set(['heal', 'buff_applied', 'debuff_applied', 'status_resisted', 'status_kept', 'status_ended']);
/** B5.3: a heal that healed nothing (a song for all reaches the whole ones too) is not a sign of anything. */
const nothing = (e: LogEntry): boolean => e.kind === 'heal' && e.data.amount === 0;
/** Entries between a deed and its dice that are not the end of it. */
const WAIT = new Set(['check_pending']);

/** The deeds of the log after `top` whose dice have landed (`cut`: the first check still in the air). What has happened to a figure
 * this screen does not show comes as a deed with nothing in it: it is over, and is not told when the figure is met later.
 * `gone`: where this screen has seen its figures last. The last blow of a training bout takes the partner off the table and ends the
 * bout with the same answer of the server; only those whom the journal names so are looked for there. */
export function deedsOf(view: GameView, logs: LogEntry[], top: number, cut = Infinity, gone?: ReadonlyMap<string, CharView>): Deed[] {
  const all = [...view.heroes, ...view.enemies, ...view.npcs];
  if (gone) for (const e of logs) if (e.kind === 'spar_over' && e.seq > top) for (const id of [e.data.winner, e.data.loser, e.data.foe]) {
    const c = typeof id === 'string' && !all.some((b) => b.id === id) ? gone.get(id) : undefined;
    if (c) all.push(c);
  }
  const who = (id: string) => all.find((c) => c.id === id && !c.hidden && c.pos.x != null && c.pos.y != null && c.pos.scene === view.scene?.id);
  const spot = (id: string): Spot | null => { const c = who(id); return c ? { x: c.pos.x!, y: c.pos.y! } : null; };
  const out: Deed[] = [];
  const deed = (seq: number): Deed => { const d: Deed = { seq, strikes: [], words: [], ...(ring ? { ring } : {}) }; out.push(d); return d; };
  // B5.4: an entry that came twice in one packet is one entry; two blows of one kind have two numbers and stay two
  const twice = new Set<string>(), log = logs.filter((e) => e.seq > top && (e.audience === undefined || e.audience === 'all' || e.kind !== 'check') && !twice.has(`${e.seq}:${e.kind}`) && !!twice.add(`${e.seq}:${e.kind}`)).sort((a, b) => a.seq - b.seq);
  let ring = (log.find((e) => /^spar_/.test(e.kind))?.kind ?? (view.world?.spar ? 'spar_over' : 'spar_started')) !== 'spar_started';     // what stood before the first word of a bout
  /** what has come by itself: no deed of this journal stands before it */
  const alone = (e: LogEntry): Deed => { const x = deed(e.seq); x.facts = [fact(e)]; return x; };
  const doing = ({ kind, id, user, aim, rolls }: Doing): Act => ({ kind, id, user, aim, rolls });
  const fact = (e: LogEntry): Fact => ({ kind: e.kind as Fact['kind'], target: str(e.data.target), ...(typeof e.data.amount === 'number' ? { amount: e.data.amount } : {}), effect: str(e.data.effect), cause: str(e.data.cause), reason: str(e.data.reason) });
  let act: Doing | null = null, cur: Deed | null = null, healed = '', actData: LogEntry['data'] | null = null;
  for (let i = 0; i < log.length; i++) {
    const e = log[i], d = e.data;
    if (e.kind === 'spar_started') ring = true;
    if (e.kind === 'spar_over') ring = false;
    if (e.kind === 'spar_down') {          // nobody has died: but down is down, and with the blow that did it
      if (e.seq >= cut) break;
      const down: Fact = { ...fact(e), kind: 'death', target: str(d.who) };
      if (cur?.facts) cur.facts.push(down); else deed(e.seq).facts = [down];
      act = null; cur = null;
      continue;
    }
    if (e.kind !== 'heal') healed = '';          // the same heal in several entries is one; the next turn's is another
    if (e.kind === 'ability' || e.kind === 'attack' || e.kind === 'item_used') {
      const user = str(d.user ?? d.attacker ?? d.hero), id = str(d.ability ?? d.weapon ?? d.item), next = log[i + 1];
      // B5.3: the server says whether dice decide. No throw in the public log is not a success: it may be hidden or still to come
      const self: Doing = { kind: e.kind === 'item_used' ? 'item' : e.kind, user, aim: str(d.target), way: 'maul', id: id.replace(/^ability\./, ''), origin: id, rolls: true };
      const rolls = typeof d.rolls === 'boolean' ? d.rolls : !next || !GIVES.has(next.kind) || !comesOf(next, self, true);
      const way: Way = e.kind === 'item_used' ? (/healing|food|bandage|cleanser/.test(id) ? 'herbs' : rolls ? 'fire' : 'gold') : wayOf(who(user), id, rolls);
      act = { ...self, way, rolls: rolls || e.kind === 'attack' };
      actData = d;
      cur = null;
      if (rolls || e.kind === 'attack') continue;                     // its dice decide what is to be seen
      if (e.seq >= cut) break;
      cur = deed(e.seq);
      cur.act = doing(act);
      const from = spot(user);
      // a help for the whole party goes to everybody it has reached; one without a named target stays with its owner
      const whole = new Set<string>(), better = new Set<string>();
      for (let k = i + 1; log[k]?.kind === 'heal'; k++) (nothing(log[k]) ? whole : better).add(str(log[k].data.target));
      // B5.4: as soon as the journal names one it has helped, those it does not name are not told of
      const party = act.id === 'envoy.rest_song' ? view.heroes.filter((h) => h.alive && (better.size ? better.has(h.id) : !whole.has(h.id))).map((h) => h.id) : [act.aim || user];
      for (const to of party) {
        const p = spot(to);
        if (p) cur.strikes.push({ seq: e.seq, way, from: to === user ? null : from, to: p, hit: true, crit: false, holy: false, pin: false });
      }
      continue;
    }
    if (e.kind === 'check') {
      if (e.seq >= cut) break;
      cur = null;
      // the page was opened while the dice were in the hand, or a thing was thrown: the roll itself names what strikes
      if (!act && d.kind === 'attack' && str(d.origin)) act = { kind: /^ability\./.test(str(d.origin)) ? 'ability' : /^consumable\.|\.item\./.test(str(d.origin)) ? 'item' : 'attack', user: str(d.actor), aim: str(d.against), way: wayOf(who(str(d.actor)), str(d.origin), true), id: str(d.origin).replace(/^ability\./, ''), origin: str(d.origin), rolls: true };
      if (!act || str(d.actor) !== act.user || d.kind !== 'attack') {
        // B5.4: a thing with a throw of its own (a strong drink, a scroll) is a deed too, and what the throw gave is its fruit
        if (act?.kind === 'item' && d.kind === 'use_item' && str(d.actor) === act.user) { cur = deed(e.seq); cur.act = doing(act); }
        act = null;
        continue;
      }
      const aim = str(d.against) || str(d.on) || act.aim, to = spot(aim);
      cur = deed(e.seq);
      cur.act = doing(act);
      if (to) cur.strikes.push({ seq: e.seq, way: act.way, from: spot(act.user), to, hit: !!d.success, crit: !!d.crit, holy: HOLY.has(act.id), pin: PIN.has(act.id) });
      if (to && !d.success) cur.words.push({ seq: e.seq, at: to, kind: 'miss' });
      act = null;
      continue;
    }
    if (WAIT.has(e.kind)) continue;
    if (nothing(e)) { if (cur) (cur.facts ??= []).push(fact(e)); continue; }
    if (!HARM.has(e.kind)) { if (e.kind !== 'flag') { act = null; cur = null; } continue; }
    const at = spot(str(d.target)), effect = str(d.effect);
    if (e.seq >= cut) break;
    if (!at) { deed(e.seq); continue; }
    // the dice were not for this screen (an unseen foe rolls in secret), but the wound is: it proves the blow, and only then
    if (act && !cur && (e.kind === 'damage' || e.kind === 'debuff_applied') && comesOf(e, act, log[i - 1]?.data === actData)) {
      cur = deed(e.seq);
      cur.act = doing(act);
      cur.strikes.push({ seq: e.seq, way: act.way, from: act.aim === act.user ? null : spot(act.user), to: at, hit: true, crit: false, holy: HOLY.has(act.id), pin: PIN.has(act.id) });
      act = null;
    }
    if (cur) (cur.facts ??= []).push(fact(e));
    // a wound that burns on is a flame of its own on its bearer
    if (e.kind === 'damage' && !cur && /^effect\.burn/.test(str(d.cause))) { alone(e).strikes.push({ seq: e.seq, way: 'flame', from: null, to: at, hit: true, crit: false, holy: false, pin: false }); continue; }
    if (e.kind === 'heal' && !cur && healed !== str(d.target)) { healed = str(d.target); alone(e).strikes.push({ seq: e.seq, way: 'herbs', from: null, to: at, hit: true, crit: false, holy: false, pin: false }); continue; }
    const kind: WordKind | null = e.kind === 'buff_applied' ? 'good' : e.kind === 'debuff_applied' ? 'ill' : e.kind === 'status_resisted' ? 'held' : e.kind === 'status_ended' && d.reason !== 'expired' ? 'gone' : null;
    if (kind && effect) (cur ?? alone(e)).words.push({ seq: e.seq, at, kind, effect, ...(str(d.effect_name) ? { name: str(d.effect_name) } : {}) });
    else if (!cur && (e.kind === 'damage' || e.kind === 'death' || e.kind === 'status_ended')) {
      const last = out.at(-1), same = last?.facts && !last.act && last.facts.every((f) => f.target === str(d.target));
      if (same && e.kind === 'death') last.facts!.push(fact(e));          // the wound and the fall are one
      else alone(e);
    }
  }
  return out;
}

/** After a break in the connection everything missed comes at once: only the last few deeds are played, the rest is in the journal. */
export const MANY = 8;
export const missed = (deeds: Deed[], done: ReadonlySet<number>): Set<number> => new Set(deeds.filter((d) => d.strikes.length > 0 && !done.has(d.seq)).slice(0, -MANY).map((d) => d.seq));

const far = (s: Strike) => (s.from ? Math.hypot(s.to.x - s.from.x, s.to.y - s.from.y) : 0);
const FLIES = new Set<Way>(['arrow', 'knife', 'sparks', 'fire', 'frost', 'seal', 'song', 'mock', 'roar']);
/** When it arrives, ms from its beginning: what flies needs its way, what strikes needs its swing. */
export function arrives(s: Strike): number {
  if (s.way === 'storm') return 170;
  if (FLIES.has(s.way) && s.from) return Math.round(Math.min(460, 170 + far(s) * 42));
  return s.way === 'blade' || s.way === 'maul' || s.way === 'claws' || s.way === 'bash' || s.way === 'sweep' ? 130 : s.way === 'roots' ? 200 : 120;
}
const AFTER: Partial<Record<Way, number>> = { herbs: 1150, song: 1050, gold: 950, ward: 850, cleanse: 1000, feather: 950, fire: 720, flame: 800, frost: 850, seal: 760, roots: 720 };
export const lasts = (s: Strike): number => arrives(s) + (s.hit ? AFTER[s.way] ?? 520 : 420);
