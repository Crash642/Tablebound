import { useEffect, useState } from 'react';
import { mediaObjectUrl } from './api';
import type { GameView } from './types';
import signal from './spoonArt/signal.svg';
import mirror from './spoonArt/mirror.svg';
import breakfast from './spoonArt/breakfast.svg';
import shoe from './spoonArt/shoe.svg';
import flight from './spoonArt/flight.svg';
import lid from './spoonArt/lid.svg';
import light from './spoonArt/light.svg';
import oath from './spoonArt/oath.svg';
import release from './spoonArt/release.svg';
import sluice from './spoonArt/sluice.svg';

const portraits: Record<string, string> = {
  Катруся: 'cat', Фёдор: 'fed', Герой: 'hero', Ланцюжиха: 'mother', Явдоха: 'yav',
  Леший: 'grove', Водяной: 'river', Горпина: 'hor', Остап: 'ost', Параска: 'para',
  Домовой: 'imp', Чёрный: 'bear', 'Вторая торговка': 'trade2', 'Первая торговка': 'trade1',
  Дунька: 'dun', Бес: 'devil',
};
const stills: Record<string, string> = {
  c1l33gather: 'dish', c2l33evening: 'event_house', c3l33air: 'salve',
  c4l33root: 'leaves', c4l33reach: 'fire', c5l33hide: 'blades', c5l33hold: 'pan',
  c6l33rule: 'event_hill', c6l33hunt: 'event_hill', c6l33sharp: 'dish', c6l33pin: 'needle',
  c8l33bell: 'pan', c8l33send: 'pan', c9l33bagel: 'n33shoe', c2l33arrive: 'dish',
  c8l33chain: 'knot', c8l33shade: 'chain', c8l33exit: 'loose', c9l33stay: 'event_home',
  c9l33leave: 'event_road', c9l33live: 'mother',
  c1l0015: 'event_fair', c2l0137: 'event_house', c3l0345: 'event_below', c4l0461: 'event_wood',
  c5l0675: 'event_slope', c6l0839: 'event_hill', c7l1109: 'event_court', c8l1311: 'event_mill',
  c8l1365: 'wolf', c8l1367: 'mother', c9l1625: 'wolf', c9l1627: 'mother',
  c6l1017: 'dish', c6l1019: 'mother', c6l1025: 'cat', c8l1515: 'knot', c8l1545: 'loose',
};
const moving: Record<string, string> = {
  c5l33loss: signal, c6l33shoe: shoe, c6l33false: shoe, c6l33rim: mirror,
  c6l33show: oath, c9l33stay: breakfast,
  c2l0323: light, c3l0395: lid, c3l0439: flight, c6l1011: oath, c6l1023: oath,
  c6l1027: oath, c8l1505: sluice, c8l1543: release,
};

export function SpoonPicture({ view, audio, speaker, icon }: {
  view: GameView; audio?: string | null; speaker?: string; icon?: string | null;
}) {
  const line = audio?.startsWith('sp.v.') ? audio.slice(5) : '';
  const edition = view.scene?.map.endsWith('.n33');
  const cast = edition && speaker === 'Явдоха' ? 'n33yav'
    : edition && speaker === 'Первая торговка' ? 'n33trade1' : speaker && portraits[speaker];
  const art = line === 'c9l1557' || line === 'c9l33hand' ? 'event_' + view.scene?.score
    : stills[line] ?? (line ? cast : undefined);
  const id = art ? 'sp.art.' + art : icon?.startsWith('sp.art.') ? icon : '';
  const [pic, setPic] = useState<{ id: string; url: string }>();
  useEffect(() => {
    if (!id || moving[line]) return;
    let live = true;
    void mediaObjectUrl(id).then((url) => { if (live && url) setPic({ id, url }); });
    return () => { live = false; };
  }, [id, line]);
  const src = moving[line] || (pic?.id === id && pic.url);
  if (!src) return null;
  return <img data-testid="spoon-picture" src={src} alt="" style={{
    display: 'block', objectFit: 'contain', width: '100%', height: art?.startsWith('event_') ? 'min(21vh, 160px)' : 'min(15vh, 110px)',
    margin: '5px auto', pointerEvents: 'none',
  }} />;
}
