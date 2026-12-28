/** B4: what the panel of the tests (`/b4`) hears of the screens of this browser, and what it asks of them. Never shown on a
 * game screen: the table carries no service words. */
import type { SceneHost, SceneReport } from './host';
import { ask, type Asked } from './probe';

export type Said = { type: 'report'; id: string; where: string; at: number; url: string; report: SceneReport } | { type: 'gone'; id: string } | { type: 'ask'; set: Asked } | { type: 'hello' };
export const CHANNEL = 'tb-b4-panel';

export function tellPanel(host: SceneHost, where: string): () => void {
  if (typeof BroadcastChannel === 'undefined') return () => undefined;
  const line = new BroadcastChannel(CHANNEL), id = `${where}-${Math.random().toString(36).slice(2, 7)}`;
  let last = '';
  const say = (always = false) => {
    const report = host.report(), text = JSON.stringify(report);
    if (!always && text === last) return;
    last = text;
    line.postMessage({ type: 'report', id, where, at: Date.now(), url: location.pathname, report } satisfies Said);
  };
  line.onmessage = (e: MessageEvent<Said>) => {
    if (e.data.type === 'ask') ask(e.data.set);
    if (e.data.type === 'ask' || e.data.type === 'hello') say(true);
  };
  const t = window.setInterval(say, 500);
  say(true);
  return () => {
    window.clearInterval(t);
    line.postMessage({ type: 'gone', id } satisfies Said);
    line.close();
  };
}
