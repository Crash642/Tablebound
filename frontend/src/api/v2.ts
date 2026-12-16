/**
 * Typed client for the rules v2 store API (`/api/v2`, backend/app/api/v2.py).
 * Paths are kept in one place; an endpoint the running backend does not have raises an
 * ApiError with `missing: true`, which screens render as "not available yet".
 */
import { api, qs } from './http';
import type { Campaign, Definition, Issue, Kind, MapDef } from './types';

export const V2 = '/api/v2';

export interface LibraryItem {
  id: string;
  version?: number;
  kind: Kind;
  name: string;
  status?: string;
  subtype?: string | null;
  tags?: string[];
  sets?: string[];
  icon?: string | null;
  origin?: string;
  updated_at?: string;
}

export interface LibraryFilter {
  kind?: Kind | '';
  subtype?: string;
  status?: string;
  tag?: string;
  set?: string;
  q?: string;
  limit?: number;
  offset?: number;
}

export interface WhereUsed { kind: 'definitions' | 'maps' | 'campaigns' | string; id: string; name?: string; version?: number; detail?: string }

/** Full stored entry (store/library.py::full): summary + the definition body. */
export interface StoredDefinition extends LibraryItem { superseded?: boolean; definition: Definition }
export interface StoredMap extends MapSummary { map: MapDef; missing_refs?: string[]; superseded?: boolean }
export interface StoredCampaign extends CampaignSummary { campaign: Campaign; rev?: number; missing_refs?: string[]; missing_maps?: string[] }

export interface MapSummary { id: string; version?: number; name: string; image?: string | null; grid?: { cols: number; rows: number } | null; created_at?: string; tags?: string[] }
export interface CampaignSummary { id: string; name: string; updated_at?: string; created_at?: string; prep?: string; rev?: number; latest_version?: number | null }

export interface ValidationReport { issues: Issue[]; ok?: boolean; errors?: number; warnings?: number }

export interface LaunchItem {
  campaign_id: string;
  version: number;
  name: string;
  premise?: string;
  origin?: string;
  players?: { min: number; max: number };
  duration?: string;
  kind?: string;
  modes?: string[];
  published_at?: string;
  completion?: 'completed' | 'in_progress' | 'not_started';
  versions?: number;
}

export interface SaveSummary {
  playthrough_id: string;
  campaign_name: string;
  campaign_id?: string;
  version?: number;
  campaign_version?: number;
  mode?: string;
  status?: string;
  unsaved_progress?: boolean;
  heroes?: { name: string | null; class_id?: string | null; alive?: boolean }[];
  progress?: { scene?: string | null; scenes_visited?: number; round?: number | null; combat?: boolean; outcome?: string | null };
  saved_at?: string;
}

export interface AutobalanceResult { ok: boolean; proposal?: Record<string, unknown>; explanations?: string[]; refusal?: string; threat?: number }

type List<T> = { items: T[]; total?: number };

/** Accepts either `{items: [...]}`, `{<key>: [...]}` or a bare list. */
function unwrap<T>(body: unknown, key: string): T[] {
  if (Array.isArray(body)) return body as T[];
  const b = body as Record<string, unknown> | null;
  if (b && Array.isArray(b.items)) return b.items as T[];
  if (b && Array.isArray(b[key])) return b[key] as T[];
  return [];
}

const enc = encodeURIComponent;

