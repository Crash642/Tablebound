/**
 * The scene instance editor of a campaign (`/workshop/campaigns/<id>?scene_map=<scene>`, D4 v3 ref-32…34): the same
 * layout as the library map editor — tools, tool help, the board fitted to the window, legend and status, the
 * inspector — but it edits only THIS campaign's scene: campaign placements, story points («Сюжетная точка», a click
 * on a passable cell; own name, text, who / N, once / always, area, voice) and mechanical triggers. The scene uses
 * the pinned map version's geometry (blocked cells, zones, entries, exits): that is edited in the library map,
 * which this editor never changes. «Сохранить в кампанию» saves the campaign draft; «‹ Назад» with unsaved changes
 * asks inside the app (save and return / return without saving / stay).
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import type { Campaign, Cell, NarrativePoint, Scene, Trigger } from '../../api/types';
import { isUndoKey, popUndo, pushUndo, recordAfter, undoState, type UndoEntry } from '../maps/destructive';
import { navigate } from '../../app/router';
import { imageSrc } from '../../game/api';
import { useT } from '../../i18n';
import { EnumSelect } from '../forms/fields';
import { useLibraryIndex } from '../libraryIndex';
import { leaveSaved } from '../session';
import {
  coord, FillDialog, GENERATED, glyphOfItem, inRect, isBlocked, Legend, MapBoard, MapStatus, PlacementPicker, sameCell, StoryPointCard, ToolHelp,
} from '../maps/board';
import { Dialog, EditorTop, Empty, Field, Pill, showToast, tOr } from '../ui';
import { useWorkspace } from './CampaignWorkspace';
import { PoolEditor, runSceneFill, clearSceneFill } from './EventsTab';
import { addAreaTrigger, addPlacement, addStoryPoint, mapScene, removeStoryPoint, setStoryPoint, setText } from './model';
import { NewerMap } from './parts';
import { PlacementDetails, TriggerCard } from './StoryTab';

export const SCENE_TOOLS = [['select', '↖'], ['place', '＋'], ['erase', '×'], ['narration', '❧'], ['trigger', '✧']] as const;
type Tool = (typeof SCENE_TOOLS)[number][0] | 'move';
type Pick = { kind: 'point' | 'trigger'; id: string } | null;

export function SceneMapEditor({ s }: { s: Scene }) {
  const t = useT();
  const ws = useWorkspace();
  const idx = useLibraryIndex();
  const map = ws.mapOf(s);
  const q = new URLSearchParams(location.search);
  const [tab, setTab] = useState<'layout' | 'details' | 'events'>('layout');
  // a template created from the picker comes back chosen for placing, NOT placed
  const [asset, setAsset] = useState<string>(() => q.get('created') ?? '');
  const [tool, setTool] = useState<Tool>(() => (q.get('created') ? 'place' : ((SCENE_TOOLS.map((x) => x[0]) as string[]).includes(q.get('tool') ?? '') ? q.get('tool') as Tool : 'select')));
  const [pick, setPick] = useState<Pick>(() => (q.get('point') ? { kind: 'point', id: q.get('point')! } : null));
  const [selected, setSelected] = useState<Cell | null>(() => {
    const p = (s.narrative ?? []).find((n) => n.id === q.get('point'));
    return p?.area?.[0] ? { x: p.area[0].x, y: p.area[0].y } : null;
  });
  const [picker, setPicker] = useState(false);
  const [fill, setFill] = useState(false);
  const [leaving, setLeaving] = useState(false);
  const [busy, setBusy] = useState(false);
  const [checks, setChecks] = useState<{ level: 'error' | 'warning'; text: string }[] | null>(null);
  // what the draft was when the editor opened: «back without saving» returns to it
  const [entry, setEntry] = useState({ c: ws.c, dirty: ws.dirty });
  const changed = ws.c !== entry.c;
  // F06: deleting a story point (its text), a trigger, a placement or the generated filling is undoable here too
  const [undo, setUndo] = useState<UndoEntry<Campaign>[]>([]);
  const undoRef = useRef(undo);
  const cRef = useRef(ws.c);
  useEffect(() => { undoRef.current = undo; cRef.current = ws.c; });
  // F19: the first change after an entry was pushed is its operation's result (remember + the change run in the same
  // handler; the async «clear filling» lands later) — kept as `after`, so undo reverts only that operation
  useEffect(() => {
    const next = recordAfter(undoRef.current, ws.c);
    if (next !== undoRef.current) {
      undoRef.current = next;
      setUndo(next);
    }
  }, [ws.c]);
  const remember = useCallback((label: string) => {
    const next = pushUndo(undoRef.current, label, cRef.current);
    undoRef.current = next;
    setUndo(next);
    showToast(t('d4.map.undo_hint', { what: label }));
  }, [t]);
  const { update: wsUpdate } = ws;
  const undoLast = useCallback(() => {
    const p = popUndo(undoRef.current);
    if (!p) return;
    undoRef.current = p.rest;
    setUndo(p.rest);
    wsUpdate((cur) => undoState(p.entry, cur));
    showToast(t('d4.map.undone', { what: p.entry.label }));
  }, [wsUpdate, t]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!isUndoKey(e) || !undoRef.current.length) return;
      e.preventDefault();
      undoLast();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [undoLast]);

  const from = q.get('from') ?? 'points';
  const back = () => ws.openTab((['params', 'scenes', 'story', 'links', 'points', 'check'].includes(from) ? from : 'points') as never, s.id);
  // pressed right after «Save», before the answer has come: nothing to ask about work that is being stored just now
  const [backAfterSave, setBackAfterSave] = useState(false);
  const onBack = () => (!changed ? back() : busy ? setBackAfterSave(true) : setLeaving(true));
  useEffect(() => {
    if (busy || !backAfterSave) return;
    setBackAfterSave(false);
    onBack();                          // stored: back; refused or edited meanwhile: the question after all
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [busy, backAfterSave]);
  const save = async (): Promise<boolean> => {
    setBusy(true);
    try {
      const ok = await ws.save();
      if (ok) setEntry({ c: ws.c, dirty: false });
      return ok;
    } finally { setBusy(false); }
  };

  if (!map) return <div className="page"><p className="caption">{t('common.loading')}</p></div>;
  const g = map.grid ?? null;
  const placements = s.placements ?? [];
  const base = map.objects ?? [];
  const points = s.narrative ?? [];
  const triggers = s.triggers ?? [];
  const setScene = (fn: (x: Scene) => Scene) => ws.update((c) => mapScene(c, s.id, fn));
  const inGrid = (c: Cell) => !!g && c.x >= 0 && c.y >= 0 && c.x < g.cols && c.y < g.rows;
  const occupied = (c: Cell) => [...base, ...placements].some((o) => sameCell(o.cell, c)) || (map.points ?? []).some((p) => sameCell(p.cell, c));

  const createTemplate = () => {
    // the draft stays as the session copy of this revision; we come back here with `created=<id>`
    const u = new URL(location.href);
    ['created', 'point'].forEach((k) => u.searchParams.delete(k));
    u.searchParams.set('tool', 'place');
    leaveSaved(`/workshop/content/new?only=placeable&return=${encodeURIComponent(u.pathname + u.search)}`);
  };

  const onCell = (c: Cell, brush: boolean) => {
    if (!g || !inGrid(c) || brush) return;
    setSelected(c);
    const blocked = isBlocked(map, c);
    if (tool !== 'move') {
      const sp = points.find((n) => (n.area ?? []).some((r) => inRect(c, r)));
      const tr = triggers.find((x) => (x.area ?? []).some((r) => inRect(c, r)));
      setPick(sp ? { kind: 'point', id: sp.id } : tr ? { kind: 'trigger', id: tr.id } : null);
    }
    switch (tool) {
      case 'select': break;
      case 'place': {
        if (!asset) { setPicker(true); break; }
        if (blocked || occupied(c)) { showToast(t('d4.map.cell_invalid'), 'err'); break; }
        const r = addPlacement(ws.c, s.id, asset, c, map);
        ws.update(() => r.campaign);
        break;
      }
      case 'erase': {
        if (base.some((o) => sameCell(o.cell, c))) { showToast(t('d4.scene.base_locked'), 'err'); break; }
        if (!placements.some((p) => sameCell(p.cell, c))) break;
        remember(t('d4.map.op.erase', { cell: coord(c) }));
        setScene((x) => ({ ...x, placements: (x.placements ?? []).filter((p) => !sameCell(p.cell, c)) }));
        break;
      }
      case 'narration': {
        if (blocked) { showToast(t('d4.map.cell_passable'), 'err'); break; }
        const r = addStoryPoint(ws.c, s.id, c, '', map);
        ws.update(() => r.campaign);
        setPick({ kind: 'point', id: r.id });
        setTool('select');
        break;
      }
      case 'trigger': {
        if (blocked) { showToast(t('d4.map.cell_passable'), 'err'); break; }
        const r = addAreaTrigger(ws.c, s.id, c, map);
        ws.update(() => r.campaign);
        setPick({ kind: 'trigger', id: r.id });
        setTool('select');
        break;
      }
      case 'move': {
        if (!pick) break;
        if (blocked) { showToast(t('d4.map.cell_passable'), 'err'); break; }
        if (pick.kind === 'point') {
          setScene((x) => ({ ...x, narrative: (x.narrative ?? []).map((n) => (n.id === pick.id ? { ...n, area: [{ ...(n.area?.[0] ?? { w: 1, h: 1 }), x: c.x, y: c.y }] } : n)) }));
        } else {
          setScene((x) => ({ ...x, triggers: (x.triggers ?? []).map((tr) => (tr.id === pick.id ? { ...tr, area: [{ ...(tr.area?.[0] ?? { w: 1, h: 1 }), x: c.x, y: c.y }] } : tr)) }));
        }
        setTool('select');
        break;
      }
    }
  };

  const check = () => {
    const out: { level: 'error' | 'warning'; text: string }[] = [];
    points.filter((n) => !(ws.c.texts?.[n.text_id] ?? '').trim()).forEach((n) => out.push({ level: 'warning', text: t('d4.map.check.story_empty', { name: n.name || n.id }) }));
    triggers.filter((x) => !x.ops?.length).forEach((x) => out.push({ level: 'error', text: t('d4.scene.check.trigger_no_op', { id: x.id }) }));
    placements.filter((p) => !p.cell && g).forEach((p) => out.push({ level: 'warning', text: t('d4.scene.check.no_cell', { name: idx.byId(p.ref)?.name ?? p.ref }) }));
    placements.filter((p) => p.cell && isBlocked(map, p.cell)).forEach((p) => out.push({ level: 'error', text: t('d4.scene.check.blocked', { name: idx.byId(p.ref)?.name ?? p.ref }) }));
    placements.filter((p) => idx.items && !idx.byId(p.ref)).forEach((p) => out.push({ level: 'error', text: t('d4.map.check.missing_ref', { id: p.ref }) }));
    setChecks(out);
    if (!out.length) showToast(t('d4.map.check.ok'));
  };

  const toolLabel = (k: Tool) => t(k === 'narration' ? 'd4.scene.tool.narration' : k === 'trigger' ? 'd4.scene.tool.trigger' : `d4.map.tool.${k}`);
  const symbol = SCENE_TOOLS.find((x) => x[0] === tool)?.[1] ?? '↔';
  const helpKey = tool === 'narration' ? 'd4.scene.help.narration' : tool === 'trigger' ? 'd4.scene.help.trigger' : tool === 'erase' ? 'd4.scene.help.erase' : `d4.map.help.${tool}`;
  const assetItem = asset ? idx.byId(asset) : undefined;
  const sp: NarrativePoint | undefined = pick?.kind === 'point' ? points.find((n) => n.id === pick.id) : undefined;
  const tr: Trigger | undefined = pick?.kind === 'trigger' ? triggers.find((x) => x.id === pick.id) : undefined;
  const placed = selected ? placements.find((p) => sameCell(p.cell, selected)) : undefined;
  const baseObj = selected && !placed ? base.find((o) => sameCell(o.cell, selected)) : undefined;
  const onCellPoints = selected ? [
    ...points.filter((n) => (n.area ?? []).some((r) => inRect(selected, r))).map((n) => ({ kind: 'point' as const, id: n.id, label: `❧ ${n.name || t('d4.map.sp.untitled')}` })),
    ...triggers.filter((x) => (x.area ?? []).some((r) => inRect(selected, r))).map((x) => ({ kind: 'trigger' as const, id: x.id, label: `✧ ${x.id}` })),
  ] : [];

  return (
    <div className="page" data-testid="scene-map-editor">
      <EditorTop onBack={onBack} title={s.name} sub={t('d4.scene.sub')}>
        <button onClick={undoLast} disabled={!undo.length} data-testid="scene-undo" title={undo.length ? t('d4.map.undo_title', { what: undo[undo.length - 1].label }) : t('d4.map.undo_none')}>
          ↶ {t('d4.map.undo')}
        </button>
        <button onClick={check} data-testid="scene-check">{t('d4.map.check')}</button>
        <button className="primary" disabled={busy || !ws.dirty} onClick={() => void save()} data-testid="scene-save">{t('d4.scene.save')}</button>
      </EditorTop>
      <div className="editor-tabs" role="tablist">
        {(['layout', 'details', 'events'] as const).map((k) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'active' : ''} onClick={() => setTab(k)} data-testid={`scene-tab-${k}`}>
            {t(k === 'events' ? 'd4.scene.tab.events' : `d4.map.tab.${k}`)}
          </button>
        ))}
      </div>
      {checks && checks.length > 0 && (
        <div className={`notice ${checks.some((c) => c.level === 'error') ? 'error' : 'warning'}`} role="alert" data-testid="scene-checks" style={{ flex: 'none', marginBottom: 10 }}>
          <ul>{checks.map((c, i) => <li key={i}>{c.text}</li>)}</ul>
        </div>
      )}
      {tab === 'details' && (
        <div className="fitbody scroll">
          <div className="split">
            <div className="card stack" data-testid="scene-details">
              <h3>{t('d4.map.basic')}</h3>
              <div className="grid">
                <Field label={t('d4.camp.instance_name')}>
                  <input value={s.name} maxLength={80} onChange={(e) => setScene((x) => ({ ...x, name: e.target.value }))} data-testid="scene-details-name" />
                </Field>
                <Field label={t('campaign.role')}>
                  <EnumSelect list="scene_role" value={s.role ?? 'free'} onChange={(v) => setScene((x) => ({ ...x, role: (v ?? 'free') as Scene['role'] }))} />
                </Field>
              </div>
              <div className="notice">{t('d4.scene.geometry_note', { name: map.name, v: s.map_version })}</div>
              <NewerMap s={s} />
              <button onClick={() => navigate(`/workshop/maps/${encodeURIComponent(s.map_id)}`)} data-testid="scene-open-template">{t('d4.scene.open_template')}</button>
            </div>
            <div className="card stack">
              {map.image ? <img src={imageSrc(map.image)} alt="" style={{ width: '100%', borderRadius: 9 }} /> : <div className="thumb noimg" style={{ width: '100%', aspectRatio: '1.6', borderRadius: 9 }} />}
              <div className="caption">{g ? t('d4.map.cells', { cols: g.cols, rows: g.rows }) : t('ws.map.no_grid')} · v{s.map_version}</div>
            </div>
          </div>
        </div>
      )}
      {tab === 'events' && (
        <div className="fitbody scroll">
          <div className="card stack" data-testid="scene-events">
            <h2>{t('campaign.scene_events')}</h2>
            <p className="caption">{t('d4.scene.events_hint')}</p>
            <PoolEditor pool={s.event_pool ?? null} defaultId={`${s.id}_pool`} onChange={(p) => setScene((x) => ({ ...x, event_pool: p }))}
              onCreate={() => void ws.createEntity('event', `event:${s.id}`)} />
          </div>
        </div>
      )}
      {tab === 'layout' && (
        <div className="fitbody">
          <div className="mapgrid-layout fill">
            <div className="card stack" data-testid="map-tools">
              <h3>{t('d4.map.tools')}</h3>
              <div className="worktools" role="toolbar" aria-label={t('d4.map.tools')}>
                {SCENE_TOOLS.map(([k, sym]) => (
                  <button key={k} type="button" className={tool === k ? 'active' : ''} aria-pressed={tool === k} disabled={!g && k !== 'select'}
                    onClick={() => { setTool(k); if (k === 'place' && !asset) setPicker(true); }} data-testid={`tool-${k}`}>
                    <span>{sym}</span><span>{toolLabel(k)}</span>
                  </button>
                ))}
              </div>
              <p className="caption" data-testid="geometry-note">{t('d4.scene.geometry_short')}</p>
              <div className="line" />
              <button className="primary" disabled={!g} onClick={() => setFill(true)} data-testid="fill-open">{t('ws.map.tool.random')}</button>
              <button className="small" disabled={!g || !placements.some((p) => GENERATED.test(p.id))} onClick={() => { remember(t('d4.map.op.fill_clear')); void clearSceneFill(ws, s, t); }} data-testid="fill-clear">{t('ws.map.tool.clear')}</button>
              <p className="caption">{t('d4.map.kept_hint')}</p>
            </div>
            <div className="centercol">
              <ToolHelp symbol={symbol} title={toolLabel(tool)}>
                <p>{tool === 'place' && assetItem ? t('d4.map.help.place_picked', { name: assetItem.name }) : t(helpKey)}</p>
              </ToolHelp>
              <div className="mapframe fill">
                {g
                  ? <MapBoard map={map} selected={selected} onCell={onCell} testId="scene-board"
                      mode={tool === 'place' ? 'place-mode' : tool === 'select' ? '' : 'paint-mode'}
                      marks={[
                        ...base.map((o) => ({ id: o.id, ref: o.ref, cell: o.cell ?? null, pinned: o.pinned, base: true })),
                        ...placements.map((p) => ({ id: p.id, ref: p.ref, cell: p.cell ?? null, pinned: p.pinned, generated: GENERATED.test(p.id) })),
                      ]}
                      story={[...points.map((n) => ({ id: n.id, area: n.area ?? [] })), ...triggers.filter((x) => x.source === 'area').map((x) => ({ id: x.id, area: x.area ?? [], glyph: '✧' }))]} />
                  : <div className="boardbox"><p className="caption">{t('d4.scene.no_grid')}</p></div>}
                <Legend />
                {g && <MapStatus map={map} objects={base.length + placements.length} story={points.length} pinned={[...base, ...placements].filter((o) => o.pinned).length} />}
              </div>
            </div>
            <div className="card inspector stack" data-testid="map-inspector">
              <h3>{t('d4.map.inspector')}</h3>
              <p className="caption">{selected ? t('d4.map.sp.cell', { cell: coord(selected) }) : t('d4.map.inspector_hint')}</p>
              {tool === 'place' && (
                <div className="stack">
                  <h3>{t('d4.map.place.step1')}</h3>
                  {assetItem
                    ? <div className="selected-object" data-testid="selected-object"><span className="glyph">{glyphOfItem(assetItem)}</span><div><b>{assetItem.name}</b><div className="caption">{tOr(t, `kind.${assetItem.kind}`, assetItem.kind)}</div></div></div>
                    : <div className="notice warning">{t('d4.map.place.none')}</div>}
                  <button className="primary block" onClick={() => setPicker(true)} data-testid="pick-object">{assetItem ? t('d4.map.place.change') : t('d4.map.place.pick')}</button>
                  <h3>{t('d4.map.place.step2')}</h3>
                  <p className="caption">{assetItem ? t('d4.map.place.click_many') : t('d4.map.place.click_after')}</p>
                  <div className="placement-create">
                    <p className="caption">{t('d4.map.no_template')}</p>
                    <button className="block" style={{ marginTop: 8 }} onClick={createTemplate} data-testid="object-create">+ {t('d4.map.create_template')}</button>
                  </div>
                </div>
              )}
              {tool === 'trigger' && <p className="caption">{t('d4.scene.trigger_hint')}</p>}
              {placed && (
                <div className="card stack" data-testid="inspector-object">
                  <div className="row"><span className="pill">{glyphOfItem(idx.byId(placed.ref))}</span><div><strong>{idx.byId(placed.ref)?.name ?? placed.ref}</strong><div className="caption">{idx.byId(placed.ref) ? tOr(t, `kind.${idx.byId(placed.ref)!.kind}`, idx.byId(placed.ref)!.kind) : ''}</div></div></div>
                  <Pill>{GENERATED.test(placed.id) ? t('d4.map.src.generated') : t('d4.map.src.manual')}</Pill>
                  <button className={`small${placed.pinned ? ' active' : ''}`} data-testid="object-pin"
                    onClick={() => setScene((x) => ({ ...x, placements: (x.placements ?? []).map((p) => (p.id === placed.id ? { ...p, pinned: !p.pinned } : p)) }))}>
                    {placed.pinned ? t('d4.map.unpin') : t('d4.map.pin')}
                  </button>
                  <PlacementDetails p={placed} set={(patch) => setScene((x) => ({ ...x, placements: (x.placements ?? []).map((p) => (p.id === placed.id ? { ...p, ...patch } : p)) }))} />
                  <button className="small danger" data-testid="object-delete" onClick={() => {
                    remember(t('d4.map.op.object_delete', { name: idx.byId(placed.ref)?.name ?? placed.ref }));
                    setScene((x) => ({ ...x, placements: (x.placements ?? []).filter((p) => p.id !== placed.id) }));
                  }}>{t('d4.map.remove_object')}</button>
                </div>
              )}
              {baseObj && (
                <div className="card stack" data-testid="inspector-base-object">
                  <div className="row"><span className="pill">{glyphOfItem(idx.byId(baseObj.ref))}</span><strong>{idx.byId(baseObj.ref)?.name ?? baseObj.ref}</strong></div>
                  <p className="caption">{t('d4.scene.base_object')}</p>
                </div>
              )}
              {!placed && !baseObj && selected && g && tool === 'select' && !onCellPoints.length && (
                <div className="notice" data-testid="cell-state">
                  {isBlocked(map, selected) ? t('d4.map.cell_blocked') : (map.points ?? []).find((p) => sameCell(p.cell, selected))
                    ? t(`d4.map.cell_${(map.points ?? []).find((p) => sameCell(p.cell, selected))!.kind}`) : t('d4.map.cell_free')}
                </div>
              )}
              {onCellPoints.length > 0 && (
                <div className="stack" style={{ gap: 5 }}>
                  <h3>{t('d4.scene.points_on_cell')}</h3>
                  <div className="mini-list">
                    {onCellPoints.map((p) => <button key={`${p.kind}${p.id}`} className={pick?.id === p.id && pick.kind === p.kind ? 'active' : ''} onClick={() => setPick({ kind: p.kind, id: p.id })}>{p.label}</button>)}
                  </div>
                </div>
              )}
              {sp && (
                <StoryPointCard title={t('d4.scene.tool.narration')} maxW={g?.cols ?? 1} maxH={g?.rows ?? 1}
                  value={{ name: sp.name ?? '', text: ws.c.texts?.[sp.text_id] ?? '', who: sp.who ?? 'any', n: sp.n ?? 1, repeat: !!sp.repeat, area: sp.area ?? [], audio: sp.audio ?? null }}
                  onChange={(p) => ws.update((c) => {
                    const { text, ...rest } = p;
                    const next = Object.keys(rest).length ? setStoryPoint(c, s.id, sp.id, rest) : c;
                    return text !== undefined ? setText(next, sp.text_id, text) : next;
                  })}
                  onMove={() => setTool('move')}
                  onDelete={() => { remember(t('d4.map.op.story_delete', { name: sp.name || t('d4.map.sp.untitled') })); ws.update((c) => removeStoryPoint(c, s.id, sp.id)); setPick(null); }} />
              )}
              {tr && (
                <div className="stack">
                  <h3>{t('d4.scene.tool.trigger')}</h3>
                  <TriggerCard s={s} tr={tr} onBoard onChange={(n) => setScene((x) => ({ ...x, triggers: (x.triggers ?? []).map((y) => (y.id === tr.id ? n : y)) }))}
                    onRemove={() => { remember(t('d4.map.op.trigger_delete', { id: tr.id })); setScene((x) => ({ ...x, triggers: (x.triggers ?? []).filter((y) => y.id !== tr.id) })); setPick(null); }} />
                  {tr.source === 'area' && <button className="small" onClick={() => setTool('move')} data-testid="trigger-move">{t('d4.map.sp.move')}</button>}
                </div>
              )}
              {(points.length > 0 || triggers.length > 0) && (
                <div className="stack" style={{ gap: 5 }}>
                  <h3>{t('d4.map.all_story', { n: points.length + triggers.length })}</h3>
                  <div className="mini-list" data-testid="story-list">
                    {points.map((n) => (
                      <button key={n.id} className={pick?.kind === 'point' && pick.id === n.id ? 'active' : ''} data-testid="story-list-point"
                        onClick={() => { setPick({ kind: 'point', id: n.id }); setSelected(n.area?.[0] ? { x: n.area[0].x, y: n.area[0].y } : null); }}>
                        <span>❧ {n.name || t('d4.map.sp.untitled')}</span>{n.area?.[0] && <span className="caption">{coord(n.area[0])}</span>}
                      </button>
                    ))}
                    {triggers.map((x) => (
                      <button key={x.id} className={pick?.kind === 'trigger' && pick.id === x.id ? 'active' : ''} data-testid="story-list-trigger"
                        onClick={() => { setPick({ kind: 'trigger', id: x.id }); setSelected(x.area?.[0] ? { x: x.area[0].x, y: x.area[0].y } : null); }}>
                        <span>✧ {x.id}</span><span className="caption">{x.area?.[0] ? coord(x.area[0]) : t(`enum.trigger_source.${x.source}`)}</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
              <div className="line" />
              <h3>{t('d4.map.objects_title', { n: base.length + placements.length })}</h3>
              {base.length + placements.length === 0 && <Empty>{t('d4.scene.no_objects')}</Empty>}
              <div className="mini-list" data-testid="object-list" style={{ maxHeight: 220, overflow: 'auto' }}>
                {[...base.map((o) => ({ o, isBase: true })), ...placements.map((o) => ({ o, isBase: false }))].map(({ o, isBase }) => {
                  const it = idx.byId(o.ref);
                  return (
                    <button key={`${isBase ? 'b' : 'p'}${o.id}`} className={sameCell(o.cell, selected) ? 'active' : ''} onClick={() => { setSelected(o.cell ?? null); setTool('select'); }}>
                      <span>{glyphOfItem(it)} {it?.name ?? o.ref}</span>
                      <span className="caption">{o.cell ? coord(o.cell) : t('ws.map.no_cell')}{o.pinned ? ' ◆' : ''}{isBase ? ` · ${t('d4.scene.from_map')}` : ''}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          </div>
        </div>
      )}
      {picker && (
        <PlacementPicker setting={ws.c.setting ?? map.setting ?? ''} onClose={() => setPicker(false)} onCreate={createTemplate}
          onPick={(rid) => { setAsset(rid); setTool('place'); setPicker(false); }} />
      )}
      {fill && g && <FillDialog regions={map.regions ?? []} onClose={() => setFill(false)} onRun={(seed, requests, partial) => runSceneFill(ws, s, seed, requests, partial, t)} />}
      {leaving && (
        <Dialog title={t('ws.leave.title')} onClose={() => setLeaving(false)} testId="leave-dialog">
          <div className="stack">
            <p>{t('d4.scene.leave_text')}</p>
            <div className="row" style={{ justifyContent: 'flex-end', marginTop: 12 }}>
              <button disabled={busy} onClick={() => setLeaving(false)} data-testid="leave-stay">{t('ws.leave.stay')}</button>
              <button className="primary" disabled={busy} data-testid="leave-discard"
                onClick={() => { ws.restore(entry.c, entry.dirty); setLeaving(false); back(); }}>{t('d4.leave.discard')}</button>
            </div>
            <button className="primary block" disabled={busy} autoFocus data-testid="leave-save"
              onClick={async () => { if (await save()) { setLeaving(false); back(); } }}>{t('d4.leave.save')}</button>
          </div>
        </Dialog>
      )}
    </div>
  );
}
