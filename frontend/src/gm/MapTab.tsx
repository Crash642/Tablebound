import { useRef, useState } from 'react';
import { ProjectionCanvas } from '../renderer/ProjectionCanvas';
import type { Grid, Placement, PublicState, Scene } from '../shared/protocol';
import { MapEditor, type Tool, type ToolOptions } from './MapEditor';
import { NumberInput, TextInput, type GmCtx } from './ui';

const TOOLS: { id: Tool; label: string; hint: string }[] = [
  { id: 'select', label: '✋ Выбор', hint: 'Перетаскивайте маркеры; по пустому месту — двигать карту. Колесо — масштаб.' },
  { id: 'reveal', label: '🖌 Открыть', hint: 'Проведите кистью, чтобы открыть часть карты игрокам.' },
  { id: 'hide', label: '🖌 Скрыть', hint: 'Проведите кистью, чтобы снова скрыть часть карты.' },
  { id: 'rect-reveal', label: '▭ Открыть', hint: 'Растяните прямоугольник, чтобы открыть область.' },
  { id: 'rect-hide', label: '▭ Скрыть', hint: 'Растяните прямоугольник, чтобы скрыть область.' },
  { id: 'region', label: '⬚ Область', hint: 'Растяните прямоугольник и назовите область — её можно открывать кнопкой или событием.' },
  { id: 'token', label: '● Маркер', hint: 'Щёлкните по карте, чтобы поставить маркер.' },
  { id: 'ruler', label: '📏 Линейка', hint: 'Протяните линию: расстояние в клетках, игровых единицах и сантиметрах на столе.' },
  { id: 'grid', label: '# Клетка', hint: 'Протяните линию от угла клетки через несколько клеток — размер клетки карты определится сам.' },
];

const COLORS = ['#d94a4a', '#3a7bd5', '#2e9e5b', '#e0a526', '#8e44ad', '#444444', '#ffffff'];

export function MapTab(props: { ctx: GmCtx; pub: PublicState | null }) {
  const { ctx } = props;
  const { state, run } = ctx;
  const [tool, setTool] = useState<Tool>('select');
  const [selected, setSelected] = useState<string | null>(null);
  const [opts, setOpts] = useState<ToolOptions>({ brushCells: 2, tokenLabel: '', tokenColor: COLORS[0], tokenSizeMm: 25, tokenHidden: false });
  const [preview, setPreview] = useState(true);
  const scene: Scene | null = state.working_scene_id ? state.scenes[state.working_scene_id] ?? null : null;
  const published = scene && state.published_scene_id === scene.id;

  return (
    <div className="tab-split">
      <aside className="gm-panel">
        <ScenesSection ctx={ctx} />
        {scene && (
          <>
            <section>
              <h3>Инструменты</h3>
              <div className="tools">
                {TOOLS.map((t) => (
                  <button key={t.id} className={tool === t.id ? 'on' : ''} onClick={() => setTool(t.id)} title={t.hint} data-testid={`tool-${t.id}`}>
                    {t.label}
                  </button>
                ))}
              </div>
              <p className="hint">{TOOLS.find((t) => t.id === tool)?.hint}</p>
              {(tool === 'reveal' || tool === 'hide') && (
                <div className="row">
                  Кисть, клеток:
                  <input type="range" min={0.5} max={8} step={0.5} value={opts.brushCells} onChange={(e) => setOpts({ ...opts, brushCells: Number(e.target.value) })} />
                  {opts.brushCells}
                </div>
              )}
              {tool === 'token' && (
                <>
                  <div className="row">
                    Подпись: <input value={opts.tokenLabel} maxLength={40} onChange={(e) => setOpts({ ...opts, tokenLabel: e.target.value })} data-testid="token-label" />
                  </div>
                  <ColorRow value={opts.tokenColor} onChange={(c) => setOpts({ ...opts, tokenColor: c })} />
                  <div className="row">
                    Диаметр, мм:
                    {[25, 32, 40, 50].map((v) => (
                      <button key={v} className={opts.tokenSizeMm === v ? 'on' : ''} onClick={() => setOpts({ ...opts, tokenSizeMm: v })}>{v}</button>
                    ))}
                  </div>
                  <label className="row">
                    <input type="checkbox" checked={opts.tokenHidden} onChange={(e) => setOpts({ ...opts, tokenHidden: e.target.checked })} />
                    Скрытый (виден только ведущему)
                  </label>
                </>
              )}
            </section>
            <FogSection ctx={ctx} scene={scene} />
            <TokensSection ctx={ctx} scene={scene} selected={selected} onSelect={setSelected} />
            <RegionsSection ctx={ctx} scene={scene} />
            <GridSection ctx={ctx} scene={scene} />
            <PlacementSection ctx={ctx} scene={scene} />
          </>
        )}
      </aside>
      <main className="gm-editor-main">
        {scene ? (
          <>
            <div className="row editor-bar">
              <strong>{scene.name}</strong>
              {published ? <span className="pill ok">на столе</span> : <span className="pill warn">не на столе</span>}
              {state.blackout && <span className="pill warn">поле скрыто (blackout)</span>}
              <span className="grow" />
              <button onClick={() => run('scene.publish', { scene_id: scene.id }, 'Сцена выведена на стол')} disabled={!!published} data-testid="publish">
                Показать на столе
              </button>
              <button onClick={() => setPreview(!preview)}>{preview ? 'Скрыть превью стола' : 'Превью стола'}</button>
            </div>
            <div className="editor-area">
              <MapEditor key={scene.id} ctx={ctx} scene={scene} tool={tool} opts={opts} selected={selected} onSelect={setSelected} />
              {preview && (
                <div className="mini-preview" title="Так выглядит стол сейчас (с учётом тумана, скрытых маркеров и blackout)">
                  <div className="preview-frame" style={{ aspectRatio: `${state.projection.output_w_px} / ${state.projection.output_h_px}` }}>
                    <ProjectionCanvas state={props.pub} sessionId={ctx.sessionId} outW={state.projection.output_w_px} outH={state.projection.output_h_px}
                      style={{ width: '100%', height: '100%', display: 'block' }} />
                  </div>
                  <span className="hint">Стол сейчас</span>
                </div>
              )}
            </div>
          </>
        ) : (
          <div className="empty-hint">Создайте сцену слева: загрузите картинку карты или возьмите демо-карту.</div>
        )}
      </main>
    </div>
  );
}

