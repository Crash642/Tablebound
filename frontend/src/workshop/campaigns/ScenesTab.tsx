/**
 * «Карты и переходы» (D4 v3): the campaign structure as scene cards (one library map can be several scenes) with
 * «+ Добавить карту» (a library map or «Создать новую карту» in the ordinary map editor and back), the start, then
 * transitions exit → entry; on the right the selected scene with «Редактировать экземпляр карты».
 */
import { useState } from 'react';
import type { Scene, Transition } from '../../api/types';
import { v2 } from '../../api/v2';
import { LoadState, useLoad } from '../../app/ui';
import { imageSrc } from '../../game/api';
import { useT } from '../../i18n';
import { ConditionEditor, EnumSelect } from '../forms/fields';
import { localId } from '../ids';
import { Dialog, Empty, Field } from '../ui';
import { useWorkspace } from './CampaignWorkspace';
import { NewerMap, SceneList } from './parts';

export function ScenesTab() {
  const t = useT();
  const ws = useWorkspace();
  const [adding, setAdding] = useState(false);
  const [menu, setMenu] = useState<Scene | null>(null);
  const s = ws.scene;
  return (
    <div className="split">
      <div className="stack">
        <div className="card stack">
          <div className="row between">
            <h2>{t('d4.camp.structure')}</h2>
            <button className="primary" onClick={() => setAdding(true)} data-testid="add-map">+ {t('d4.camp.add_map')}</button>
          </div>
          <SceneList onMenu={setMenu} />
        </div>
        <Transitions />
      </div>
      <div className="card stack sticky" data-testid="scene-card">
        <h3>{t('d4.camp.selected_scene')}</h3>
        {s ? <SelectedScene s={s} key={s.id} /> : <Empty>{t('d4.camp.no_selected_scene')}</Empty>}
      </div>
      {adding && <AddMapDialog onClose={() => setAdding(false)} />}
      {menu && <SceneMenu s={menu} onClose={() => setMenu(null)} />}
    </div>
  );
}

function setScene(ws: ReturnType<typeof useWorkspace>, sid: string, patch: Partial<Scene>) {
  ws.update((c) => ({ ...c, scenes: (c.scenes ?? []).map((x) => (x.id === sid ? { ...x, ...patch } : x)) }));
}

function SelectedScene({ s }: { s: Scene }) {
  const t = useT();
  const ws = useWorkspace();
  const map = ws.mapOf(s);
  return (
    <>
      {map?.image ? <img src={imageSrc(map.image)} alt="" style={{ width: '100%', borderRadius: 9 }} /> : <div className="wide-img thumb noimg" style={{ width: '100%', aspectRatio: '1.6', borderRadius: 9 }} />}
      <Field label={t('d4.camp.instance_name')}>
        <input value={s.name} maxLength={80} onChange={(e) => setScene(ws, s.id, { name: e.target.value })} data-testid="scene-name" />
      </Field>
      <Field label={t('campaign.role')}>
        <EnumSelect list="scene_role" value={s.role ?? 'free'} onChange={(v) => setScene(ws, s.id, { role: (v ?? 'free') as Scene['role'] })} testId="scene-role" />
      </Field>
      {s.role === 'terminal' && (
        <Field label={t('campaign.outcome')}>
          <select value={s.outcome ?? ''} onChange={(e) => setScene(ws, s.id, { outcome: (e.target.value || null) as Scene['outcome'] })} data-testid="scene-outcome">
            <option value="">{t('common.none')}</option>
            {(['victory', 'defeat', 'neutral'] as const).map((o) => <option key={o} value={o}>{t(`campaign.outcome.${o}`)}</option>)}
          </select>
        </Field>
      )}
      <span className="caption" data-testid="scene-template">{t('d4.camp.template_of', { name: map?.name ?? s.map_id, v: s.map_version })}</span>
      <NewerMap s={s} />
      <button className="primary" onClick={() => ws.openSceneMap(s.id)} disabled={!map} data-testid="edit-scene-map">{t('d4.camp.edit_instance')}</button>
      <p className="caption">{t('d4.camp.instance_hint')}</p>
    </>
  );
}

