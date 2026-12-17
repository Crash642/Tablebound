/**
 * Choose a prepared hero or create one from an allowed class (lobby step 2; the same form on the phone and
 * for solo on the PC). The recommended heroes come first (server order) with their text, whether they manage
 * alone and their numbers at the start (computed by the engine); a custom hero gets a line on what each stat
 * does. Ranges/budget come from the pinned ruleset in the lobby view; the server validates again (and takes a
 * limited class by the first valid confirmation), its refusal is shown as is.
 */
import { useState } from 'react';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import type { Lobby, LobbySeat, LobbyTemplate } from './api';
import { STAT_KEYS } from './types';

export function HeroForm({ lb, seat, takenClasses, onSubmit, testPrefix }: {
  lb: Lobby; seat: LobbySeat; takenClasses: string[]; onSubmit: (hero: Record<string, unknown>) => Promise<void>; testPrefix: string;
}) {
  const t = useT();
  const r = lb.rules;
  const base = () => Object.fromEntries(STAT_KEYS.map((k) => [k, r.base_min])) as Record<string, number>;
  const [name, setName] = useState(seat.hero?.name ?? '');
  const [description, setDescription] = useState(seat.hero?.description ?? '');
  const [template, setTemplate] = useState(seat.hero?.template_id ?? (lb.templates[0]?.id ?? ''));
  const [cls, setCls] = useState(seat.hero?.class_id ?? '');
  const [stats, setStats] = useState<Record<string, number>>(seat.hero?.base_stats ?? base());
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const sum = Object.values(stats).reduce((a, b) => a + b, 0);
  const tpl = lb.templates.find((x) => x.id === template);
  const clsId = tpl ? tpl.class_id : cls;
  const limit = lb.classes.find((c) => c.id === clsId)?.limit;
  const full = limit != null && takenClasses.filter((c) => c === clsId).length >= limit;
  // D13: a class penalty is paid from the base points (base >= -modifier); the server refuses anything lower
  const mods = lb.classes.find((c) => c.id === clsId)?.stat_mods ?? {};
  const minFor = (k: string) => Math.max(r.base_min, -(mods[k] ?? 0));
  const low = STAT_KEYS.filter((k) => (stats[k] ?? 0) < minFor(k));
  const statsOk = !!tpl || (sum <= r.budget && low.length === 0 && Object.values(stats).every((v) => v >= r.base_min && v <= r.base_max));
  const ok = name.trim().length > 0 && !!clsId && statsOk && !full;
  const className = (id: string) => lb.classes.find((c) => c.id === id)?.name ?? id;
  const groups: [string, LobbyTemplate[]][] = [['recommended', lb.templates.filter((x) => x.recommended)],
    ['other', lb.templates.filter((x) => !x.recommended)]];

  const submit = async () => {
    setBusy(true);
    setErr(null);
    try {
      await onSubmit(tpl ? { template_id: tpl.id, name: name.trim(), description: description.trim() }
        : { class_id: cls, name: name.trim(), description: description.trim(), base_stats: stats });
    } catch (e) {
      setErr(describeError(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form className="hero-form" onSubmit={(e) => {
      e.preventDefault();
      if (ok) void submit();
    }} data-testid={`${testPrefix}-form`}>
      <label className="field-block">{t('lobby.hero_name')}
        <input maxLength={40} value={name} onChange={(e) => setName(e.target.value)} data-testid={`${testPrefix}-name`} required />
      </label>
      <label className="field-block">{t('lobby.template')}
        <select value={template} onChange={(e) => setTemplate(e.target.value)} data-testid={`${testPrefix}-template`}>
          {groups.map(([key, list]) => list.length > 0 && (
            <optgroup key={key} label={t(`lobby.group.${key}`)}>
              {list.map((x) => <option key={x.id} value={x.id}>{x.name} · {className(x.class_id)}</option>)}
            </optgroup>
          ))}
          <optgroup label={t('lobby.group.custom')}>
            <option value="">{t('lobby.custom_hero')}</option>
          </optgroup>
        </select>
      </label>
      {tpl && <TemplateCard tpl={tpl} testId={`${testPrefix}-template-card`} />}
      {!tpl && (
        <>
          <label className="field-block">{t('lobby.class')}
            <select value={cls} onChange={(e) => setCls(e.target.value)} data-testid={`${testPrefix}-class`}>
              <option value="">—</option>
              {lb.classes.map((c) => {
                const used = takenClasses.filter((x) => x === c.id).length;
                return <option key={c.id} value={c.id} disabled={c.limit != null && used >= c.limit}>{c.name}{c.limit != null ? ` (${t('lobby.limit_used', { used, n: c.limit })})` : ''}</option>;
              })}
            </select>
          </label>
          <p className="muted small" data-testid={`${testPrefix}-custom-hint`}>{t('lobby.custom_hint', { budget: r.budget, min: r.base_min, max: r.base_max })}</p>
          <div className="stats-grid">
            {STAT_KEYS.map((k) => (
              <label key={k} className="stat-cell" title={t(`lobby.stat_hint.${k}`)}>
                <span>{t(`stat.${k}`)}{mods[k] ? <span className="muted small"> ({mods[k] > 0 ? '+' : ''}{mods[k]})</span> : null}
                  <span className="muted small stat-hint">{t(`lobby.stat_hint.${k}`)}</span></span>
                <input className="num" type="number" inputMode="numeric" min={minFor(k)} max={r.base_max} value={stats[k]}
                  onChange={(e) => setStats((o) => ({ ...o, [k]: Number(e.target.value) || 0 }))} data-testid={`${testPrefix}-stat-${k}`} />
              </label>
            ))}
          </div>
          <div className={`small ${sum > r.budget ? 'danger-text' : 'muted'}`} data-testid={`${testPrefix}-budget`}>{t('lobby.budget', { sum, budget: r.budget, min: r.base_min, max: r.base_max })}</div>
          {low.length > 0 && <div className="field-error" data-testid={`${testPrefix}-class-min`}>{t('lobby.class_penalty_min', { stats: low.map((k) => `${t(`stat.${k}`)} ≥ ${minFor(k)}`).join(', ') })}</div>}
        </>
      )}
      <label className="field-block">{t('lobby.hero_description')}
        <input maxLength={500} value={description} onChange={(e) => setDescription(e.target.value)} />
      </label>
      {full && <div className="field-error">{t('lobby.class_full')}</div>}
      {err && <div className="notice err" role="alert" data-testid={`${testPrefix}-error`}>{err}</div>}
      {!name.trim() && <div className="muted small" data-testid={`${testPrefix}-name-needed`}>{t('lobby.name_needed')}</div>}
      <button className="primary" type="submit" disabled={!ok || busy} data-testid={`${testPrefix}-ready`}>{t('lobby.confirm_ready')}</button>
    </form>
  );
}

/** A ready-made hero at a glance: who it is, whether it manages alone, its numbers at the start (from the server). */
function TemplateCard({ tpl, testId }: { tpl: LobbyTemplate; testId: string }) {
  const t = useT();
  const st = tpl.start;
  return (
    <div className="template-card" data-testid={testId}>
      {tpl.fit && <span className={`fit-chip fit-${tpl.fit}`}>{t(`lobby.fit.${tpl.fit}`)}</span>}
      {tpl.flavor && <p className="small">{tpl.flavor}</p>}
      <div className="small">{t('lobby.start_line', { hp: st.hp, defense: st.defense, movement: st.movement })}</div>
      {st.weapon && <div className="small muted">{t('lobby.weapon_line', { weapon: st.weapon, damage: st.damage, range: st.range })}</div>}
      {st.abilities.length > 0 && <div className="small muted">{t('lobby.abilities', { list: st.abilities.join(', ') })}</div>}
    </div>
  );
}
