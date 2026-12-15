/**
 * Story stages ("beats") and scripted events: play mode for the session and a form
 * editor. The server validates every reference and runs events atomically; the editor
 * only prepares a draft and sends it as one `story.configure` command.
 */
import { useCallback, useEffect, useState } from 'react';
import { eventStatus, type Action, type Beat, type EventDef, type SessionState } from '../shared/protocol';
import type { GmCtx } from './ui';
import { newId } from '../state/session';

const STATUS: Record<string, string> = { available: 'доступно', done: 'выполнено', unavailable: 'недоступно' };

interface LogEntry { execution_id: string; event_id: string; name: string; cause: string; initiator: string; created_at: string }

export function StoryTab({ ctx, liveTick }: { ctx: GmCtx; liveTick: number }) {
  const [mode, setMode] = useState<'play' | 'edit'>('play');
  return (
    <div className="tab-page">
      <div className="row">
        <button className={mode === 'play' ? 'on' : ''} onClick={() => setMode('play')}>Ведение</button>
        <button className={mode === 'edit' ? 'on' : ''} onClick={() => setMode('edit')} data-testid="story-edit">Редактор сюжета</button>
      </div>
      {mode === 'play' ? <StoryPlay ctx={ctx} liveTick={liveTick} /> : <StoryEditor ctx={ctx} onDone={() => setMode('play')} />}
    </div>
  );
}

function StoryPlay({ ctx, liveTick }: { ctx: GmCtx; liveTick: number }) {
  const { state, run, sessionId } = ctx;
  const [log, setLog] = useState<LogEntry[]>([]);
  const beats = state.story.beats;
  const cur = beats.find((b) => b.id === state.story.current_beat_id) ?? null;
  const name = (id: string) => beats.find((b) => b.id === id)?.name ?? id;

  const loadLog = useCallback(
    () => fetch(`/api/sessions/${sessionId}/events/log?limit=30`).then((r) => r.json()).then((b) => setLog(b.executions), () => {}),
    [sessionId],
  );
  useEffect(() => {
    loadLog();
  }, [loadLog, liveTick, state.revision]);

  const trigger = (e: EventDef) => {
    if (e.confirm && !window.confirm(`Выполнить «${e.name}»?`)) return;
    run('event.trigger', { event_id: e.id }, `Событие «${e.name}» выполнено`);
  };
  const go = (to: string, force = false) => run('story.advance', { from_beat_id: state.story.current_beat_id, to_beat_id: to, force });

  return (
    <div className="story-grid">
      <section>
        <h3>Этап</h3>
        {beats.length === 0 && <p className="hint">Этапов нет. Создайте их в редакторе сюжета — или ведите игру без сюжета.</p>}
        {cur && <p className="current-beat" data-testid="current-beat">{cur.name}</p>}
        {!cur && beats.length > 0 && <p className="hint">Игра ещё не начата.</p>}
        <div className="col">
          {(cur ? cur.next : beats.slice(0, 1).map((b) => b.id)).map((id) => (
            <button key={id} onClick={() => go(id)} data-testid={`go-${id}`}>→ {name(id)}</button>
          ))}
        </div>
        {beats.length > 0 && (
          <details>
            <summary>Перейти на любой этап</summary>
            {beats.map((b) => (
              <button key={b.id} className="link" onClick={() => window.confirm(`Перейти на «${b.name}»? События входа выполнятся, если ещё не выполнялись.`) && go(b.id, true)}>
                {b.name}
              </button>
            ))}
          </details>
        )}
      </section>
      <section>
        <h3>События</h3>
        {state.events.length === 0 && <p className="hint">Событий нет.</p>}
        {state.events.map((e) => {
          const st = eventStatus(state, e);
          return (
            <div key={e.id} className={`row event ${st}`}>
              <span className="grow">{e.name}{!e.remote && <span className="pill">только ПК</span>}</span>
              <span className={`pill ${st === 'available' ? 'ok' : ''}`}>{STATUS[st]}</span>
              <button disabled={st !== 'available'} onClick={() => trigger(e)} data-testid={`trigger-${e.id}`}>Выполнить</button>
            </div>
          );
        })}
        {state.events.length > 0 && (
          <button onClick={() => window.confirm('Сбросить отметки «выполнено» у всех событий? Последствия на карте не откатываются.') && run('event.reset', {}, 'События сброшены')}>
            Сбросить выполненные
          </button>
        )}
      </section>
      <section>
        <h3>Журнал</h3>
        {log.length === 0 && <p className="hint">Пока ничего не происходило.</p>}
        {log.map((l) => (
          <div key={l.execution_id} className="row log">
            <span className="muted">{new Date(l.created_at).toLocaleTimeString()}</span>
            <span className="grow">{l.name}</span>
            <span className="muted">{l.cause === 'manual' ? (l.initiator.startsWith('remote') ? 'с телефона' : 'вручную') : 'при входе в этап'}</span>
          </div>
        ))}
      </section>
    </div>
  );
}

