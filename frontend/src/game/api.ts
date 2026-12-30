/**
 * Play-screen client for the rules-v2 play API (backend/app/api/play.py, `/api/v2/play`, ADR-0013) and
 * its WebSocket `/ws/v2/playthroughs/{pid}` (app/play/hub.py, protocol play-1).
 *
 * - Every game command goes through `sendCommand`: one uuid `command_id` per user intent,
 *   `expected_revision` from the last view; a network failure is retried with the SAME command_id
 *   (the server answers the stored result, never a second effect); a 409 refreshes the view and the
 *   command is NOT re-sent: the user acted on a table that has changed, so they see the new state and decide again
 *   (audit C-FTS-14: the revision guards the intent, not only the legality).
 * - A paired phone authenticates with its device token (Authorization: Bearer); the token never goes
 *   into a URL. The computer (loopback) needs no token.
 * - Endpoints that this backend build does not have raise ApiError{missing:true}; screens say so.
 */
import { ApiError } from '../api/http';
import type { SoundWord } from './sound/types';
import type { CommandResult, GameView, LogEntry, StateResponse } from './types';

export const V2 = '/api/v2';
export const PLAY = '/api/v2/play';
const enc = encodeURIComponent;

// ------------------------------------------------------------------ device (phone) credentials

const TOKEN_KEY = 'tb.v2.device';

export interface DeviceCred { device_id: string; token: string; name?: string }

export function deviceCred(): DeviceCred | null {
  try {
    const raw = localStorage.getItem(TOKEN_KEY);
    return raw ? (JSON.parse(raw) as DeviceCred) : null;
  } catch {
    return null;
  }
}

export function setDeviceCred(c: DeviceCred | null): void {
  if (c) localStorage.setItem(TOKEN_KEY, JSON.stringify(c));
  else localStorage.removeItem(TOKEN_KEY);
}

let useDeviceToken = false;
/** Phone screens call this once: every request then carries the paired device token. */
export function enableDeviceAuth(on: boolean): void {
  useDeviceToken = on;
}

// ------------------------------------------------------------------ http

function toError(status: number, body: unknown, path: string): ApiError {
  const b = (body ?? {}) as Record<string, unknown>;
  const err = b.error as { code?: string; message?: string; params?: Record<string, string | number> } | undefined;
  if (err && typeof err === 'object') return new ApiError(status, err.code ?? `http_${status}`, err.message ?? '', err.params ?? {}, false, body);
  const detail = b.detail;
  if ((status === 404 || status === 405) && (detail === undefined || detail === 'Not Found' || detail === 'Method Not Allowed')) {
    return new ApiError(status, 'endpoint_missing', path, { path }, true, body);
  }
  if (Array.isArray(detail)) {
    const first = detail[0] as { loc?: unknown[]; msg?: string } | undefined;
    return new ApiError(status, 'invalid_request', `${(first?.loc ?? []).join('.')}: ${first?.msg ?? ''}`, {}, false, body);
  }
  if (detail && typeof detail === 'object') {
    const d = detail as { code?: string; message?: string; params?: Record<string, string | number> };
    return new ApiError(status, d.code ?? `http_${status}`, d.message ?? '', d.params ?? {}, false, body);
  }
  return new ApiError(status, `http_${status}`, typeof detail === 'string' ? detail : '', {}, false, body);
}

export async function call<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const headers: Record<string, string> = {};
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  const cred = useDeviceToken ? deviceCred() : null;
  if (cred) headers.Authorization = `Bearer ${cred.token}`;
  let r: Response;
  try {
    r = await fetch(path, { method, signal, headers, body: body === undefined ? undefined : JSON.stringify(body) });
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e;
    throw new ApiError(0, 'offline', '', {}, false, null);
  }
  const text = await r.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = text;
    }
  }
  if (r.ok && typeof parsed === 'string' && parsed.trimStart().startsWith('<')) throw new ApiError(404, 'endpoint_missing', path, { path }, true, null);
  if (!r.ok) throw toError(r.status, parsed, path);
  return parsed as T;
}

// ------------------------------------------------------------------ media (definition icons)

