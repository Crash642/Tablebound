/**
 * «Сюжет» and «Связи» (D4 v3). Сюжет: the free campaign story, the narration of the selected scene (the texts of
 * its story points), campaign texts, quests and dialogues; the scene cards on the right. Связи: what the selected
 * scene binds — campaign placements (pinned = a required binding that survives the random filling, its cell is
 * pointed on the board), quests of the scene, mechanical triggers — and the overview of all story points.
 * Free text can be anything; mechanics come only from defined, executable library entities.
 */
import { useState } from 'react';
import type { Cell, MapDef, Placement, Rect, Scene, Trigger } from '../../api/types';
import { useT } from '../../i18n';
import { ConditionEditor, EnumSelect, NumberField, OpsEditor, RefList, RefSelect } from '../forms/fields';
import { localId } from '../ids';
import { useLibraryIndex } from '../libraryIndex';
import { placeTrouble } from '../maps/areas';
import { coord, glyphOfItem, isBlocked, PlacementPicker } from '../maps/board';
import { AreaScope, PlaceDialog } from '../maps/pickers';
import { Empty, Field, Pill, showToast, tOr } from '../ui';
import { useWorkspace } from './CampaignWorkspace';
import { addPlacement, mapScene, setText, STORY_TEXT } from './model';
import { SceneBoard, SceneChooser, SceneList, sceneMarks } from './parts';

export function StoryTab() {
  const t = useT();
  const ws = useWorkspace();
  const s = ws.scene;
  return (
    <div className="split">
      <div className="stack">
        <div className="card stack">
          <h2>{t('d4.camp.story_title')}</h2>
          <Field label={t('d4.camp.story_text')}>
            <textarea style={{ minHeight: 160 }} maxLength={4000} value={ws.c.texts?.[STORY_TEXT] ?? ''} onChange={(e) => ws.update((c) => setText(c, STORY_TEXT, e.target.value))} data-testid="campaign-story" />
          </Field>
          <div className="notice">{t('d4.camp.story_notice')}</div>
        </div>
        <div className="card stack" data-testid="scene-narration">
          <h3>{t('d4.camp.scene_narration')}</h3>
          {s ? <SceneNarration s={s} /> : <Empty>{t('d4.camp.maps_first')}</Empty>}
        </div>
        <Quests />
        <div className="card stack">
          <h3>{t('campaign.dialogues')}</h3>
          <p className="caption">{t('campaign.dialogues_hint')}</p>
          <button onClick={() => void ws.createEntity('dialogue', '')} data-testid="create-dialogue">+ {t('campaign.create_dialogue')}</button>
        </div>
        <Texts />
      </div>
      <div className="card stack sticky">
        <h3>{t('d4.camp.story_maps')}</h3>
        <SceneList />
      </div>
    </div>
  );
}

/** The narration of a scene: its story points with their texts, editable here; new points are made on the map. */
function SceneNarration({ s }: { s: Scene }) {
  const t = useT();
  const ws = useWorkspace();
  const points = s.narrative ?? [];
  return (
    <>
      <SceneChooser testId="story-scene" />
      {points.length === 0 && <p className="caption">{t('d4.camp.no_story_points')}</p>}
      {points.map((n) => (
        <Field key={n.id} label={`❧ ${n.name || t('d4.map.sp.untitled')}${n.area?.[0] ? ` · ${coord(n.area[0])}` : ''}`}>
          <textarea value={ws.c.texts?.[n.text_id] ?? ''} maxLength={4000} placeholder={t('d4.map.sp.text_ph')}
            onChange={(e) => ws.update((c) => setText(c, n.text_id, e.target.value))} data-testid="narration-text" />
        </Field>
      ))}
      <div className="row wrap">
        <button onClick={() => ws.openSceneMap(s.id, { tool: 'narration' })} disabled={!ws.mapOf(s)?.grid} data-testid="story-new-point">❧ {t('d4.camp.new_story_point')}</button>
      </div>
    </>
  );
}

