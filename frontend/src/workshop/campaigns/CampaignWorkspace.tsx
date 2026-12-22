/**
 * One campaign's editor (D4 v3): «‹ Назад» to the catalogue, the name with the draft / published state, «Сохранить
 * черновик» always top right, and six tabs — Настройки / Карты и переходы / Сюжет / Связи / Точки и наполнение /
 * Проверка и публикация (`?tab=`). `?scene_map=<scene>` opens the scene instance editor (./SceneMapEditor), fitted
 * to the window. A missing map or entity is created in the ordinary editor and the author comes back to the same
 * draft: an unsaved draft is kept as a session copy of the same revision and restored on return.
 */
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { Campaign, Kind, MapDef, Scene } from '../../api/types';
import { ApiError } from '../../api/http';
import { v2 } from '../../api/v2';
import { navigate, setQuery, useRoute } from '../../app/router';
import { describeError, isMissing, NotAvailable } from '../../app/ui';
import { useT } from '../../i18n';
import { leaveSaved, useWork } from '../session';
import { EditorTop, Pill, showToast } from '../ui';
import { CheckTab } from './CheckTab';
import { PointsTab } from './EventsTab';
import { applyBinding, mapScene, triggersWithoutOps, withSceneFromMap } from './model';
import { ParamsForm } from './ParamsForm';
import { SceneMapEditor } from './SceneMapEditor';
import { ScenesTab } from './ScenesTab';
import { LinksTab, StoryTab } from './StoryTab';

export const TABS = ['params', 'scenes', 'story', 'links', 'points', 'check'] as const;
export type Tab = (typeof TABS)[number];

export interface Workspace {
  c: Campaign;
  id: string;
  dirty: boolean;
  /** Latest published version, null for a never published draft. */
  published: number | null;
  setPublished: (v: number) => void;
  update: (fn: (c: Campaign) => Campaign) => void;
  /** Put a whole draft back (the instance editor's «back without saving»). */
  restore: (c: Campaign, dirty: boolean) => void;
  save: () => Promise<boolean>;
  maps: Record<string, MapDef>;
  mapOf: (s: Scene) => MapDef | undefined;
  /** The library version of the scene's map when it is newer than the one the scene was made from. */
  newerMap: (s: Scene) => number | null;
  /** Put the scene on the current library version of its map; what is placed in the scene stays on its cells. */
  takeMap: (s: Scene) => Promise<void>;
  /** The selected scene (`?scene=`, else the first one). */
  scene: Scene | undefined;
  selectScene: (id: string | null) => void;
  openTab: (t: Tab, scene?: string | null) => void;
  /** Open the instance editor of a scene, optionally with a tool armed or a story point selected. */
  openSceneMap: (scene: string, o?: { tool?: string; point?: string }) => void;
  createMap: () => Promise<void>;
  /** Create a missing library entity and come back; `kind` null offers everything that stands on a cell. */
  createEntity: (kind: Kind | null, bind: string) => Promise<void>;
  addSceneFromMap: (mapId: string) => Promise<void>;
}

const Ctx = createContext<Workspace | null>(null);
export const useWorkspace = () => useContext(Ctx)!;

const backupKey = (id: string) => `tb.campaign.draft.${id}`;
/** Edits of this window made to a revision that another window has replaced meanwhile (offered back, see `stale`). */
const staleKey = (id: string) => `tb.campaign.stale.${id}`;

export const mapKey = (id: string, v: number) => `${id}@${v}`;