const MEDIA_ID = /^[a-z0-9][a-z0-9_.-]{0,95}$/;
const mediaCache = new Map<string, Promise<string | null>>();

/**
 * Object URL of a local media asset (`/api/v2/media/{id}`), or null when there is no pack / no such
 * asset (the caller shows its placeholder). A paired phone sends its token in the header, so the image is
 * fetched as a blob instead of an <img src> (a token never goes into a URL). A 64-hex id is a map picture uploaded
 * on the computer (`/api/assets/{sha}`), read the same way (audit C-SRV-04: the phone showed no map background).
 */
export function mediaObjectUrl(id: string): Promise<string | null> {
  if (!MEDIA_ID.test(id)) return Promise.resolve(null);
  let p = mediaCache.get(id);
  if (!p) {
    const cred = useDeviceToken ? deviceCred() : null;
    const url = /^[0-9a-f]{64}$/.test(id) ? `/api/assets/${id}` : `${V2}/media/${enc(id)}`;
    p = fetch(url, { headers: cred ? { Authorization: `Bearer ${cred.token}` } : {} })
      .then(async (r) => {
        const type = r.headers.get('content-type') ?? '';
        if (!r.ok || !type.startsWith('image/')) return null;
        return URL.createObjectURL(await r.blob());
      })
      .catch(() => null);
    mediaCache.set(id, p);
  }
  return p;
}

/** The picture URL of a map/scene background on this computer (workshop, no device token): a legacy upload by its
 * sha256 from /api/assets, any other id from the media layer — the same rule the game board uses. */
export function imageSrc(id: string): string {
  return /^[0-9a-f]{64}$/.test(id) ? `/api/assets/${id}` : `${V2}/media/${enc(id)}`;
}

// ------------------------------------------------------------------ ids

/** 32 hex chars; crypto.getRandomValues works on plain-http LAN pages where randomUUID does not. */
export function newCommandId(): string {
  const b = new Uint8Array(16);
  crypto.getRandomValues(b);
  return Array.from(b, (x) => x.toString(16).padStart(2, '0')).join('');
}

// ------------------------------------------------------------------ play API (/api/v2/play)

interface ViewBody { id: string; mode: string; test: boolean; status: string; revision: number; view: GameView | null; has_save?: boolean }

const toState = (b: ViewBody): StateResponse => ({
  id: b.id, mode: b.mode, test: b.test, status: b.status, revision: b.revision, state: b.view, has_save: b.has_save, campaign_id: '', campaign_version: 0,
});

export const play = {
  state: async (pid: string, signal?: AbortSignal) => toState(await call<ViewBody>('GET', `${PLAY}/${enc(pid)}/view`, undefined, signal)),
  saveAndFinish: (pid: string, expected_revision?: number) =>
    call<{ playthrough_id: string; revision: number; saved_at: string }>('POST', `${PLAY}/${enc(pid)}/save-and-finish`,
      expected_revision === undefined ? {} : { expected_revision }),
  /** D2: «repeat placement» / «table ready» (the computer only; presentation, no game revision) */
  table: async (pid: string, action: 'place_again' | 'place_ready') => toState(await call<ViewBody>('POST', `${PLAY}/${enc(pid)}/table`, { action })),
  /** D1-06: before continuing a saved solo / no-GM game — heroes on this computer or on phones */
  /** this computer plays on with a hero whose phone is gone (refused once the phone is back) */
  takeOver: (pid: string, hero: string) => call<unknown>('POST', `${PLAY}/${enc(pid)}/heroes/${enc(hero)}/take-over`, {}),
  control: (pid: string, control: 'pc' | 'phones', again = false) => call<{ mode: string; lobby_status: string; revoked: number }>('POST', `${PLAY}/${enc(pid)}/control`, again ? { control, again } : { control }),
  resume: async (pid: string, discard_unsaved = false) => toState(await call<ViewBody>('POST', `${PLAY}/${enc(pid)}/resume`, { discard_unsaved })),
  exit: (pid: string) => call<{ exited: string; saved: boolean }>('POST', `${PLAY}/${enc(pid)}/exit`, {}),
};

