/**
 * The D4 v3 map board and its companions, shared by the library map editor (./MapEditor) and the scene
 * instance editor of a campaign: a DOM grid of cell buttons over the map picture (the picture is placed by the
 * grid's cell size and origin, so cells line up with the drawn tiles), the tool help line, the legend, the
 * status row, the grouped placement picker, the story point card and the random filling dialog.
 * The board fits the space it is given (ResizeObserver); zoom only scrolls inside the board box.
 */
import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import type { Cell, Kind, MapDef, Rect, Region } from '../../api/types';
import { api } from '../../api/http';
import type { FillProblem, FillRequest, LibraryItem } from '../../api/v2';
import { imageSrc } from '../../game/api';
import { useT } from '../../i18n';
import { useLibraryIndex } from '../libraryIndex';
import { CATEGORIES, PLACEABLE_KINDS, typeOf } from '../content/taxonomy';
import { Dialog, Empty, Field, norm, tOr } from '../ui';

export type ZoneKind = 'chest' | 'enemy' | 'npc' | 'item' | 'area';
export const ZONE_KINDS: ZoneKind[] = ['chest', 'enemy', 'npc', 'item', 'area'];
/** What a painted generation zone prefers (rules v2 Region.kinds; a container is matched by its subtype). */
export const ZONE_PREFERS: Record<ZoneKind, string[]> = {
  chest: ['container'], enemy: ['enemy'], npc: ['npc'], item: ['weapon', 'gear', 'consumable', 'tool', 'item'], area: [],
};

export interface BoardMark { id: string; ref: string; cell: Cell | null; pinned?: boolean; generated?: boolean; base?: boolean }
export interface BoardStory { id: string; area: Rect[]; glyph?: string }

export const GENERATED = /^(gen-|rk-)/;
export const sameCell = (a?: Cell | null, b?: Cell | null) => !!a && !!b && a.x === b.x && a.y === b.y;
export const inRect = (c: Cell, q: Rect) => c.x >= q.x && c.y >= q.y && c.x < q.x + q.w && c.y < q.y + q.h;
export const isBlocked = (m: MapDef, c: Cell) => m.blocked?.[c.y]?.[c.x] === '#';

/** Zone class of a region on the board: painted zones by what they prefer, an «area» region as an event area. */
export function zoneOf(r: Region): ZoneKind {
  if (r.purpose === 'area') return 'area';
  const k = new Set(r.kinds ?? []);
  if (k.has('container')) return 'chest';
  if (k.has('enemy')) return 'enemy';
  if (k.has('npc')) return 'npc';
  return 'item';
}

/** Cells of a list of rects. */
export function rectCells(rects: Rect[]): Cell[] {
  const out: Cell[] = [];
  for (const q of rects) for (let y = q.y; y < q.y + q.h; y++) for (let x = q.x; x < q.x + q.w; x++) out.push({ x, y });
  return out;
}

/** The smallest set of horizontal runs covering the cells (stable order: rows, then columns). */
export function cellsToRects(cells: Cell[]): Rect[] {
  const keys = [...new Set(cells.map((c) => `${c.y}:${c.x}`))].map((k) => k.split(':').map(Number) as [number, number])
    .sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  const out: Rect[] = [];
  for (const [y, x] of keys) {
    const last = out[out.length - 1];
    if (last && last.y === y && last.x + last.w === x) last.w += 1;
    else out.push({ x, y, w: 1, h: 1 });
  }
  return out;
}

/** Marker class of a library entity on the board (the reference's chest / enemy / npc / item colours). */
export function markClass(it: LibraryItem | undefined): string {
  if (!it) return '';
  if (it.kind === 'enemy') return 'enemy';
  if (it.kind === 'npc') return 'npc';
  if (it.kind === 'world_object') return it.subtype === 'container' ? 'chest' : '';
  return 'item';
}

