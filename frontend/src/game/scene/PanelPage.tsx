/**
 * `/b4` — the panel of the tests: what every screen of this browser has started and how often, how even its frames are, and
 * a few requests to the probes. It is a window of its own: nothing of it is shown on the table or in the game.
 */
import { useEffect, useRef, useState } from 'react';
import { useT } from '../../i18n';
import { setSceneOn, useSceneOn } from './flag';
import type { Asked } from './probe';
import { CHANNEL, type Said } from './report';

type Screen = Extract<Said, { type: 'report' }>;

export function p95(gaps: number[]): number {
  return gaps.length ? [...gaps].sort((a, b) => a - b)[Math.min(gaps.length - 1, Math.floor(gaps.length * .95))] : 0;
}

const clock = (at: number) => { const d = new Date(at); return `${d.toLocaleTimeString()}.${String(d.getMilliseconds()).padStart(3, '0')}`; };

export default function PanelPage() {
  const t = useT(), on = useSceneOn(true), line = useRef<BroadcastChannel | null>(null);
  const [screens, setScreens] = useState<Record<string, Screen>>({});
  const [set, setSet] = useState<Asked>({ marks: '', fail: false, cover: false });
  useEffect(() => {
    const c = new BroadcastChannel(CHANNEL);
    line.current = c;
    c.onmessage = (e: MessageEvent<Said>) => {
      const m = e.data;
      if (m.type === 'report') setScreens((s) => ({ ...s, [m.id]: m }));
      if (m.type === 'gone') setScreens(({ [m.id]: _, ...rest }) => rest);
    };
    c.postMessage({ type: 'hello' } satisfies Said);
    return () => c.close();
  }, []);
  useEffect(() => { document.title = t('b4.title'); }, [t]);
  const ask = (more: Asked) => {
    if (!more.lose) setSet((s) => ({ ...s, ...more }));
    line.current?.postMessage({ type: 'ask', set: more } satisfies Said);
  };
  const button = (label: string, more: Asked, pressed: boolean, id: string) => <button aria-pressed={pressed} className={pressed ? 'primary' : ''} onClick={() => ask(more)} data-testid={id}>{label}</button>;
  return (
    <main style={{ padding: 20, overflow: 'auto', height: '100vh', boxSizing: 'border-box' }} data-testid="b4-panel">
      <h1>{t('b4.head')}</h1>
      <p>{t('b4.about')}</p>
      <div className="row" style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
        <button className={on ? 'primary' : ''} aria-pressed={on} onClick={() => setSceneOn(!on)} data-testid="b4-flag">{t(on ? 'b4.on' : 'b4.off')}</button>
        {button(t('b4.marks_2d'), { marks: set.marks === '2d' ? '' : '2d' }, set.marks === '2d', 'b4-marks-2d')}
        {button(t('b4.marks_gl'), { marks: set.marks === 'gl' ? '' : 'gl' }, set.marks === 'gl', 'b4-marks-gl')}
        {button(t('b4.cover'), { cover: !set.cover }, !!set.cover, 'b4-cover')}
        {button(t('b4.fail'), { fail: !set.fail }, !!set.fail, 'b4-fail')}
        <button onClick={() => ask({ lose: true })} data-testid="b4-lose">{t('b4.lose')}</button>
      </div>
      {!Object.keys(screens).length && <p>{t('b4.none')}</p>}
      {Object.values(screens).sort((a, b) => a.id.localeCompare(b.id)).map(({ id, where, report: r }) => {
        const slow = p95(r.gaps), mean = r.gaps.reduce((a, b) => a + b, 0) / (r.gaps.length || 1);
        return (
          <section key={id} data-testid={`b4-screen-${where}`} style={{ marginTop: 16, borderTop: '1px solid #555', paddingTop: 8 }}>
            <h2>{t(`b4.where.${where}`)}: {r.scene ?? t('b4.no_map')}</h2>
            <p>{[t('b4.counts', { layers: r.layers, opened: r.opened, paints: r.paints }),
              r.gaps.length > 0 && t('b4.rate', { fps: (1000 / mean).toFixed(0), p95: slow.toFixed(1) }),
              r.surface && t('b4.surface', { w: r.surface.w, h: r.surface.h, cell: r.surface.cell.toFixed(1) }),
              r.loading > 0 && t('b4.loading', { n: r.loading }),
              r.lost > 0 && t('b4.lost', { n: r.lost })].filter(Boolean).join(' ')}</p>
            {r.broken.length > 0 && <p style={{ color: '#ff9b8f' }}>{t('b4.broken', { list: r.broken.slice(-3).join('; ') })}</p>}
            {r.missed.length > 0 && <p>{t('b4.missed', { list: r.missed.join(', ') })}</p>}
            {r.unknown.length > 0 && <p>{t('b4.unknown', { list: r.unknown.join(', ') })}</p>}
            <table style={{ borderSpacing: '14px 4px' }}><thead><tr><th>{t('b4.col.n')}</th><th>{t('b4.col.at')}</th><th>{t('b4.col.fx')}</th><th>{t('b4.col.params')}</th><th>{t('b4.col.channel')}</th><th>play</th></tr></thead>
              <tbody>{r.fired.slice(-12).reverse().map((f) => (
                <tr key={f.play + f.id} data-testid="b4-fired" style={f.n > 1 ? { color: '#ff9b8f' } : undefined}>
                  <td>{f.n}</td><td>{clock(f.at)}</td><td>{f.fx}</td><td>{JSON.stringify(f.params)}</td><td>{t(f.channel === 'pause' ? 'b4.pause' : 'b4.dialogue')}</td><td>{f.play}</td>
                </tr>))}</tbody></table>
          </section>
        );
      })}
    </main>
  );
}
