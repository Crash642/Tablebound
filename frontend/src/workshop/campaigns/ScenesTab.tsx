/**
 * «Сцены и переходы» — maps first: pick prepared maps as scene instances (one map can be several
 * scenes), set the start, roles and terminal outcomes, then exits → entries as plain cards
 * (exit card, target scene, entry, condition, policy). No mandatory graph editor.
 */
import { useState } from 'react';
import type { Scene, Transition } from '../../api/types';
import { v2 } from '../../api/v2';
import { Labeled, LoadState, useLoad } from '../../app/ui';
import { useT } from '../../i18n';
import { ConditionEditor, EnumSelect } from '../forms/fields';
import { localId } from '../ids';
import { useWorkspace } from './CampaignWorkspace';

export function ScenesTab() {
  const t = useT();
  const ws = useWorkspace();
  const scenes = ws.c.scenes ?? [];
  const current = scenes.find((s) => s.id === ws.scene) ?? scenes[0];
  return (
    <div className="ws-split">
      <aside className="ws-list">
        <h3>{t('campaign.scenes')}</h3>
        {scenes.length === 0 && <p className="muted">{t('campaign.no_scenes')}</p>}
        <ul className="mini-list" data-testid="scene-list">
          {scenes.map((s) => (
            <li key={s.id} className={s.id === current?.id ? 'hit' : ''}>
              <button className="link" onClick={() => ws.selectScene(s.id)}>{s.name}</button>
              <span className="muted">{t(`enum.scene_role.${s.role ?? 'free'}`)}{ws.c.start_scene === s.id ? ` · ${t('campaign.start')}` : ''}</span>
            </li>
          ))}
        </ul>
        <AddScene />
      </aside>
      <div className="ws-main">
        {current ? <SceneCard s={current} key={current.id} /> : <p className="muted">{t('campaign.maps_first')}</p>}
        <Transitions />
      </div>
    </div>
  );
}

function AddScene() {
  const t = useT();
  const ws = useWorkspace();
  const maps = useLoad((s) => v2.maps.list(s), 'maps');
  const [pick, setPick] = useState('');
  return (
    <section className="sub-card">
      <h4>{t('campaign.add_scene')}</h4>
      <LoadState value={maps} testId="maps">
        {(list) => (
          <div className="col">
            <select value={pick} onChange={(e) => setPick(e.target.value)} aria-label={t('campaign.pick_map')} data-testid="pick-map">
              <option value="">{list.length ? t('campaign.pick_map') : t('ws.map.empty')}</option>
              {list.map((m) => <option key={m.id} value={m.id}>{m.name}{m.grid ? ` (${m.grid.cols}×${m.grid.rows})` : ''}</option>)}
            </select>
            <button disabled={!pick} onClick={() => { void ws.addSceneFromMap(pick); setPick(''); }} data-testid="add-scene">{t('campaign.add_scene_btn')}</button>
          </div>
        )}
      </LoadState>
      <button className="link" onClick={() => void ws.createMap()} data-testid="create-missing-map">{t('campaign.create_missing_map')}</button>
    </section>
  );
}

function SceneCard({ s }: { s: Scene }) {
  const t = useT();
  const ws = useWorkspace();
  const map = ws.mapOf(s);
  const set = (patch: Partial<Scene>) => ws.update((c) => ({ ...c, scenes: (c.scenes ?? []).map((x) => (x.id === s.id ? { ...x, ...patch } : x)) }));
  const entries = (map?.points ?? []).filter((p) => p.kind === 'entry' || p.kind === 'spawn');
  const isStart = ws.c.start_scene === s.id;
  const used = (ws.c.transitions ?? []).some((tr) => tr.from_scene === s.id || tr.to_scene === s.id);
  return (
    <section className="card-section" data-testid="scene-card">
      <div className="row">
        <h3 className="grow">{s.name}</h3>
        <span className="muted">{s.id}</span>
        <button className="danger" disabled={used} title={used ? t('campaign.scene_in_use') : ''} onClick={() => {
          ws.update((c) => ({ ...c, scenes: (c.scenes ?? []).filter((x) => x.id !== s.id), start_scene: c.start_scene === s.id ? null : c.start_scene }));
          ws.selectScene(null);
        }}>{t('common.delete')}</button>
      </div>
      <div className="form-grid">
        <Labeled label={t('field.name')}><input value={s.name} maxLength={80} onChange={(e) => set({ name: e.target.value })} data-testid="scene-name" /></Labeled>
        <Labeled label={t('campaign.map')}>
          <span>{map ? `${map.name} · v${s.map_version}${map.grid ? ` · ${map.grid.cols}×${map.grid.rows}` : ` · ${t('ws.map.no_grid')}`}` : t('campaign.map_loading', { id: s.map_id })}</span>
        </Labeled>
        <Labeled label={t('campaign.role')}>
          <EnumSelect list="scene_role" value={s.role ?? 'free'} onChange={(v) => set({ role: (v ?? 'free') as Scene['role'] })} testId="scene-role" />
        </Labeled>
        {s.role === 'terminal' && (
          <Labeled label={t('campaign.outcome')}>
            <select value={s.outcome ?? ''} onChange={(e) => set({ outcome: (e.target.value || null) as Scene['outcome'] })} data-testid="scene-outcome">
              <option value="">{t('common.none')}</option>
              {(['victory', 'defeat', 'neutral'] as const).map((o) => <option key={o} value={o}>{t(`campaign.outcome.${o}`)}</option>)}
            </select>
          </Labeled>
        )}
        <Labeled label={t('campaign.start')}>
          <div className="row">
            <label className="toggle"><input type="checkbox" checked={isStart} data-testid="scene-start"
              onChange={(e) => ws.update((c) => ({ ...c, start_scene: e.target.checked ? s.id : null, start_point: e.target.checked ? entries[0]?.id ?? null : null }))} /> {t('campaign.is_start')}</label>
            {isStart && (
              <select value={ws.c.start_point ?? ''} onChange={(e) => ws.update((c) => ({ ...c, start_point: e.target.value || null }))} aria-label={t('campaign.start_point')} data-testid="start-point">
                <option value="">{t('common.choose')}</option>
                {entries.map((p) => <option key={p.id} value={p.id}>{p.id} ({t(`enum.point_kind.${p.kind}`)})</option>)}
              </select>
            )}
            {isStart && map && entries.length === 0 && <span className="warn-text">{t('campaign.no_entry_points')}</span>}
          </div>
        </Labeled>
      </div>
    </section>
  );
}

