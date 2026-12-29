/**
 * Choose a hero (lobby step 2; the same form on the phone and for solo on the PC) — 0.3.0 rework U04:
 *   1. cards: every allowed ready-made hero (recommended first, server order) with its class glyph, role, text,
 *      whether it manages alone, its six stats and its numbers at the start (computed by the engine), plus «your own
 *      hero». A class that is already taken says so (no secret is told). Nothing is picked by default.
 *   2. after an explicit choice: the name and the personal description, then «ready». «Another hero» goes back; the
 *      seat is taken only by the server's confirmation (first valid confirmation wins a limited class).
 * Ranges/budget come from the pinned ruleset in the lobby view; the server validates again, its refusal is shown.
 */
import { useState } from 'react';
import { heroUrl } from './heroLook';
import { HeroPicture, IconSvg } from './Icon';
import { charGlyph } from './icons';
import { describeError } from '../app/ui';
import { useT } from '../i18n';
import type { Lobby, LobbyClass, LobbySeat, LobbyTemplate } from './api';
import { STAT_KEYS } from './types';

export function HeroForm({ lb, seat, takenClasses, onSubmit, testPrefix }: {
  lb: Lobby; seat: LobbySeat; takenClasses: string[]; onSubmit: (hero: Record<string, unknown>) => Promise<void>; testPrefix: string;
}) {
  const t = useT();
  const r = lb.rules;
  const base = () => Object.fromEntries(STAT_KEYS.map((k) => [k, r.base_min])) as Record<string, number>;
  const [name, setName] = useState(seat.hero?.name ?? '');
  const [description, setDescription] = useState(seat.hero?.description ?? '');
  const [template, setTemplate] = useState(seat.hero?.template_id ?? '');
  // null: the cards; a template id or '' (own hero): the name step. A seat that already has a hero opens on its name.
  const [picked, setPicked] = useState<string | null>(seat.hero ? (seat.hero.template_id ?? '') : null);
  const [cls, setCls] = useState(seat.hero?.class_id ?? '');
  const [stats, setStats] = useState<Record<string, number>>(seat.hero?.base_stats ?? base());
  // the class's free points: one select per point ('' = not placed)
  const [free, setFree] = useState<string[]>(() => Object.entries(seat.hero?.bonus ?? {}).flatMap(([k, n]) => Array<string>(n).fill(k)));
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const sum = Object.values(stats).reduce((a, b) => a + b, 0);
  const tpl = lb.templates.find((x) => x.id === template);
  const clsId = tpl ? tpl.class_id : cls;
  const limit = lb.classes.find((c) => c.id === clsId)?.limit;
  const freePoints = lb.classes.find((c) => c.id === clsId)?.free_points ?? 0;
  const bonus = Object.fromEntries(STAT_KEYS.map((k) => [k, free.slice(0, freePoints).filter((x) => x === k).length]).filter(([, n]) => n));
  const full = limit != null && takenClasses.filter((c) => c === clsId).length >= limit;
  // D13: a class penalty is paid from the base points (base >= -modifier); the server refuses anything lower
  const mods = lb.classes.find((c) => c.id === clsId)?.stat_mods ?? {};
  const minFor = (k: string) => Math.max(r.base_min, -(mods[k] ?? 0));
  const low = STAT_KEYS.filter((k) => (stats[k] ?? 0) < minFor(k));
  const statsOk = !!tpl || (sum <= r.budget && low.length === 0 && Object.values(stats).every((v) => v >= r.base_min && v <= r.base_max));
  const ok = name.trim().length > 0 && !!clsId && statsOk && !full;
  const used = (id: string) => takenClasses.filter((c) => c === id).length;
  const taken = (id: string) => {
    const l = lb.classes.find((c) => c.id === id)?.limit;
    return l != null && used(id) >= l ? { used: used(id), n: l } : null;
  };
  const choose = (id: string) => {
    setTemplate(id);
    setPicked(id);
    setErr(null);
  };

  const submit = async () => {
    setBusy(true);
    setErr(null);
    try {
      const extra = freePoints ? { bonus } : {};
      await onSubmit(tpl ? { template_id: tpl.id, name: name.trim(), description: description.trim(), ...extra }
        : { class_id: cls, name: name.trim(), description: description.trim(), base_stats: stats, ...extra });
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
      {picked === null ? (
        <section className="hero-pick" aria-label={t('hero.pick_title')} data-testid={`${testPrefix}-pick`}>
          <h3>{t('hero.pick_title')}</h3>
          <p className="muted small">{t('hero.pick_hint')}</p>
          <div className="hero-cards" role="list">
            {lb.templates.map((x) => (
              <HeroCard key={x.id} tpl={x} cls={lb.classes.find((c) => c.id === x.class_id)} taken={taken(x.class_id)}
                onPick={() => choose(x.id)} testId={`${testPrefix}-pick-${x.id}`} />
            ))}
            <button type="button" role="listitem" className="hero-card hero-card-custom" onClick={() => choose('')} data-testid={`${testPrefix}-pick-custom`}>
              <span className="hero-card-head"><span className="hero-glyph" aria-hidden="true">+</span>
                <span><strong>{t('hero.custom')}</strong></span></span>
              <span className="small">{t('hero.custom_hint')}</span>
            </button>
          </div>
        </section>
      ) : (
        <>
          <div className="hero-picked row">
            <h3 className="grow">{t('hero.name_title')}</h3>
            <button type="button" onClick={() => setPicked(null)} data-testid={`${testPrefix}-change`}>{t('hero.change')}</button>
          </div>
          {tpl && <HeroCard tpl={tpl} cls={lb.classes.find((c) => c.id === tpl.class_id)} taken={null} open testId={`${testPrefix}-template-card`} />}
          <label className="field-block">{t('lobby.hero_name')}
            <input maxLength={40} value={name} onChange={(e) => setName(e.target.value)} data-testid={`${testPrefix}-name`} required autoFocus />
          </label>
      {!tpl && (
        <>
          <fieldset className="class-pick" data-testid={`${testPrefix}-class`}>
            <legend>{t('hero.pick_class')}</legend>
            <div className="class-cards" role="radiogroup">
              {lb.classes.map((c) => {
                const full2 = taken(c.id);
                return (
                  <label key={c.id} className={`class-card${cls === c.id ? ' on' : ''}${full2 ? ' off' : ''}`} title={full2 ? t('hero.class_taken', full2) : undefined}>
                    <input type="radio" name={`${testPrefix}-class`} value={c.id} checked={cls === c.id} disabled={!!full2} onChange={() => setCls(c.id)} data-testid={`${testPrefix}-class-${c.id}`} />
                    <ClassGlyph id={c.id} look={onlyOf(lb.templates, c.id)} />
                    <span><strong>{c.name}</strong><span className="small muted">{roleOf(t, c)}</span>
                      {full2 && <span className="small danger-text">{t('hero.class_taken', full2)}</span>}</span>
                  </label>
                );
              })}
            </div>
          </fieldset>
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
          {Array.from({ length: freePoints }, (_, i) => (
            <label key={i} className="field-block">{t('lobby.free_point')}
              <select value={free[i] ?? ''} onChange={(e) => setFree((o) => Array.from({ length: freePoints }, (_x, j) => (j === i ? e.target.value : o[j] ?? '')))}
                data-testid={`${testPrefix}-free-${i}`}>
                <option value="">{t('lobby.free_point_none')}</option>
                {STAT_KEYS.map((k) => <option key={k} value={k}>{t(`stat.${k}`)}</option>)}
              </select>
            </label>
          ))}
          <label className="field-block">{t('lobby.hero_description')}
            <textarea maxLength={500} rows={2} value={description} onChange={(e) => setDescription(e.target.value)} data-testid={`${testPrefix}-description`} />
          </label>
          {full && <div className="field-error">{t('lobby.class_full')}</div>}
          {err && <div className="notice err" role="alert" data-testid={`${testPrefix}-error`}>{err}</div>}
          {!name.trim() && <div className="muted small" data-testid={`${testPrefix}-name-needed`}>{t('lobby.name_needed')}</div>}
          <button className="primary" type="submit" disabled={!ok || busy} data-testid={`${testPrefix}-ready`}>{t('lobby.confirm_ready')}</button>
        </>
      )}
    </form>
  );
}

type T = ReturnType<typeof useT>;

/** The same rule as on the server (views.hero_look): a hero made by hand looks like the only ready-made one of its class. */
const onlyOf = (list: readonly LobbyTemplate[], cls: string): string | undefined => {
  const same = list.filter((x) => x.class_id === cls);
  return same.length === 1 ? same[0].id : undefined;
};

/** The class's role line: the built-in classes have a localized one; a class from the Workshop shows its own text. */
function roleOf(t: T, c: LobbyClass | undefined): string {
  if (!c) return '';
  const key = `hero.role.${c.id.split('.').pop()}`;
  const v = t(key);
  return v !== key ? v : (c.flavor ?? '');
}

/** The class as its pictogram; in a campaign with painted heroes the only ready-made hero of the class shows its face. */
function ClassGlyph({ id, look }: { id: string; look?: string }) {
  const g = charGlyph({ side: 'hero', ref: '', class_id: id });
  if (heroUrl(look, true)) return <span className="hero-glyph is-face" aria-hidden="true"><HeroPicture look={look} face>{g && <IconSvg name={g} size={30} cc="#f3e2b3" bg="#1d2633" />}</HeroPicture></span>;
  return <span className="hero-glyph" aria-hidden="true">{g ? <IconSvg name={g} size={30} cc="#f3e2b3" bg="#1d2633" /> : '?'}</span>;
}

/** A ready-made hero at a glance: class and role, whether it manages alone, its stats and numbers at the start. */
function HeroCard({ tpl, cls, taken, onPick, open, testId }: {
  tpl: LobbyTemplate; cls: LobbyClass | undefined; taken: { used: number; n: number } | null; onPick?: () => void; open?: boolean; testId: string;
}) {
  const t = useT();
  const [more, setMore] = useState(!!open);
  const st = tpl.start;
  const mods = cls?.stat_mods ?? {};
  const body = (
    <>
      <span className="hero-card-head">
        {heroUrl(tpl.id) ? <span className="hero-figure"><HeroPicture look={tpl.id}><ClassGlyph id={tpl.class_id} /></HeroPicture></span> : <ClassGlyph id={tpl.class_id} />}
        {/* 0.3.2 (owner's remark 5): the badge has its own line under the class, never laid over the name */}
        <span className="grow hero-card-title"><strong>{tpl.name}</strong><span className="small muted">{cls?.name ?? ''}</span>
          {tpl.fit && <span className={`fit-chip fit-${tpl.fit}`} data-testid="hero-fit">{t(`lobby.fit.${tpl.fit}`)}</span>}
        </span>
      </span>
      <span className="small hero-role">{roleOf(t, cls)}</span>
      <span className="small">{t('lobby.start_line', { hp: st.hp, defense: st.defense, movement: st.movement })}</span>
      {(cls?.weapon_categories?.length ?? 0) > 0 && <span className="small muted">{t('hero.weapons', { list: cls!.weapon_categories!.map((w) => t(`hero.weapon.${w}`)).join(', ') })}</span>}
      {taken && <span className="small danger-text" data-testid={`${testId}-taken`}>{t('hero.class_taken', taken)}</span>}
    </>
  );
  const details = more && (
    <div className="hero-more">
      {tpl.flavor && <p className="small">{tpl.flavor}</p>}
      <dl className="hero-stats" aria-label={t('hero.stats')}>
        {STAT_KEYS.map((k) => {
          const m = mods[k] ?? 0;
          return (
            <div key={k} title={t(`lobby.stat_hint.${k}`)}><dt>{t(`stat.${k}`)}</dt>
              <dd>{(tpl.base_stats[k] ?? 0) + m}{m !== 0 && <span className={`small ${m > 0 ? 'ok-text' : 'muted'}`}> ({m > 0 ? '+' : ''}{m})</span>}</dd></div>
          );
        })}
      </dl>
      {st.weapon && <div className="small muted">{t('lobby.weapon_line', { weapon: st.weapon, damage: st.damage, range: st.range })}</div>}
      {st.abilities.length > 0 && <div className="small muted">{t('lobby.abilities', { list: st.abilities.join(', ') })}</div>}
    </div>
  );
  if (!onPick) {
    return <div className="hero-card picked" data-testid={testId}>{body}{details}</div>;
  }
  return (
    <div role="listitem" className={`hero-card${taken ? ' off' : ''}`} data-testid={`${testId}-card`}>
      {body}
      {details}
      <span className="row hero-card-actions">
        <button type="button" className="link" aria-expanded={more} onClick={() => setMore((v) => !v)} data-testid={`${testId}-more`}>{t(more ? 'hero.less' : 'hero.details')}</button>
        <button type="button" className="primary" disabled={!!taken} onClick={onPick} data-testid={testId}>{t('hero.choose')}</button>
      </span>
    </div>
  );
}
