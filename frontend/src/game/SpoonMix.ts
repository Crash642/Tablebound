import type { GameView } from './types';

// Each new recording has its own media ID. Staging follows the line across takes.
export function spoonLine(audio: unknown): string {
  return typeof audio === 'string' && audio.startsWith('sp.v.') ? audio.slice(5).replace(/-r[a-f0-9]{7}$/, '') : '';
}

type Mix = [string | undefined, string | undefined, string | undefined];

const cues: Record<string, string> = {
  c5l33loss: 'n33warning', c6l33rim: 'n33reflection', c6l1027: 'n33seventh',
  c8l33send: 'n33answer',
  c6l33show: 'n33seventh', c3l33gift: 'n33unlock', c8l33rope: 'n33unlock', c8l1505: 'wheel',
};

/** A versioned map keeps the first edition's mixer and its saved scenes intact. */
export function spoonMix(view: GameView | null | undefined, key: string,
                         music?: string, bed?: string, cue?: string): Mix {
  const scene = view?.scene;
  if (!scene?.map.endsWith('.n33') || !music) return [music, bed, cue];
  const heard = (id: string) => view?.logs?.some(entry => spoonLine(entry.data.audio) === id);
  const headingHome = view?.quests?.some(q => q.id === 'sp.q.return' && q.status === 'active');
  const ceremony = scene.id === 'hill' && ((scene.score as string) === 'ritual' || heard('c6l1011')
    || /^c6l(10|11|33(?:rim|cost|stop|father|why|bargain|needle))/.test(key));
  if (!view?.combat) {
    if (scene.id === 'slope' && music !== 'alarm') music = 'n33patrol';
    if (scene.id === 'hill' && (music !== 'alarm' || ceremony)) music = ceremony ? 'n33ritual' : 'n33reel';
    if (scene.id === 'mill' && (headingHome || (scene.score as string) === 'quiet')) music = undefined;
  }
  if (scene.id === 'hill') bed = ceremony ? undefined : 'n33skirts';
  if (scene.id === 'mill' && ((scene.score as string) === 'turning' || key === 'c8l33turn'
    || view?.names?.['sp.npc.c8.gate']?.icon === 'sp.art.turning' || heard('c8l33turn'))) {
    if (music === 'turning') music = 'mill';
    bed = 'n33turning';
  }
  return [music, bed, cues[key] ?? cue];
}