/** ⋯ of a scene card: rename, role, make it the start, delete (not while a transition uses it; a filled scene asks first). */
function SceneMenu({ s, onClose }: { s: Scene; onClose: () => void }) {
  const t = useT();
  const ws = useWorkspace();
  const cur = (ws.c.scenes ?? []).find((x) => x.id === s.id) ?? s;
  const used = (ws.c.transitions ?? []).some((tr) => tr.from_scene === s.id || tr.to_scene === s.id);
  const entries = (ws.mapOf(cur)?.points ?? []).filter((p) => p.kind === 'entry' || p.kind === 'spawn');
  const [asking, setAsking] = useState(false);
  const loss = ([['placements', cur.placements], ['narrative', cur.narrative], ['triggers', cur.triggers], ['events', cur.event_pool?.events]] as const)
    .filter(([, list]) => list?.length).map(([k, list]) => t(`d4.camp.loss.${k}`, { n: list!.length }));
  const drop = () => {
    ws.update((c) => ({ ...c, scenes: (c.scenes ?? []).filter((x) => x.id !== s.id), start_scene: c.start_scene === s.id ? null : c.start_scene, start_point: c.start_scene === s.id ? null : c.start_point }));
    ws.selectScene(null);
    onClose();
  };
  return (
    <Dialog title={cur.name} onClose={onClose} testId="scene-menu-dialog">
      <div className="stack">
        <Field label={t('d4.camp.instance_name')}>
          <input value={cur.name} maxLength={80} autoFocus onChange={(e) => setScene(ws, s.id, { name: e.target.value })} data-testid="scene-menu-name" />
        </Field>
        <Field label={t('campaign.role')}>
          <EnumSelect list="scene_role" value={cur.role ?? 'free'} onChange={(v) => setScene(ws, s.id, { role: (v ?? 'free') as Scene['role'] })} testId="scene-menu-role" />
        </Field>
        <button disabled={ws.c.start_scene === s.id} data-testid="scene-make-start"
          onClick={() => ws.update((c) => ({ ...c, start_scene: s.id, start_point: entries[0]?.id ?? null }))}>
          {ws.c.start_scene === s.id ? t('d4.camp.is_start') : t('d4.camp.make_start')}
        </button>
        {asking ? (
          <div className="notice warning stack" role="alert" data-testid="scene-delete-loss">
            <span>{t('d4.camp.delete_scene_loss', { list: loss.join(', ') })}</span>
            <div className="row" style={{ justifyContent: 'flex-end' }}>
              <button autoFocus onClick={() => setAsking(false)} data-testid="scene-delete-no">{t('common.cancel')}</button>
              <button className="danger" onClick={drop} data-testid="scene-delete-yes">{t('d4.camp.delete_scene')}</button>
            </div>
          </div>
        ) : (
          <button className="danger" disabled={used} title={used ? t('campaign.scene_in_use') : ''} data-testid="scene-delete"
            onClick={() => (loss.length ? setAsking(true) : drop())}>{t('d4.camp.delete_scene')}</button>
        )}
        {used && <span className="caption">{t('campaign.scene_in_use')}</span>}
      </div>
    </Dialog>
  );
}

/** «+ Добавить карту»: a prepared library map (its story points come along), or a new one in the map editor. */
function AddMapDialog({ onClose }: { onClose: () => void }) {
  const t = useT();
  const ws = useWorkspace();
  const maps = useLoad((sig) => v2.maps.list(sig), 'campaign-add-map');
  return (
    <Dialog title={t('d4.camp.add_map')} onClose={onClose} testId="add-map-dialog" wide>
      <div className="stack">
        <p className="caption">{t('d4.camp.add_map_lead')}</p>
        <LoadState value={maps} testId="maps">
          {(list) => list.length ? (
            <div className="stack" style={{ gap: 7, maxHeight: 400, overflow: 'auto' }} data-testid="add-map-list">
              {list.map((m) => (
                <div className="list-row" key={m.id} data-testid="add-map-row">
                  {m.image ? <img src={imageSrc(m.image)} alt="" style={{ width: 70, aspectRatio: '1.6', objectFit: 'cover', borderRadius: 7 }} /> : <span className="glyph">▧</span>}
                  <div className="grow">
                    <span className="name">{m.name}</span>
                    <div className="caption">
                      {m.grid ? t('d4.map.cells', { cols: m.grid.cols, rows: m.grid.rows }) : t('ws.map.no_grid')} · v{m.version ?? 1}
                      {m.story_points ? ` · ${t('d4.camp.map_points', { count: m.story_points })}` : ''}
                    </div>
                  </div>
                  <button className="primary small" onClick={() => { void ws.addSceneFromMap(m.id); onClose(); }} data-testid="add-map-pick">{t('d4.camp.add')}</button>
                </div>
              ))}
            </div>
          ) : <Empty>{t('ws.map.empty')}</Empty>}
        </LoadState>
        <div className="placement-create">
          <p className="caption">{t('d4.camp.no_map')}</p>
          <button className="block" style={{ marginTop: 8 }} onClick={() => void ws.createMap()} data-testid="create-missing-map">+ {t('d4.camp.create_map')}</button>
        </div>
      </div>
    </Dialog>
  );
}

