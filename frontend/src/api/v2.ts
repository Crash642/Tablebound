/**
 * Typed client for the rules v2 store API (`/api/v2`, backend/app/api/v2.py).
 * Paths are kept in one place; an endpoint the running backend does not have raises an
 * ApiError with `missing: true`, which screens render as "not available yet".
 */
import { api, qs } from './http';
import type { Campaign, Definition, Issue, Kind, MapDef } from './types';

export const V2 = '/api/v2';

/** What of a campaign is really voiced: lines with a recording that is there and still speaks their text. An older
 * server sends no `state`; `fixture` marks a trial set of recordings, which is never counted as the voiceover. */
export interface VoiceCoverage { voiced: number; points: number; state?: 'none' | 'partial' | 'full'; fixture?: boolean }

export const voiceState = (v?: VoiceCoverage): 'none' | 'partial' | 'full' =>
  !v?.voiced ? 'none' : v.state ?? (v.voiced >= v.points ? 'full' : 'partial');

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
  setting?: string;
  /** a short line for the catalogue: what a player reads, or the author's note */
  hint?: string;
}

export interface LibraryFilter {
  /** one kind, or a comma list of the kinds of a catalogue category */
  kind?: Kind | '' | string;
  subtype?: string;
  status?: string;
  tag?: string;
  set?: string;
  setting?: string;
  q?: string;
  limit?: number;
  offset?: number;
  /** D12: stable order — name (default), kind, recent */
  sort?: 'name' | 'kind' | 'recent';
}

export interface LibraryPage { total: number; offset: number; limit: number; items: LibraryItem[] }
export interface LibraryTree { total: number; kinds: { kind: Kind; count: number; unsupported: number; subtypes: { subtype: string; count: number }[] }[] }

export interface WhereUsed { kind: 'definitions' | 'maps' | 'campaigns' | string; id: string; name?: string; version?: number; detail?: string }

/** Full stored entry (store/library.py::full): summary + the definition body. */
export interface StoredDefinition extends LibraryItem { superseded?: boolean; definition: Definition }
export interface StoredMap extends MapSummary { map: MapDef; missing_refs?: string[]; superseded?: boolean }
export interface StoredCampaign extends CampaignSummary { campaign: Campaign; rev?: number; missing_refs?: string[]; missing_maps?: string[] }

export interface MapSummary {
  id: string; version?: number; name: string; image?: string | null; grid?: { cols: number; rows: number } | null; created_at?: string; tags?: string[];
  setting?: string; description?: string; objects?: number; free_cells?: number | null; story_points?: number;
}
export interface CampaignSummary {
  id: string; name: string; updated_at?: string; created_at?: string; prep?: string; rev?: number; latest_version?: number | null;
  /** catalogue card (D4 v3 tile) */
  description?: string; premise?: string; setting?: string; duration?: string; kind?: string;
  players?: { min: number; max: number }; scenes?: number; tags?: string[]; cover?: string | null;
}

/** One «Случайное наполнение» request: N members of a library group, optionally inside a zone. */
export interface FillRequest { group: string; count: number; region?: string | null }
export interface FillProblem { code: string; message: string; group: string }
/** D4-S05: a refusal returns the map exactly as sent (ok=false); allow_partial is the explicit «place what fits». */
export interface MapFillResult { ok: boolean; map: MapDef; placed: string[]; problems: FillProblem[]; requested: number; placeable: number; reroll_seed: number | null }
export interface SceneFillResult { ok: boolean; campaign: Campaign; issues: Issue[]; log: string[]; changed: string[]; placed: string[]; requested: number; placeable: number; reroll_seed: number | null }
export interface FillOptions { clear?: boolean; allowPartial?: boolean; keepGenerated?: boolean }

export interface ValidationReport { issues: Issue[]; ok?: boolean; errors?: number; warnings?: number }

/** A file a package does not carry: why, and where the author sees it (`file` — only in the author's own preview). */
export interface PackageNote {
  code: string; asset_id?: string | null; map?: string | null; ref?: string; file?: string;
  used_in?: { use: 'background' | 'map' | 'card' | 'scene' | 'campaign'; name: string }[];
}
export interface PackagePreview {
  kind: 'campaign' | 'map'; root_id: string; name: string; maps: number; definitions: number; media: number; bytes: number;
  warnings: PackageNote[];
}

/** POST /library/validate: dry run (schema, references, uniqueness, autobalance); nothing is written. */
export interface LibraryValidation extends ValidationReport {
  mode?: 'create' | 'update' | null;
  definition?: Definition | null;
  assessment?: Omit<AutobalanceAssessment, 'issues' | 'ok' | 'mode'> | null;
  written?: boolean;
}

