/**
 * «Сюжет, задания, диалоги»: campaign texts (narration/endings), quest bindings of EXISTING quests
 * (or create the missing one in the ordinary editor and come back), narrative points and game
 * triggers per scene. Free text can be anything; mechanics only from defined, executable entities.
 */
import { useState } from 'react';
import type { NarrativePoint, Rect, Scene, Trigger } from '../../api/types';
import { useT } from '../../i18n';
import { ConditionEditor, EnumSelect, NumberField, OpsEditor, RefSelect } from '../forms/fields';
import { localId } from '../ids';
import { useLibraryIndex } from '../libraryIndex';
import { useWorkspace } from './CampaignWorkspace';

export function StoryTab() {
  const t = useT();
  const ws = useWorkspace();
  const scenes = ws.c.scenes ?? [];
  const current = scenes.find((s) => s.id === ws.scene) ?? scenes[0];
  return (
    <div className="col">
      <Texts />
      <Quests />
      <section className="card-section">
        <div className="row">
          <h3 className="grow">{t('campaign.scene_story')}</h3>
          <select value={current?.id ?? ''} onChange={(e) => ws.selectScene(e.target.value)} aria-label={t('campaign.scene')} data-testid="story-scene">
            {scenes.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
        </div>
        {!current && <p className="muted">{t('campaign.maps_first')}</p>}
        {current && <SceneStory s={current} key={current.id} />}
      </section>
      <section className="card-section">
        <h3>{t('campaign.dialogues')}</h3>
        <p className="muted">{t('campaign.dialogues_hint')}</p>
        <button onClick={() => void ws.createEntity('dialogue', '')}>{t('campaign.create_dialogue')}</button>
      </section>
    </div>
  );
}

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
    <section className="card-section" data-testid="texts">
      <h3>{t('campaign.texts')}</h3>
      <p className="muted">{t('campaign.texts_hint')}</p>
      {Object.entries(texts).map(([k, v]) => (
        <div key={k} className="row nowrap">
          <code className="text-key">{k}</code>
          <textarea className="grow" value={v} onChange={(e) => set(k, e.target.value)} aria-label={k} />
          <button className="chip-x" aria-label={t('common.remove')} onClick={() => set(k, null)}>×</button>
        </div>
      ))}
      <div className="row">
        <input value={newKey} placeholder={t('campaign.text_key')} onChange={(e) => setNewKey(e.target.value)} data-testid="new-text-key" />
        <button disabled={!valid} onClick={() => { set(newKey, ''); setNewKey(''); }} data-testid="add-text">{t('campaign.add_text')}</button>
      </div>
    </section>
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
    <section className="card-section" data-testid="quests">
      <h3>{t('campaign.quests')}</h3>
      {list.map((q, i) => (
        <div key={i} className="row">
          <strong>{idx.byId(q.quest)?.name ?? q.quest}</strong>
          <select value={q.assigned_to ?? 'party'} onChange={(e) => setAt(i, { assigned_to: e.target.value, hero_slot: e.target.value === 'hero_slot' ? 0 : null })}>
            <option value="party">{t('campaign.quest.party')}</option>
            <option value="hero_slot">{t('campaign.quest.hero_slot')}</option>
          </select>
          {q.assigned_to === 'hero_slot' && <label className="inline"><span>{t('campaign.quest.slot')}</span><NumberField value={(q.hero_slot ?? 0) + 1} min={1} max={8} onChange={(n) => setAt(i, { hero_slot: n - 1 })} /></label>}
          <select value={q.scene ?? ''} onChange={(e) => setAt(i, { scene: e.target.value || null })} aria-label={t('campaign.scene')}>
            <option value="">{t('campaign.any_scene')}</option>
            {scenes.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
          </select>
          <button className="chip-x" aria-label={t('common.remove')} onClick={() => ws.update((c) => ({ ...c, quests: (c.quests ?? []).filter((_, j) => j !== i) }))}>×</button>
        </div>
      ))}
      <div className="row">
        <RefSelect kinds={['quest']} value="" optional label={t('campaign.bind_quest')} testId="bind-quest"
          onChange={(id) => id && ws.update((c) => ({ ...c, quests: [...(c.quests ?? []), { quest: id, assigned_to: 'party', hero_slot: null, scene: null }] }))} />
        <button className="link" onClick={() => void ws.createEntity('quest', 'quest')} data-testid="create-missing-quest">{t('campaign.create_missing_quest')}</button>
      </div>
    </section>
  );
}

function RectInput({ value, onChange }: { value: Rect[] | undefined; onChange: (v: Rect[]) => void }) {
  const t = useT();
  const r = value?.[0];
  if (!r) return <button className="link" onClick={() => onChange([{ x: 0, y: 0, w: 1, h: 1 }])}>{t('campaign.add_area')}</button>;
  const set = (k: keyof Rect, n: number) => onChange([{ ...r, [k]: n }, ...(value ?? []).slice(1)]);
  return (
    <span className="row">
      {(['x', 'y', 'w', 'h'] as const).map((k) => (
        <label key={k} className="inline"><span>{k}</span><NumberField value={r[k]} min={k === 'w' || k === 'h' ? 1 : 0} max={199} onChange={(n) => set(k, n)} /></label>
      ))}
      <button className="chip-x" aria-label={t('common.remove')} onClick={() => onChange([])}>×</button>
    </span>
  );
}