function ColorRow(props: { value: string; onChange: (c: string) => void }) {
  return (
    <div className="row">
      {COLORS.map((c) => (
        <button key={c} className={`swatch ${props.value === c ? 'on' : ''}`} style={{ background: c }} onClick={() => props.onChange(c)} aria-label={c} />
      ))}
      <input type="color" value={props.value} onChange={(e) => props.onChange(e.target.value)} />
    </div>
  );
}

function ScenesSection({ ctx }: { ctx: GmCtx }) {
  const { state, run, notify } = ctx;
  const fileRef = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const upload = async (f: File) => {
    setBusy(true);
    try {
      const fd = new FormData();
      fd.append('file', f);
      const res = await fetch('/api/assets', { method: 'POST', body: fd });
      const body = await res.json().catch(() => null);
      if (!res.ok) {
        notify('err', body?.error?.message ?? `Не удалось загрузить файл (${res.status})`);
        return;
      }
      const name = f.name.replace(/\.[^.]+$/, '').slice(0, 80) || 'Карта';
      const r = await run('scene.create', { name, asset_id: body.id }, 'Карта загружена. Укажите размер клетки инструментом «# Клетка».');
      if (r.status === 'committed') run('scene.select_working', { scene_id: (r.data as { scene_id: string }).scene_id });
    } catch {
      notify('err', 'Нет связи с сервером');
    } finally {
      setBusy(false);
      if (fileRef.current) fileRef.current.value = '';
    }
  };
  const scenes = Object.values(state.scenes);
  return (
    <section>
      <h3>Сцены</h3>
      {scenes.map((s) => (
        <div key={s.id} className={`row scene-row ${s.id === state.working_scene_id ? 'current' : ''}`}>
          <button className="link grow" onClick={() => run('scene.select_working', { scene_id: s.id })} data-testid={`scene-${s.name}`}>
            {s.name}
          </button>
          {s.id === state.published_scene_id && <span className="pill ok">на столе</span>}
        </div>
      ))}
      <div className="row">
        <button disabled={busy} onClick={() => fileRef.current?.click()} data-testid="upload">{busy ? 'Загрузка…' : '＋ Загрузить карту'}</button>
        <input ref={fileRef} type="file" accept="image/png,image/jpeg,image/webp" hidden data-testid="upload-input"
          onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} />
        <button onClick={() => run('scene.create', { name: 'Демо: склеп', demo: 'crypt' })}>＋ Демо</button>
      </div>
      <p className="hint">PNG, JPEG или WebP до 40 МБ. Файлы хранятся только на этом компьютере.</p>
      {state.working_scene_id && (
        <SceneActions ctx={ctx} scene={state.scenes[state.working_scene_id]} />
      )}
    </section>
  );
}

