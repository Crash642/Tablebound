/** Pieces shared by the campaign workspace tabs: the scene cards (`.scene-card`), the scene chooser, the scene board. */
import type { ReactNode } from 'react';
import type { Cell, MapDef, Scene } from '../../api/types';
import { imageSrc } from '../../game/api';
import { useT } from '../../i18n';
import { GENERATED, MapBoard, type BoardMark } from '../maps/board';
import { Empty, Field, Pill } from '../ui';
import { useWorkspace } from './CampaignWorkspace';

export function SceneThumb({ s }: { s: Scene }) {
  const ws = useWorkspace();
  const m = ws.mapOf(s);
  return m?.image ? <img className="thumb" src={imageSrc(m.image)} alt="" /> : <div className="thumb noimg" aria-hidden="true" />;
}

/** Scene tags: «Старт» for the start scene, «Финал» for a terminal one, else the role. */
export function SceneTags({ s }: { s: Scene }) {
  const t = useT();
  const ws = useWorkspace();
  return (
    <div className="row wrap" style={{ gap: 5, marginTop: 4 }}>
      {ws.c.start_scene === s.id && <Pill>{t('d4.camp.start')}</Pill>}
      {s.role === 'terminal' && <Pill tone="purple">{t('d4.camp.final')}{s.outcome ? ` · ${t(`campaign.outcome.${s.outcome}`)}` : ''}</Pill>}
      {s.role && s.role !== 'terminal' && s.role !== 'start' && s.role !== 'free' && <Pill>{t(`enum.scene_role.${s.role}`)}</Pill>}
    </div>
  );
}

/** The library map was corrected after the scene was made from it: say so and offer the new version. */
export function NewerMap({ s }: { s: Scene }) {
  const t = useT();
  const ws = useWorkspace();
  const v = ws.newerMap(s);
  if (!v) return null;
  return (
    <div className="notice warning stack" role="status" data-testid="map-newer">
      <span>{t('d4.camp.map_newer', { v })}</span>
      <button onClick={() => void ws.takeMap(s)} data-testid="map-take">{t('d4.camp.map_take')}</button>
    </div>
  );
}

/** The structure list of scenes: thumbnail, name (selects), template · version, tags, an optional ⋯ menu. */
export function SceneList({ onMenu }: { onMenu?: (s: Scene) => void }) {
  const t = useT();
  const ws = useWorkspace();
  const scenes = ws.c.scenes ?? [];
  if (!scenes.length) return <Empty testId="scenes-empty">{t('d4.camp.no_scenes')}</Empty>;
  return (
    <div className="stack" style={{ gap: 10 }} data-testid="scene-list">
      {scenes.map((s) => {
        const m = ws.mapOf(s);
        return (
          <div key={s.id} className={`scene-card${ws.scene?.id === s.id ? ' selected' : ''}`} data-testid="scene-item">
            <SceneThumb s={s} />
            <div className="grow" style={{ minWidth: 0 }}>
              <button className="ghost scene-name" onClick={() => ws.selectScene(s.id)} aria-current={ws.scene?.id === s.id ? 'true' : undefined} data-testid="scene-select">{s.name}</button>
              <small>{m ? m.name : s.map_id} · v{s.map_version}</small>
              <SceneTags s={s} />
            </div>
            {onMenu && <button className="small" onClick={() => onMenu(s)} aria-label={t('d4.camp.scene_menu', { name: s.name })} data-testid="scene-menu">⋯</button>}
          </div>
        );
      })}
    </div>
  );
}

export function SceneChooser({ testId }: { testId: string }) {
  const t = useT();
  const ws = useWorkspace();
  return (
    <Field label={t('d4.camp.current_scene')}>
      <select value={ws.scene?.id ?? ''} onChange={(e) => ws.selectScene(e.target.value)} data-testid={testId}>
        {(ws.c.scenes ?? []).map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}
      </select>
    </Field>
  );
}

/** Everything that stands on a scene: the objects of its map and the campaign's own placements. */
export const sceneMarks = (map: MapDef, s: Scene): BoardMark[] => [
  ...(map.objects ?? []).map((o) => ({ id: o.id, ref: o.ref, cell: o.cell ?? null, pinned: o.pinned, base: true })),
  ...(s.placements ?? []).map((p) => ({ id: p.id, ref: p.ref, cell: p.cell ?? null, pinned: p.pinned, generated: GENERATED.test(p.id) })),
];

/** The scene board (map snapshot + campaign placements + story points + places of the events) inside a `.mapframe`, for the tabs. */
export function SceneBoard({ s, selected, onCell, caption, armed }: { s: Scene; selected: Cell | null; onCell: (c: Cell) => void; caption: ReactNode; armed?: boolean }) {
  const t = useT();
  const ws = useWorkspace();
  const map = ws.mapOf(s);
  return (
    <div className="mapframe scene-board">
      {!map && <p className="caption">{t('common.loading')}</p>}
      {map && !map.grid && <p className="caption">{t('d4.camp.no_grid_scene')}</p>}
      {map?.grid && (
        <MapBoard map={map} selected={selected} mode={armed ? 'place-mode' : ''} testId="scene-board"
          marks={sceneMarks(map, s)}
          story={[
            ...(s.narrative ?? []).map((n) => ({ id: n.id, area: n.area ?? [] })),
            ...(s.triggers ?? []).filter((x) => x.source === 'area').map((x) => ({ id: x.id, area: x.area ?? [], glyph: '✧' })),
          ]}
          onCell={(c, brush) => { if (!brush) onCell(c); }} />
      )}
      <div className="caption" style={{ marginTop: 8 }}>{caption}</div>
    </div>
  );
}
