/**
 * B5.4: what a deed of a fight sounds of. Pure: from the deed as the board tells it (strikes.ts) to the phases of the set and their moments.
 * What is begun sounds at once, what lands sounds when the picture lands, a state only when the server has confirmed it.
 */
import type { Act, Deed, Fact } from '../strikes';
import type { CharView, GameView } from '../types';

export interface Beat { code: string; phase: string; /** ms after the beginning of the deed */ at: number; actor: string; /** it has to fall together with the picture */ contact?: boolean; gain?: number }

/** `start`: at once. `flash`: when it arrives, hit or not. `ill`/`good`: a state it has laid on. `healed`, `gone`, `none`: what came of a help. */
interface Row { start?: string[]; hit?: string[]; miss?: string[]; flash?: string[]; back?: string; ill?: string[]; good?: string[]; healed?: string[]; gone?: string[]; none?: string[] }
export const SKILLS: Record<string, Row> = {
  'warrior.power_strike': { start: ['swing'], hit: ['hit'], miss: ['miss'] },
  'warrior.battle_cry': { good: ['buff'] },
  'guardian.shield_bash': { hit: ['hit'], ill: ['shock'], miss: ['miss'] },
  'guardian.stance': { good: ['stance'] },
  'guardian.cover': { good: ['cover'] },
  'paladin.smite': { hit: ['hit'], ill: ['exposed'] },
  'paladin.banish': { hit: ['seal'], ill: ['muted'] },
  'paladin.consecrate': { good: ['buff'] },
  'berserker.rage': { good: ['rage'] },
  'berserker.crush': { start: ['swing'], hit: ['hit'], miss: ['miss'] },
  'berserker.roar': { start: ['shout'], ill: ['fatigue'] },
  'ranger.aimed_shot': { start: ['draw', 'release'], hit: ['hit'], miss: ['miss'] },
  'ranger.pinning_shot': { start: ['release'], hit: ['hit'], ill: ['pin'] },
  'ranger.keen_eye': { good: ['focus'] },
  'wanderer.second_wind': { start: ['inhale'], healed: ['healed'] },
  'wanderer.quick_wits': { good: ['shift'] },
  'wanderer.precise_hit': { start: ['swing'], hit: ['hit'], back: 'back' },
  'mage.fire_bolt': { start: ['launch'], hit: ['hit'], ill: ['burn'] },
  'mage.frost_chains': { start: ['fly'], ill: ['slow'] },
  'mage.lightning': { flash: ['flash'] },
  'healer.prayer': { healed: ['healed'], none: ['zero'] },
  'healer.blessing': { good: ['buff'] },
  'healer.lift_curse': { gone: ['removed'], none: ['empty'] },
  'envoy.inspire': { good: ['ally'] },
  'envoy.mock': { start: ['cast'], ill: ['distracted'] },
  'envoy.rest_song': { start: ['cast'], healed: ['healed'] },
  'scout.flurry': { start: ['release'], hit: ['hit'], miss: ['miss'] },
  'scout.sweep': { start: ['foot'], hit: ['hit'], ill: ['tripped'] },
  'scout.inner_calm': { gone: ['removed'] },
};

type Pair = [code: string, phase: string];
/** A weapon in the hand of a hero, or of an enemy that carries one. */
function arms(id: string): { start: Pair; hit: Pair } {
  if (/staff\.frost/.test(id)) return { start: ['common.ranged', 'frost'], hit: ['common.ranged', 'contact'] };
  if (/staff|wand|grimoire/.test(id)) return { start: ['skill.mage.lightning', 'flash'], hit: ['common.ranged', 'contact'] };
  if (/bow|sling/.test(id)) return { start: ['common.ranged', 'bow'], hit: ['common.ranged', 'contact'] };
  if (/knives|javelin/.test(id)) return { start: ['common.ranged', 'dagger'], hit: ['common.ranged', 'contact'] };
  const kind = /sword/.test(id) ? 'sword' : /axe/.test(id) ? 'axe' : /spear|rapier|dagger/.test(id) ? 'spear' : 'club';
  return { start: ['common.melee', 'swing'], hit: ['common.melee', kind] };
}
const FOES: Record<string, { start: Pair; hit: Pair }> = {
  wolves: { start: ['common.beast', 'wolf'], hit: ['common.beast', 'attack'] },
  wolf: { start: ['common.beast', 'shewolf'], hit: ['common.beast', 'attack'] },
  black: { start: ['common.beast', 'bear'], hit: ['common.beast', 'paw'] },
  black1: { start: ['common.beast', 'bear'], hit: ['common.beast', 'paw'] },
  shade: { start: ['common.shade', 'reveal'], hit: ['common.shade', 'hit'] },
  mara: { start: ['common.shade', 'reveal'], hit: ['common.shade', 'hit'] },
  para: { start: ['skill.mage.fire_bolt', 'launch'], hit: ['skill.mage.fire_bolt', 'hit'] },
  para1: { start: ['skill.mage.fire_bolt', 'launch'], hit: ['skill.mage.fire_bolt', 'hit'] },
  dun: { start: ['common.melee', 'swing'], hit: ['common.melee', 'spear'] },
  dun1: { start: ['common.melee', 'swing'], hit: ['common.melee', 'spear'] },
};
const foe = (c: CharView | undefined) => c?.ref.replace(/^.*enemy\./, '') ?? '';
const BEASTS = new Set(['wolves', 'wolf', 'black', 'black1']);