function SceneActions({ ctx, scene }: { ctx: GmCtx; scene: Scene }) {
  return (
    <details>
      <summary>Переименовать / удалить сцену</summary>
      <div className="row">
        <TextInput value={scene.name} onCommit={(name) => ctx.run('scene.rename', { scene_id: scene.id, name })} />
      </div>
      <button className="danger" onClick={() => window.confirm(`Удалить сцену «${scene.name}»?`) && ctx.run('scene.delete', { scene_id: scene.id }, 'Сцена удалена')}>
        Удалить сцену
      </button>
    </details>
  );
}

function FogSection({ ctx, scene }: { ctx: GmCtx; scene: Scene }) {
  const { run } = ctx;
  return (
    <section>
      <h3>Туман войны</h3>
      <label className="row">
        <input type="checkbox" checked={scene.fog.enabled} onChange={(e) => run('fog.set_enabled', { scene_id: scene.id, enabled: e.target.checked })} data-testid="fog-enabled" />
        Туман включён
      </label>
      <div className="row">
        <button onClick={() => run('fog.undo', { scene_id: scene.id })} data-testid="fog-undo">↶ Отменить</button>
        <button onClick={() => window.confirm('Скрыть всю карту?') && run('fog.reset', { scene_id: scene.id, revealed: false })}>Скрыть всё</button>
        <button onClick={() => window.confirm('Открыть всю карту?') && run('fog.reset', { scene_id: scene.id, revealed: true })}>Открыть всё</button>
      </div>
    </section>
  );
}

function TokensSection(props: { ctx: GmCtx; scene: Scene; selected: string | null; onSelect: (id: string | null) => void }) {
  const { ctx, scene } = props;
  const tokens = Object.values(scene.tokens);
  const sel = props.selected ? scene.tokens[props.selected] : null;
  const upd = (patch: object) => sel && ctx.run('token.update', { scene_id: scene.id, token_id: sel.id, patch });
  return (
    <section>
      <h3>Маркеры ({tokens.length})</h3>
      {tokens.map((t) => (
        <div key={t.id} className={`row ${t.id === props.selected ? 'current' : ''}`}>
          <span className="dot" style={{ background: t.color }} />
          <button className="link grow" onClick={() => props.onSelect(t.id)}>{t.label || 'без подписи'}</button>
          <button title={t.hidden ? 'Показать игрокам' : 'Скрыть от игроков'} data-testid={`token-vis-${t.label}`}
            onClick={() => ctx.run('token.update', { scene_id: scene.id, token_id: t.id, patch: { hidden: !t.hidden } })}>
            {t.hidden ? '🙈 скрыт' : '👁 виден'}
          </button>
        </div>
      ))}
      {sel && (
        <div className="subpanel">
          <div className="row">Подпись: <TextInput value={sel.label || ''} maxLength={40} onCommit={(label) => upd({ label })} /></div>
          <ColorRow value={sel.color} onChange={(color) => upd({ color })} />
          <div className="row">Диаметр, мм: <NumberInput value={sel.size_mm} min={5} max={300} onCommit={(size_mm) => upd({ size_mm })} /></div>
          <button className="danger" onClick={() => ctx.run('token.delete', { scene_id: scene.id, token_id: sel.id }).then((r) => r.status === 'committed' && props.onSelect(null))}>
            Удалить маркер
          </button>
        </div>
      )}
    </section>
  );
}

function RegionsSection({ ctx, scene }: { ctx: GmCtx; scene: Scene }) {
  const regions = Object.values(scene.regions);
  return (
    <section>
      <h3>Области ({regions.length})</h3>
      {regions.length === 0 && <p className="hint">Инструмент «⬚ Область» — для комнат, которые открываются одной кнопкой.</p>}
      {regions.map((r) => (
        <div key={r.id} className="row">
          <span className="grow">{r.name}</span>
          <button onClick={() => ctx.run('fog.region', { scene_id: scene.id, region_id: r.id, mode: 'reveal' })} data-testid={`region-reveal-${r.name}`}>открыть</button>
          <button onClick={() => ctx.run('fog.region', { scene_id: scene.id, region_id: r.id, mode: 'hide' })} data-testid={`region-hide-${r.name}`}>скрыть</button>
          <button title="Удалить область" onClick={() => window.confirm(`Удалить область «${r.name}»?`) && ctx.run('region.delete', { scene_id: scene.id, region_id: r.id })}>✕</button>
        </div>
      ))}
    </section>
  );
}