/** All campaign texts (story points and `narrate` actions refer to them by code). */
function Texts() {
  const t = useT();
  const ws = useWorkspace();
  const texts = ws.c.texts ?? {};
  const [newKey, setNewKey] = useState('');
  const set = (k: string, v: string | null) => ws.update((c) => {
    const next = { ...(c.texts ?? {}) };
    if (v === null) delete next[k];
    else next[k] = v;
    return { ...c, texts: next };
  });
  const valid = /^[a-z0-9_.-]{1,96}$/.test(newKey) && !(newKey in texts);
  return (
    <details className="card stack" data-testid="texts">
      <summary><h3 style={{ display: 'inline' }}>{t('campaign.texts')} ({Object.keys(texts).length})</h3></summary>
      <p className="caption">{t('campaign.texts_hint')}</p>
      {Object.entries(texts).map(([k, v]) => (
        <div key={k} className="row" style={{ alignItems: 'start' }}>
          <code className="caption" style={{ minWidth: 140, paddingTop: 8 }}>{k}</code>
          <textarea className="grow" value={v} onChange={(e) => set(k, e.target.value)} aria-label={k} />
          <button className="small danger" aria-label={t('common.remove')} onClick={() => set(k, null)}>×</button>
        </div>
      ))}
      <div className="row">
        <input value={newKey} placeholder={t('campaign.text_key')} onChange={(e) => setNewKey(e.target.value)} data-testid="new-text-key" />
        <button disabled={!valid} onClick={() => { set(newKey, ''); setNewKey(''); }} data-testid="add-text">+ {t('campaign.text')}</button>
      </div>
    </details>
  );
}

