import { useEffect, useState } from 'react';
import { mediaObjectUrl } from './api';
import type { GameView } from './types';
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
  c1l0015: 'event_fair', c2l0137: 'event_house', c3l0345: 'event_below', c4l0461: 'event_wood',
  c5l0675: 'event_slope', c6l0839: 'event_hill', c7l1109: 'event_court', c8l1311: 'event_mill',
  c8l1365: 'wolf', c8l1367: 'mother', c9l1625: 'wolf', c9l1627: 'mother',
  c6l1017: 'dish', c6l1019: 'mother', c6l1025: 'cat', c8l1515: 'knot', c8l1545: 'loose',
};
const moving: Record<string, string> = {
  c2l0323: light, c3l0395: lid, c3l0439: flight, c6l1011: oath, c6l1023: oath,
  c6l1027: oath, c8l1505: sluice, c8l1543: release,
};

export function SpoonPicture({ view, audio, speaker, icon }: {
  view: GameView; audio?: string | null; speaker?: string; icon?: string | null;
}) {
  const line = audio?.startsWith('sp.v.') ? audio.slice(5) : '';
  const art = line === 'c9l1557' ? 'event_' + view.scene?.score
    : stills[line] ?? (line && speaker ? portraits[speaker] : undefined);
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
