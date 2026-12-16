/** Campaign starting parameters (§5.2 step 1) — used by the initial card and the «Параметры» tab. */
import { DEATH_MODES, PLAY_MODES, type Campaign, type PartyRules } from '../../api/types';
import { Labeled } from '../../app/ui';
import { useT } from '../../i18n';
import { NumberField, RefList, StrList } from '../forms/fields';

export function ParamsForm({ c, set, errors = {}, full }: { c: Campaign; set: (patch: Partial<Campaign>) => void; errors?: Record<string, string>; full?: boolean }) {
  const t = useT();
  const party = c.party ?? {};
  const setParty = (p: Partial<PartyRules>) => set({ party: { ...party, ...p } });
  const toggle = <T extends string>(list: T[] | undefined, v: T, on: boolean): T[] => (on ? [...(list ?? []), v] : (list ?? []).filter((x) => x !== v));
  const modes = party.modes ?? [...PLAY_MODES];
  const deaths = party.death_modes ?? [...DEATH_MODES];
  return (
    <div className="form-grid">
      <Labeled label={t('field.name')} error={errors.name} hint={t('campaign.name_hint')}>
        <input value={c.name} maxLength={80} onChange={(e) => set({ name: e.target.value })} data-testid="campaign-name" autoFocus={!full} />
      </Labeled>
      <Labeled label={t('field.description')}>
        <textarea value={c.description ?? ''} maxLength={4000} onChange={(e) => set({ description: e.target.value })} data-testid="campaign-description" />
      </Labeled>
      <Labeled label={t('field.premise')} hint={t('campaign.premise_hint')}>
        <textarea value={c.premise ?? ''} maxLength={4000} onChange={(e) => set({ premise: e.target.value })} data-testid="campaign-premise" />
      </Labeled>
      <Labeled label={t('field.campaign_kind')}>
        <select value={c.kind ?? 'story'} onChange={(e) => set({ kind: e.target.value as Campaign['kind'] })} data-testid="campaign-kind">
          <option value="story">{t('campaign.kind.story')}</option>
          <option value="free_table">{t('campaign.kind.free_table')}</option>
        </select>
      </Labeled>
      <Labeled label={t('field.prep')}>
        <select value={c.prep ?? 'manual'} onChange={(e) => set({ prep: e.target.value as Campaign['prep'] })}>
          {(['manual', 'procedural', 'hybrid', 'ai'] as const).map((p) => <option key={p} value={p}>{t(`campaign.prep.${p}`)}</option>)}
        </select>
      </Labeled>
      <Labeled label={t('field.duration')}>
        <select value={c.duration ?? 'short'} onChange={(e) => set({ duration: e.target.value as Campaign['duration'] })}>
          {(['short', 'medium', 'long'] as const).map((p) => <option key={p} value={p}>{t(`campaign.duration.${p}`)}</option>)}
        </select>
      </Labeled>
      <Labeled label={t('campaign.heroes')} error={errors.party}>
        <div className="row">
          <label className="inline"><span>{t('campaign.min')}</span><NumberField value={party.min_heroes ?? 1} min={1} max={8} onChange={(n) => setParty({ min_heroes: n })} testId="min-heroes" /></label>
          <label className="inline"><span>{t('campaign.max')}</span><NumberField value={party.max_heroes ?? 2} min={1} max={8} onChange={(n) => setParty({ max_heroes: n })} testId="max-heroes" /></label>
          {(party.min_heroes ?? 1) > (party.max_heroes ?? 2) && <span className="warn-text">{t('campaign.min_gt_max')}</span>}
        </div>
      </Labeled>
      <Labeled label={t('campaign.modes')}>
        <div className="row">
          {PLAY_MODES.map((m) => (
            <label key={m} className="toggle"><input type="checkbox" checked={modes.includes(m)} onChange={(e) => setParty({ modes: toggle(modes, m, e.target.checked) })} /> {t(`start.mode.${m}`)}</label>
          ))}
        </div>
      </Labeled>
      <Labeled label={t('campaign.death_modes')}>
        <div className="row">
          {DEATH_MODES.map((m) => (
            <label key={m} className="toggle"><input type="checkbox" checked={deaths.includes(m)} onChange={(e) => setParty({ death_modes: toggle(deaths, m, e.target.checked) })} /> {t(`campaign.death.${m}`)}</label>
          ))}
        </div>
      </Labeled>
      <Labeled label={t('field.setting')}>
        <input value={c.setting ?? 'fantasy'} pattern="^[a-z0-9_\-]{1,32}$" onChange={(e) => set({ setting: e.target.value })} />
      </Labeled>
      <Labeled label={t('field.sets')}>
        <StrList value={c.sets} onChange={(v) => set({ sets: v })} />
      </Labeled>
      {full && (
        <>
          <Labeled label={t('campaign.allowed_classes')} hint={t('campaign.allowed_classes_hint')}>
            <div data-testid="party-classes"><RefList kinds={['class']} value={party.allowed_classes} onChange={(v) => setParty({ allowed_classes: v })} /></div>
          </Labeled>
          <Labeled label={t('campaign.hero_templates')}>
            <RefList kinds={['hero_template']} value={party.hero_templates} onChange={(v) => setParty({ hero_templates: v })} />
          </Labeled>
          <Labeled label={t('field.tags')}>
            <StrList value={c.tags} onChange={(v) => set({ tags: v })} />
          </Labeled>
          <Labeled label={t('field.seed')}>
            <NumberField value={c.seed ?? 0} min={0} max={2 ** 31 - 1} onChange={(n) => set({ seed: n })} />
          </Labeled>
        </>
      )}
    </div>
  );
}