// --- editor -----------------------------------------------------------------------------------

const rid = (p: string) => `${p}-${newId().slice(0, 8)}`;

const ACTION_LABELS: Record<Action['type'], string> = {
  'fog.reveal_region': 'Открыть область',
  'fog.hide_region': 'Скрыть область',
  'token.show': 'Показать маркер',
  'token.hide': 'Скрыть маркер',
  'scene.publish': 'Вывести сцену на стол',
  'blackout.on': 'Затемнить стол (blackout)',
  'flag.set': 'Установить флаг',
};

function defaultAction(type: Action['type'], s: SessionState): Action {
  const sc = Object.values(s.scenes)[0];
  const sid = s.working_scene_id ?? sc?.id ?? '';
  const scene = s.scenes[sid];
  switch (type) {
    case 'fog.reveal_region':
    case 'fog.hide_region':
      return { type, scene_id: sid, region_id: Object.keys(scene?.regions ?? {})[0] ?? '' };
    case 'token.show':
    case 'token.hide':
      return { type, scene_id: sid, token_id: Object.keys(scene?.tokens ?? {})[0] ?? '' };
    case 'scene.publish':
      return { type, scene_id: sid };
    case 'blackout.on':
      return { type };
    case 'flag.set':
      return { type, name: 'flag', value: true };
  }
}