export function glyphOfItem(it: LibraryItem | undefined): string {
  if (!it) return '?';
  return typeOf(it as unknown as { kind: Kind } & Record<string, unknown>)?.glyph ?? '◇';
}

export const coord = (c: Cell) => `${c.x + 1}, ${c.y + 1}`;

// ------------------------------------------------------------------ board
export function MapBoard({ map, marks, story, selected, mode, onCell, testId = 'map-board', lit, tags }: {
  map: MapDef; marks: BoardMark[]; story: BoardStory[]; selected: Cell | null; mode: '' | 'place-mode' | 'paint-mode';
  onCell: (c: Cell, brush: boolean) => void; testId?: string;
  /** Cells of the place being chosen (W21, W25) and the numbers of the zones, each on its first cell. */
  lit?: Rect[]; tags?: { cell: Cell; text: string }[];
}) {
  const t = useT();
  const idx = useLibraryIndex();
  const box = useRef<HTMLDivElement>(null);
  const [room, setRoom] = useState({ w: 600, h: 400 });
  const [zoom, setZoom] = useState(1);
  // natural size / failure of the picture, keyed by its id (a cached picture may load before any effect runs)
  const [natOf, setNat] = useState<{ src: string; w: number; h: number } | null>(null);
  const [errOf, setErrOf] = useState<string | null>(null);
  const nat = natOf && natOf.src === map.image ? natOf : null;
  const imgErr = !!map.image && errOf === map.image;
  const painting = useRef(false);
  const g = map.grid!;

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setRoom({ w: el.clientWidth, h: el.clientHeight }));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  useEffect(() => {
    const up = () => { painting.current = false; };
    window.addEventListener('pointerup', up);
    return () => window.removeEventListener('pointerup', up);
  }, []);

  const fitSize = Math.max(10, Math.floor(Math.min((room.w - 4) / g.cols, (room.h - 4) / g.rows)));
  const size = Math.max(8, Math.round(fitSize * zoom));
  const scale = size / g.cell_px;

  const zoneAt = useMemo(() => {
    const out = new Map<string, ZoneKind>();
    for (const r of map.regions ?? []) for (const c of rectCells(r.rects)) if (!out.has(`${c.x},${c.y}`)) out.set(`${c.x},${c.y}`, zoneOf(r));
    return out;
  }, [map.regions]);

  const chosen = useMemo(() => new Set(rectCells(lit ?? []).map((c) => `${c.x},${c.y}`)), [lit]);

  const cells: ReactNode[] = [];
  for (let y = 0; y < g.rows; y++) {
    for (let x = 0; x < g.cols; x++) {
      const c = { x, y };
      const blocked = isBlocked(map, c);
      const zone = zoneAt.get(`${x},${y}`);
      const pts = (map.points ?? []).filter((p) => sameCell(p.cell, c));
      const here = marks.filter((o) => sameCell(o.cell, c));
      const sp = story.filter((s) => s.area.some((q) => inRect(c, q)));
      const spStart = sp.filter((s) => s.area[0] && s.area[0].x === x && s.area[0].y === y);
      const o = here[0];
      const tag = tags?.find((z) => sameCell(z.cell, c));
      const isLit = chosen.has(`${x},${y}`);
      const it = o ? idx.byId(o.ref) : undefined;
      let marker: ReactNode = null;
      if (pts[0]) marker = <span className={`marker ${pts[0].kind}`}>{pts[0].kind === 'entry' ? '⇥' : pts[0].kind === 'exit' ? '⇤' : '◎'}</span>;
      else if (o) marker = <span className={`marker ${markClass(it)}${o.generated ? ' gen' : ''}`}>{glyphOfItem(it)}</span>;
      else if (spStart.length) marker = <span className="marker point">{spStart[0].glyph ?? '❧'}</span>;
      const extra = here.length + pts.length > 1 ? here.length + pts.length - 1 : 0;
      const title = [coord(c), it?.name, blocked ? t('d4.map.cell_blocked_short') : '', ...pts.map((p) => t(`enum.point_kind.${p.kind}`)), sp.length ? t('d4.map.story_here', { count: sp.length }) : '']
        .filter(Boolean).join(' · ');
      cells.push(
        <button key={`${x}-${y}`} type="button" data-x={x} data-y={y} data-testid="map-cell"
          className={`cell${blocked ? ' blocked' : ''}${zone ? ` zone-${zone}` : ''}${sameCell(selected, c) ? ' selected' : ''}${sp.length ? ' point-mark' : ''}${o ? ' occupied' : ''}${pts.length ? ' reserved' : ''}${isLit ? ' lit' : ''}`}
          title={title} aria-label={t('d4.map.cell_label', { cell: coord(c) })}
          onPointerDown={(e) => { if (e.button !== 0) return; e.preventDefault(); painting.current = true; onCell(c, false); }}
          onPointerEnter={(e) => { if (painting.current && (e.buttons & 1)) onCell(c, true); }}
          onClick={(e) => { if (e.detail === 0) onCell(c, false); }}>
          {marker}
          {extra > 0 && <span className="extra">+{extra}</span>}
          {tag && <span className="zonetag" data-testid="zone-tag">{tag.text}</span>}
          {o?.pinned && <span className="lock" title={t('d4.map.legend.pinned')}>◆</span>}
        </button>,
      );
    }
  }

  return (
    <>
      <div className="boardbox" ref={box}>
        <div className={`mapboard sized ${mode}`} data-testid={testId} data-cell-size={size}
          style={{ width: g.cols * size, height: g.rows * size, gridTemplateColumns: `repeat(${g.cols}, ${size}px)`, gridTemplateRows: `repeat(${g.rows}, ${size}px)`, fontSize: Math.max(9, Math.round(size * 0.42)) }}>
          {map.image && !imgErr && (
            <img className="bgimg" src={imageSrc(map.image)} alt="" draggable={false}
              onLoad={(e) => setNat({ src: map.image!, w: e.currentTarget.naturalWidth, h: e.currentTarget.naturalHeight })} onError={() => setErrOf(map.image!)}
              style={nat ? { left: -(g.origin_x_px ?? 0) * scale, top: -(g.origin_y_px ?? 0) * scale, width: nat.w * scale, height: nat.h * scale } : { opacity: 0 }} />
          )}
          {cells}
        </div>
      </div>
      <div className="row between" style={{ marginTop: 6 }}>
        {imgErr ? <span className="caption warn-text">{t('ws.map.image_missing')}</span> : <span />}
        <div className="zoombar" aria-label={t('d4.map.zoom')}>
          <button type="button" onClick={() => setZoom((z) => Math.max(0.5, z / 1.25))} aria-label={t('d4.map.zoom_out')} data-testid="zoom-out">−</button>
          <span>{Math.round(zoom * 100)}%</span>
          <button type="button" onClick={() => setZoom((z) => Math.min(4, z * 1.25))} aria-label={t('d4.map.zoom_in')} data-testid="zoom-in">+</button>
          <button type="button" onClick={() => setZoom(1)} data-testid="zoom-fit">{t('ws.map.fit')}</button>
        </div>
      </div>
    </>
  );
}