export interface LaunchItem {
  campaign_id: string;
  version: number;
  name: string;
  /** 0.3.2: the campaign's assigned illustration (same rule as the D0 book); null = the drawn decorative cover */
  cover?: string | null;
  premise?: string;
  origin?: string;
  players?: { min: number; max: number };
  duration?: string;
  kind?: string;
  modes?: string[];
  /** D1-07: death rules the campaign allows (public party rules, known before a lobby exists) */
  death_modes?: ('permadeath' | 'lenient')[];
  /** §12: the voiced lines of the campaign, of all that are spoken in it */
  voice?: VoiceCoverage;
  published_at?: string;
  completion?: 'completed' | 'in_progress' | 'not_started';
  /** Outcome of this campaign's non-test playthroughs: victory beats defeat beats never_finished. */
  result?: 'victory' | 'neutral' | 'defeat' | 'never_finished' | 'not_started';
  results?: { victory: number; defeat: number; neutral?: number; never_finished: number };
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
  heroes?: { name: string | null; class_id?: string | null; class_name?: string | null; alive?: boolean }[];
  progress?: { scene?: string | null; scenes_visited?: number; round?: number | null; combat?: boolean; outcome?: string | null };
  /** D0 book (0.3.2): media id of the illustration the server assigned (backend media.menu_picture: the entered scene's
   * or the campaign's explicit `illustration`-kind asset, never a map background); null = the neutral frame */
  image?: string | null;
  saved_at?: string;
}

/** POST /autobalance {kind, request}: concrete values for a request in human terms, or a refusal. */
export interface AutobalanceProposal {
  mode: 'propose';
  ok: boolean;
  kind: string;
  values: Record<string, unknown>;
  explanation: string[];
  alternatives: Record<string, unknown>[];
  refusal_code: string | null;
  refusal_params?: Record<string, unknown>;
  refusal_text?: string;
  assessment?: Record<string, unknown> | null;
  version?: string;
}

/** POST /autobalance {definition}: budget / threat / impact of an existing draft. */
export interface AutobalanceAssessment {
  mode: 'evaluate';
  ok: boolean;
  kind: string;
  verdict: 'ok' | 'weak' | 'strong' | 'out_of_range' | 'refused' | 'not_applicable';
  budget?: Record<string, unknown>;
  threat?: number | null;
  impact?: number | null;
  issues: Issue[];
  explanation: string[];
  /** A suggested correction (e.g. the computed threat) the author may apply. */
  proposal?: Record<string, unknown> | null;
  version?: string;
}

export interface ModuleInfo {
  id: string;
  name: string;
  kind?: string;
  status: 'installed' | 'not_installed' | 'unavailable' | string;
  installed?: boolean;
  available?: boolean | null;
  enabled?: boolean;
  reason?: string | null;
  need?: string | null;
  detail?: string | null;
  license?: string | null;
  size_mb?: number | null;
  model?: string;
  endpoint?: string;
}
export interface ModulesStatus {
  core: { status: string; detail?: string };
  modules: ModuleInfo[];
  hardware?: {
    os?: string; os_release?: string; machine?: string; cpu_logical?: number | null;
    memory?: { total_mb: number | null; available_mb: number | null };
    disk_data_folder?: { free_mb: number | null; total_mb: number | null };
    gpu?: { detected: boolean | null; detail?: string };
    limits?: { hard_caps: boolean; detail?: string };
  };
  policy?: string;
}

