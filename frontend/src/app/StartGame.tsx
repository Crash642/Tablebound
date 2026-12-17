/**
 * `/start` — launch path (§6.1): mode first, then the local catalog of compatible published
 * content, then the lobby (owned by the play screens). Dynamic AI adventures are visible but
 * unavailable with the reason. Drafts never appear here: only published versions.
 */
import { useMemo, useState } from 'react';
import { v2, type LaunchItem } from '../api/v2';
import { useT } from '../i18n';
import { navigate, setQuery, useRoute } from './router';
import { Shell } from './Shell';
import { LoadState, useLoad } from './ui';

// D21: one campaign playthrough — with or without a GM. Playing alone on this PC is a party/device configuration of
// "without a GM" (internally the solo layout), not a separate game in the menu; ?mode=solo keeps old links working.
const MODES = ['gm', 'no_gm', 'solo', 'free_table', 'ai_dynamic'] as const;
const MENU_MODES = ['gm', 'no_gm', 'free_table', 'ai_dynamic'] as const;
type Mode = (typeof MODES)[number];

function fits(item: LaunchItem, mode: Mode): boolean {
  if (mode === 'free_table') return item.kind === 'free_table';
  if (item.kind === 'free_table') return false;
  return !item.modes || item.modes.includes(mode);
}


const RESULT_TONE = { victory: 'ok', neutral: 'ok', defeat: 'offline', never_finished: 'warn' } as const;

export function StartGame() {
  const t = useT();
  const route = useRoute();
  const mode = (MODES as readonly string[]).includes(route.query.get('mode') ?? '') ? (route.query.get('mode') as Mode) : null;
  return (
    <Shell title={t('start.title')} back="/">
      {!mode ? (
        <section className="page-narrow">
          <h2>{t('start.choose_mode')}</h2>
          <div className="mode-grid" role="list">
            {MENU_MODES.map((m) => (
              <button key={m} role="listitem" className="mode-card" disabled={m === 'ai_dynamic'} onClick={() => setQuery('mode', m)} data-testid={`mode-${m}`}>
                <strong>{t(`start.mode.${m}`)}</strong>
                <span className="muted">{t(`start.mode.${m}.hint`)}</span>
              </button>
            ))}
          </div>
        </section>
      ) : (
        <Catalog mode={mode} />
      )}
    </Shell>
  );
}

function Catalog({ mode: chosen }: { mode: Mode }) {
  const t = useT();
  const noGm = chosen === 'no_gm' || chosen === 'solo';
  const mode: Mode = chosen;
  const cat = useLoad((s) => v2.launchCatalog(s), 'catalog');
  const [q, setQ] = useState('');
  const [players, setPlayers] = useState('');
  return (
    <section className="page-narrow">
      <div className="row">
        <button onClick={() => setQuery('mode', null)}>{t('common.back')}</button>
        <h2 className="grow">{t('start.catalog', { mode: t(`start.mode.${noGm ? 'no_gm' : mode}`) })}</h2>
      </div>
      {noGm && (
        <fieldset className="row devices" data-testid="devices">
          <legend>{t('start.devices')}</legend>
          <label><input type="radio" name="devices" checked={chosen === 'no_gm'} onChange={() => setQuery('mode', 'no_gm')} data-testid="devices-phones" /> {t('start.devices.phones')}</label>
          <label><input type="radio" name="devices" checked={chosen === 'solo'} onChange={() => setQuery('mode', 'solo')} data-testid="devices-pc" /> {t('start.devices.pc')}</label>
        </fieldset>
      )}
      <div className="row filters">
        <input type="search" placeholder={t('common.search_name')} value={q} onChange={(e) => setQ(e.target.value)} aria-label={t('common.search_name')} />
        <label>{t('start.players')} <input className="num" type="number" min={1} max={8} value={players} onChange={(e) => setPlayers(e.target.value)} /></label>
      </div>
      <LoadState value={cat} testId="catalog">
        {(items) => <CatalogList items={items} mode={mode} q={q} players={Number(players) || 0} />}
      </LoadState>
    </section>
  );
}

function CatalogList({ items, mode, q, players }: { items: LaunchItem[]; mode: Mode; q: string; players: number }) {
  const t = useT();
  const shown = useMemo(() => items.filter((i) => fits(i, mode)
    && (!q || i.name.toLocaleLowerCase().includes(q.toLocaleLowerCase()))
    && (!players || ((i.players?.min ?? 1) <= players && players <= (i.players?.max ?? 8)))), [items, mode, q, players]);
  if (shown.length === 0) return <p className="muted" data-testid="catalog-empty">{t('start.empty')}</p>;
  return (
    <ul className="catalog" data-testid="catalog-list">
      {shown.map((i) => (
        <li key={`${i.campaign_id}@${i.version}`} className="catalog-item">
          <div className="grow">
            <strong>{i.name}</strong> <span className="pill">v{i.version}</span>
            {i.origin && <span className="pill">{t(`origin.${i.origin}`)}</span>}
            {i.result && i.result !== 'not_started'
              ? <span className={`pill ${RESULT_TONE[i.result]}`} data-testid="catalog-result" data-result={i.result}
                  title={i.results ? t('start.results', { victory: i.results.victory, defeat: i.results.defeat, open: i.results.never_finished }) : undefined}>{t(`start.result.${i.result}`)}</span>
              : i.completion === 'completed' && <span className="pill ok">{t('start.completion.completed')}</span>}
            {i.completion === 'in_progress' && <span className="pill" data-testid="catalog-saved">{t('start.completion.in_progress')}</span>}
            {i.premise && <p className="muted clamp">{i.premise}</p>}
            <div className="muted">
              {t('start.heroes_range', { min: i.players?.min ?? 1, max: i.players?.max ?? 1 })}
              {i.duration && ` · ${t(`campaign.duration.${i.duration}`)}`}
              {i.published_at && ` · ${new Date(i.published_at).toLocaleDateString()}`}
            </div>
          </div>
          <button className="primary" onClick={() => navigate(`/game?campaign=${encodeURIComponent(i.campaign_id)}&version=${i.version}&mode=${mode}`)}
            data-testid="catalog-choose">{t('start.choose')}</button>
        </li>
      ))}
    </ul>
  );
}