function StoryEditor({ ctx, onDone }: { ctx: GmCtx; onDone: () => void }) {
  const { state, run } = ctx;
  const [beats, setBeats] = useState<Beat[]>(() => structuredClone(state.story.beats));
  const [events, setEvents] = useState<EventDef[]>(() => structuredClone(state.events));
  const scenes = Object.values(state.scenes);

  const save = async () => {
    const r = await run('story.configure', { beats, events }, 'Сюжет сохранён');
    if (r.status === 'committed') onDone();
  };
  const setBeat = (i: number, b: Beat) => setBeats(beats.map((x, j) => (j === i ? b : x)));
  const setEvent = (i: number, e: EventDef) => setEvents(events.map((x, j) => (j === i ? e : x)));
  const removeBeat = (id: string) => {
    setBeats(beats.filter((b) => b.id !== id).map((b) => ({ ...b, next: b.next.filter((n) => n !== id) })));
    setEvents(events.map((e) => ({ ...e, beat_ids: e.beat_ids.filter((b) => b !== id) })));
  };
  const removeEvent = (id: string) => {
    setEvents(events.filter((e) => e.id !== id));
    setBeats(beats.map((b) => ({ ...b, on_enter: b.on_enter.filter((x) => x !== id) })));
  };
  const toggle = (list: string[], id: string, on: boolean) => (on ? [...list, id] : list.filter((x) => x !== id));

  return (
    <div className="story-editor">
      <div className="row">
        <button className="primary" onClick={save} data-testid="story-save">Сохранить сюжет</button>
        <button onClick={onDone}>Отмена</button>
        <span className="hint">Изменения применяются только после «Сохранить». Сервер проверит все ссылки.</span>
      </div>
      <section>
        <h3>Этапы</h3>
        {beats.map((b, i) => (
          <div key={b.id} className="card">
            <div className="row">
              <input value={b.name} maxLength={80} onChange={(e) => setBeat(i, { ...b, name: e.target.value })} />
              <button onClick={() => removeBeat(b.id)}>Удалить</button>
            </div>
            <div className="row wrap">
              Дальше можно перейти в:
              {beats.filter((x) => x.id !== b.id).map((x) => (
                <label key={x.id}><input type="checkbox" checked={b.next.includes(x.id)} onChange={(e) => setBeat(i, { ...b, next: toggle(b.next, x.id, e.target.checked) })} />{x.name}</label>
              ))}
            </div>
            <div className="row wrap">
              При входе выполнить:
              {events.map((x) => (
                <label key={x.id}><input type="checkbox" checked={b.on_enter.includes(x.id)} onChange={(e) => setBeat(i, { ...b, on_enter: toggle(b.on_enter, x.id, e.target.checked) })} />{x.name}</label>
              ))}
            </div>
          </div>
        ))}
        <button onClick={() => setBeats([...beats, { id: rid('b'), name: `Этап ${beats.length + 1}`, next: [], on_enter: [] }])}>＋ Этап</button>
      </section>
      <section>
        <h3>События</h3>
        {events.map((e, i) => (
          <div key={e.id} className="card">
            <div className="row">
              <input value={e.name} maxLength={80} onChange={(x) => setEvent(i, { ...e, name: x.target.value })} />
              <button onClick={() => removeEvent(e.id)}>Удалить</button>
            </div>
            <div className="row wrap">
              Доступно на сцене:
              <select value={e.scene_id ?? ''} onChange={(x) => setEvent(i, { ...e, scene_id: x.target.value || null })}>
                <option value="">любой</option>
                {scenes.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
              </select>
            </div>
            {beats.length > 0 && (
              <div className="row wrap">
                Только на этапах:
                {beats.map((b) => (
                  <label key={b.id}><input type="checkbox" checked={e.beat_ids.includes(b.id)} onChange={(x) => setEvent(i, { ...e, beat_ids: toggle(e.beat_ids, b.id, x.target.checked) })} />{b.name}</label>
                ))}
                {e.beat_ids.length === 0 && <span className="muted">(на любом)</span>}
              </div>
            )}
            <div className="row wrap">
              <label><input type="checkbox" checked={e.one_shot} onChange={(x) => setEvent(i, { ...e, one_shot: x.target.checked })} />однократное</label>
              <label><input type="checkbox" checked={e.remote} onChange={(x) => setEvent(i, { ...e, remote: x.target.checked })} />доступно с телефона</label>
              <label><input type="checkbox" checked={e.confirm} onChange={(x) => setEvent(i, { ...e, confirm: x.target.checked })} />спрашивать подтверждение</label>
            </div>
            <div className="actions">
              {e.actions.map((a, j) => (
                <ActionRow key={j} action={a} state={state}
                  onChange={(na) => setEvent(i, { ...e, actions: e.actions.map((x, k) => (k === j ? na : x)) })}
                  onRemove={() => setEvent(i, { ...e, actions: e.actions.filter((_, k) => k !== j) })} />
              ))}
              <select value="" onChange={(x) => x.target.value && setEvent(i, { ...e, actions: [...e.actions, defaultAction(x.target.value as Action['type'], state)] })}>
                <option value="">＋ добавить действие…</option>
                {Object.entries(ACTION_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
              </select>
              {e.actions.length === 0 && <span className="warn-text">Нужно хотя бы одно действие.</span>}
            </div>
          </div>
        ))}
        <button onClick={() => setEvents([...events, { id: rid('ev'), name: `Событие ${events.length + 1}`, scene_id: null, beat_ids: [], actions: [], one_shot: true, remote: true, confirm: false }])}>
          ＋ Событие
        </button>
        <p className="hint">Событие не может снять blackout: снять затемнение можно только вручную.</p>
      </section>
    </div>
  );
}

function ActionRow(props: { action: Action; state: SessionState; onChange: (a: Action) => void; onRemove: () => void }) {
  const { action: a, state } = props;
  const scenes = Object.values(state.scenes);
  const scene = 'scene_id' in a ? state.scenes[a.scene_id] : null;
  return (
    <div className="row wrap action">
      <strong>{ACTION_LABELS[a.type]}</strong>
      {'scene_id' in a && (
        <select value={a.scene_id} onChange={(e) => props.onChange({ ...defaultAction(a.type, { ...state, working_scene_id: e.target.value }), scene_id: e.target.value } as Action)}>
          {scenes.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
        </select>
      )}
      {'region_id' in a && (
        <select value={a.region_id} onChange={(e) => props.onChange({ ...a, region_id: e.target.value })}>
          {Object.values(scene?.regions ?? {}).map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
        </select>
      )}
      {'token_id' in a && (
        <select value={a.token_id} onChange={(e) => props.onChange({ ...a, token_id: e.target.value })}>
          {Object.values(scene?.tokens ?? {}).map((t) => <option key={t.id} value={t.id}>{t.label || t.id}</option>)}
        </select>
      )}
      {a.type === 'flag.set' && (
        <>
          <input value={a.name} maxLength={64} onChange={(e) => props.onChange({ ...a, name: e.target.value.replace(/[^A-Za-z0-9_-]/g, '') })} />
          =
          <input value={String(a.value)} maxLength={40} onChange={(e) => props.onChange({ ...a, value: e.target.value === 'true' ? true : e.target.value === 'false' ? false : e.target.value })} />
        </>
      )}
      <button onClick={props.onRemove} title="Убрать действие">✕</button>
    </div>
  );
}
