/**
 * /gm — M0 dashboard: calibration, map placement, blackout/publish, and a split
 * preview rendered by the SAME ProjectionCanvas at a virtual output resolution.
 */
import { useEffect, useMemo, useRef, useState } from 'react';
import { validateQuad, type Vec2 } from '../calibration/geometry';
import { ProjectionCanvas, type ProjectionInfo } from '../renderer/ProjectionCanvas';
import { CORNER_COLORS, CORNER_LABELS } from '../renderer/renderTable';
import { publicFromSession, type Placement, type ProjectionProfile, type Scene } from '../shared/protocol';
import { useSession } from '../state/session';

const OUTPUTS = [
  { w: 1920, h: 1080 },
  { w: 1280, h: 720 },
];

const QUAD_ERRORS: Record<string, string> = {
  self_intersecting: 'углы перекрещены (переставлены точки)',
  wrong_order: 'неверный порядок: нужно ЛВ → ПВ → ПН → ЛН по часовой',
  not_convex: '4-угольник невыпуклый',
  degenerate: 'вырожденный 4-угольник',
  out_of_range: 'координата вне допустимого диапазона',
  non_finite: 'нечисловое значение',
  not_four_points: 'нужно ровно 4 точки',
  singular: 'матрица необратима',
};

export function GmPage() {
  const { state, status, displays, send } = useSession('gm');
  const [virtual, setVirtual] = useState(0);
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const [info, setInfo] = useState<ProjectionInfo | null>(null);
  const [draft, setDraft] = useState<ProjectionProfile | null>(null);
  const [split, setSplit] = useState(true);

  // Stable public view: a new object per render would force a full re-render of the preview.
  const pub = useMemo(() => (state ? publicFromSession(state) : null), [state]);
  const projection = state?.projection;
  useEffect(() => {
    if (projection) setDraft(structuredClone(projection));
  }, [projection]);

  if (!state || !draft) return <div className="gm-loading">Подключение к серверу… ({status})</div>;

  const run = async (type: string, payload: object, okText?: string) => {
    const r = await send(type, payload);
    if (r.status === 'committed') setMsg(okText ? { kind: 'ok', text: okText } : null);
    else {
      const code = r.error?.code ?? '';
      const quad = code.startsWith('quad_') ? QUAD_ERRORS[code.slice(5)] : null;
      setMsg({ kind: 'err', text: quad ? `Калибровка отклонена: ${quad}. Сохранённый профиль не изменён.` : (r.error?.message ?? 'Ошибка') });
      if (code.startsWith('quad_')) setDraft(structuredClone(state.projection));
    }
    return r;
  };

  const scene: Scene | null = state.working_scene_id ? state.scenes[state.working_scene_id] : null;
  const out = OUTPUTS[virtual];
  const draftCheck = validateQuad(draft.corners_px, { w: draft.output_w_px, h: draft.output_h_px });

  const placement = (patch: Partial<Placement>) =>
    scene && run('scene.update', { scene_id: scene.id, placement: { ...scene.placement, ...patch } });
  const nudge = (dx: number, dy: number) =>
    scene &&
    placement({
      center_mm: {
        x: scene.placement.center_mm.x + dx * scene.placement.cell_mm,
        y: scene.placement.center_mm.y + dy * scene.placement.cell_mm,
      },
    });

  const applyProfile = (p: ProjectionProfile) =>
    run('projection.set', { ...p, physically_verified: false }, 'Профиль сохранён — требуется проверка линейкой');

  const resetCorners = () => {
    const w = draft.output_w_px, h = draft.output_h_px;
    applyProfile({ ...draft, corners_px: [{ x: 0, y: 0 }, { x: w, y: 0 }, { x: w, y: h }, { x: 0, y: h }] });
  };

  const openDisplay = () => window.open('/display', 'tabletop-display', 'popup,width=960,height=540');

  return (
    <div className="gm">
      <header className="gm-bar">
        <strong>Tabletop Engine · GM</strong>
        <span className={`pill ${status}`}>{status === 'online' ? 'связь есть' : status === 'offline' ? 'нет связи' : 'подключение'}</span>
        <span className="pill" data-testid="revision">рев. {state.revision} · сохранено</span>
        <span className="grow" />
        <button className={state.blackout ? 'danger on' : 'danger'} onClick={() => run('blackout.set', { on: !state.blackout })} data-testid="blackout">
          {state.blackout ? 'Blackout ВКЛ — снять' : 'Скрыть поле (blackout)'}
        </button>
        <button onClick={openDisplay}>Открыть игровой экран</button>
        <button onClick={() => setSplit(!split)}>{split ? 'Скрыть превью' : 'Показать превью'}</button>
      </header>

      <div className="gm-body">
        <aside className="gm-panel">
          <section>
            <h3>Сцена</h3>
            {scene && (
              <>
                <div className="row">
                  <span>{scene.name}</span>
                  {state.published_scene_id === scene.id ? <span className="pill ok">опубликована</span> : <span className="pill warn">не опубликована</span>}
                </div>
                <button onClick={() => run('scene.publish', { scene_id: scene.id }, 'Сцена опубликована')} disabled={state.published_scene_id === scene.id} data-testid="publish">
                  Опубликовать сцену
                </button>
              </>
            )}
            <label className="row">
              <input type="checkbox" checked={state.test_pattern} onChange={(e) => run('test_pattern.set', { on: e.target.checked })} data-testid="test-pattern" />
              Калибровочная решётка на выходе
            </label>
          </section>

          {scene && (
            <section>
              <h3>Карта</h3>
              <div className="row">
                Масштаб:
                <select value={scene.placement.scale_mode} onChange={(e) => placement({ scale_mode: e.target.value as Placement['scale_mode'] })}>
                  <option value="true">Истинный (true scale)</option>
                  <option value="fit">Вписать в стол</option>
                </select>
              </div>
              {scene.placement.scale_mode === 'fit' && (
                <p className="warn-text">Физический масштаб не гарантируется — клетки не равны {scene.placement.cell_mm} мм.</p>
              )}
              <div className="row">
                Клетка, мм:
                {[25.4, 32].map((v) => (
                  <button key={v} className={scene.placement.cell_mm === v ? 'on' : ''} onClick={() => placement({ cell_mm: v })}>
                    {String(v).replace('.', ',')}
                  </button>
                ))}
                <NumberInput value={scene.placement.cell_mm} min={1} max={200} onCommit={(v) => placement({ cell_mm: v })} />
              </div>
              <div className="row">
                Клетка на карте, px:
                <NumberInput value={scene.grid.map_cell_px} min={3} max={2000}
                  onCommit={(v) => run('scene.update', { scene_id: scene.id, grid: { ...scene.grid, map_cell_px: v } })} />
              </div>
              <div className="row">
                Поворот:
                {([0, 90, 180, 270] as const).map((r) => (
                  <button key={r} className={scene.placement.rotation === r ? 'on' : ''} onClick={() => placement({ rotation: r })}>{r}°</button>
                ))}
              </div>
              <div className="row">
                Сдвиг на клетку:
                <button onClick={() => nudge(-1, 0)}>←</button>
                <button onClick={() => nudge(1, 0)}>→</button>
                <button onClick={() => nudge(0, -1)}>↑</button>
                <button onClick={() => nudge(0, 1)}>↓</button>
              </div>
              <div className="row">
                Сетка:
                <select value={scene.grid.kind} onChange={(e) => run('scene.update', { scene_id: scene.id, grid: { ...scene.grid, kind: e.target.value } })}>
                  <option value="square">квадратная</option>
                  <option value="none">нет</option>
                </select>
                <input type="range" min={0} max={1} step={0.05} value={scene.grid.opacity}
                  onChange={(e) => run('scene.update', { scene_id: scene.id, grid: { ...scene.grid, opacity: Number(e.target.value) } })} />
              </div>
            </section>
          )}

          <section>
            <h3>Калибровка стола</h3>
            <div className="row">
              Поле, мм:
              <NumberInput value={draft.table_w_mm} min={51} max={5000} onCommit={(v) => applyProfile({ ...draft, table_w_mm: v })} />×
              <NumberInput value={draft.table_h_mm} min={51} max={5000} onCommit={(v) => applyProfile({ ...draft, table_h_mm: v })} />
            </div>
            <div className="row">
              Выход профиля:
              <select
                value={`${draft.output_w_px}x${draft.output_h_px}`}
                onChange={(e) => {
                  const [w, h] = e.target.value.split('x').map(Number);
                  const sx = w / draft.output_w_px, sy = h / draft.output_h_px;
                  applyProfile({ ...draft, output_w_px: w, output_h_px: h, corners_px: draft.corners_px.map((c) => ({ x: c.x * sx, y: c.y * sy })) });
                }}
              >
                {OUTPUTS.map((o) => <option key={o.w} value={`${o.w}x${o.h}`}>{o.w} × {o.h}</option>)}
              </select>
            </div>
            <table className="corners">
              <tbody>
                {draft.corners_px.map((c, i) => (
                  <tr key={i}>
                    <td style={{ color: CORNER_COLORS[i] }}>{CORNER_LABELS[i]}</td>
                    {(['x', 'y'] as const).map((ax) => (
                      <td key={ax}>
                        <NumberInput value={Math.round(c[ax] * 10) / 10} min={-10000} max={20000}
                          onCommit={(v) => applyProfile({ ...draft, corners_px: draft.corners_px.map((p, j) => (j === i ? { ...p, [ax]: v } : p)) })} />
                      </td>
                    ))}
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="row">
              <button onClick={resetCorners}>Сбросить углы</button>
            </div>
            <p className="hint">
              Перетаскивайте цветные углы в превью, совмещая их с углами измеренного прямоугольника на столе. Затем включите решётку и проверьте линейкой 100 мм и 127 мм.
            </p>
            {!draftCheck.ok && <p className="warn-text">Черновик некорректен: {QUAD_ERRORS[draftCheck.error!]}</p>}
          </section>

          <section>
            <h3>Игровые экраны</h3>
            {displays.length === 0 && <p className="hint">Нет подключённых экранов /display.</p>}
            {displays.map((d, i) => {
              const mismatch = d.width !== state.projection.output_w_px || d.height !== state.projection.output_h_px;
              return (
                <div key={i} className="row">
                  Экран {i + 1}: {d.width}×{d.height} (dpr {d.dpr})
                  {mismatch ? <span className="pill warn">не совпадает с профилем — требуется проверка</span> : <span className="pill ok">совпадает</span>}
                </div>
              );
            })}
          </section>
          {msg && <div className={`toast ${msg.kind}`} onClick={() => setMsg(null)} data-testid="toast">{msg.text}</div>}
        </aside>

        {split && (
          <main className="gm-preview">
            <div className="row">
              Превью выхода:
              {OUTPUTS.map((o, i) => (
                <button key={i} className={virtual === i ? 'on' : ''} onClick={() => setVirtual(i)}>{o.w}×{o.h}</button>
              ))}
              {info?.mismatch && <span className="pill warn">виртуальный выход ≠ профиль: геометрия пересчитана, масштаб не гарантирован</span>}
              {info?.mode === 'canvas2d' && <span className="pill warn">WebGL2 недоступен: перспектива не корректируется</span>}
            </div>
            <div className="preview-frame" style={{ aspectRatio: `${out.w} / ${out.h}` }} data-testid="preview-frame">
              <ProjectionCanvas state={pub} outW={out.w} outH={out.h} onInfo={setInfo} style={{ width: '100%', height: '100%', display: 'block' }} />
              <CornerHandles
                corners={draft.corners_px}
                profile={draft}
                outW={out.w}
                outH={out.h}
                onDrag={(corners) => setDraft({ ...draft, corners_px: corners })}
                onCommit={(corners) => applyProfile({ ...draft, corners_px: corners })}
              />
            </div>
            <p className="hint">
              Превью рендерится тем же кодом, что и /display, в {out.w}×{out.h} device px; CSS-размер панели не влияет на масштаб и профиль.
            </p>
          </main>
        )}
      </div>
    </div>
  );
}

function CornerHandles(props: {
  corners: Vec2[];
  profile: ProjectionProfile;
  outW: number;
  outH: number;
  onDrag: (c: Vec2[]) => void;
  onCommit: (c: Vec2[]) => void;
}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const drag = useRef<{ i: number; corners: Vec2[] } | null>(null);
  // Handles are stored in PROFILE pixels; the preview may show a different virtual output.
  const sx = props.outW / props.profile.output_w_px, sy = props.outH / props.profile.output_h_px;

  const toProfile = (e: React.PointerEvent): Vec2 => {
    const r = svgRef.current!.getBoundingClientRect();
    return { x: (((e.clientX - r.left) / r.width) * props.outW) / sx, y: (((e.clientY - r.top) / r.height) * props.outH) / sy };
  };

  return (
    <svg
      ref={svgRef}
      className="corner-handles"
      viewBox={`0 0 ${props.outW} ${props.outH}`}
      onPointerMove={(e) => {
        const d = drag.current;
        if (!d) return;
        const p = toProfile(e);
        d.corners = d.corners.map((c, j) => (j === d.i ? { x: Math.round(p.x), y: Math.round(p.y) } : c));
        props.onDrag(d.corners);
      }}
      onPointerUp={() => {
        if (drag.current) props.onCommit(drag.current.corners);
        drag.current = null;
      }}
    >
      <polygon points={props.corners.map((c) => `${c.x * sx},${c.y * sy}`).join(' ')} fill="none" stroke="#ffffff88" strokeDasharray="12 8" strokeWidth={2} />
      {props.corners.map((c, i) => (
        <circle
          key={i}
          cx={c.x * sx}
          cy={c.y * sy}
          r={Math.max(props.outW, props.outH) / 80}
          fill={CORNER_COLORS[i]}
          fillOpacity={0.7}
          stroke="#000"
          strokeWidth={3}
          style={{ cursor: 'grab' }}
          onPointerDown={(e) => {
            svgRef.current!.setPointerCapture(e.pointerId);
            drag.current = { i, corners: props.corners };
          }}
        />
      ))}
    </svg>
  );
}

function NumberInput(props: { value: number; min: number; max: number; onCommit: (v: number) => void }) {
  const [text, setText] = useState(String(props.value));
  const [shown, setShown] = useState(props.value);
  if (shown !== props.value) {
    setShown(props.value);
    setText(String(props.value));
  }
  const commit = () => {
    const v = Number(text.replace(',', '.'));
    if (Number.isFinite(v) && v >= props.min && v <= props.max) {
      if (v !== props.value) props.onCommit(v);
    } else setText(String(props.value));
  };
  return (
    <input
      className="num"
      inputMode="decimal"
      value={text}
      onChange={(e) => setText(e.target.value)}
      onBlur={commit}
      onKeyDown={(e) => e.key === 'Enter' && commit()}
    />
  );
}
