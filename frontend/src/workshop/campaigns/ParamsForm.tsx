/** Campaign settings card «Основная идея» (D4 v3 «Настройки»): the creation card and the first workspace tab. */
import { DEATH_MODES, PLAY_MODES, type Campaign, type PartyRules } from '../../api/types';
import { useT } from '../../i18n';
import { NumberField, RefList, StrList } from '../forms/fields';
import { Field, tOr } from '../ui';

export const SETTINGS = ['fantasy', 'scifi'];

export function ParamsForm({ c, set, errors = {}, full }: { c: Campaign; set: (patch: Partial<Campaign>) => void; errors?: Record<string, string>; full?: boolean }) {
  const t = useT();
  const party = c.party ?? {};
  const setParty = (p: Partial<PartyRules>) => set({ party: { ...party, ...p } });
  const toggle = <T extends string>(list: T[] | undefined, v: T, on: boolean): T[] => (on ? [...(list ?? []), v] : (list ?? []).filter((x) => x !== v));
  const modes = party.modes ?? [...PLAY_MODES];
  const deaths = party.death_modes ?? [...DEATH_MODES];
  const settings = [...new Set([...SETTINGS, c.setting ?? 'fantasy'])];
  return (
    <div className="stack">
      <div className="card stack">
        <h2>{t('d4.camp.main_idea')}</h2>
        <div className="grid">
          <Field label={t('field.name')} error={errors.name} help={t('campaign.name_hint')}>
            <input value={c.name} maxLength={80} onChange={(e) => set({ name: e.target.value })} data-testid="campaign-name" autoFocus={!full} />
          </Field>
          <Field label={t('d4.setting')}>
            <select value={c.setting ?? 'fantasy'} onChange={(e) => set({ setting: e.target.value })} data-testid="campaign-setting">
              {settings.map((s) => <option key={s} value={s}>{tOr(t, `ws.setting.${s}`, s)}</option>)}
            </select>
          </Field>
          <Field label={t('d4.camp.description')} help={t('d4.camp.description_help')}>
            <textarea value={c.description ?? ''} maxLength={4000} onChange={(e) => set({ description: e.target.value })} data-testid="campaign-description" />
          </Field>
          <Field label={t('d4.camp.hook')} help={t('campaign.premise_hint')}>
            <textarea value={c.premise ?? ''} maxLength={4000} onChange={(e) => set({ premise: e.target.value })} data-testid="campaign-premise" />
          </Field>
          <Field label={t('d4.camp.players_min')} error={errors.party}>
            <NumberField value={party.min_heroes ?? 1} min={1} max={8} onChange={(n) => setParty({ min_heroes: n })} testId="min-heroes" />
          </Field>
          <Field label={t('d4.camp.players_max')} error={(party.min_heroes ?? 1) > (party.max_heroes ?? 2) ? t('campaign.min_gt_max') : null}>
            <NumberField value={party.max_heroes ?? 2} min={1} max={8} onChange={(n) => setParty({ max_heroes: n })} testId="max-heroes" />
          </Field>
          <Field label={t('d4.camp.duration')}>
            <select value={c.duration ?? 'short'} onChange={(e) => set({ duration: e.target.value as Campaign['duration'] })} data-testid="campaign-duration">
              {(['short', 'medium', 'long'] as const).map((p) => <option key={p} value={p}>{t(`campaign.duration.${p}`)}</option>)}
            </select>
          </Field>
          <Field label={t('field.campaign_kind')}>
            <select value={c.kind ?? 'story'} onChange={(e) => set({ kind: e.target.value as Campaign['kind'] })} data-testid="campaign-kind">
              <option value="story">{t('campaign.kind.story')}</option>
              <option value="free_table">{t('campaign.kind.free_table')}</option>
            </select>
          </Field>
          <Field label={t('d4.camp.prep')}>
            <select value={c.prep ?? 'manual'} onChange={(e) => set({ prep: e.target.value as Campaign['prep'] })} data-testid="campaign-prep">
              {(['manual', 'procedural', 'hybrid', 'ai'] as const).map((p) => <option key={p} value={p}>{t(`campaign.prep.${p}`)}</option>)}
            </select>
          </Field>
          <Field label={t('field.tags')}>
            <StrList value={c.tags} onChange={(v) => set({ tags: v })} />
          </Field>
          <div className="field">
            <span>{t('d4.camp.modes')}</span>
            <div className="row wrap">
              {PLAY_MODES.map((m) => (
                <label key={m} className="check"><input type="checkbox" checked={modes.includes(m)} onChange={(e) => setParty({ modes: toggle(modes, m, e.target.checked) })} /> {t(`d4.mode.${m}`)}</label>
              ))}
            </div>
          </div>
          <div className="field">
            <span>{t('campaign.death_modes')}</span>
            <div className="row wrap">
              {DEATH_MODES.map((m) => (
                <label key={m} className="check"><input type="checkbox" checked={deaths.includes(m)} onChange={(e) => setParty({ death_modes: toggle(deaths, m, e.target.checked) })} /> {t(`campaign.death.${m}`)}</label>
              ))}
            </div>
          </div>
        </div>
      </div>
      {full && (
        <div className="card stack">
          <h3>{t('d4.camp.party_rules')}</h3>
          <div className="grid">
            <Field label={t('campaign.allowed_classes')} help={t('campaign.allowed_classes_hint')}>
              <div data-testid="party-classes"><RefList kinds={['class']} value={party.allowed_classes} onChange={(v) => setParty({ allowed_classes: v })} /></div>
            </Field>
            <Field label={t('campaign.hero_templates')} help={t('campaign.hero_templates_hint')}>
              <div data-testid="party-heroes"><RefList kinds={['hero_template']} value={party.hero_templates} onChange={(v) => setParty({ hero_templates: v })} /></div>
            </Field>
            <Field label={t('field.sets')}>
              <StrList value={c.sets} onChange={(v) => set({ sets: v })} />
            </Field>
            <Field label={t('field.seed')} help={t('d4.camp.seed_help')}>
              <NumberField value={c.seed ?? 0} min={0} max={2 ** 31 - 1} onChange={(n) => set({ seed: n })} />
            </Field>
          </div>
        </div>
      )}
    </div>
  );
}
