/**
 * «События и наполнение»: campaign placements on top of the map's base objects (only existing
 * library entities; pinned ones survive regeneration), per-scene event pools and the global pool.
 */
import { useState } from 'react';
import type { EventPool, Placement, Scene } from '../../api/types';
import { useT } from '../../i18n';
import { NumberField, RefList, RefSelect } from '../forms/fields';
import { localId } from '../ids';
import { useLibraryIndex } from '../libraryIndex';
import { useWorkspace } from './CampaignWorkspace';
import { ScenePreview } from './ScenePreview';

const PLACEABLE = ['npc', 'enemy', 'world_object', 'weapon', 'gear', 'consumable', 'tool', 'item', 'encounter'] as const;

export function EventsTab() {
  const t = useT();
  const ws = useWorkspace();
  const scenes = ws.c.scenes ?? [];
  const current = scenes.find((s) => s.id === ws.scene) ?? scenes[0];
  return (
    <div className="col">
      <section className="card-section">
        <div className="row">
          <h3 className="grow">{t('campaign.scene_fill')}</h3>
          <select value={current?.id ?? ''} onChange={(e) => ws.selectScene(e.target.value)} aria-label={t('campaign.scene')} data-testid="fill-scene">
            {scenes.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </div>
        {!current && <p className="muted">{t('campaign.maps_first')}</p>}
        {current && <SceneFill s={current} key={current.id} />}
      </section>
      <section className="card-section" data-testid="global-events">
        <h3>{t('campaign.global_events')}</h3>
        <PoolEditor pool={ws.c.global_events ?? null} defaultId="global"
          onChange={(p) => ws.update((c) => ({ ...c, global_events: p }))} onCreate={() => void ws.createEntity('event', 'event:global')} />
      </section>
    </div>
  );
}

function SceneFill({ s }: { s: Scene }) {
  const t = useT();
  const ws = useWorkspace();
  const idx = useLibraryIndex();
  const map = ws.mapOf(s);
  const g = map?.grid;
  const placements = s.placements ?? [];
  const setScene = (fn: (s: Scene) => Scene) => ws.update((c) => ({ ...c, scenes: (c.scenes ?? []).map((x) => (x.id === s.id ? fn(x) : x)) }));
  const setAt = (i: number, p: Placement) => setScene((x) => ({ ...x, placements: placements.map((y, j) => (j === i ? p : y)) }));
  const [sel, setSel] = useState<string | null>(null);
  const taken = [...placements.map((p) => p.id), ...(map?.objects ?? []).map((o) => o.id), ...(map?.points ?? []).map((p) => p.id), ...(map?.regions ?? []).map((r) => r.id)];
  return (
    <div className="col">
      {map && (map.objects ?? []).length > 0 && (
        <p className="muted">{t('campaign.base_objects', { list: (map.objects ?? []).map((o) => idx.byId(o.ref)?.name ?? o.ref).join(', ') })}</p>
      )}
      {map?.grid && <ScenePreview map={map} placements={placements} selected={sel}
        onCell={(c) => sel && setScene((x) => ({ ...x, placements: (x.placements ?? []).map((p) => (p.id === sel ? { ...p, cell: c } : p)) }))} />}
      <h4>{t('campaign.placements')}</h4>
      {placements.length === 0 && <p className="muted">{t('campaign.no_placements')}</p>}
      {placements.map((p, i) => (
        <div key={i} className="sub-card" data-testid="placement">
          <div className="row">
            <strong>{idx.byId(p.ref)?.name ?? p.ref}</strong>
            <span className="muted">{p.id}</span>
            {g ? (
              <>
                <label className="inline"><span>x</span><NumberField value={p.cell?.x ?? null} min={0} max={g.cols - 1} onChange={(n) => setAt(i, { ...p, cell: { x: n, y: p.cell?.y ?? 0 } })} /></label>
                <label className="inline"><span>y</span><NumberField value={p.cell?.y ?? null} min={0} max={g.rows - 1} onChange={(n) => setAt(i, { ...p, cell: { x: p.cell?.x ?? 0, y: n } })} /></label>
                {!p.cell && <span className="warn-text">{t('campaign.no_cell')}</span>}
                {p.cell && map?.blocked?.[p.cell.y]?.[p.cell.x] === '#' && <span className="warn-text">{t('campaign.cell_blocked')}</span>}
              </>
            ) : <span className="muted">{t('ws.map.no_grid')}</span>}
            {g && <button className={sel === p.id ? 'on' : ''} onClick={() => setSel(sel === p.id ? null : p.id)} data-testid="place-on-map">{t('campaign.place_on_map')}</button>}
            <label className="toggle"><input type="checkbox" checked={!!p.pinned} onChange={(e) => setAt(i, { ...p, pinned: e.target.checked })} /> {t('campaign.pinned')}</label>
            <label className="toggle"><input type="checkbox" checked={!!p.hidden} onChange={(e) => setAt(i, { ...p, hidden: e.target.checked })} /> {t('campaign.hidden')}</label>
            <button className="chip-x" aria-label={t('common.remove')} onClick={() => setScene((x) => ({ ...x, placements: placements.filter((_, j) => j !== i) }))}>×</button>
          </div>
          {idx.byId(p.ref)?.kind === 'world_object' && (
            <div className="row">
              <label className="inline"><span>{t('field.open_group')}</span><RefSelect kinds={['group']} purpose="open" value={p.open_group} optional onChange={(v) => setAt(i, { ...p, open_group: v })} /></label>
              <label className="inline"><span>{t('campaign.contents')}</span><RefList kinds={['weapon', 'gear', 'consumable', 'tool', 'item', 'world_object']} value={p.contents} onChange={(v) => setAt(i, { ...p, contents: v })} /></label>
            </div>
          )}
        </div>
      ))}
      <div className="row">
        <RefSelect kinds={[...PLACEABLE]} value="" optional label={t('campaign.add_placement')} testId="add-placement"
          onChange={(ref) => ref && setScene((x) => ({ ...x, placements: [...placements, { id: localId('p', taken), ref, cell: null, pinned: true, hidden: false, contents: [] }] }))} />
        <select value="" aria-label={t('campaign.create_missing_entity')} data-testid="create-missing-entity"
          onChange={(e) => e.target.value && void ws.createEntity(e.target.value as (typeof PLACEABLE)[number], `placement:${s.id}`)}>
          <option value="">{t('campaign.create_missing_entity')}</option>
          {PLACEABLE.map((k) => <option key={k} value={k}>{t(`kind.${k}`)}</option>)}
        </select>
      </div>
      <h4>{t('campaign.scene_events')}</h4>
      <PoolEditor pool={s.event_pool ?? null} defaultId={`${s.id}_pool`}
        onChange={(p) => setScene((x) => ({ ...x, event_pool: p }))} onCreate={() => void ws.createEntity('event', `event:${s.id}`)} />
    </div>
  );
}

function PoolEditor({ pool, defaultId, onChange, onCreate }: { pool: EventPool | null; defaultId: string; onChange: (p: EventPool | null) => void; onCreate: () => void }) {
  const t = useT();
  if (!pool) {
    return (
      <div className="row">
        <button onClick={() => onChange({ id: defaultId, events: [], groups: [], size: 0, frequency: 'round' })} data-testid="add-pool">{t('campaign.add_pool')}</button>
        <button className="link" onClick={onCreate}>{t('campaign.create_missing_event')}</button>
      </div>
    );
  }
  return (
    <div className="sub-card">
      <label className="inline"><span>{t('campaign.pool_events')}</span><RefList kinds={['event']} value={pool.events} onChange={(v) => onChange({ ...pool, events: v })} /></label>
      <label className="inline"><span>{t('campaign.pool_groups')}</span><RefList kinds={['group']} purpose="event_pool" value={pool.groups} onChange={(v) => onChange({ ...pool, groups: v })} /></label>
      <div className="row">
        <label className="inline"><span>{t('campaign.pool_size')}</span><NumberField value={pool.size ?? 0} min={0} max={200} onChange={(n) => onChange({ ...pool, size: n })} /></label>
        <label className="inline"><span>{t('campaign.pool_frequency')}</span>
          <select value={pool.frequency ?? 'round'} onChange={(e) => onChange({ ...pool, frequency: e.target.value as EventPool['frequency'] })}>
            <option value="round">{t('campaign.freq.round')}</option>
            <option value="turn">{t('campaign.freq.turn')}</option>
          </select>
        </label>
        <button className="link" onClick={onCreate}>{t('campaign.create_missing_event')}</button>
        <button className="link danger-text" onClick={() => onChange(null)}>{t('campaign.remove_pool')}</button>
      </div>
    </div>
  );
}
