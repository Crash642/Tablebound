/**
 * «Точки и наполнение» (D4 v3): the selected scene's board (read-only here: a click selects), «❧ Новая сюжетная
 * точка» / «✧ Новый механический триггер» open the scene instance editor with that tool, the list of story points
 * and mechanical triggers, the random filling of the unpinned layer (refused atomically, or explicitly partial) and
 * the event pools of the scene and of the whole campaign. The library map is never changed.
 */
import { useState } from 'react';
import type { Cell, EventPool, Scene } from '../../api/types';
import { v2 } from '../../api/v2';
import { describeError } from '../../app/ui';
import { useT } from '../../i18n';
import { NumberField, RefList } from '../forms/fields';
import { coord, FillDialog, GENERATED, inRect, type FillOutcome } from '../maps/board';
import { Empty, Field, showToast } from '../ui';
import { useWorkspace, type Workspace } from './CampaignWorkspace';
import { SceneBoard, SceneChooser } from './parts';

export function PointsTab() {
  const t = useT();
  const ws = useWorkspace();
  const s = ws.scene;
  if (!s) return <Empty>{t('d4.camp.maps_first')}</Empty>;
  return <ScenePoints s={s} key={s.id} />;
}

/** Run the campaign scene filling on the current draft; a refusal leaves the draft untouched. */
export async function runSceneFill(ws: Workspace, s: Scene, seed: number, requests: Parameters<typeof v2.campaigns.fillScene>[4], partial: boolean, t: (k: string, p?: Record<string, string | number>) => string): Promise<FillOutcome> {
  try {
    const r = await v2.campaigns.fillScene(ws.id, s.id, ws.c, seed, requests, { allowPartial: partial });
    const problems = r.issues.filter((i) => i.level !== 'ok' && i.code !== 'fill_not_applied').map((i) => ({ code: i.code, message: i.text || i.message, group: '' }));
    if (r.ok) {
      const next = r.campaign.scenes?.find((x) => x.id === s.id);
      if (next) ws.update((c) => ({ ...c, scenes: (c.scenes ?? []).map((x) => (x.id === s.id ? next : x)) }));
      showToast(t('ws.map.fill.placed', { n: r.placed.length }));
    }
    return { ok: r.ok, problems, placed: r.placed.length, requested: r.requested, placeable: r.placeable, reroll_seed: r.reroll_seed };
  } catch (e) {
    return { ok: false, problems: [{ code: 'error', message: describeError(e), group: '' }], placed: 0, requested: 0, placeable: 0, reroll_seed: null };
  }
}

export async function clearSceneFill(ws: Workspace, s: Scene, t: (k: string) => string): Promise<void> {
  try {
    const r = await v2.campaigns.fillScene(ws.id, s.id, ws.c, 1, [], { clear: true });
    const next = r.campaign.scenes?.find((x) => x.id === s.id);
    if (next) ws.update((c) => ({ ...c, scenes: (c.scenes ?? []).map((x) => (x.id === s.id ? next : x)) }));
    showToast(t('ws.map.fill.cleared'));
  } catch (e) {
    showToast(describeError(e), 'err');
  }
}