function Transitions() {
  const t = useT();
  const ws = useWorkspace();
  const scenes = ws.c.scenes ?? [];
  const list = ws.c.transitions ?? [];
  const setAt = (i: number, tr: Transition) => ws.update((c) => ({ ...c, transitions: (c.transitions ?? []).map((x, j) => (j === i ? tr : x)) }));
  const points = (sceneId: string | null | undefined, kinds: string[]) => {
    const s = scenes.find((x) => x.id === sceneId);
    const m = s ? ws.mapOf(s) : undefined;
    return (m?.points ?? []).filter((p) => kinds.includes(p.kind));
  };
  const add = () => {
    const from = ws.scene?.id ?? scenes[0]?.id;
    const to = scenes.find((s) => s.id !== from)?.id ?? from;
    if (!from || !to) return;
    ws.update((c) => ({ ...c, transitions: [...(c.transitions ?? []), {
      id: localId('t', (c.transitions ?? []).map((x) => x.id)), from_scene: from, from_point: points(from, ['exit'])[0]?.id ?? '',
      to_scene: to, to_point: points(to, ['entry'])[0]?.id ?? '', condition: {}, two_way: true, activation: 'confirm' }] }));
  };
  const starts = points(ws.c.start_scene, ['entry', 'spawn']);
  return (
    <div className="card stack" data-testid="transitions">
      <h3>{t('d4.camp.transitions')}</h3>
      <div className="grid">
        <Field label={t('d4.camp.start')}>
          <select value={ws.c.start_scene ?? ''} data-testid="start-scene"
            onChange={(e) => { const sid = e.target.value || null; ws.update((c) => ({ ...c, start_scene: sid, start_point: points(sid, ['entry', 'spawn'])[0]?.id ?? null })); }}>
            <option value="">{t('d4.choose')}</option>
            {scenes.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </Field>
        <Field label={t('campaign.start_point')} error={ws.c.start_scene && !starts.length && ws.mapOf(scenes.find((s) => s.id === ws.c.start_scene)!) ? t('campaign.no_entry_points') : null}>
          <select value={ws.c.start_point ?? ''} disabled={!ws.c.start_scene} onChange={(e) => ws.update((c) => ({ ...c, start_point: e.target.value || null }))} data-testid="start-point">
            <option value="">{t('d4.choose')}</option>
            {starts.map((p) => <option key={p.id} value={p.id}>{p.id} · {t(`enum.point_kind.${p.kind}`)}</option>)}
          </select>
        </Field>
      </div>
      {list.length === 0 && <p className="caption">{t('campaign.no_transitions')}</p>}
      {list.map((tr, i) => {
        const exits = points(tr.from_scene, ['exit']);
        const ins = points(tr.to_scene, ['entry']);
        return (
          <div key={tr.id || i} className="card stack transition-card" data-testid="transition">
            <div className="scene-link">
              <div className="stack" style={{ gap: 6 }}>
                <Field label={t('d4.camp.from')}>
                  <select value={tr.from_scene} onChange={(e) => setAt(i, { ...tr, from_scene: e.target.value, from_point: points(e.target.value, ['exit'])[0]?.id ?? '' })} data-testid="from-scene">
                    {scenes.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                  </select>
                </Field>
                <Field label={t('d4.camp.exit_point')}>
                  <select value={tr.from_point} onChange={(e) => setAt(i, { ...tr, from_point: e.target.value })} data-testid="from-point">
                    <option value="">{t('d4.choose')}</option>
                    {exits.map((p) => <option key={p.id} value={p.id}>{p.id}</option>)}
                  </select>
                </Field>
              </div>
              <span className="arr" aria-hidden="true">→</span>
              <div className="stack" style={{ gap: 6 }}>
                <Field label={t('d4.camp.to')}>
                  <select value={tr.to_scene} onChange={(e) => setAt(i, { ...tr, to_scene: e.target.value, to_point: points(e.target.value, ['entry'])[0]?.id ?? '' })} data-testid="to-scene">
                    {scenes.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
                  </select>
                </Field>
                <Field label={t('d4.camp.entry_point')}>
                  <select value={tr.to_point} onChange={(e) => setAt(i, { ...tr, to_point: e.target.value })} data-testid="to-point">
                    <option value="">{t('d4.choose')}</option>
                    {ins.map((p) => <option key={p.id} value={p.id}>{p.id}</option>)}
                  </select>
                </Field>
              </div>
              <button className="small danger" style={{ alignSelf: 'start' }} aria-label={t('common.remove')} data-testid="transition-remove"
                onClick={() => ws.update((c) => ({ ...c, transitions: (c.transitions ?? []).filter((_, j) => j !== i) }))}>×</button>
            </div>
            <div className="row wrap">
              <label className="check"><input type="checkbox" checked={tr.two_way !== false} onChange={(e) => setAt(i, { ...tr, two_way: e.target.checked })} data-testid="two-way" /> {t('d4.camp.two_way')}</label>
              <label className="check">{t('d4.camp.activation')}
                <select value={tr.activation ?? 'confirm'} onChange={(e) => setAt(i, { ...tr, activation: e.target.value as Transition['activation'] })} data-testid="activation" style={{ marginLeft: 6 }}>
                  <option value="confirm">{t('campaign.activation.confirm')}</option>
                  <option value="auto">{t('campaign.activation.auto')}</option>
                </select>
              </label>
              {(exits.length === 0 || ins.length === 0) && <span className="caption warn-text">{t('campaign.points_missing')}</span>}
            </div>
            <details>
              <summary className="caption">{t('d4.camp.condition')}</summary>
              <ConditionEditor value={tr.condition} onChange={(v) => setAt(i, { ...tr, condition: v })} />
            </details>
          </div>
        );
      })}
      <button disabled={scenes.length === 0} onClick={add} data-testid="add-transition">+ {t('d4.camp.add_transition')}</button>
      <p className="caption">{t('d4.camp.transitions_hint')}</p>
    </div>
  );
}
