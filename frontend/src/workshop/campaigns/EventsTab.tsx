/**
 * «Точки и наполнение» (D4 v3): on the scene map of THIS campaign the author creates story points
 * by clicking a cell (own name, own text, condition 1/N/all, optional voice), places library entities
 * (pinned ones survive regeneration), lays out random filling of the unpinned remainder (required keys
 * first) and edits per-scene / global event pools. The library map is never changed.
 */
import { useState } from 'react';
import type { EventPool, NarrativePoint, Placement, Scene } from '../../api/types';
import { v2, type FillProblem } from '../../api/v2';
import { describeError } from '../../app/ui';
import { useT } from '../../i18n';
import { NumberField, RefList, RefSelect } from '../forms/fields';
import { localId } from '../ids';
import { useLibraryIndex } from '../libraryIndex';
import { useWorkspace } from './CampaignWorkspace';
import { ScenePreview } from './ScenePreview';

const PLACEABLE = ['npc', 'enemy', 'world_object', 'weapon', 'gear', 'consumable', 'tool', 'item', 'encounter'] as const;

export function PointsTab() {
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
  const [mode, setMode] = useState<'place' | 'story'>('story');
  const [focus, setFocus] = useState<string | null>(null);
  const narrative = s.narrative ?? [];
  const taken = [...placements.map((p) => p.id), ...(map?.objects ?? []).map((o) => o.id), ...(map?.points ?? []).map((p) => p.id), ...(map?.regions ?? []).map((r) => r.id)];
  return (
    <div className="col">
      {map && (map.objects ?? []).length > 0 && (
        <p className="muted">{t('campaign.base_objects', { list: (map.objects ?? []).map((o) => idx.byId(o.ref)?.name ?? o.ref).join(', ') })}</p>
      )}
      {map?.grid && (
        <div className="seg" role="radiogroup" aria-label={t('campaign.map_tool')}>
          <button role="radio" aria-checked={mode === 'story'} className={mode === 'story' ? 'on' : ''} onClick={() => { setMode('story'); setSel(null); }} data-testid="mode-story">✦ {t('ws.map.tool.story')}</button>
          <button role="radio" aria-checked={mode === 'place'} className={mode === 'place' ? 'on' : ''} onClick={() => setMode('place')} data-testid="mode-place">{t('ws.map.tool.object')}</button>
        </div>
      )}
      {map?.grid && <ScenePreview map={map} placements={placements} selected={sel} points={narrative} focus={focus}
        armed={mode === 'story'} hint={mode === 'story' ? t('campaign.story_tool_hint') : undefined}
        onCell={(c) => {
          if (mode === 'story') {
            const pid = localId('point', [...taken, ...narrative.map((n) => n.id)]);
            const textId = `${s.id}.${pid}`.toLowerCase().replace(/[^a-z0-9_.-]/g, '_').slice(0, 96);
            ws.update((cur) => ({
              ...cur,
              texts: { ...(cur.texts ?? {}), [textId]: '' },
              scenes: (cur.scenes ?? []).map((x) => (x.id === s.id ? { ...x, narrative: [...(x.narrative ?? []), { id: pid, name: t('campaign.point_default', { n: (x.narrative ?? []).length + 1 }), area: [{ x: c.x, y: c.y, w: 1, h: 1 }], who: 'any', n: 1, text_id: textId, repeat: false }] } : x)),
            }));
            setFocus(pid);
            return;
          }
          if (sel) setScene((x) => ({ ...x, placements: (x.placements ?? []).map((p) => (p.id === sel ? { ...p, cell: c } : p)) }));
        }} />}
      <h4>{t('campaign.narrative')}</h4>
      {narrative.length === 0 && <p className="muted">{map?.grid ? t('campaign.no_points_here') : t('campaign.no_grid_area')}</p>}
      {narrative.map((n) => <StoryPoint key={n.id} s={s} n={n} open={focus === n.id} onOpen={() => setFocus(focus === n.id ? null : n.id)} />)}
      {!map?.grid && (
        <button data-testid="add-narrative" onClick={() => {
          const pid = localId('point', [...taken, ...narrative.map((n) => n.id)]);
          const textId = `${s.id}.${pid}`.toLowerCase().replace(/[^a-z0-9_.-]/g, '_').slice(0, 96);
          ws.update((cur) => ({ ...cur, texts: { ...(cur.texts ?? {}), [textId]: '' },
            scenes: (cur.scenes ?? []).map((x) => (x.id === s.id ? { ...x, narrative: [...(x.narrative ?? []), { id: pid, name: t('campaign.point_default', { n: narrative.length + 1 }), area: [], who: 'any', n: 1, text_id: textId, repeat: false }] } : x)) }));
          setFocus(pid);
        }}>{t('campaign.add_narrative')}</button>
      )}
      <SceneRandom s={s} />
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
            {g && <button className={sel === p.id ? 'on' : ''} onClick={() => { setMode('place'); setSel(sel === p.id ? null : p.id); }} data-testid="place-on-map">{t('campaign.place_on_map')}</button>}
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

function StoryPoint({ s, n, open, onOpen }: { s: Scene; n: NarrativePoint; open: boolean; onOpen: () => void }) {
  const t = useT();
  const ws = useWorkspace();
  const text = ws.c.texts?.[n.text_id] ?? '';
  const set = (patch: Partial<NarrativePoint>) => ws.update((c) => ({ ...c, scenes: (c.scenes ?? []).map((x) => (x.id === s.id ? { ...x, narrative: (x.narrative ?? []).map((y) => (y.id === n.id ? { ...y, ...patch } : y)) } : x)) }));
  const setText = (v: string) => ws.update((c) => ({ ...c, texts: { ...(c.texts ?? {}), [n.text_id]: v } }));
  const remove = () => ws.update((c) => {
    const scenes = (c.scenes ?? []).map((x) => (x.id === s.id ? { ...x, narrative: (x.narrative ?? []).filter((y) => y.id !== n.id) } : x));
    const still = JSON.stringify({ ...c, texts: {}, scenes }).includes(`"${n.text_id}"`);   // narrated elsewhere too
    const texts = { ...(c.texts ?? {}) };
    if (!still) delete texts[n.text_id];
    return { ...c, scenes, texts };
  });
  const r = n.area?.[0];
  return (
    <div className={`sub-card story-point${open ? ' open' : ''}`} data-testid="narrative">
      <div className="row">
        <button className="link" onClick={onOpen} aria-expanded={open}>✦ <strong>{n.name || n.id}</strong></button>
        <span className="muted">{r ? `${r.x}, ${r.y}${r.w > 1 || r.h > 1 ? ` · ${r.w}×${r.h}` : ''}` : t('campaign.on_entry')}</span>
        {!text.trim() && <span className="warn-text">{t('campaign.point_no_text')}</span>}
        <span className="grow" />
        <button className="chip-x" aria-label={t('common.remove')} onClick={remove} data-testid="point-remove">×</button>
      </div>
      {open && (
        <div className="col">
          <label className="inline"><span>{t('campaign.point_name')}</span>
            <input value={n.name ?? ''} maxLength={80} onChange={(e) => set({ name: e.target.value })} data-testid="point-name" />
          </label>
          <label className="col"><span>{t('campaign.point_text')}</span>
            <textarea rows={4} value={text} maxLength={4000} onChange={(e) => setText(e.target.value)} data-testid="point-text" />
          </label>
          <div className="row">
            <label className="inline"><span>{t('campaign.who')}</span>
              <select value={n.who ?? 'any'} onChange={(e) => set({ who: e.target.value as NarrativePoint['who'] })} data-testid="point-who">
                {(['any', 'n', 'all'] as const).map((w) => <option key={w} value={w}>{t(`campaign.who.${w}`)}</option>)}
              </select>
            </label>
            {n.who === 'n' && <NumberField value={n.n ?? 1} min={1} max={8} onChange={(x) => set({ n: x })} />}
            {r && (['w', 'h'] as const).map((k) => (
              <label key={k} className="inline"><span>{t(`campaign.area_${k}`)}</span><NumberField value={r[k]} min={1} max={50} onChange={(v) => set({ area: [{ ...r, [k]: v }] })} /></label>
            ))}
            <label className="toggle"><input type="checkbox" checked={!!n.repeat} onChange={(e) => set({ repeat: e.target.checked })} /> {t('campaign.repeat')}</label>
          </div>
          <label className="inline"><span>{t('campaign.point_audio')}</span>
            <input value={n.audio ?? ''} placeholder={t('campaign.point_audio_hint')} pattern="^[a-z0-9][a-z0-9_.\-]{0,95}$" onChange={(e) => set({ audio: e.target.value.trim() || null })} data-testid="point-audio" />
          </label>
        </div>
      )}
    </div>
  );
}

function SceneRandom({ s }: { s: Scene }) {
  const t = useT();
  const ws = useWorkspace();
  const [group, setGroup] = useState('');
  const [count, setCount] = useState(2);
  const [seed, setSeed] = useState(1);
  const [busy, setBusy] = useState(false);
  const [problems, setProblems] = useState<FillProblem[]>([]);
  const [note, setNote] = useState<string | null>(null);
  const run = async (sd: number, clear = false) => {
    setBusy(true);
    setNote(null);
    try {
      const r = await v2.campaigns.fillScene(ws.id, s.id, ws.c, sd, clear || !group ? [] : [{ group, count }], clear);
      const next = r.campaign.scenes?.find((x) => x.id === s.id);
      if (next) ws.update((c) => ({ ...c, scenes: (c.scenes ?? []).map((x) => (x.id === s.id ? next : x)) }));
      setProblems(r.issues.filter((i) => i.level !== 'ok').map((i) => ({ code: i.code, message: i.text || i.message, group })));
      setNote(clear ? t('ws.map.fill.cleared') : t('campaign.fill_done'));
    } catch (e) {
      setProblems([{ code: 'error', message: describeError(e), group }]);
    } finally {
      setBusy(false);
    }
  };
  return (
    <section className="sub-card" data-testid="scene-random">
      <h4>{t('ws.map.tool.random')}</h4>
      <p className="hint">{t('campaign.fill_hint')}</p>
      <div className="row">
        <RefSelect kinds={['group']} value={group} onChange={(v) => setGroup(v ?? '')} label={t('ws.map.fill.group')} testId="scene-fill-group" />
        <label className="inline"><span>{t('ws.map.fill.count')}</span><NumberField value={count} min={1} max={50} onChange={setCount} /></label>
        <label className="inline"><span>{t('ws.map.fill.seed')}</span><NumberField value={seed} min={0} max={2147483647} onChange={setSeed} /></label>
        <button className="primary" disabled={busy} onClick={() => run(seed)} data-testid="scene-fill-run">{t('ws.map.fill.run')}</button>
        <button disabled={busy} onClick={() => { const n = seed + 1; setSeed(n); void run(n); }} data-testid="scene-fill-reroll">{t('ws.map.fill.reroll')}</button>
        <button disabled={busy} onClick={() => run(seed, true)} data-testid="scene-fill-clear">{t('ws.map.tool.clear')}</button>
      </div>
      {note && <p className="muted" role="status">{note}</p>}
      {problems.length > 0 && <ul className="fill-problems">{problems.map((p, i) => <li key={i} className="warn-text">{p.message}</li>)}</ul>}
    </section>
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