// ------------------------------------------------------------------ tool help, legend, status
export function ToolHelp({ symbol, title, children }: { symbol: string; title: string; children: ReactNode }) {
  return (
    <div className="tool-help" data-testid="tool-help">
      <span className="tool-symbol" aria-hidden="true">{symbol}</span>
      <div className="grow"><strong>{title}</strong>{children}</div>
    </div>
  );
}

export function Legend({ story = true }: { story?: boolean }) {
  const t = useT();
  return (
    <div className="maplegend" data-testid="map-legend">
      <span><i className="mark" />{t('d4.map.legend.blocked')}</span>
      <span><i className="mark zone-chest" />{t('d4.map.zone.chest')}</span>
      <span><i className="mark zone-enemy" />{t('d4.map.zone.enemy')}</span>
      <span><i className="mark zone-npc" />{t('d4.map.zone.npc')}</span>
      <span><i className="mark zone-item" />{t('d4.map.zone.item')}</span>
      <span><i className="mark zone-area" />{t('d4.map.zone.area')}</span>
      {story && <span><i className="mark narration" />{t('d4.map.legend.story')}</span>}
      <span><i className="mark gen" />{t('d4.map.legend.generated')}</span>
      <span><i className="mark lock" />{t('d4.map.legend.pinned')}</span>
      <span>⇥ {t('enum.point_kind.entry')} · ⇤ {t('enum.point_kind.exit')}</span>
    </div>
  );
}

