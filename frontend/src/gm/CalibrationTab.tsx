/**
 * Projection calibration: table size, projector output, 4 corners (keystone), saved
 * profiles, and the explicit "measured with a ruler" mark. The split preview is the SAME
 * ProjectionCanvas as /display at a virtual output — a virtual check, never a substitute
 * for measuring the real projected image.
 */
import { useEffect, useRef, useState } from 'react';
import { validateQuad, type Vec2 } from '../calibration/geometry';
import { ProjectionCanvas, type ProjectionInfo } from '../renderer/ProjectionCanvas';
import { CORNER_COLORS, CORNER_LABELS } from '../renderer/renderTable';
import type { DisplayInfo, ProjectionProfile, PublicState } from '../shared/protocol';
import { NumberInput, QUAD_ERRORS, TextInput, type GmCtx } from './ui';

export const OUTPUTS = [
  { w: 1920, h: 1080, label: '1920×1080 (16:9)' },
  { w: 1280, h: 720, label: '1280×720 (16:9)' },
  { w: 1920, h: 1200, label: '1920×1200 (16:10)' },
  { w: 1024, h: 768, label: '1024×768 (4:3)' },
  { w: 3840, h: 2160, label: '3840×2160 (4K)' },
];

interface SavedProfile { id: string; name: string; updated_at: string }