function Quests() {
  const t = useT();
  const ws = useWorkspace();
  const idx = useLibraryIndex();
  const list = ws.c.quests ?? [];
  const scenes = ws.c.scenes ?? [];
  const setAt = (i: number, patch: Record<string, unknown>) => ws.update((c) => ({ ...c, quests: (c.quests ?? []).map((q, j) => (j === i ? { ...q, ...patch } : q)) }));
  return (
    <div className="card stack" data-testid="quests">
      <h3>{t('campaign.quests')}</h3>
      {list.length === 0 && <p className="caption">{t('d4.camp.no_quests')}</p>}
      {list.map((q, i) => (
        <div key={questKey(list, i)} className="list-row" data-testid="quest-row">
          <span className="glyph">◇</span>
          <div className="grow stack" style={{ gap: 6 }}>
            <span className="name">{idx.byId(q.quest)?.name ?? q.quest}</span>
            <div className="row wrap">
              <select value={q.assigned_to ?? 'party'} aria-label={t('d4.camp.quest_for')} onChange={(e) => setAt(i, { assigned_to: e.target.value, hero_slot: e.target.value === 'hero_slot' ? 0 : null })}>
                <option value="party">{t('campaign.quest.party')}</option>
                <option value="hero_slot">{t('campaign.quest.hero_slot')}</option>
              </select>
              {q.assigned_to === 'hero_slot' && <label className="check">{t('campaign.quest.slot')} <NumberField value={(q.hero_slot ?? 0) + 1} min={1} max={8} onChange={(n) => setAt(i, { hero_slot: n - 1 })} /></label>}
              <select value={q.scene ?? ''} onChange={(e) => setAt(i, { scene: e.target.value || null })} aria-label={t('campaign.scene')}>
                <option value="">{t('campaign.any_scene')}</option>
                {scenes.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            </div>
          </div>
          <button className="small danger" aria-label={t('common.remove')} onClick={() => ws.update((c) => ({ ...c, quests: (c.quests ?? []).filter((_, j) => j !== i) }))}>×</button>
        </div>
      ))}
      <div className="row wrap">
        <RefSelect kinds={['quest']} value="" optional label={t('campaign.bind_quest')} testId="bind-quest"
          onChange={(id) => id && ws.update((c) => ({ ...c, quests: [...(c.quests ?? []), { quest: id, assigned_to: 'party', hero_slot: null, scene: null }] }))} />
        <button className="small" onClick={() => void ws.createEntity('quest', 'quest')} data-testid="create-missing-quest">+ {t('campaign.create_missing_quest')}</button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ «Связи»
export function LinksTab() {
  const t = useT();
  const ws = useWorkspace();
  const s = ws.scene;
  const scenes = ws.c.scenes ?? [];
  if (!s) return <Empty>{t('d4.camp.maps_first')}</Empty>;
  return (
    <div className="split">
      <div className="stack">
        <Bindings s={s} key={s.id} />
        <div className="card stack" data-testid="scene-triggers">
          <h3>{t('d4.camp.triggers')}</h3>
          <p className="caption">{t('campaign.links_hint')}</p>
          <SceneTriggers s={s} key={s.id} />
        </div>
        <div className="card stack" data-testid="points-overview">
          <h3>{t('campaign.points_overview')}</h3>
          {scenes.every((x) => !(x.narrative ?? []).length) && <p className="caption">{t('campaign.no_points')}</p>}
          <div className="mini-list">
            {scenes.flatMap((x) => (x.narrative ?? []).map((n) => (
              <button key={`${x.id}/${n.id}`} onClick={() => ws.openTab('points', x.id)} data-testid="overview-point">
                <span>❧ {x.name}: {n.name || n.id}</span>{n.area?.[0] && <span className="caption">{coord(n.area[0])}</span>}
              </button>
            )))}
          </div>
        </div>
      </div>
      <div className="card stack sticky">
        <h3>{t('d4.camp.prep_order')}</h3>
        <p className="caption">{t('d4.camp.prep_order_hint')}</p>
        <button className="primary" onClick={() => ws.openSceneMap(s.id)} data-testid="links-open-map">{t('d4.camp.open_scene_fill')}</button>
        <button onClick={() => ws.openTab('check')} data-testid="links-check">{t('d4.camp.check_deps')}</button>
        <button onClick={() => ws.openTab('points', s.id)}>{t('d4.camp.tab.points')}</button>
      </div>
    </div>
  );
}

function Bindings({ s }: { s: Scene }) {
  const t = useT();
  const ws = useWorkspace();
  const idx = useLibraryIndex();
  const map = ws.mapOf(s);
  const [picker, setPicker] = useState(false);
  const [armed, setArmed] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [sel, setSel] = useState<Cell | null>(null);
  const placements = s.placements ?? [];
  const quests = (ws.c.quests ?? []).map((q, i) => ({ q, i })).filter(({ q }) => q.scene === s.id);
  const setP = (pid: string, patch: Partial<Placement>) => ws.update((c) => mapScene(c, s.id, (x) => ({ ...x, placements: (x.placements ?? []).map((p) => (p.id === pid ? { ...p, ...patch } : p)) })));
  const onCell = (c: Cell) => {
    setSel(c);
    if (!armed || !map) return;
    const taken = [...(map.objects ?? []), ...placements.filter((p) => p.id !== armed)].some((o) => o.cell && o.cell.x === c.x && o.cell.y === c.y)
      || (map.points ?? []).some((p) => p.cell && p.cell.x === c.x && p.cell.y === c.y);
    if (isBlocked(map, c) || taken) { showToast(t('d4.map.cell_invalid'), 'err'); return; }
    setP(armed, { cell: c });
    setArmed(null);
  };
  return (
    <>
      <div className="card stack" data-testid="bindings">
        <div className="row between">
          <h2>{t('d4.camp.bindings')}</h2>
          <button className="primary" onClick={() => setPicker(true)} data-testid="bind-entity">+ {t('d4.camp.bind_entity')}</button>
        </div>
        <SceneChooser testId="links-scene" />
        {placements.length === 0 && quests.length === 0 && <Empty>{t('d4.camp.no_bindings')}</Empty>}
        {placements.map((p) => {
          const it = idx.byId(p.ref);
          return (
            <div key={p.id} className="list-row" style={{ flexWrap: 'wrap' }} data-testid="placement">
              <span className="glyph">{glyphOfItem(it)}</span>
              <div className="grow">
                <b>{it?.name ?? p.ref}</b><span className="caption"> · {it ? tOr(t, `kind.${it.kind}`, it.kind) : p.ref}</span>
                <div><label className="check"><input type="checkbox" checked={!!p.pinned} onChange={(e) => setP(p.id, { pinned: e.target.checked })} data-testid="placement-pinned" /> {t('d4.camp.required')}</label></div>
                <div className="caption" data-testid="placement-cell">{t('d4.camp.cell_is', { cell: p.cell ? coord(p.cell) : '—' })}{p.cell && map && isBlocked(map, p.cell) ? ` · ${t('campaign.cell_blocked')}` : ''}</div>
              </div>
              <button className={`small${open === p.id ? ' active' : ''}`} onClick={() => setOpen(open === p.id ? null : p.id)} data-testid="placement-config">{t('d4.camp.binding')}</button>
              {map?.grid && <button className={`small${armed === p.id ? ' active' : ''}`} onClick={() => setArmed(armed === p.id ? null : p.id)} data-testid="bind-place">{t('d4.camp.cell')}</button>}
              <button className="small danger" aria-label={t('common.remove')} data-testid="placement-remove"
                onClick={() => ws.update((c) => mapScene(c, s.id, (x) => ({ ...x, placements: (x.placements ?? []).filter((y) => y.id !== p.id) })))}>×</button>
              {open === p.id && <PlacementDetails p={p} set={(patch) => setP(p.id, patch)} />}
            </div>
          );
        })}
        {quests.map(({ q, i }) => (
          <div key={questKey(ws.c.quests ?? [], i)} className="list-row" data-testid="binding-quest">
            <span className="glyph">◇</span>
            <div className="grow"><b>{idx.byId(q.quest)?.name ?? q.quest}</b><span className="caption"> · {t('kind.quest')}</span>
              <div className="caption">{q.assigned_to === 'hero_slot' ? t('campaign.quest.hero_slot') : t('campaign.quest.party')}</div></div>
            <button className="small danger" aria-label={t('common.remove')} onClick={() => ws.update((c) => ({ ...c, quests: (c.quests ?? []).filter((_, j) => j !== i) }))}>×</button>
          </div>
        ))}
        <button className="small" onClick={() => void ws.createEntity(null, `placement:${s.id}`)} data-testid="create-missing-entity">+ {t('d4.camp.create_missing')}</button>
      </div>
      <SceneBoard s={s} selected={sel} onCell={onCell} armed={!!armed}
        caption={armed ? t('d4.camp.pick_cell_for', { name: idx.byId(placements.find((p) => p.id === armed)?.ref ?? '')?.name ?? armed }) : t('d4.camp.pick_cell_hint')} />
      {picker && (
        <PlacementPicker setting={ws.c.setting ?? ''} onClose={() => setPicker(false)}
          onCreate={() => { setPicker(false); void ws.createEntity(null, `placement:${s.id}`); }}
          onPick={(ref) => {
            const r = addPlacement(ws.c, s.id, ref, null, map);
            ws.update(() => r.campaign);
            setPicker(false);
            if (map?.grid) setArmed(r.id);
          }} />
      )}
    </>
  );
}

/** A campaign placement's own settings: hidden, and for containers / doors the contents and the opening group. */
export function PlacementDetails({ p, set }: { p: Placement; set: (patch: Partial<Placement>) => void }) {
  const t = useT();
  const idx = useLibraryIndex();
  const it = idx.byId(p.ref);
  return (
    <div className="stack" style={{ flexBasis: '100%', gap: 8 }} data-testid="placement-details">
      <span className="caption">{t('d4.camp.placement_code')} <code data-testid="placement-code">{p.id}</code></span>
      <label className="check"><input type="checkbox" checked={!!p.hidden} onChange={(e) => set({ hidden: e.target.checked })} /> {t('d4.camp.hidden')}</label>
      {it?.kind === 'world_object' && (
        <>
          <Field label={t('field.open_group')}><RefSelect kinds={['group']} purpose="open" value={p.open_group} optional onChange={(v) => set({ open_group: v })} /></Field>
          <Field label={t('campaign.contents')}><RefList kinds={['weapon', 'gear', 'consumable', 'tool', 'item', 'world_object']} value={p.contents} onChange={(v) => set({ contents: v })} /></Field>
        </>
      )}
    </div>
  );
}

/** Where an event happens (W25): chosen on the scene's map, or by exact numbers. The first rectangle is edited; further
 *  ones of an imported event are kept. `onBoard`: the scene editor, whose own board already chooses the place. */
function RectInput({ s, map, value, onChange, onBoard }: { s: Scene; map: MapDef; value: Rect[] | undefined; onChange: (v: Rect[]) => void; onBoard?: boolean }) {
  const t = useT();
  const [open, setOpen] = useState(false);
  const r = value?.[0];
  const rest = (value ?? []).slice(1);
  const set = (k: keyof Rect, n: number) => r && onChange([{ ...r, [k]: k === 'x' || k === 'y' ? n - 1 : n }, ...rest]);
  const trouble = placeTrouble(map, value ?? []);
  return (
    <div className="stack" style={{ gap: 6 }} data-testid="trigger-place">
      <div className="row wrap">
        {!r && <Pill tone="warn" testId="trigger-place-none">{t('d4.place.none')}</Pill>}
        {!onBoard && <button className={`small${r ? '' : ' primary'}`} onClick={() => setOpen(true)} data-testid="trigger-place-map">{t(r ? 'd4.place.change' : 'd4.place.on_map')}</button>}
        {!r && <button className="small" onClick={() => onChange([{ x: 0, y: 0, w: 1, h: 1 }])} data-testid="trigger-place-numbers">{t('campaign.add_area')}</button>}
        {r && (['x', 'y', 'w', 'h'] as const).map((k) => (
          <label key={k} className="check">{t(`d4.place.${k}`)} <NumberField value={k === 'x' || k === 'y' ? r[k] + 1 : r[k]} min={1} max={200} onChange={(n) => set(k, n)} testId={`trigger-${k}`} /></label>
        ))}
      </div>
      {trouble && <span className="caption warn-text" data-testid="trigger-place-trouble">{t(`d4.place.${trouble}`)}</span>}
      {open && <PlaceDialog map={map} marks={sceneMarks(map, s)} value={r} rest={rest} title={t('d4.place.title', { scene: s.name })} onClose={() => setOpen(false)}
        onPick={(x) => { onChange([x, ...rest]); setOpen(false); }} />}
    </div>
  );
}

/** One mechanical trigger: source, object / area, once, order, condition, actions (at least one). */
export function TriggerCard({ s, tr, onChange, onRemove, onBoard }: { s: Scene; tr: Trigger; onChange: (tr: Trigger) => void; onRemove: () => void; onBoard?: boolean }) {
  const t = useT();
  const ws = useWorkspace();
  const map = ws.mapOf(s);
  const objects = [...(map?.objects ?? []), ...(s.placements ?? [])].map((o) => o.id);
  return (
    <div className="list-row stack" style={{ alignItems: 'stretch' }} data-testid="trigger">
      <div className="row between"><b>✧ {tr.id}</b><button className="small danger" aria-label={t('common.remove')} onClick={onRemove} data-testid="trigger-remove">×</button></div>
      <Field label={t('d4.camp.trigger_source')}>
        <EnumSelect list="trigger_source" value={tr.source} onChange={(v) => onChange({ ...tr, source: (v ?? 'scene_enter') as Trigger['source'] })} testId="trigger-source" />
      </Field>
      {tr.source === 'object' && <Field label={t('campaign.object')}><EnumSelect list={objects} value={tr.object_id} onChange={(v) => onChange({ ...tr, object_id: v })} /></Field>}
      {tr.source === 'area' && (map?.grid ? <RectInput s={s} map={map} value={tr.area} onBoard={onBoard} onChange={(v) => onChange({ ...tr, area: v })} /> : <span className="caption">{t('campaign.no_grid_area')}</span>)}
      <div className="row wrap">
        <label className="check"><input type="checkbox" checked={tr.once !== false} onChange={(e) => onChange({ ...tr, once: e.target.checked })} /> {t('d4.camp.once')}</label>
        <label className="check">{t('d4.camp.order')} <NumberField value={tr.order ?? 0} min={-100} max={100} onChange={(n) => onChange({ ...tr, order: n })} /></label>
      </div>
      <ConditionEditor value={tr.condition} onChange={(v) => onChange({ ...tr, condition: v })} />
      <AreaScope.Provider value={{ places: map ? [{ key: s.id, title: s.name, map }] : [] }}>
        <OpsEditor value={tr.ops} onChange={(v) => onChange({ ...tr, ops: v })} testId="trigger-ops" />
      </AreaScope.Provider>
      {tr.ops.length === 0 && <Pill tone="warn">{t('campaign.trigger_needs_op')}</Pill>}
    </div>
  );
}

function SceneTriggers({ s }: { s: Scene }) {
  const t = useT();
  const ws = useWorkspace();
  const triggers = s.triggers ?? [];
  const setAll = (fn: (list: Trigger[]) => Trigger[]) => ws.update((c) => mapScene(c, s.id, (x) => ({ ...x, triggers: fn(x.triggers ?? []) })));
  return (
    <>
      {triggers.length === 0 && <p className="caption">{t('d4.camp.no_triggers')}</p>}
      {triggers.map((tr) => (
        <TriggerCard key={tr.id} s={s} tr={tr} onChange={(n) => setAll((l) => l.map((y) => (y.id === tr.id ? n : y)))} onRemove={() => setAll((l) => l.filter((y) => y.id !== tr.id))} />
      ))}
      <button data-testid="add-trigger" onClick={() => setAll((l) => [...l, { id: localId('tr', l.map((y) => y.id)), source: 'scene_enter', area: [], condition: {}, ops: [], once: true, order: 0 }])}>
        + {t('d4.camp.add_trigger')}
      </button>
    </>
  );
}

/** A quest row's key (C-FTS-20): its quest id, plus how many earlier rows bind the same quest, so removing
 *  another row never hands this row's state to its neighbour. */
function questKey(list: { quest: string }[], i: number): string {
  const id = list[i].quest;
  return `${id}#${list.slice(0, i).filter((q) => q.quest === id).length}`;
}