function Transitions() {
  const t = useT();
  const ws = useWorkspace();
  const scenes = ws.c.scenes ?? [];
  const list = ws.c.transitions ?? [];
  const setAt = (i: number, tr: Transition) => ws.update((c) => ({ ...c, transitions: (c.transitions ?? []).map((x, j) => (j === i ? tr : x)) }));
  const points = (sceneId: string, kinds: string[]) => {
    const s = scenes.find((x) => x.id === sceneId);
    const m = s ? ws.mapOf(s) : undefined;
    return (m?.points ?? []).filter((p) => kinds.includes(p.kind));
  };
  const add = () => {
    const from = ws.scene && scenes.some((s) => s.id === ws.scene) ? ws.scene : scenes[0]?.id;
    const to = scenes.find((s) => s.id !== from)?.id ?? from;
    if (!from || !to) return;
    ws.update((c) => ({ ...c, transitions: [...(c.transitions ?? []), {
      id: localId('t', (c.transitions ?? []).map((x) => x.id)), from_scene: from, from_point: points(from, ['exit'])[0]?.id ?? '',
      to_scene: to, to_point: points(to, ['entry'])[0]?.id ?? '', condition: {}, two_way: true, activation: 'confirm' }] }));
  };
  return (
    <section className="card-section" data-testid="transitions">
      <h3>{t('campaign.transitions')}</h3>
      {list.length === 0 && <p className="muted">{t('campaign.no_transitions')}</p>}
      {list.map((tr, i) => {
        const exits = points(tr.from_scene, ['exit']);
        const ins = points(tr.to_scene, ['entry']);
        return (
          <div key={i} className="sub-card" data-testid="transition">
            <div className="row">
              <strong>{tr.id}</strong>
              <label className="inline"><span>{t('campaign.from')}</span>
                <select value={tr.from_scene} onChange={(e) => setAt(i, { ...tr, from_scene: e.target.value, from_point: points(e.target.value, ['exit'])[0]?.id ?? '' })}>
                  {scenes.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </label>
              <label className="inline"><span>{t('campaign.exit_point')}</span>
                <select value={tr.from_point} onChange={(e) => setAt(i, { ...tr, from_point: e.target.value })} data-testid="from-point">
                  <option value="">{t('common.choose')}</option>
                  {exits.map((p) => <option key={p.id} value={p.id}>{p.id}</option>)}
                </select>
              </label>
              <span aria-hidden="true">→</span>
              <label className="inline"><span>{t('campaign.to')}</span>
                <select value={tr.to_scene} onChange={(e) => setAt(i, { ...tr, to_scene: e.target.value, to_point: points(e.target.value, ['entry'])[0]?.id ?? '' })} data-testid="to-scene">
                  {scenes.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                </select>
              </label>
              <label className="inline"><span>{t('campaign.entry_point')}</span>
                <select value={tr.to_point} onChange={(e) => setAt(i, { ...tr, to_point: e.target.value })} data-testid="to-point">
                  <option value="">{t('common.choose')}</option>
                  {ins.map((p) => <option key={p.id} value={p.id}>{p.id}</option>)}
                </select>
              </label>
              <button className="chip-x" aria-label={t('common.remove')} onClick={() => ws.update((c) => ({ ...c, transitions: (c.transitions ?? []).filter((_, j) => j !== i) }))}>×</button>
            </div>
            <div className="row">
              <label className="toggle"><input type="checkbox" checked={tr.two_way !== false} onChange={(e) => setAt(i, { ...tr, two_way: e.target.checked })} /> {t('campaign.two_way')}</label>
              <label className="inline"><span>{t('campaign.activation')}</span>
                <select value={tr.activation ?? 'confirm'} onChange={(e) => setAt(i, { ...tr, activation: e.target.value as Transition['activation'] })}>
                  <option value="confirm">{t('campaign.activation.confirm')}</option>
                  <option value="auto">{t('campaign.activation.auto')}</option>
                </select>
              </label>
              {(exits.length === 0 || ins.length === 0) && <span className="warn-text">{t('campaign.points_missing')}</span>}
            </div>
            <ConditionEditor value={tr.condition} onChange={(v) => setAt(i, { ...tr, condition: v })} />
          </div>
        );
      })}
      <button disabled={scenes.length === 0} onClick={add} data-testid="add-transition">{t('campaign.add_transition')}</button>
    </section>
  );
}