export const v2 = {
  // --- library ------------------------------------------------------------------------
  library: {
    async list(f: LibraryFilter = {}, signal?: AbortSignal): Promise<LibraryItem[]> {
      return unwrap<LibraryItem>(await api.get<List<LibraryItem>>(`${V2}/library/definitions${qs({ ...f })}`, signal), 'definitions');
    },
    getStored: (id: string) => api.get<StoredDefinition>(`${V2}/library/definitions/${enc(id)}`),
    async get(id: string): Promise<Definition> {
      const r = await v2.library.getStored(id);
      return { ...r.definition, version: r.version ?? r.definition.version };
    },
    create: (def: Definition) => api.post<StoredDefinition>(`${V2}/library/definitions`, { definition: def }),
    update: (id: string, def: Definition, expectedVersion?: number) =>
      api.put<StoredDefinition>(`${V2}/library/definitions/${enc(id)}`, { definition: def, expected_version: expectedVersion ?? null }),
    remove: (id: string) => api.del<unknown>(`${V2}/library/definitions/${enc(id)}`),
    clone: (id: string, name?: string) => api.post<StoredDefinition>(`${V2}/library/definitions/${enc(id)}/clone`, name ? { name } : {}),
    async whereUsed(id: string): Promise<WhereUsed[]> {
      const r = await api.get<Record<string, unknown>>(`${V2}/library/definitions/${enc(id)}/where-used`);
      if (Array.isArray(r)) return r as WhereUsed[];
      return (['definitions', 'maps', 'campaigns'] as const).flatMap((k) =>
        ((r[k] as WhereUsed[] | undefined) ?? []).map((x) => ({ ...x, kind: k, detail: (x as { kind?: string }).kind })));
    },
    async suggestName(kind: Kind, hint: Record<string, unknown>): Promise<string> {
      const r = await api.post<{ name?: string | null; free?: boolean; names?: string[] }>(`${V2}/library/suggest-name`, { kind, ...hint });
      return r.name ?? r.names?.[0] ?? '';
    },
    validate: (def: Definition) => api.post<ValidationReport>(`${V2}/library/validate`, def),
  },
  autobalance: (def: Definition) => api.post<AutobalanceResult>(`${V2}/autobalance`, def),

  // --- maps ---------------------------------------------------------------------------
  maps: {
    async list(signal?: AbortSignal): Promise<MapSummary[]> {
      return unwrap<MapSummary>(await api.get(`${V2}/maps`, signal), 'maps');
    },
    getStored: (id: string, version?: number) => api.get<StoredMap>(`${V2}/maps/${enc(id)}${qs({ version })}`),
    async get(id: string, version?: number): Promise<MapDef> {
      const r = await v2.maps.getStored(id, version);
      return { ...r.map, version: r.version ?? r.map.version };
    },
    create: (m: MapDef) => api.post<StoredMap>(`${V2}/maps`, { map: m }),
    update: (id: string, m: MapDef, expectedVersion?: number) => api.put<StoredMap>(`${V2}/maps/${enc(id)}`, { map: m, expected_version: expectedVersion ?? null }),
    remove: (id: string) => api.del<unknown>(`${V2}/maps/${enc(id)}`),
  },

  // --- campaigns ------------------------------------------------------------------------
  campaigns: {
    async list(signal?: AbortSignal): Promise<CampaignSummary[]> {
      return unwrap<CampaignSummary>(await api.get(`${V2}/campaigns`, signal), 'campaigns');
    },
    get: (id: string) => api.get<StoredCampaign>(`${V2}/campaigns/${enc(id)}`),
    create: (c: Campaign) => api.post<StoredCampaign>(`${V2}/campaigns`, { campaign: c }),
    update: (id: string, c: Campaign, expectedRev?: number) => api.put<StoredCampaign>(`${V2}/campaigns/${enc(id)}`, { campaign: c, expected_rev: expectedRev ?? null }),
    remove: (id: string) => api.del<unknown>(`${V2}/campaigns/${enc(id)}`),
    validate: (id: string) => api.post<ValidationReport>(`${V2}/campaigns/${enc(id)}/validate`),
    publish: (id: string) => api.post<{ campaign_id: string; version: number; content_hash?: string; issues?: Issue[] }>(`${V2}/campaigns/${enc(id)}/publish`),
    async versions(id: string): Promise<{ version: number; created_at?: string; content_hash?: string }[]> {
      return unwrap(await api.get(`${V2}/campaigns/${enc(id)}/versions`), 'versions');
    },
    exportUrl: (id: string) => `${V2}/campaigns/${enc(id)}/export`,
  },

  // --- playthroughs (editor test = a playthrough with test=true of a published version) ------
  playthroughs: {
    create: (body: { campaign_id: string; version: number; mode: string; test?: boolean; setup?: Record<string, unknown> }) =>
      api.post<{ id: string; campaign_id: string; campaign_version: number; test?: boolean }>(`${V2}/playthroughs`, body),
  },

  // --- launch / saves / legacy ------------------------------------------------------------
  async launchCatalog(signal?: AbortSignal): Promise<LaunchItem[]> {
    return unwrap<LaunchItem>(await api.get(`${V2}/catalog`, signal), 'campaigns');
  },
  async saves(signal?: AbortSignal): Promise<SaveSummary[]> {
    return unwrap<SaveSummary>(await api.get(`${V2}/saves`, signal), 'saves');
  },
  legacyStatus: () => api.get<Record<string, unknown>>(`${V2}/legacy`),
  mapExportUrl: (id: string) => `${V2}/maps/${encodeURIComponent(id)}/export`,
};