function SceneStory({ s }: { s: Scene }) {
  const t = useT();
  const ws = useWorkspace();
  const map = ws.mapOf(s);
  const texts = Object.keys(ws.c.texts ?? {});
  const setScene = (fn: (s: Scene) => Scene) => ws.update((c) => ({ ...c, scenes: (c.scenes ?? []).map((x) => (x.id === s.id ? fn(x) : x)) }));
  const narrative = s.narrative ?? [];
  const triggers = s.triggers ?? [];
  const setN = (i: number, n: NarrativePoint) => setScene((x) => ({ ...x, narrative: narrative.map((y, j) => (j === i ? n : y)) }));
  const setT = (i: number, tr: Trigger) => setScene((x) => ({ ...x, triggers: triggers.map((y, j) => (j === i ? tr : y)) }));
  const objects = [...(map?.objects ?? []), ...(s.placements ?? [])].map((o) => o.id);
  const areaHint = map?.grid ? null : <span className="muted">{t('campaign.no_grid_area')}</span>;
  return (
    <div className="col">
      <h4>{t('campaign.narrative')}</h4>
      {narrative.map((n, i) => (
        <div key={i} className="sub-card" data-testid="narrative">
          <div className="row">
            <strong>{n.id}</strong>
            <label className="inline"><span>{t('campaign.text')}</span><EnumSelect list={texts} value={n.text_id} onChange={(v) => setN(i, { ...n, text_id: v ?? '' })} /></label>
            <label className="inline"><span>{t('campaign.who')}</span>
              <select value={n.who ?? 'any'} onChange={(e) => setN(i, { ...n, who: e.target.value as NarrativePoint['who'] })}>
                {(['any', 'n', 'all'] as const).map((w) => <option key={w} value={w}>{t(`campaign.who.${w}`)}</option>)}
              </select>
            </label>
            {n.who === 'n' && <NumberField value={n.n ?? 1} min={1} max={8} onChange={(x) => setN(i, { ...n, n: x })} />}
            <label className="toggle"><input type="checkbox" checked={!!n.repeat} onChange={(e) => setN(i, { ...n, repeat: e.target.checked })} /> {t('campaign.repeat')}</label>
            <button className="chip-x" aria-label={t('common.remove')} onClick={() => setScene((x) => ({ ...x, narrative: narrative.filter((_, j) => j !== i) }))}>×</button>
          </div>
          {map?.grid ? <RectInput value={n.area} onChange={(v) => setN(i, { ...n, area: v })} /> : areaHint}
        </div>
      ))}
      <button disabled={texts.length === 0} title={texts.length ? '' : t('campaign.need_text')} data-testid="add-narrative"
        onClick={() => setScene((x) => ({ ...x, narrative: [...narrative, { id: localId('n', narrative.map((y) => y.id)), area: [], who: 'any', n: 1, text_id: texts[0], repeat: false }] }))}>
        {t('campaign.add_narrative')}
      </button>

      <h4>{t('campaign.triggers')}</h4>
      {triggers.map((tr, i) => (
        <div key={i} className="sub-card" data-testid="trigger">
          <div className="row">
            <strong>{tr.id}</strong>
            <label className="inline"><span>{t('campaign.source')}</span><EnumSelect list="trigger_source" value={tr.source} onChange={(v) => setT(i, { ...tr, source: (v ?? 'scene_enter') as Trigger['source'] })} /></label>
            {tr.source === 'object' && <label className="inline"><span>{t('campaign.object')}</span><EnumSelect list={objects} value={tr.object_id} onChange={(v) => setT(i, { ...tr, object_id: v })} /></label>}
            <label className="toggle"><input type="checkbox" checked={tr.once !== false} onChange={(e) => setT(i, { ...tr, once: e.target.checked })} /> {t('campaign.once')}</label>
            <label className="inline"><span>{t('campaign.order')}</span><NumberField value={tr.order ?? 0} min={-100} max={100} onChange={(n) => setT(i, { ...tr, order: n })} /></label>
            <button className="chip-x" aria-label={t('common.remove')} onClick={() => setScene((x) => ({ ...x, triggers: triggers.filter((_, j) => j !== i) }))}>×</button>
          </div>
          {tr.source === 'area' && (map?.grid ? <RectInput value={tr.area} onChange={(v) => setT(i, { ...tr, area: v })} /> : areaHint)}
          <ConditionEditor value={tr.condition} onChange={(v) => setT(i, { ...tr, condition: v })} />
          <OpsEditor value={tr.ops} onChange={(v) => setT(i, { ...tr, ops: v })} />
          {tr.ops.length === 0 && <span className="warn-text">{t('campaign.trigger_needs_op')}</span>}
        </div>
      ))}
      <button data-testid="add-trigger" onClick={() => setScene((x) => ({ ...x, triggers: [...triggers, { id: localId('tr', triggers.map((y) => y.id)), source: 'scene_enter', area: [], condition: {}, ops: [], once: true, order: 0 }] }))}>
        {t('campaign.add_trigger')}
      </button>
    </div>
  );
}