function ScenePoints({ s }: { s: Scene }) {
  const t = useT();
  const ws = useWorkspace();
  const map = ws.mapOf(s);
  const [sel, setSel] = useState<Cell | null>(null);
  const [fill, setFill] = useState(false);
  const points = s.narrative ?? [];
  const triggers = s.triggers ?? [];
  const focused = sel ? points.filter((n) => (n.area ?? []).some((q) => inRect(sel, q))).map((n) => n.id) : [];
  const generated = (s.placements ?? []).filter((p) => GENERATED.test(p.id)).length;
  const grid = !!map?.grid;
  return (
    <div className="split">
      <div className="stack">
        <div className="card stack">
          <div className="row between">
            <h2>{t('d4.camp.points_title')}</h2>
            <button className="primary" onClick={() => ws.openSceneMap(s.id)} disabled={!map} data-testid="open-scene-map">{t('d4.camp.open_map_editor')}</button>
          </div>
          <SceneChooser testId="fill-scene" />
          <div className="row wrap">
            <button className="primary" disabled={!grid} onClick={() => ws.openSceneMap(s.id, { tool: 'narration' })} data-testid="new-story-point">❧ {t('d4.camp.new_story_point')}</button>
            <button disabled={!map} onClick={() => ws.openSceneMap(s.id, { tool: grid ? 'trigger' : undefined })} data-testid="new-trigger">✧ {t('d4.camp.new_trigger')}</button>
          </div>
          <p className="caption">{t('d4.camp.points_hint')}</p>
        </div>
        <SceneBoard s={s} selected={sel} onCell={setSel} caption={t('d4.camp.points_board_hint')} />
        <div className="card stack" data-testid="scene-events">
          <h3>{t('campaign.scene_events')}</h3>
          <PoolEditor pool={s.event_pool ?? null} defaultId={`${s.id}_pool`}
            onChange={(p) => ws.update((c) => ({ ...c, scenes: (c.scenes ?? []).map((x) => (x.id === s.id ? { ...x, event_pool: p } : x)) }))}
            onCreate={() => void ws.createEntity('event', `event:${s.id}`)} />
        </div>
        <div className="card stack" data-testid="global-events">
          <h3>{t('campaign.global_events')}</h3>
          <PoolEditor pool={ws.c.global_events ?? null} defaultId="global"
            onChange={(p) => ws.update((c) => ({ ...c, global_events: p }))} onCreate={() => void ws.createEntity('event', 'event:global')} />
        </div>
      </div>
      <div className="card stack sticky" data-testid="points-side">
        <h3>{t('d4.camp.story_points_n', { n: points.length })}</h3>
        {points.length === 0 && <p className="caption">{t('d4.camp.no_story_points')}</p>}
        {points.map((n) => {
          const text = ws.c.texts?.[n.text_id] ?? '';
          return (
            <div key={n.id} className={`list-row${focused.includes(n.id) ? ' active' : ''}`} data-testid="narrative">
              <div className="grow" style={{ minWidth: 0 }}>
                <strong>{n.name || t('d4.map.sp.untitled')}</strong>
                <div className="caption">❧ {n.area?.[0] ? coord(n.area[0]) : t('campaign.on_entry')}</div>
                {text ? <div className="caption" style={{ fontSize: 12 }}>{text.slice(0, 90)}</div> : <div className="caption warn-text" style={{ fontSize: 12 }}>{t('campaign.point_no_text')}</div>}
              </div>
              <button className="small" onClick={() => ws.openSceneMap(s.id, { point: n.id })} data-testid="point-edit">{t('d4.camp.edit')}</button>
            </div>
          );
        })}
        <div className="line" />
        <h3>{t('d4.camp.triggers')}</h3>
        {triggers.length === 0 && <p className="caption">{t('d4.camp.no_triggers')}</p>}
        {triggers.map((tr) => (
          <div key={tr.id} className="list-row" data-testid="trigger-row">
            <div className="grow">
              <strong>{tr.id}</strong>
              <div className="caption">✧ {t(`enum.trigger_source.${tr.source}`)}{tr.area?.[0] ? ` · ${coord(tr.area[0])}` : ''}</div>
            </div>
            <button className="small" onClick={() => ws.openTab('links', s.id)} data-testid="trigger-edit">{t('d4.camp.edit')}</button>
          </div>
        ))}
        <div className="line" />
        <h3>{t('d4.camp.fill_title')}</h3>
        <div className="caption" data-testid="fill-counts">{t('d4.camp.fill_counts', { objects: (map?.objects ?? []).length + (s.placements ?? []).length, generated, events: (s.event_pool?.events ?? []).length })}</div>
        <button disabled={!grid} onClick={() => setFill(true)} data-testid="fill-open">{t('ws.map.tool.random')}</button>
        <button className="small" disabled={!grid || !generated} onClick={() => void clearSceneFill(ws, s, t)} data-testid="scene-fill-clear">{t('ws.map.tool.clear')}</button>
        <button className="primary" disabled={!map} onClick={() => ws.openSceneMap(s.id)} data-testid="points-open-map">{t('d4.camp.instance_editor')}</button>
      </div>
      {fill && map && (
        <FillDialog regions={map.regions ?? []} onClose={() => setFill(false)} onRun={(seed, requests, partial) => runSceneFill(ws, s, seed, requests, partial, t)} />
      )}
    </div>
  );
}

export function PoolEditor({ pool, defaultId, onChange, onCreate }: { pool: EventPool | null; defaultId: string; onChange: (p: EventPool | null) => void; onCreate: () => void }) {
  const t = useT();
  if (!pool) {
    return (
      <div className="row wrap">
        <button onClick={() => onChange({ id: defaultId, events: [], groups: [], size: 0, frequency: 'round' })} data-testid="add-pool">+ {t('d4.camp.add_pool')}</button>
        <button className="small" onClick={onCreate}>+ {t('campaign.create_missing_event')}</button>
      </div>
    );
  }
  return (
    <div className="stack" data-testid="pool">
      <Field label={t('campaign.pool_events')}><RefList kinds={['event']} value={pool.events} onChange={(v) => onChange({ ...pool, events: v })} /></Field>
      <Field label={t('campaign.pool_groups')}><RefList kinds={['group']} purpose="event_pool" value={pool.groups} onChange={(v) => onChange({ ...pool, groups: v })} /></Field>
      <div className="grid">
        <Field label={t('campaign.pool_size')}><NumberField value={pool.size ?? 0} min={0} max={200} onChange={(n) => onChange({ ...pool, size: n })} /></Field>
        <Field label={t('campaign.pool_frequency')}>
          <select value={pool.frequency ?? 'round'} onChange={(e) => onChange({ ...pool, frequency: e.target.value as EventPool['frequency'] })}>
            <option value="round">{t('campaign.freq.round')}</option>
            <option value="turn">{t('campaign.freq.turn')}</option>
          </select>
        </Field>
      </div>
      <div className="row wrap">
        <button className="small" onClick={onCreate}>+ {t('campaign.create_missing_event')}</button>
        <button className="small danger" onClick={() => onChange(null)}>{t('campaign.remove_pool')}</button>
      </div>
    </div>
  );
}