export interface TestFromDraftResult {
  id: string;
  campaign_id: string;
  campaign_version?: number;
  draft_campaign_id: string;
  test_version: number;
  hidden: boolean;
  start?: { status?: string; revision?: number; error?: unknown };
}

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
    /** D12: one page with the total of the whole filtered catalogue. */
    page: (f: LibraryFilter, signal?: AbortSignal) => api.get<LibraryPage>(`${V2}/library/definitions${qs({ ...f })}`, signal),
    /** D12: every definition of the filter, fetched page by page (the server caps a page at 1000). */
    async all(f: LibraryFilter = {}, signal?: AbortSignal): Promise<LibraryItem[]> {
      const out: LibraryItem[] = [];
      for (let offset = 0; ; offset += 1000) {
        const p = await v2.library.page({ ...f, limit: 1000, offset }, signal);
        out.push(...p.items);
        if (p.items.length === 0 || out.length >= p.total) return out;
      }
    },
    tree: (signal?: AbortSignal) => api.get<LibraryTree>(`${V2}/library/tree`, signal),
    getStored: (id: string) => api.get<StoredDefinition>(`${V2}/library/definitions/${enc(id)}`),
    async get(id: string): Promise<Definition> {
      const r = await v2.library.getStored(id);
      return { ...r.definition, version: r.version ?? r.definition.version };
    },
    create: (def: Definition) => api.post<StoredDefinition>(`${V2}/library/definitions`, { definition: def }),
    /** `expectedVersion`: the version this edit is based on (required by the server; a stale one answers 409). */
    update: (id: string, def: Definition, expectedVersion: number | undefined) =>
      api.put<StoredDefinition>(`${V2}/library/definitions/${enc(id)}`, { definition: def, expected_version: expectedVersion }),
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
    validate: (def: Definition) => api.post<LibraryValidation>(`${V2}/library/validate`, { definition: def }),
  },
  autobalance: {
    propose: (kind: Kind, request: Record<string, unknown>) => api.post<AutobalanceProposal>(`${V2}/autobalance`, { kind, request }),
    evaluate: (def: Definition) => api.post<AutobalanceAssessment>(`${V2}/autobalance`, { definition: def }),
  },
  modules: (probe = true) => api.get<ModulesStatus>(`${V2}/modules${qs({ probe })}`),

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
    /** `expectedVersion`: the version this edit is based on (required by the server; a stale one answers 409). */
    update: (id: string, m: MapDef, expectedVersion: number | undefined) => api.put<StoredMap>(`${V2}/maps/${enc(id)}`, { map: m, expected_version: expectedVersion }),
    remove: (id: string) => api.del<unknown>(`${V2}/maps/${enc(id)}`),
    /** Random filling of the unsaved map (nothing is stored). `clear` only drops unpinned generated objects. */
    fill: (m: MapDef, seed: number, requests: FillRequest[], o: FillOptions = {}) =>
      api.post<MapFillResult>(`${V2}/maps/fill`, { map: m, seed, requests, clear_only: !!o.clear, allow_partial: !!o.allowPartial, keep_generated: !!o.keepGenerated }),
  },

  // --- campaigns ------------------------------------------------------------------------
  campaigns: {
    async list(signal?: AbortSignal): Promise<CampaignSummary[]> {
      return unwrap<CampaignSummary>(await api.get(`${V2}/campaigns`, signal), 'campaigns');
    },
    get: (id: string) => api.get<StoredCampaign>(`${V2}/campaigns/${enc(id)}`),
    create: (c: Campaign) => api.post<StoredCampaign>(`${V2}/campaigns`, { campaign: c }),
    /** `expectedRev`: the draft revision this edit is based on (required by the server; a stale one answers 409). */
    update: (id: string, c: Campaign, expectedRev: number | undefined) => api.put<StoredCampaign>(`${V2}/campaigns/${enc(id)}`, { campaign: c, expected_rev: expectedRev }),
    remove: (id: string) => api.del<unknown>(`${V2}/campaigns/${enc(id)}`),
    validate: (id: string) => api.post<ValidationReport>(`${V2}/campaigns/${enc(id)}/validate`),
    /** Regenerate the unpinned layer of one scene of the unsaved draft (keys first; nothing is stored). */
    fillScene: (id: string, scene: string, draft: Campaign, seed: number, requests: FillRequest[], o: FillOptions = {}) =>
      api.post<SceneFillResult>(`${V2}/campaigns/${enc(id)}/scenes/${enc(scene)}/fill`, { campaign: draft, seed, requests, clear_only: !!o.clear, allow_partial: !!o.allowPartial, keep_generated: !!o.keepGenerated }),
    publish: (id: string) => api.post<{ campaign_id: string; version: number; content_hash?: string; issues?: Issue[] }>(`${V2}/campaigns/${enc(id)}/publish`),
    async versions(id: string): Promise<{ version: number; created_at?: string; content_hash?: string }[]> {
      return unwrap(await api.get(`${V2}/campaigns/${enc(id)}/versions`), 'versions');
    },
    exportUrl: (id: string) => `${V2}/campaigns/${enc(id)}/export`,
    /** What the package would carry and what it would leave behind (nothing is downloaded). */
    exportPreview: (id: string, signal?: AbortSignal) => api.get<PackagePreview>(`${V2}/campaigns/${enc(id)}/export/preview`, signal),
  },

  // --- playthroughs ----------------------------------------------------------------------
  playthroughs: {
    /** Editor test of the CURRENT DRAFT: a hidden test version (never in the catalog), then a test playthrough. */
    testFromDraft: (body: { campaign_id: string; scene?: string; heroes?: Record<string, unknown>[]; dice_mode?: 'digital' | 'physical' }) =>
      api.post<TestFromDraftResult>(`${V2}/playthroughs/test-from-draft`, body),
  },

  // --- launch / saves -------------------------------------------------------------------
  async launchCatalog(signal?: AbortSignal): Promise<LaunchItem[]> {
    return unwrap<LaunchItem>(await api.get(`${V2}/catalog`, signal), 'campaigns');
  },
  async saves(signal?: AbortSignal): Promise<SaveSummary[]> {
    return unwrap<SaveSummary>(await api.get(`${V2}/saves`, signal), 'saves');
  },
  mapExportUrl: (id: string) => `${V2}/maps/${encodeURIComponent(id)}/export`,
  mapExportPreview: (id: string, signal?: AbortSignal) => api.get<PackagePreview>(`${V2}/maps/${encodeURIComponent(id)}/export/preview`, signal),
};