export function CampaignWorkspace({ id }: { id: string }) {
  const t = useT();
  const route = useRoute();
  const asked = route.query.get('tab') === 'events' ? 'points' : route.query.get('tab') ?? '';   // old links
  const tab: Tab = (TABS as readonly string[]).includes(asked) ? (asked as Tab) : 'params';
  const sceneMap = route.query.get('scene_map');
  const [c, setC] = useState<Campaign | null>(null);
  const [rev, setRev] = useState<number | undefined>(undefined);
  const [dirty, setDirty] = useState(false);
  const [loadErr, setLoadErr] = useState<unknown>(null);
  const [maps, setMaps] = useState<Record<string, MapDef>>({});
  const [library, setLibrary] = useState<Record<string, number>>({});      // map id -> its latest version
  const [restored, setRestored] = useState(false);
  const [stale, setStale] = useState<Campaign | null>(null);
  const [published, setPublished] = useState<number | null>(null);
  const cRef = useRef<Campaign | null>(null);
  const revRef = useRef<number | undefined>(undefined);
  const savedRef = useRef<Campaign | null>(null);
  useLayoutEffect(() => {
    cRef.current = c;
    revRef.current = rev;
  });

  // load the stored draft; an unsaved session copy of the same revision wins (nothing is lost)
  useEffect(() => {
    v2.campaigns.get(id).then((r) => {
      let data = r.campaign;
      savedRef.current = r.campaign;
      const raw = sessionStorage.getItem(backupKey(id));
      if (raw) {
        try {
          const b = JSON.parse(raw) as { rev?: number; data: Campaign };
          if (b.rev === r.rev) {
            data = b.data;
            setDirty(true);
            setRestored(true);
          } else {
            // stored from another window meanwhile: this window's edits are offered back, never dropped in silence
            sessionStorage.setItem(staleKey(id), JSON.stringify(b.data));
            sessionStorage.removeItem(backupKey(id));
          }
        } catch {
          sessionStorage.removeItem(backupKey(id));
        }
      }
      try {
        setStale(JSON.parse(sessionStorage.getItem(staleKey(id)) ?? 'null') as Campaign | null);
      } catch {
        sessionStorage.removeItem(staleKey(id));
      }
      setC(data);
      setRev(r.rev);
    }, setLoadErr);
    v2.campaigns.versions(id).then((list) => setPublished(list.reduce<number | null>((m, v) => Math.max(m ?? 0, v.version), null)), () => {});
  }, [id]);

  // a scene is pinned to the map version it was made from: a map corrected later has to be offered to it
  useEffect(() => {
    v2.maps.list().then((list) => setLibrary(Object.fromEntries(list.map((m) => [m.id, m.version ?? 1]))), () => {});
  }, [id]);

  // load the map snapshot of every scene (pinned id@version)
  const needed = useMemo(() => [...new Set((c?.scenes ?? []).map((s) => mapKey(s.map_id, s.map_version)))], [c?.scenes]);
  useEffect(() => {
    for (const k of needed) {
      if (maps[k]) continue;
      const at = k.lastIndexOf('@');
      v2.maps.get(k.slice(0, at), Number(k.slice(at + 1))).then((m) => setMaps((x) => ({ ...x, [k]: m })), () => {});
    }
  }, [needed, maps]);

  const update = useCallback((fn: (c: Campaign) => Campaign) => {
    setC((x) => {
      if (!x) return x;
      const next = fn(x);
      sessionStorage.setItem(backupKey(id), JSON.stringify({ rev: revRef.current, data: next }));
      return next;
    });
    setDirty(true);
  }, [id]);

  const restore = useCallback((next: Campaign, wasDirty: boolean) => {
    setC(next);
    setDirty(wasDirty);
    if (wasDirty) sessionStorage.setItem(backupKey(id), JSON.stringify({ rev: revRef.current, data: next }));
    else sessionStorage.removeItem(backupKey(id));
  }, [id]);

  const store = useCallback(async (): Promise<boolean> => {
    const cur = cRef.current;
    if (!cur) return false;
    const empty = triggersWithoutOps(cur);
    if (empty.length) {
      showToast(t('d4.camp.trigger_needs_op', { list: empty.map((x) => `${(cur.scenes ?? []).find((s) => s.id === x.scene)?.name ?? x.scene}: ${x.id}`).join(', ') }), 'err');
      return false;
    }
    try {
      const r = await v2.campaigns.update(id, cur, revRef.current);
      setRev(r?.rev);
      revRef.current = r?.rev;
      savedRef.current = cur;
      setRestored(false);
      const now = cRef.current;
      if (now && now !== cur) sessionStorage.setItem(backupKey(id), JSON.stringify({ rev: r?.rev, data: now }));   // edited meanwhile: that part is not stored yet
      else {
        setDirty(false);
        sessionStorage.removeItem(backupKey(id));
      }
      showToast(t('campaign.saved'));
      return true;
    } catch (e) {
      showToast(e instanceof ApiError && e.code === 'stale_version' ? t('d4.camp.save_stale') : t('campaign.save_failed', { reason: describeError(e) }), 'err');
      return false;
    }
  }, [id, t]);
  // one save at a time: a second click waits for the first (it is not refused as «changed elsewhere») and stores what was
  // written meanwhile, if anything was
  const flying = useRef<Promise<boolean> | null>(null);
  const save = useCallback(async (): Promise<boolean> => {
    while (flying.current) {
      const ok = await flying.current;
      if (!ok || cRef.current === savedRef.current) return ok;
    }
    flying.current = store().finally(() => { flying.current = null; });
    return flying.current;
  }, [store]);

  const addSceneFromMap = useCallback(async (mapId: string) => {
    try {
      const m = await v2.maps.get(mapId);
      const v = m.version ?? 1;
      setMaps((x) => ({ ...x, [mapKey(mapId, v)]: m }));
      const cur = cRef.current;
      if (!cur) return;
      const { campaign, sceneId } = withSceneFromMap(cur, { ...m, id: m.id || mapId, version: v });
      update(() => campaign);
      setQuery('scene', sceneId);
      const n = (m.story_points ?? []).length;
      showToast(n ? t('d4.camp.map_added_points', { name: m.name, count: n }) : t('d4.camp.map_added', { name: m.name }));
    } catch (e) {
      showToast(describeError(e), 'err');
    }
  }, [update, t]);

  useWork(c ? { title: c.name, what: t('ws.what.campaign'), href: `/workshop/campaigns/${encodeURIComponent(id)}`, dirty } : null,
    save, () => {
      sessionStorage.removeItem(backupKey(id));
      if (savedRef.current) setC(savedRef.current);
      setDirty(false);
    });

  // coming back from the map editor / content card: attach what was just created
  const handled = useRef<string | null>(null);
  useEffect(() => {
    if (!c) return;
    const createdMap = route.query.get('created_map');
    const created = route.query.get('created');
    const bind = route.query.get('bind');
    const key = `${createdMap}|${created}|${bind}`;
    if ((!createdMap && !created) || handled.current === key) return;
    handled.current = key;
    if (createdMap) void addSceneFromMap(createdMap);
    if (created && bind) {
      const [what, target] = bind.split(':');
      const s = (c.scenes ?? []).find((x) => x.id === target);
      update((cur) => applyBinding(cur, what, target, created, s ? maps[mapKey(s.map_id, s.map_version)] : undefined));
      showToast(t('campaign.bound_created'));
    }   // a `created` without `bind` belongs to the instance editor's picker: it reads it on mount (chosen, not placed)
    const u = new URL(location.href);
    ['created_map', 'created', 'bind'].forEach((k) => u.searchParams.delete(k));
    navigate(u.pathname + u.search, true);
  }, [c, route.query, addSceneFromMap, update, t, maps]);

  if (loadErr) return isMissing(loadErr) ? <NotAvailable error={loadErr} /> : <div className="notice error" role="alert">{describeError(loadErr)}</div>;
  if (!c) return <p className="caption">{t('common.loading')}</p>;

  const scenes = c.scenes ?? [];
  const here = (extra: Record<string, string | null>) => {
    const u = new URL(location.href);
    for (const [k, v] of Object.entries(extra)) {
      if (v === null) u.searchParams.delete(k);
      else u.searchParams.set(k, v);
    }
    return u.pathname + u.search;
  };
  const ws: Workspace = {
    c, id, dirty, published, setPublished, update, restore, save, maps,
    mapOf: (s) => maps[mapKey(s.map_id, s.map_version)],
    newerMap: (s) => ((library[s.map_id] ?? 0) > s.map_version ? library[s.map_id] : null),
    takeMap: async (s) => {
      try {
        const m = await v2.maps.get(s.map_id);
        const v = m.version ?? 1;
        setMaps((x) => ({ ...x, [mapKey(s.map_id, v)]: m }));
        setLibrary((x) => ({ ...x, [s.map_id]: v }));
        update((cur) => mapScene(cur, s.id, (x) => ({ ...x, map_version: v })));
        showToast(t('d4.camp.map_taken', { v }));
      } catch (e) {
        showToast(describeError(e), 'err');
      }
    },
    scene: scenes.find((s) => s.id === route.query.get('scene')) ?? scenes[0],
    selectScene: (sid) => setQuery('scene', sid),
    openTab: (tb, sid) => {
      const extra: Record<string, string | null> = { tab: tb, scene_map: null, tool: null, point: null, from: null };
      if (sid !== undefined) extra.scene = sid;
      navigate(here(extra), true);
    },
    openSceneMap: (sid, o = {}) => navigate(here({ scene_map: sid, scene: sid, from: tab, tool: o.tool ?? null, point: o.point ?? null })),
    createMap: async () => {
      if (dirty && !(await save())) return;
      leaveSaved(`/workshop/maps/new?return=${encodeURIComponent(here({ tab: 'scenes', scene_map: null }))}`);
    },
    createEntity: async (kind, bind) => {
      if (dirty && !(await save())) return;
      const back = new URL(here({}), location.origin);
      if (bind) back.searchParams.set('bind', bind);
      leaveSaved(`/workshop/content/new?${kind ? `kind=${kind}` : 'only=placeable'}&return=${encodeURIComponent(back.pathname + back.search)}`);
    },
    addSceneFromMap,
  };

  if (sceneMap) {
    const s = scenes.find((x) => x.id === sceneMap);
    return (
      <Ctx.Provider value={ws}>
        {s ? <SceneMapEditor key={s.id} s={s} /> : <div className="page"><div className="notice error" role="alert">{t('d4.scene.missing', { id: sceneMap })}</div></div>}
      </Ctx.Provider>
    );
  }

  return (
    <Ctx.Provider value={ws}>
      <div className="page" data-testid="campaign-workspace">
        <EditorTop onBack={() => navigate('/workshop/campaigns')} title={c.name || t('ws.untitled')}
          sub={(
            <div className="row wrap" style={{ marginTop: 5, gap: 8 }}>
              {published ? <Pill testId="publish-state">{t('d4.camp.published_snapshot', { v: published })}</Pill> : <Pill tone="warn" testId="publish-state">{t('d4.camp.draft')}</Pill>}
              <span className="caption">{t('d4.scenes_n', { count: scenes.length })}{published ? ` · v${published}` : ''}</span>
            </div>
          )}>
          <span className={`caption${dirty ? ' warn-text' : ''}`} data-testid="draft-state">{dirty ? t('ws.unsaved') : t('campaign.draft_saved')}</span>
          <button className="primary" disabled={!dirty} onClick={() => void save()} data-testid="campaign-save">{t('d4.camp.save_draft')}</button>
        </EditorTop>
        <div className="editor-tabs" role="tablist">
          {TABS.map((x) => (
            <button key={x} role="tab" aria-selected={tab === x} className={tab === x ? 'active' : ''} onClick={() => setQuery('tab', x)} data-testid={`ws-tab-${x}`}>
              {t(`d4.camp.tab.${x}`)}
            </button>
          ))}
        </div>
        {restored && <div className="notice warning" role="status" style={{ marginBottom: 12 }} data-testid="draft-restored">{t('campaign.restored')}</div>}
        {stale && (
          <div className="notice warning stack" role="alert" style={{ marginBottom: 12 }} data-testid="draft-stale">
            <span>{t('d4.camp.stale')}</span>
            <div className="row wrap">
              <button className="primary" data-testid="stale-take" onClick={() => {
                update(() => stale);
                sessionStorage.removeItem(staleKey(id));
                setStale(null);
              }}>{t('d4.camp.stale_take')}</button>
              <button data-testid="stale-drop" onClick={() => { sessionStorage.removeItem(staleKey(id)); setStale(null); }}>{t('d4.camp.stale_drop')}</button>
            </div>
          </div>
        )}
        <div role="tabpanel">
          {tab === 'params' && <ParamsForm c={c} full set={(p) => update((x) => ({ ...x, ...p }))} />}
          {tab === 'scenes' && <ScenesTab />}
          {tab === 'story' && <StoryTab />}
          {tab === 'links' && <LinksTab />}
          {tab === 'points' && <PointsTab />}
          {tab === 'check' && <CheckTab />}
        </div>
      </div>
    </Ctx.Provider>
  );
}