export function soundsOf(d: Deed, view: GameView, arrive: number, ground: (id: string) => string): Beat[] {
  const all = [...view.heroes, ...view.enemies, ...view.npcs], who = (id: string) => all.find((c) => c.id === id);
  const out: Beat[] = [], a: Act | undefined = d.act, facts = d.facts ?? [], spar = !!view.world?.spar;
  const add = (code: string, phases: string[] | undefined, at: number, actor: string, contact = false) => { for (const phase of phases ?? []) out.push({ code, phase, at, actor, ...(contact ? { contact } : {}) }); };
  const strike = d.strikes.find((s) => s.way !== 'flame'), hit = strike?.hit ?? false, of = (kind: Fact['kind']) => facts.filter((f) => f.kind === kind);
  const own = a && a.kind === 'ability' ? SKILLS[a.id] : undefined;
  let tail = arrive;
  if (a && own) {
    const code = `skill.${a.id}`;
    add(code, own.start, 0, a.user);
    if (a.rolls && strike) {
      add(code, own.flash, arrive, a.user, true);
      if (hit) { add(code, own.hit, arrive, a.user, true); if (own.back) add(code, [own.back], arrive + 190, a.user); }
      else if (own.miss) add(code, own.miss, arrive, a.user);
      else if (!own.start && !own.flash) add('common.miss', ['miss'], arrive, a.user);
    }
    if (of('debuff_applied').length) add(code, own.ill, arrive + 70, a.user);
    if (of('buff_applied').length) add(code, own.good, a.rolls ? arrive + 70 : 0, a.user);
    const healed = of('heal').some((f) => f.amount), gone = of('status_ended').length > 0;
    if (healed) add(code, own.healed, 380, a.user);
    if (gone) add(code, own.gone, 120, a.user);
    if (!healed && !gone) add(code, own.none, 0, a.user);
  } else if (a?.kind === 'attack' && strike) {
    const c = who(a.user), arm = (c?.side === 'enemy' && FOES[foe(c)]) || arms(a.id), dry = spar && c?.side === 'enemy' ? { start: ['common.melee', 'swing'] as Pair, hit: arm.hit } : arm;
    const flash = dry.start[1] === 'flash';
    add(dry.start[0], [dry.start[1]], flash ? arrive : 0, a.user, flash);
    if (hit) { const [code, phase] = spar && dry.hit[0] === 'common.melee' ? ['common.melee', 'practice'] : dry.hit; add(code, [phase], arrive, a.user, true); }
    else add('common.miss', ['miss'], arrive, a.user);
  } else if (a?.kind === 'item') {
    if (/healing_potion|elixir|tonic|antidote|tea|purgative/.test(a.id)) { add('common.drink', ['spent'], 0, a.user); if (of('heal').some((f) => f.amount)) add('common.drink', ['healed'], 720, a.user); }
    else if (a.rolls && strike) { add('skill.mage.fire_bolt', ['launch'], 0, a.user); add(...(hit ? ['skill.mage.fire_bolt', ['hit']] as const : ['common.miss', ['miss']] as const).map((x) => x) as [string, string[]], arrive, a.user, hit); }
    else add('common.gear', [/flask|oil|salve|balm/.test(a.id) ? 'vial' : 'bag'], 0, a.user);
  } else tail = 0;
  // what came of it, or what has come by itself: a wound that burns on, a state that is over
  const down = new Set(of('death').map((f) => f.target));
  for (const f of facts) {
    const c = who(f.target);
    if (f.kind === 'damage' && f.amount) {
      if (!a && /^effect\.(burn|poison|bleed)/.test(f.cause)) add('common.status', ['tick'], 0, f.target);
      if (c?.side === 'hero' && !down.has(f.target)) add('common.hurt', ['damage'], tail + 60, f.target);
    } else if (f.kind === 'death') {
      const g = ground(f.target);
      add('common.fall', [spar ? 'spar' : BEASTS.has(foe(c)) && c?.side === 'enemy' ? 'beast' : g === 'forest' ? 'ground' : g === 'soil' ? 'ground' : g], tail + 170, f.target);
    } else if (f.kind === 'status_ended' && !a && f.reason === 'expired') {
      if (/slow/.test(f.effect)) add('common.status', ['thaw'], 0, f.target);
      else if (/root|stun|silence|daze/.test(f.effect)) add('common.status', ['released'], 0, f.target);
    }
  }
  return out;
}