export function freeCells(m: MapDef): number {
  if (!m.grid) return 0;
  let n = 0;
  for (let y = 0; y < m.grid.rows; y++) for (let x = 0; x < m.grid.cols; x++) if (!isBlocked(m, { x, y })) n++;
  return n;
}

export function MapStatus({ map, objects, story, pinned }: { map: MapDef; objects: number; story: number; pinned: number }) {
  const t = useT();
  const g = map.grid!;
  const entry = (map.points ?? []).some((p) => p.kind === 'entry' || p.kind === 'spawn');
  const exit = (map.points ?? []).some((p) => p.kind === 'exit');
  return (
    <div className="mapstatus" data-testid="map-status">
      <span>{t('d4.map.st.free')} <b>{freeCells(map)} / {g.cols * g.rows}</b></span>
      <span>{t('d4.map.st.objects')} <b>{objects}</b></span>
      <span>{t('d4.map.st.story')} <b>{story}</b></span>
      <span>{t('d4.map.st.pinned')} <b>{pinned}</b></span>
      <span className={entry && exit ? 'good' : 'warn'}>{entry && exit ? t('d4.map.st.points_ok') : !entry ? t('d4.map.st.no_entry') : t('d4.map.st.no_exit')}</span>
    </div>
  );
}

// ------------------------------------------------------------------ placement picker
/** «Выберите объект для размещения»: grouped by category and type, a search, category filters; choose → close. */
export function PlacementPicker({ setting, onPick, onClose, onCreate }: {
  setting: string; onPick: (id: string) => void; onClose: () => void; onCreate?: () => void;
}) {
  const t = useT();
  const idx = useLibraryIndex();
  const [q, setQ] = useState('');
  const [cat, setCat] = useState<string>('all');
  const list = idx.ofKinds(PLACEABLE_KINDS).filter((i) => !i.setting || !setting || i.setting === setting);
  const nq = norm(q);
  const groups = CATEGORIES.filter((c) => c.types.some((ty) => PLACEABLE_KINDS.includes(ty.kind) && list.some((i) => typeOf(i as never)?.id === ty.id)));
  return (
    <Dialog title={t('d4.map.picker.title')} onClose={onClose} testId="placement-picker" wide>
      <div className="stack">
        <p className="caption">{t('d4.map.picker.lead')}</p>
        <input type="search" autoFocus placeholder={t('d4.map.picker.search')} value={q} onChange={(e) => setQ(e.target.value)} data-testid="picker-search" aria-label={t('d4.map.picker.search')} />
        <div className="picker-filters">
          <button type="button" className={cat === 'all' ? 'active' : ''} onClick={() => setCat('all')} data-testid="picker-cat-all">{t('d4.cat.all')}</button>
          {groups.map((c) => <button type="button" key={c.id} className={cat === c.id ? 'active' : ''} onClick={() => setCat(c.id)} data-testid={`picker-cat-${c.id}`}>{t(`d4.cat.${c.id}`)}</button>)}
        </div>
        <div style={{ maxHeight: 390, overflow: 'auto' }} data-testid="picker-list">
          {idx.loading && !idx.items && <p className="caption">{t('common.loading')}</p>}
          {groups.filter((c) => cat === 'all' || c.id === cat).map((c) => {
            const types = c.types.map((ty) => ({ ty, rows: list.filter((i) => typeOf(i as never)?.id === ty.id && (!nq || norm(`${i.name} ${t(`d4.type.${ty.id}`)}`).includes(nq))) }))
              .filter((x) => x.rows.length);
            if (!types.length) return null;
            return (
              <div className="picker-group" key={c.id} data-testid={`picker-group-${c.id}`}>
                <h3>{t(`d4.cat.${c.id}`)}</h3>
                {types.map(({ ty, rows }) => (
                  <div key={ty.id} className="stack" style={{ gap: 5 }}>
                    <div className="caption" style={{ padding: '5px 2px' }}>{t(`d4.type.${ty.id}`)}</div>
                    {rows.map((i) => (
                      <div className="list-row pickrow" key={i.id} data-testid="pick-row">
                        <span className="glyph">{ty.glyph}</span>
                        <div className="grow"><strong>{i.name}</strong>{i.hint && <div className="caption">{i.hint}</div>}</div>
                        <button type="button" className="primary small" onClick={() => onPick(i.id)} data-testid="pick-choose">{t('d4.map.pick')}</button>
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            );
          })}
          {!list.length && !idx.loading && <Empty>{t('d4.map.picker.none')}</Empty>}
        </div>
        {onCreate && (
          <div className="placement-create">
            <p className="caption">{t('d4.map.no_template')}</p>
            <button type="button" className="block" onClick={onCreate} data-testid="picker-create">+ {t('d4.map.create_template')}</button>
          </div>
        )}
      </div>
    </Dialog>
  );
}

// ------------------------------------------------------------------ story point card
export interface StoryValue { name: string; text: string; who: 'any' | 'n' | 'all'; n: number; repeat: boolean; area: Rect[]; audio: string | null }
interface PackItem { id: string; kind: string; mime: string; tags?: string[] }

/** «Точка рассказа» / «Сюжетная точка»: what is said, who must reach it, how often, where (cell or area), voice. */
export function StoryPointCard({ title, value, onChange, onMove, onDelete, maxW, maxH }: {
  title: string; value: StoryValue; onChange: (patch: Partial<StoryValue>) => void; onMove: () => void; onDelete: () => void; maxW: number; maxH: number;
}) {
  const t = useT();
  const [pack, setPack] = useState<PackItem[] | null>(null);
  useEffect(() => {
    let live = true;
    api.get<{ media: PackItem[] }>('/api/v2/media').then((r) => live && setPack(r.media), () => live && setPack([]));
    return () => { live = false; };
  }, []);
  const sounds = (pack ?? []).filter((p) => p.mime?.startsWith('audio/'));
  const a = value.area[0];
  const setArea = (patch: Partial<Rect>) => a && onChange({ area: [{ ...a, ...patch }] });
  return (
    <div className="card point-edit stack" data-testid="story-card">
      <h3>{title}</h3>
      {a && <span className="caption">{a.w === 1 && a.h === 1 ? t('d4.map.sp.cell', { cell: coord(a) }) : t('d4.map.sp.area', { cell: coord(a), w: a.w, h: a.h })}</span>}
      <Field label={t('d4.map.sp.name')}>
        <input value={value.name} maxLength={80} onChange={(e) => onChange({ name: e.target.value })} data-testid="sp-name" />
      </Field>
      <Field label={t('d4.map.sp.text')}>
        <textarea value={value.text} maxLength={4000} placeholder={t('d4.map.sp.text_ph')} onChange={(e) => onChange({ text: e.target.value })} data-testid="sp-text" />
      </Field>
      <Field label={t('d4.map.sp.who')}>
        <select value={value.who} onChange={(e) => onChange({ who: e.target.value as StoryValue['who'] })} data-testid="sp-who">
          <option value="any">{t('d4.map.sp.who.any')}</option>
          <option value="n">{t('d4.map.sp.who.n')}</option>
          <option value="all">{t('d4.map.sp.who.all')}</option>
        </select>
      </Field>
      {value.who === 'n' && (
        <Field label={t('d4.map.sp.n')}>
          <input type="number" min={1} max={8} value={value.n} onChange={(e) => onChange({ n: Math.max(1, Math.min(8, Number(e.target.value) || 1)) })} data-testid="sp-n" />
        </Field>
      )}
      <Field label={t('d4.map.sp.repeat')} help={t('d4.map.sp.repeat_help')}>
        <select value={value.repeat ? 'always' : 'once'} onChange={(e) => onChange({ repeat: e.target.value === 'always' })} data-testid="sp-repeat">
          <option value="once">{t('d4.map.sp.once')}</option>
          <option value="always">{t('d4.map.sp.always')}</option>
        </select>
      </Field>
      {a && (
        <div className="grid">
          <Field label={t('d4.map.sp.w')}>
            <input type="number" min={1} max={Math.max(1, maxW - a.x)} value={a.w} onChange={(e) => setArea({ w: Math.max(1, Math.min(maxW - a.x, Number(e.target.value) || 1)) })} data-testid="sp-w" />
          </Field>
          <Field label={t('d4.map.sp.h')}>
            <input type="number" min={1} max={Math.max(1, maxH - a.y)} value={a.h} onChange={(e) => setArea({ h: Math.max(1, Math.min(maxH - a.y, Number(e.target.value) || 1)) })} data-testid="sp-h" />
          </Field>
        </div>
      )}
      <Field label={t('d4.map.sp.audio')} help={sounds.length ? undefined : t('d4.map.sp.audio_none')}>
        <select value={value.audio ?? ''} disabled={!sounds.length && !value.audio} onChange={(e) => onChange({ audio: e.target.value || null })} data-testid="sp-audio">
          <option value="">{t('d4.map.sp.no_audio')}</option>
          {value.audio && !sounds.some((s) => s.id === value.audio) && <option value={value.audio}>{value.audio}</option>}
          {sounds.map((s) => <option key={s.id} value={s.id}>{(s.tags ?? []).join(', ') || s.id.split('.').slice(-2).join(' ')}</option>)}
        </select>
      </Field>
      {value.audio && <audio controls src={imageSrc(value.audio)} />}
      <div className="row wrap">
        <button type="button" className="small" onClick={onMove} data-testid="sp-move">{t('d4.map.sp.move')}</button>
        <button type="button" className="small danger" onClick={onDelete} data-testid="sp-delete">{t('d4.map.sp.delete')}</button>
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ random filling dialog
export interface FillOutcome { ok: boolean; problems: FillProblem[]; placed: number; requested: number; placeable: number; reroll_seed: number | null }

/** «Случайное наполнение»: several group rows (group, count, zone), a seed; a refusal changes nothing and offers
 * the nearest seed that fits or an explicit «place what fits» (D4-S05). */
export function FillDialog({ regions, groupsOk = true, onRun, onClose }: {
  regions: Region[]; groupsOk?: boolean; onRun: (seed: number, requests: FillRequest[], partial: boolean) => Promise<FillOutcome>; onClose: () => void;
}) {
  const t = useT();
  const idx = useLibraryIndex();
  const groups = idx.ofKinds(['group']).filter((g) => !g.subtype || ['fill', 'encounter', 'loot'].includes(g.subtype));
  const [rows, setRows] = useState<FillRequest[]>([{ group: '', count: 3, region: null }]);
  const [seed, setSeed] = useState(1);
  const [busy, setBusy] = useState(false);
  const [out, setOut] = useState<FillOutcome | null>(null);
  const zones = regions.filter((r) => r.purpose === 'placement');
  const valid = rows.filter((r) => r.group);
  const run = async (s: number, partial: boolean) => {
    setBusy(true);
    try {
      const r = await onRun(s, valid, partial);
      setOut(r);
      if (r.ok) onClose();
    } finally { setBusy(false); }
  };
  const setRow = (i: number, patch: Partial<FillRequest>) => setRows((x) => x.map((r, k) => (k === i ? { ...r, ...patch } : r)));
  return (
    <Dialog title={t('ws.map.tool.random')} onClose={onClose} testId="fill-dialog" wide>
      <div className="stack">
        <div className="notice">{t('d4.map.fill.lead')}</div>
        {!groupsOk && <div className="notice warning">{t('d4.map.fill.no_grid')}</div>}
        {rows.map((r, i) => (
          <div className="fill-row" key={i} data-testid="fill-row">
            <Field label={t('ws.map.fill.group')}>
              <select value={r.group} onChange={(e) => setRow(i, { group: e.target.value })} data-testid="fill-group">
                <option value="">{t('d4.choose')}</option>
                {groups.map((g) => <option key={g.id} value={g.id}>{g.name}</option>)}
              </select>
            </Field>
            <Field label={t('ws.map.fill.count')}>
              <input type="number" min={1} max={50} value={r.count} onChange={(e) => setRow(i, { count: Math.max(1, Math.min(50, Number(e.target.value) || 1)) })} data-testid="fill-count" />
            </Field>
            <Field label={t('ws.map.fill.zone')}>
              <select value={r.region ?? ''} onChange={(e) => setRow(i, { region: e.target.value || null })} data-testid="fill-zone">
                <option value="">{t('ws.map.fill.anywhere')}</option>
                {zones.map((z) => <option key={z.id} value={z.id}>{tOr(t, `d4.map.zone.${zoneOf(z)}`, z.id)} · {z.id}</option>)}
              </select>
            </Field>
            <button type="button" className="small danger" disabled={rows.length < 2} aria-label={t('common.remove')} onClick={() => setRows((x) => x.filter((_, k) => k !== i))}>×</button>
          </div>
        ))}
        <button type="button" className="small" onClick={() => setRows((x) => [...x, { group: '', count: 1, region: null }])} data-testid="fill-add">+ {t('d4.map.fill.add_row')}</button>
        <div className="grid">
          <Field label={t('ws.map.fill.seed')} help={t('d4.map.fill.seed_help')}>
            <input type="number" min={0} value={seed} onChange={(e) => setSeed(Math.max(0, Number(e.target.value) || 0))} data-testid="fill-seed" />
          </Field>
        </div>
        {out && !out.ok && (
          <div className="notice warning" role="alert" data-testid="fill-refused">
            <strong>{t('d4.map.fill.refused', { placeable: out.placeable, requested: out.requested })}</strong>
            <ul>{out.problems.filter((p) => p.code !== 'not_applied').map((p, i) => <li key={i}>{p.message}</li>)}</ul>
            <div className="row wrap" style={{ marginTop: 8 }}>
              {out.reroll_seed != null && (
                <button type="button" className="small primary" disabled={busy} onClick={() => { setSeed(out.reroll_seed!); void run(out.reroll_seed!, false); }} data-testid="fill-try-seed">
                  {t('d4.map.fill.try_seed', { seed: out.reroll_seed })}
                </button>
              )}
              {out.placeable > 0 && <button type="button" className="small" disabled={busy} onClick={() => void run(seed, true)} data-testid="fill-partial">{t('d4.map.fill.partial', { n: out.placeable })}</button>}
            </div>
          </div>
        )}
        <button type="button" className="primary block" disabled={busy || !valid.length} onClick={() => void run(seed, false)} data-testid="fill-run">{t('d4.map.fill.run')}</button>
      </div>
    </Dialog>
  );
}