export function CalibrationTab(props: { ctx: GmCtx; pub: PublicState | null; displays: DisplayInfo[] }) {
  const { state, run, sessionId } = props.ctx;
  const [draft, setDraft] = useState<ProjectionProfile>(() => structuredClone(state.projection));
  const [shown, setShown] = useState(state.projection);
  const [virtual, setVirtual] = useState(0);
  const [info, setInfo] = useState<ProjectionInfo | null>(null);
  const [profiles, setProfiles] = useState<SavedProfile[]>([]);
  const projection = state.projection;
  if (shown !== projection) { // server profile changed: the draft follows it
    setShown(projection);
    setDraft(structuredClone(projection));
  }
  const loadProfiles = () => fetch('/api/projection-profiles').then((r) => r.json()).then((b) => setProfiles(b.profiles), () => {});
  useEffect(() => {
    loadProfiles();
  }, []);

  const out = OUTPUTS[virtual];
  const check = validateQuad(draft.corners_px, { w: draft.output_w_px, h: draft.output_h_px });
  const apply = async (p: ProjectionProfile) => {
    const r = await run('projection.set', p, 'Профиль применён — проверьте линейкой на столе');
    if (r.status !== 'committed') setDraft(structuredClone(state.projection));
  };
  const resetCorners = () => {
    const w = draft.output_w_px, h = draft.output_h_px;
    apply({ ...draft, corners_px: [{ x: 0, y: 0 }, { x: w, y: 0 }, { x: w, y: h }, { x: 0, y: h }] });
  };
  const display = props.displays[0];

  return (
    <div className="tab-split">
      <aside className="gm-panel">
        <section>
          <h3>Шаг 1. Игровой экран</h3>
          <p className="hint">
            Откройте игровой экран, перетащите окно на проектор (или второй монитор) и дважды щёлкните по нему для
            полноэкранного режима. Без проектора окно можно просто оставить рядом — всё работает и так.
          </p>
          {props.displays.length === 0 && <p className="hint">Нет подключённых игровых экранов.</p>}
          {props.displays.map((d, i) => {
            const mismatch = d.width !== projection.output_w_px || d.height !== projection.output_h_px;
            return (
              <div key={i} className="row">
                Экран {i + 1}: {d.width}×{d.height} (dpr {d.dpr})
                {mismatch ? <span className="pill warn">не совпадает с профилем</span> : <span className="pill ok">совпадает</span>}
              </div>
            );
          })}
          {display && (display.width !== projection.output_w_px || display.height !== projection.output_h_px) && (
            <button
              onClick={() => {
                const sx = display.width / draft.output_w_px, sy = display.height / draft.output_h_px;
                apply({ ...draft, output_w_px: display.width, output_h_px: display.height,
                  corners_px: draft.corners_px.map((c) => ({ x: c.x * sx, y: c.y * sy })) });
              }}
            >
              Взять разрешение экрана {display.width}×{display.height}
            </button>
          )}
        </section>

        <section>
          <h3>Шаг 2. Размер поля</h3>
          <p className="hint">Измерьте рулеткой прямоугольник на столе, куда будет проецироваться карта.</p>
          <div className="row">
            Поле, мм:
            <NumberInput value={draft.table_w_mm} min={51} max={5000} onCommit={(v) => apply({ ...draft, table_w_mm: v })} testId="table-w" />×
            <NumberInput value={draft.table_h_mm} min={51} max={5000} onCommit={(v) => apply({ ...draft, table_h_mm: v })} testId="table-h" />
          </div>
          <div className="row">
            Выход проектора, px:
            <NumberInput value={draft.output_w_px} min={320} max={8192} onCommit={(v) => apply({ ...draft, output_w_px: Math.round(v) })} />×
            <NumberInput value={draft.output_h_px} min={240} max={8192} onCommit={(v) => apply({ ...draft, output_h_px: Math.round(v) })} />
          </div>
        </section>

        <section>
          <h3>Шаг 3. Углы</h3>
          <label className="row">
            <input type="checkbox" checked={state.test_pattern} onChange={(e) => run('test_pattern.set', { on: e.target.checked })} data-testid="test-pattern" />
            Показать калибровочную решётку
          </label>
          <label className="row">
            <input type="checkbox" checked={!state.blackout} onChange={(e) => run('blackout.set', { on: !e.target.checked })} data-testid="table-lit" />
            Включить проектор (снять затемнение стола)
          </label>
          <p className="hint">Перетаскивайте цветные углы в превью справа, совмещая их с углами измеренного прямоугольника на столе.</p>
          <table className="corners">
            <tbody>
              {draft.corners_px.map((c, i) => (
                <tr key={i}>
                  <td style={{ color: CORNER_COLORS[i] }}>{CORNER_LABELS[i]}</td>
                  {(['x', 'y'] as const).map((ax) => (
                    <td key={ax}>
                      <NumberInput value={Math.round(c[ax] * 10) / 10} min={-10000} max={20000} testId={`corner-${i}-${ax}`}
                        onCommit={(v) => apply({ ...draft, corners_px: draft.corners_px.map((p, j) => (j === i ? { ...p, [ax]: v } : p)) })} />
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
          <button onClick={resetCorners}>Сбросить углы</button>
          {!check.ok && <p className="warn-text">Черновик некорректен: {QUAD_ERRORS[check.error!]}</p>}
        </section>

        <section>
          <h3>Шаг 4. Проверка линейкой</h3>
          <p className="hint">
            Положите линейку на стол: отрезок «100 мм» и пять клеток «127 мм» на решётке должны совпасть с реальными
            размерами. Совпадение в превью — это только виртуальная проверка.
          </p>
          <label className="row">
            <input type="checkbox" checked={projection.physically_verified} data-testid="verified"
              onChange={(e) => run('projection.mark_verified', { verified: e.target.checked })} />
            Проверено линейкой на реальном столе
          </label>
          {!projection.physically_verified && <p className="warn-text">Физический масштаб не подтверждён.</p>}
        </section>

        <section>
          <h3>Профили</h3>
          <div className="row">
            <SaveProfile onSave={(name) => run('projection.save_profile', { name }, 'Профиль сохранён').then(loadProfiles)} />
          </div>
          {profiles.map((p) => (
            <div key={p.id} className="row">
              <span className="grow">{p.name}</span>
              <button onClick={() => run('projection.load_profile', { profile_id: p.id }, `Загружен профиль «${p.name}»`)}>Загрузить</button>
            </div>
          ))}
        </section>
      </aside>

      <main className="gm-preview">
        <div className="row">
          Виртуальный выход:
          <select value={virtual} onChange={(e) => setVirtual(Number(e.target.value))}>
            {OUTPUTS.map((o, i) => <option key={i} value={i}>{o.label}</option>)}
          </select>
          {info?.mismatch && <span className="pill warn">выход ≠ профиль: геометрия пересчитана с сохранением пропорций</span>}
          {info?.mode === 'canvas2d' && <span className="pill warn">WebGL2 недоступен: перспектива не корректируется</span>}
        </div>
        <div className="preview-frame" style={{ aspectRatio: `${out.w} / ${out.h}` }} data-testid="preview-frame">
          <ProjectionCanvas state={props.pub} sessionId={sessionId} outW={out.w} outH={out.h} onInfo={setInfo}
            style={{ width: '100%', height: '100%', display: 'block' }} />
          <CornerHandles corners={draft.corners_px} profile={draft} outW={out.w} outH={out.h}
            onDrag={(corners) => setDraft({ ...draft, corners_px: corners })}
            onCommit={(corners) => apply({ ...draft, corners_px: corners })} />
        </div>
        <p className="hint">
          Превью рендерится тем же кодом, что и игровой экран, в {out.w}×{out.h} px. Размер панели не влияет на масштаб.
        </p>
      </main>
    </div>
  );
}

function SaveProfile(props: { onSave: (name: string) => void }) {
  const [name, setName] = useState('');
  return (
    <>
      <input value={name} placeholder="Название профиля" maxLength={80} onChange={(e) => setName(e.target.value)} />
      <button disabled={!name.trim()} onClick={() => { props.onSave(name.trim()); setName(''); }}>Сохранить</button>
    </>
  );
}

function CornerHandles(props: {
  corners: Vec2[]; profile: ProjectionProfile; outW: number; outH: number;
  onDrag: (c: Vec2[]) => void; onCommit: (c: Vec2[]) => void;
}) {
  const svgRef = useRef<SVGSVGElement>(null);
  const drag = useRef<{ i: number; corners: Vec2[] } | null>(null);
  // Handles are stored in PROFILE pixels; the preview may show a different virtual output
  // (rescaleForOutput letterboxes uniformly — mirror it so handles sit on the drawn corners).
  const s = Math.min(props.outW / props.profile.output_w_px, props.outH / props.profile.output_h_px);
  const ox = (props.outW - props.profile.output_w_px * s) / 2, oy = (props.outH - props.profile.output_h_px * s) / 2;

  const toProfile = (e: React.PointerEvent): Vec2 => {
    const r = svgRef.current!.getBoundingClientRect();
    const x = ((e.clientX - r.left) / r.width) * props.outW, y = ((e.clientY - r.top) / r.height) * props.outH;
    return { x: (x - ox) / s, y: (y - oy) / s };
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
      <polygon points={props.corners.map((c) => `${ox + c.x * s},${oy + c.y * s}`).join(' ')} fill="none" stroke="#ffffff88" strokeDasharray="12 8" strokeWidth={2} />
      {props.corners.map((c, i) => (
        <circle key={i} cx={ox + c.x * s} cy={oy + c.y * s} r={Math.max(props.outW, props.outH) / 80}
          fill={CORNER_COLORS[i]} fillOpacity={0.7} stroke="#000" strokeWidth={3} style={{ cursor: 'grab' }}
          onPointerDown={(e) => {
            svgRef.current!.setPointerCapture(e.pointerId);
            drag.current = { i, corners: props.corners };
          }} />
      ))}
    </svg>
  );
}

export { TextInput };