// ------------------------------------------------------------------ the one command helper

export interface CommandOutcome {
  result: CommandResult | null;
  /** The newest view the server gave us on the way (409 body), if any. */
  fresh: StateResponse | null;
  error: ApiError | null;
}

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

/**
 * Send one game command. `revision()` returns the revision of the view the user acted on.
 * Network failures retry with the same command_id (idempotent); a 409 refreshes the view
 * (`onFresh`) and returns the `stale_revision` error — never a silent re-send on the new revision (C-FTS-14).
 */
export async function sendCommand(pid: string, type: string, payload: Record<string, unknown>, revision: () => number,
  onFresh?: (s: StateResponse) => void, commandId = newCommandId()): Promise<CommandOutcome> {
  const rev = revision();
  let fresh: StateResponse | null = null;
  for (let attempt = 0; attempt < 5; attempt++) {
    try {
      const result = await call<CommandResult>('POST', `${PLAY}/${enc(pid)}/commands`,
        { command_id: commandId, type, expected_revision: rev, payload });
      return { result, fresh, error: null };
    } catch (e) {
      const err = e as ApiError;
      if (err.status === 409 && err.code === 'stale_revision') {
        try {
          fresh = await play.state(pid);
        } catch {
          fresh = null;
        }
        if (fresh) onFresh?.(fresh);
        return { result: null, fresh, error: err };
      }
      if (err.code === 'offline' || err.status >= 502) {
        await sleep(300 * (attempt + 1));
        continue;
      }
      return { result: null, fresh, error: err };
    }
  }
  return { result: null, fresh, error: new ApiError(0, 'offline', '', {}, false, null) };
}

// ------------------------------------------------------------------ live updates (WS play-1)

export type LiveStatus = 'connecting' | 'live' | 'polling' | 'offline';

export interface SharedMap { id: number; shown: number }
export type Say = (m: { type: 'stage'; shown: number | null }
  /** B5.4, screens of this computer: this window can sound (or must not); this telling has begun to sound here */
  | { type: 'sound'; can: boolean; take?: boolean } | { type: 'said'; play: string }) => void;

export type LiveMessage =
  | { type: 'hello'; role: string; playthrough_id: string; device_id: string | null; seat_id: string | null }
  | { type: 'view'; revision: number; status: string; view: GameView | null; log: LogEntry[];
      /** F09: the newest log seq this connection has delivered (its cursor) */
      log_seq?: number;
      /** F09: seq numbers start over (a resume): the client drops its old entries before adding these */
      log_reset?: boolean;
      /** F09: the server could not deliver every entry since log_since (the chronicle still has the story) */
      log_gap?: boolean }
  | { type: 'lobby'; lobby: Lobby }
  /** hero phones: the shared maps that are open now and the last log entry whose dice each has shown */
  | { type: 'stage'; maps: SharedMap[] }
  /** B5.4, screens of this computer: which window of the game sounds and what has been told aloud already */
  | SoundWord
  | { type: 'result'; result: CommandResult }
  | { type: 'error'; error: { code: string; message: string } };

/**
 * Subscribe to a playthrough over WS (auth in the first message; token never in the URL).
 * `as: 'display'` asks for the public table view (loopback only). When the socket cannot be opened,
 * `poll` (if given) is called every `pollMs`; the table display passes none — it never falls back to a
 * route that would return more than the public view.
 */
/**
 * F09: the auth message. A RE-connect of the same subscription sends the log cursor it last got (`log_since`), so the
 * server delivers every visible entry missed meanwhile; the first connect of a screen sends none (no replay of old
 * results on a fresh page).
 */
export function authMessage(token: string | null, as: 'pc' | 'display', logSince: number | null, reconnect: boolean): Record<string, unknown> {
  const m: Record<string, unknown> = { type: 'auth', token, as };
  if (reconnect && logSince != null) m.log_since = logSince;
  return m;
}

