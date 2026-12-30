/** Made by `tools/scene/witches_d10.py`: do not edit. */
import { draw as awake } from './awake.mjs';
import { draw as court } from './court.mjs';
import { draw as dawn } from './dawn.mjs';
import { draw as direct } from './direct.mjs';
import { draw as door } from './door.mjs';
import { draw as fair } from './fair.mjs';
import { draw as first } from './first.mjs';
import { draw as kat } from './kat.mjs';
import { draw as ritual } from './ritual.mjs';
import { draw as sky } from './sky.mjs';
import { draw as via } from './via.mjs';

export interface DrawFrame { variant: string; ageMs: number; nowMs: number; still: boolean; assets: Readonly<Record<string, CanvasImageSource>>; visibleIds?: readonly string[]; detail?: string; staticPose?: boolean; control?: boolean; spent?: number; grass?: boolean; heroCells?: readonly (readonly [number, number])[] }
/** What a module may say of the moment it has drawn: points of the field. */
export interface Drawn { threadAnchor?: readonly number[]; rimCenter?: readonly number[]; arm?: Readonly<Record<string, readonly number[]>> }
export type Draw = (ctx: CanvasRenderingContext2D, frame: DrawFrame) => unknown;
export interface Show { draw: Draw; size: number[]; anchor: number[]; ms: number; assets: string[] }
export interface Slot extends Show { variants: Record<string, Partial<Show>> }
export const REVISION: string | null = "D10.2.2.3";
export const MANIFEST: string | null = "03828ef54acfd8d634388ebd25a321c6f5769c4c805cac751a12950d931ca4a1";
/** 2 = from D10.2 on: a pose to stand still in, the blow by the open ids, the points of the thread. */
export const CONTRACT: 1 | 2 = 2;
/** The foregrounds a module draws on their own when `detail` names them. */
export const DETAILS: readonly string[] = ["knock"];
/** The ritual lays a support of its own under the heroes who stand at the pot (`heroCells`). */
export const FOOTING: boolean = true;
export const SLOTS: Readonly<Record<string, Slot>> = {
  'court.fedor': { draw: court, size: [1568, 1120], anchor: [616, 728], ms: 4200, assets: ["art/rooms_Lbare.webp", "art/rooms_sabre.webp"], variants: { 'dark': {}, 'halt': { ms: 0 }, 'halt-dark': { ms: 0 } } },
  'dawn.cast': { draw: dawn, size: [1568, 1120], anchor: [784, 560], ms: 2700, assets: ["art/d8_mother.webp", "art/rooms_gate.webp", "art/rooms_plank.webp", "art/rooms_cup.webp", "art/rooms_bootFixed.webp", "art/rooms_Lkat.webp", "art/rooms_oneFed.webp", "art/rooms_fed.webp", "art/rooms_sew.webp", "art/rooms_cloth.webp", "art/rooms_necklace.webp", "art/rooms_grasp.webp", "art/rooms_sit.webp", "art/rooms_ser.webp", "art/rooms_curled.webp", "art/rooms_caustic.webp", "art/rooms_millDoor.webp", "art/rooms_palm.webp"], variants: { 'fin1.0': {}, 'fin1.0.ser': {}, 'fin1.1': {}, 'fin1.1.ser': {}, 'fin1.2': {}, 'fin1.2.ser': {}, 'fin1.3': {}, 'fin1.3.ser': {}, 'fin1.4': {}, 'fin1.4.ser': {}, 'fin10.0': {}, 'fin10.0.ser': {}, 'fin10.1': {}, 'fin10.2': {}, 'fin10.3': {}, 'fin10.4': {}, 'fin10.5': {}, 'fin10.5.ser': {}, 'fin2.0': {}, 'fin2.0.ser': {}, 'fin2.1': {}, 'fin2.1.ser': {}, 'fin2.2': {}, 'fin2.2.ser': {}, 'fin2.3': {}, 'fin2.3.ser': {}, 'fin3.0': {}, 'fin3.0.ser': {}, 'fin3.1': {}, 'fin3.1.ser': {}, 'fin3.2': {}, 'fin3.2.ser': {}, 'fin4.0': {}, 'fin4.0.ser': {}, 'fin4.1': {}, 'fin4.1.ser': {}, 'fin4.2': {}, 'fin4.2.ser': {}, 'fin4.3': {}, 'fin4.3.ser': {}, 'fin5.0': {}, 'fin5.0.ser': {}, 'fin5.1': {}, 'fin5.1.ser': {}, 'fin5.2': {}, 'fin5.2.ser': {}, 'fin5.3': {}, 'fin5.3.ser': {}, 'fin6a.0': {}, 'fin6a.0.ser': {}, 'fin6a.1': {}, 'fin6a.1.ser': {}, 'fin6a.2': {}, 'fin6a.2.mom': {}, 'fin6a.2.ser': {}, 'fin6a.3': {}, 'fin6a.3.mom': {}, 'fin6a.3.ser': {}, 'fin6a.4': {}, 'fin6a.4.mom': {}, 'fin6a.4.ser': {}, 'fin6a.5': {}, 'fin6a.5.mom': {}, 'fin6a.5.ser': {}, 'fin6b.0': {}, 'fin6b.0.ser': {}, 'fin6b.1': {}, 'fin6b.1.ser': {}, 'fin6b.2': {}, 'fin6b.2.ser': {}, 'fin6b.3': {}, 'fin6b.3.ser': {}, 'fin7.0': {}, 'fin7.0.ser': {}, 'fin7.1': {}, 'fin7.2': {}, 'fin8.0': {}, 'fin8.0.ser': {}, 'fin8.1': {}, 'fin8.1.ser': {}, 'fin8.2': {}, 'fin8.2.ser': {}, 'fin8.3': {}, 'fin8.3.ser': {}, 'fin9.0': {}, 'fin9.0.ser': {}, 'fin9.1': {}, 'fin9.2': {}, 'fin9.3': {}, 'missing.0': { ms: 5900 }, 'missing.0.fed': { ms: 5900 }, 'missing.0.ser': { ms: 5900 } } },
  'fair.sunset': { draw: fair, size: [1568, 1120], anchor: [784, 560], ms: 2650, assets: ["art/rooms_LlooseFed.webp", "art/rooms_LstepKat.webp", "art/rooms_Lgate.webp", "art/rooms_Lshop.webp", "art/rooms_Lplank.webp", "art/rooms_Lcossack.webp", "art/rooms_Lrubaka.webp", "art/rooms_Lleaf.webp", "art/rooms_gate.webp", "art/rooms_cup.webp", "art/rooms_barrel.webp", "art/rooms_lamp.webp", "art/rooms_whistle.webp", "art/rooms_bootSolo.webp", "art/rooms_ser.webp", "art/rooms_curled.webp", "art/rooms_grasp.webp", "art/d8_mother.webp", "art/d8_worried.webp", "art/new_blossom.webp", "art/d8_sedge.webp", "art/new_apples.webp", "art/new_branch.webp", "art/new_breadDish.webp", "art/new_calm.webp", "art/new_carryBench.webp", "art/new_clothRed.webp", "art/new_eve.webp", "art/new_feast.webp", "art/new_feastTable.webp", "art/new_fed.webp", "art/new_fiddle.webp", "art/new_guestBlue.webp", "art/new_guestRed.webp", "art/new_helper.webp", "art/new_holdDoor.webp", "art/new_horp.webp", "art/new_kindling.webp", "art/new_lamplight.webp", "art/new_lute.webp", "art/new_Lyav.webp", "art/new_match.webp", "art/new_noon.webp", "art/new_ostap.webp", "art/new_pair.webp", "art/new_pledge.webp", "art/new_produce.webp", "art/new_rolls.webp", "art/new_taras.webp"], variants: { 'clean': {}, 'mask': {} } },
  'hill.kat': { draw: kat, size: [528, 240], anchor: [320, 216], ms: 0, assets: ["art/d8_Lkat.webp"], variants: { 'spent0': {}, 'spent1': {}, 'spent2': {}, 'spent3': {}, 'spent4': {}, 'spent5': {}, 'spent6': {} } },
  'hill.ritual': { draw: ritual, size: [1568, 1120], anchor: [840, 504], ms: 1310, assets: ["art/d8_sedge.webp", "art/d8_sacred.webp", "art/d8_trace.webp", "art/d8_clothRed.webp", "art/d8_worried.webp", "art/d8_mother.webp", "art/d8_bindRite.webp", "art/d8_huntRite.webp", "art/d8_spinRite.webp", "art/d8_reckon.webp", "art/d8_match.webp", "art/d8_Lbucket.webp", "art/d8_Lkat.webp", "art/field_pewter.webp", "art/field_yav.webp"], variants: { 'strike1': {}, 'strike2': {}, 'strike3': {}, 'strike4': {}, 'strike5': {}, 'strike6': {}, 'strike7': {} } },
  'house.awake': { draw: awake, size: [1568, 1120], anchor: [784, 560], ms: 0, assets: [], variants: {} },
  'house.sparks': { draw: sky, size: [1568, 1120], anchor: [784, 560], ms: 2590, assets: ["art/roof.webp"], variants: {} },
  'mill.door': { draw: door, size: [1568, 1120], anchor: [784, 560], ms: 4200, assets: ["art/field9_keyring.webp", "art/field9_keys.webp", "art/field9_ward.webp", "art/field9_katAir.webp", "art/field9_fedAir.webp", "art/field9_fedEase.webp", "art/field9_caustic.webp", "art/rooms_Lgate.webp", "art/rooms_grasp.webp", "art/rooms_offer.webp", "art/forge_bolt.webp", "art/forge_iron.webp", "art/forge_staple.webp", "art/forge_timber.webp", "art/forge_turn.webp"], variants: {} },
  'mill.keys.direct': { draw: direct, size: [1568, 1120], anchor: [784, 560], ms: 3900, assets: ["art/field9_keyring.webp", "art/field9_keys.webp", "art/field9_ward.webp", "art/field9_katAir.webp", "art/field9_fedAir.webp", "art/field9_fedEase.webp", "art/field9_caustic.webp", "art/rooms_Lgate.webp", "art/rooms_grasp.webp", "art/rooms_offer.webp"], variants: {} },
  'mill.keys.first': { draw: first, size: [1568, 1120], anchor: [784, 560], ms: 4500, assets: ["art/field9_keyring.webp", "art/field9_keys.webp", "art/field9_ward.webp", "art/field9_katAir.webp", "art/field9_fedAir.webp", "art/field9_fedEase.webp", "art/field9_caustic.webp", "art/rooms_Lgate.webp", "art/rooms_grasp.webp", "art/rooms_offer.webp"], variants: {} },
  'mill.keys.via': { draw: via, size: [1568, 1120], anchor: [784, 560], ms: 5600, assets: ["art/field9_keyring.webp", "art/field9_keys.webp", "art/field9_ward.webp", "art/field9_katAir.webp", "art/field9_fedAir.webp", "art/field9_fedEase.webp", "art/field9_caustic.webp", "art/rooms_Lgate.webp", "art/rooms_grasp.webp", "art/rooms_offer.webp"], variants: {} },
};
const FILES = import.meta.glob('./**/*.{webp,png,jpg,jpeg}', { query: '?url', import: 'default', eager: true }) as Record<string, string>;
export const fileOf = (asset: string): string => FILES[`./${asset}`] ?? '';
