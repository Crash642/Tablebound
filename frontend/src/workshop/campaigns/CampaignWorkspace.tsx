/**
 * One campaign workspace (§5.2): tabs Параметры / Сцены и переходы / Сюжет, задания, диалоги /
 * События и наполнение / Проверка и публикация. The author returns to any part without a wizard.
 * Maps first; a missing map or entity is created in the ordinary editor and the author comes back
 * to the same draft: the draft is saved before leaving, and a session copy guards unsaved edits.
 */
import { createContext, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import type { Campaign, Kind, MapDef, Scene } from '../../api/types';
import { v2 } from '../../api/v2';
import { navigate, setQuery, useRoute } from '../../app/router';
import { describeError, isMissing, NotAvailable } from '../../app/ui';
import { useT } from '../../i18n';
import { localId } from '../ids';
import { leaveSaved, useWork } from '../session';
import { CheckTab } from './CheckTab';
import { PointsTab } from './EventsTab';
import { ParamsForm } from './ParamsForm';
import { ScenesTab } from './ScenesTab';
import { LinksTab, StoryTab } from './StoryTab';

export const TABS = ['params', 'scenes', 'story', 'links', 'points', 'check'] as const;
export type Tab = (typeof TABS)[number];

export interface Workspace {
  c: Campaign;
  id: string;
  dirty: boolean;
  update: (fn: (c: Campaign) => Campaign) => void;
  save: () => Promise<boolean>;
  maps: Record<string, MapDef>;
  mapOf: (s: Scene) => MapDef | undefined;
  scene: string | null;
  selectScene: (id: string | null) => void;
  openTab: (t: Tab, scene?: string | null) => void;
  createMap: () => Promise<void>;
  createEntity: (kind: Kind, bind: string) => Promise<void>;
  addSceneFromMap: (mapId: string) => Promise<void>;
  notify: (kind: 'ok' | 'err', text: string) => void;
}

const Ctx = createContext<Workspace | null>(null);
export const useWorkspace = () => useContext(Ctx)!;

const backupKey = (id: string) => `tb.campaign.draft.${id}`;

export const mapKey = (id: string, v: number) => `${id}@${v}`;

export function CampaignWorkspace({ id }: { id: string }) {
  const t = useT();
  const route = useRoute();
  const asked = route.query.get('tab') === 'events' ? 'points' : route.query.get('tab') ?? '';   // old links
  const tab: Tab = (TABS as readonly string[]).includes(asked) ? (asked as Tab) : 'params';
  const [c, setC] = useState<Campaign | null>(null);
  const [rev, setRev] = useState<number | undefined>(undefined);
  const [dirty, setDirty] = useState(false);
  const [loadErr, setLoadErr] = useState<unknown>(null);
  const [maps, setMaps] = useState<Record<string, MapDef>>({});
  const [msg, setMsg] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);
  const [restored, setRestored] = useState(false);
  const scene = route.query.get('scene');
  const cRef = useRef<Campaign | null>(null);
  const revRef = useRef<number | undefined>(undefined);
  useLayoutEffect(() => {
    cRef.current = c;
    revRef.current = rev;
  });

  const notify = useCallback((kind: 'ok' | 'err', text: string) => setMsg({ kind, text }), []);

  // load the stored draft; an unsaved session copy of the same revision wins (nothing is lost)
  useEffect(() => {
    v2.campaigns.get(id).then((r) => {
      let data = r.campaign;
      const raw = sessionStorage.getItem(backupKey(id));
      if (raw) {
        try {
          const b = JSON.parse(raw) as { rev?: number; data: Campaign };
          if (b.rev === r.rev) {
            data = b.data;
            setDirty(true);
            setRestored(true);
          } else sessionStorage.removeItem(backupKey(id));
        } catch {
          sessionStorage.removeItem(backupKey(id));
        }
      }
      setC(data);
      setRev(r.rev);
    }, setLoadErr);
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

  const save = useCallback(async (): Promise<boolean> => {
    const cur = cRef.current;
    if (!cur) return false;
    try {
      const r = await v2.campaigns.update(id, cur, revRef.current);
      setRev(r?.rev);
      revRef.current = r?.rev;
      setDirty(false);
      setRestored(false);
      sessionStorage.removeItem(backupKey(id));
      setMsg({ kind: 'ok', text: t('campaign.saved') });
      return true;
    } catch (e) {
      setMsg({ kind: 'err', text: t('campaign.save_failed', { reason: describeError(e) }) });
      return false;
    }
  }, [id, t]);

  const here = (extra: Record<string, string>) => {
    const u = new URL(location.href);
    for (const [k, v] of Object.entries(extra)) u.searchParams.set(k, v);
    return u.pathname + u.search;
  };

  const addSceneFromMap = useCallback(async (mapId: string) => {
    try {
      const m = await v2.maps.get(mapId);
      const v = m.version ?? 1;
      setMaps((x) => ({ ...x, [mapKey(mapId, v)]: m }));
      let newScene = '';
      update((cur) => {
        const sid = localId('scene', (cur.scenes ?? []).map((s) => s.id));
        newScene = sid;
        const first = (cur.scenes ?? []).length === 0;
        const entry = (m.points ?? []).find((p) => p.kind === 'entry');
        return {
          ...cur,
          scenes: [...(cur.scenes ?? []), { id: sid, map_id: mapId, map_version: v, name: m.name, role: first ? 'start' : 'free', placements: [], narrative: [], triggers: [], atmosphere: [] }],
          start_scene: first ? sid : cur.start_scene,
          start_point: first && entry ? entry.id : cur.start_point,
        };
      });
      if (newScene) setQuery('scene', newScene);
    } catch (e) {
      setMsg({ kind: 'err', text: describeError(e) });
    }
  }, [update]);

  // coming back from the map editor / content card: attach what was just created
  useWork(c ? { title: c.name, what: t('ws.what.campaign'), href: `/workshop/campaigns/${encodeURIComponent(id)}`, dirty } : null,
    save, () => { sessionStorage.removeItem(backupKey(id)); setDirty(false); });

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
      update((cur) => applyBinding(cur, what, target, created));
      setMsg({ kind: 'ok', text: t('campaign.bound_created') });
    }
    const u = new URL(location.href);
    ['created_map', 'created', 'bind'].forEach((k) => u.searchParams.delete(k));
    navigate(u.pathname + u.search, true);
  }, [c, route.query, addSceneFromMap, update, t]);

  if (loadErr) return isMissing(loadErr) ? <NotAvailable error={loadErr} /> : <div className="notice err" role="alert">{describeError(loadErr)}</div>;
  if (!c) return <p className="muted">{t('common.loading')}</p>;

  const ws: Workspace = {
    c, id, dirty, update, save, maps,
    mapOf: (s) => maps[mapKey(s.map_id, s.map_version)],
    scene,
    selectScene: (sid) => setQuery('scene', sid),
    openTab: (tb, sid) => {
      const u = new URL(location.href);
      u.searchParams.set('tab', tb);
      if (sid !== undefined) {
        if (sid) u.searchParams.set('scene', sid);
        else u.searchParams.delete('scene');
      }
      navigate(u.pathname + u.search, true);
    },
    createMap: async () => {
      if (dirty && !(await save())) return;
      leaveSaved(`/workshop/maps/new?return=${encodeURIComponent(here({ tab: 'scenes' }))}`);
    },
    createEntity: async (kind, bind) => {
      if (dirty && !(await save())) return;
      const back = new URL(here({}), location.origin);
      back.searchParams.set('bind', bind);
      leaveSaved(`/workshop/content/new?kind=${kind}&return=${encodeURIComponent(back.pathname + back.search)}`);
    },
    addSceneFromMap,
    notify,
  };

  return (
    <Ctx.Provider value={ws}>
      <div className="workspace" data-testid="campaign-workspace">
        <header className="ws-head">
          <h2 className="grow">{c.name}</h2>
          <span className={`pill ${dirty ? 'warn' : 'ok'}`} data-testid="draft-state">{dirty ? t('ws.unsaved') : t('campaign.draft_saved')}</span>
          <button className="primary" disabled={!dirty} onClick={() => void save()} data-testid="campaign-save">{t('campaign.save_draft')}</button>
          <a className="button" href={v2.campaigns.exportUrl(id)} download data-testid="campaign-export">{t('campaign.export')}</a>
        </header>
        <nav className="ws-tabs" role="tablist">
          {TABS.map((x, i) => (
            <button key={x} role="tab" aria-selected={tab === x} className={tab === x ? 'on' : ''} onClick={() => setQuery('tab', x)} data-testid={`ws-tab-${x}`}>
              {i + 1}. {t(`campaign.tab.${x}`)}
            </button>
          ))}
        </nav>
        {restored && <div className="notice warn" role="status">{t('campaign.restored')}</div>}
        {msg && <div className={`notice ${msg.kind}`} role="status" onClick={() => setMsg(null)} data-testid="ws-msg">{msg.text}</div>}
        <div className="ws-body" role="tabpanel">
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

/** Attach a freshly created library entity where the author asked for it. */
function applyBinding(c: Campaign, what: string, target: string | undefined, ref: string): Campaign {
  const scenes = c.scenes ?? [];
  const onScene = (fn: (s: Scene) => Scene) => ({ ...c, scenes: scenes.map((s) => (s.id === target ? fn(s) : s)) });
  switch (what) {
    case 'quest':
      return { ...c, quests: [...(c.quests ?? []), { quest: ref, assigned_to: 'party', hero_slot: null, scene: target || null }] };
    case 'placement':
      return onScene((s) => ({ ...s, placements: [...(s.placements ?? []), { id: localId('p', (s.placements ?? []).map((p) => p.id)), ref, cell: null, pinned: true, hidden: false, contents: [] }] }));
    case 'event':
      if (target === 'global' || !target) {
        const g = c.global_events ?? { id: 'global', events: [], groups: [], size: 0, frequency: 'round' as const };
        return { ...c, global_events: { ...g, events: [...(g.events ?? []), ref] } };
      }
      return onScene((s) => {
        const p = s.event_pool ?? { id: `${s.id}_pool`, events: [], groups: [], size: 0, frequency: 'round' as const };
        return { ...s, event_pool: { ...p, events: [...(p.events ?? []), ref] } };
      });
    default:
      return c;
  }
}