export function subscribe(pid: string, opts: {
  as?: 'pc' | 'display'; onMessage: (m: LiveMessage) => void; onStatus: (s: LiveStatus) => void;
  /** the REST fallback; resolves false when the computer did not answer at all (status «offline», not «polling») */
  poll?: () => Promise<boolean> | void; pollMs?: number;
  /** a way to speak to the server on this very connection, null as soon as it is gone */
  onLine?: (say: Say | null) => void;
}): () => void {
  let closed = false;
  let ws: WebSocket | null = null;
  let pollId: number | undefined;
  let retry: number | undefined;
  let failures = 0;
  // F09: the newest log seq delivered on this subscription, and whether a socket was already opened once
  let logSince: number | null = null;
  let opened = false;

  const startPolling = () => {
    if (closed) return;
    if (!opts.poll) {
      opts.onStatus('offline');
      return;
    }
    if (pollId !== undefined) return;
    opts.onStatus('polling');
    const tick = () => {
      void Promise.resolve(opts.poll?.()).then((ok) => {
        if (!closed && pollId !== undefined) opts.onStatus(ok === false ? 'offline' : 'polling');
      });
    };
    pollId = window.setInterval(tick, opts.pollMs ?? 1500);
  };
  const stopPolling = () => {
    if (pollId !== undefined) window.clearInterval(pollId);
    pollId = undefined;
  };

  const open = () => {
    if (closed) return;
    if (pollId === undefined) opts.onStatus('connecting');
    const proto = location.protocol === 'https:' ? 'wss' : 'ws';
    try {
      ws = new WebSocket(`${proto}://${location.host}/ws/v2/playthroughs/${enc(pid)}`);
    } catch {
      startPolling();
      return;
    }
    const sock = ws;
    const reconnect = opened;
    opened = true;
    sock.onopen = () => {
      const cred = useDeviceToken ? deviceCred() : null;
      sock.send(JSON.stringify(authMessage(cred?.token ?? null, opts.as ?? 'pc', logSince, reconnect)));
    };
    sock.onmessage = (ev) => {
      let m: LiveMessage;
      try {
        m = JSON.parse(String(ev.data)) as LiveMessage;
      } catch {
        return;
      }
      if (m.type === 'view' && typeof m.log_seq === 'number') logSince = m.log_seq;
      if (m.type === 'hello') {
        failures = 0;
        stopPolling();
        opts.onStatus('live');
        opts.onLine?.((x) => { if (sock.readyState === WebSocket.OPEN) sock.send(JSON.stringify(x)); });
      }
      if ((m as { type: string }).type !== 'pong') opts.onMessage(m);
    };
    sock.onclose = () => {
      if (ws === sock) ws = null;
      if (closed) return;
      opts.onLine?.(null);
      failures += 1;
      startPolling();
      retry = window.setTimeout(open, Math.min(10000, 700 * failures));
    };
  };
  open();
  const ping = window.setInterval(() => {
    if (ws?.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: 'ping' }));
  }, 20000);
  return () => {
    closed = true;
    stopPolling();
    window.clearTimeout(retry);
    window.clearInterval(ping);
    ws?.close();
  };
}

// ------------------------------------------------------------------ lobby / pairing

export interface LobbyHero { name: string; class_id: string; template_id?: string | null; description?: string; base_stats?: Record<string, number>; bonus?: Record<string, number> }
export interface LobbySeat {
  seat: string;
  position: number;
  claimed: boolean;
  mine: boolean;
  owner_kind: 'pc' | 'device' | null;
  connected: boolean;
  hero: LobbyHero | null;
  ready: boolean;
}
export interface LobbyClass {
  id: string; name: string; limit?: number | null; stat_mods?: Record<string, number>;
  /** U04: the class card */
  flavor?: string; weapon_categories?: ('melee' | 'ranged' | 'magic')[]; hp_bonus?: number;
  /** extra stat points the player places here (ClassDef.free_points) */
  free_points?: number;
}
/** A ready-made hero the seat may pick (server order: the recommended ones first). */
export interface LobbyTemplate {
  id: string; name: string; class_id: string; base_stats: Record<string, number>;
  /** player-facing text (may be empty) */
  flavor: string;
  recommended: boolean;
  /** `solo`: manages alone; `party`: better with a companion; null: not rated */
  fit: 'solo' | 'party' | null;
  /** the hero as the game will make it */
  start: { hp: number; defense: number; movement: number; damage: number; range: number; weapon: string | null; abilities: string[] };
}
export interface LobbySettings { hero_count: number; dice_mode: 'digital' | 'physical'; death_mode: 'permadeath' | 'lenient'; display: boolean; figures: 'virtual' | 'physical'; voice?: 'voice' | 'text' | null }