/** M1-04: square grid, cell size, colour, opacity, snapping, off — stored per scene. */
function GridSection({ ctx, scene }: { ctx: GmCtx; scene: Scene }) {
  const g = scene.grid;
  const set = (patch: Partial<Grid>) => ctx.run('scene.update', { scene_id: scene.id, grid: { ...g, ...patch } });
  return (
    <section>
      <h3>Сетка</h3>
      <label className="row">
        <input type="checkbox" checked={g.kind === 'square'} onChange={(e) => set({ kind: e.target.checked ? 'square' : 'none' })} data-testid="grid-on" />
        Показывать квадратную сетку
      </label>
      <div className="row">
        Клетка на карте, px: <NumberInput value={g.map_cell_px} min={3} max={2000} onCommit={(v) => set({ map_cell_px: v })} testId="grid-cell" />
      </div>
      <div className="row">
        Смещение, px: <NumberInput value={g.origin_map_px.x} min={-2000} max={2000} onCommit={(x) => set({ origin_map_px: { ...g.origin_map_px, x } })} />
        <NumberInput value={g.origin_map_px.y} min={-2000} max={2000} onCommit={(y) => set({ origin_map_px: { ...g.origin_map_px, y } })} />
      </div>
      <div className="row">
        Цвет: <input type="color" value={g.color} onChange={(e) => set({ color: e.target.value })} data-testid="grid-color" />
        Прозрачность:
        <input type="range" min={0} max={1} step={0.05} value={g.opacity} onChange={(e) => set({ opacity: Number(e.target.value) })} data-testid="grid-opacity" />
      </div>
      <label className="row">
        <input type="checkbox" checked={g.snap} onChange={(e) => set({ snap: e.target.checked })} data-testid="grid-snap" />
        Привязка маркеров к клеткам
      </label>
      <div className="row">
        1 клетка =
        <NumberInput value={g.units_per_cell} min={0.01} max={10000} onCommit={(v) => set({ units_per_cell: v })} />
        <TextInput value={g.unit_name} maxLength={12} onCommit={(unit_name) => set({ unit_name })} />
      </div>
    </section>
  );
}

function PlacementSection({ ctx, scene }: { ctx: GmCtx; scene: Scene }) {
  const pl = scene.placement;
  const set = (patch: Partial<Placement>) => ctx.run('scene.update', { scene_id: scene.id, placement: { ...pl, ...patch } });
  const nudge = (dx: number, dy: number) => set({ center_mm: { x: pl.center_mm.x + dx * pl.cell_mm, y: pl.center_mm.y + dy * pl.cell_mm } });
  return (
    <section>
      <h3>Карта на столе</h3>
      <div className="row">
        Масштаб:
        <select value={pl.scale_mode} onChange={(e) => set({ scale_mode: e.target.value as Placement['scale_mode'] })}>
          <option value="true">Истинный (клетка = мм на столе)</option>
          <option value="fit">Вписать в стол</option>
        </select>
      </div>
      {pl.scale_mode === 'fit' && <p className="warn-text">Физический масштаб не гарантируется — клетки не равны {pl.cell_mm} мм, линейка не покажет сантиметры.</p>}
      <div className="row">
        Клетка на столе, мм:
        {[25.4, 32].map((v) => (
          <button key={v} className={pl.cell_mm === v ? 'on' : ''} onClick={() => set({ cell_mm: v })}>{String(v).replace('.', ',')}</button>
        ))}
        <NumberInput value={pl.cell_mm} min={1.01} max={200} onCommit={(v) => set({ cell_mm: v })} testId="cell-mm" />
      </div>
      <div className="row">
        Поворот:
        {([0, 90, 180, 270] as const).map((r) => (
          <button key={r} className={pl.rotation === r ? 'on' : ''} onClick={() => set({ rotation: r })}>{r}°</button>
        ))}
      </div>
      <div className="row">
        Сдвиг на клетку:
        <button onClick={() => nudge(-1, 0)}>←</button>
        <button onClick={() => nudge(1, 0)}>→</button>
        <button onClick={() => nudge(0, -1)}>↑</button>
        <button onClick={() => nudge(0, 1)}>↓</button>
      </div>
    </section>
  );
}