export interface Lobby {
  playthrough_id: string;
  mode: 'gm' | 'no_gm' | 'solo';
  /** D1-06: `handover` = a saved game waits for phones to take its existing heroes */
  status: 'open' | 'started' | 'handover' | string;
  revision: number;
  campaign: { id: string; version: number; name?: string; voice?: import('../api/v2').VoiceCoverage };
  settings: LobbySettings;
  party: { min_heroes: number; max_heroes: number; death_modes: string[]; class_limits: Record<string, number>; modes?: string[] };
  classes: LobbyClass[];
  templates: LobbyTemplate[];
  rules: { base_min: number; base_max: number; budget: number; stats: string[] };
  seats: LobbySeat[];
  problems: { code: string; seat?: string }[];
  you: { kind: string; seat: string | null };
}

export interface InviteAddress { url: string; address: string; kind: 'wifi' | 'ethernet' | 'other' | 'vpn' | 'virtual'; name: string; manual_url: string; qr_svg: string }
export interface Invite { code: string;
  /** a six-digit PIN to type on a hero phone (null for a GM remote), valid `pin_minutes` */
  pin: string | null; pin_minutes: number | null; role: string; expires_at: string; urls: string[]; qr_svg: string | null; lan_enabled: boolean;
  /** P7: every address with its own QR (first = recommended Wi-Fi/Ethernet) and the page for typing the code */
  alternatives?: InviteAddress[]; manual_url?: string | null }

export const lobby = {
  /** D1-07: the form's settings travel with the creation and are checked first — a refusal creates nothing */
  create: (campaign_id: string, version: number, mode: string, settings?: LobbySettings) => call<Lobby>('POST', `${PLAY}/lobbies`, { campaign_id, version, mode, ...(settings ? { settings } : {}) }),
  get: (pid: string, signal?: AbortSignal) => call<Lobby>('GET', `${PLAY}/${enc(pid)}/lobby`, undefined, signal),
  settings: (pid: string, s: LobbySettings, expected_revision?: number) => call<Lobby>('PUT', `${PLAY}/${enc(pid)}/lobby/settings`, { ...s, expected_revision: expected_revision ?? null }),
  invite: (pid: string, role: 'hero' | 'gm_remote') => call<Invite>('POST', `${PLAY}/${enc(pid)}/invitations`, { role }),
  claim: (pid: string, seat: string) => call<Lobby>('POST', `${PLAY}/${enc(pid)}/seats/${enc(seat)}/claim`, {}),
  release: (pid: string, seat: string) => call<Lobby>('POST', `${PLAY}/${enc(pid)}/seats/${enc(seat)}/release`, {}),
  hero: (pid: string, seat: string, hero: Record<string, unknown>) => call<Lobby>('PUT', `${PLAY}/${enc(pid)}/seats/${enc(seat)}/hero`, hero),
  ready: (pid: string, seat: string, ready: boolean) => call<Lobby>('POST', `${PLAY}/${enc(pid)}/seats/${enc(seat)}/ready`, { ready }),
  start: (pid: string) => call<Lobby>('POST', `${PLAY}/${enc(pid)}/start`, {}),
  devices: (pid: string) => call<{ devices: { id: string; name: string; role: string; connected: boolean }[] }>('GET', `${PLAY}/${enc(pid)}/devices`),
  pair: (code: string, name: string) => call<{ device_id: string; token: string; playthrough_id: string; role: string }>('POST', `${PLAY}/pair`, { code, name }),
  me: () => call<{ device_id: string | null; role: string; playthrough_id: string | null; seat_id: string | null }>('GET', `${PLAY}/me`),
};
