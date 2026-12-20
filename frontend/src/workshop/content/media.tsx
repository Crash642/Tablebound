/**
 * «Медиа и состояния»: for a world object its states and the actions a hero can take (typed: from-states,
 * to-state, opening group, check, condition, ops, the text the hero reads); for every definition the media
 * attached to a slot — the general view (icon / illustration), an action or a state — as image, sound or
 * animation/effect. Images are uploaded from a local file (PNG / JPEG / WebP, POST /api/assets, previewed) or
 * picked from the imported local media pack; sounds and animations come from the pack (the server takes no
 * audio upload yet, which the screen says). Never a raw asset id field.
 */
import { useState } from 'react';
import { api } from '../../api/http';
import type { Kind, Media } from '../../api/types';
import { useLoad } from '../../app/ui';
import { imageSrc } from '../../game/api';
import { useT } from '../../i18n';
import { InteractionsEditor, StatesEditor } from '../forms/fields';
import { Field, tOr } from '../ui';
import type { Rec } from './model';

type ResKind = 'image' | 'sound' | 'animation';
interface Att { slot: string; kind: ResKind; id: string | null }
interface PackItem { id: string; kind: string; mime: string; tags?: string[] }

const PACK_KINDS: Record<ResKind, string[]> = {
  image: ['icon', 'portrait', 'illustration', 'object', 'sprite'],
  sound: ['sfx', 'ambience'],
  animation: ['vfx', 'sprite'],
};
const KIND_SLOTS: Partial<Record<Kind, string[]>> = {
  weapon: ['attack'], enemy: ['attack'], npc: ['talk'], consumable: ['use'], tool: ['use'], ability: ['use'],
  effect: ['apply'], event: ['trigger'],
};

/** Slots of a definition: the general view, its actions, its states. */
function slotsOf(d: Rec): string[] {
  const own = d.kind === 'world_object'
    ? [...new Set(((d.interactions as { action: string }[] | undefined) ?? []).map((i) => i.action)),
      ...((d.states as string[] | undefined) ?? []).map((s) => `state.${s}`)]
    : KIND_SLOTS[d.kind as Kind] ?? [];
  return ['icon', 'image', ...own];
}

function attachments(m: Media): Att[] {
  return [
    ...(m.icon ? [{ slot: 'icon', kind: 'image' as const, id: m.icon }] : []),
    ...(m.image ? [{ slot: 'image', kind: 'image' as const, id: m.image }] : []),
    ...Object.entries(m.sfx ?? {}).map(([slot, id]) => ({ slot, kind: 'sound' as const, id })),
    ...Object.entries(m.animation ?? {}).map(([slot, id]) => ({ slot, kind: 'animation' as const, id })),
  ];
}

function put(m: Media, a: Att, id: string | null): Media {
  const out: Media = { ...m, sfx: { ...(m.sfx ?? {}) }, animation: { ...(m.animation ?? {}) } };
  if (a.slot === 'icon' || a.slot === 'image') out[a.slot] = id;
  else {
    const map = a.kind === 'sound' ? out.sfx! : out.animation!;
    if (id) map[a.slot] = id;
    else delete map[a.slot];
  }
  return out;
}

export const mediaCount = (d: Rec) => attachments((d.media ?? {}) as Media).length;

function slotLabel(t: ReturnType<typeof useT>, slot: string): string {
  if (slot === 'icon' || slot === 'image' || slot in { attack: 1, talk: 1, use: 1, apply: 1, trigger: 1 }) return t(`d4.media.slot.${slot}`);
  if (slot.startsWith('state.')) return t('d4.media.slot.state', { state: tOr(t, `play.state.${slot.slice(6)}`, slot.slice(6)) });
  return t('d4.media.slot.action', { action: tOr(t, `enum.interaction_action.${slot}`, slot) });
}

async function upload(f: File): Promise<string> {
  const fd = new FormData();
  fd.append('file', f);
  const r = await fetch('/api/assets', { method: 'POST', body: fd });
  const b = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(b?.error?.message ?? r.statusText);
  return String(b.id);
}

interface LicenseInfo { id: string; license: string | null; exportable: boolean }

/** An uploaded image carries no licence, so a campaign export leaves it out (`media_license_unknown`). The author
 *  marks their own work as distributable here; a picked licence is never removed silently. */
function OwnWork({ id }: { id: string }) {
  const t = useT();
  const [rev, setRev] = useState(0);
  const info = useLoad<LicenseInfo>(() => api.get(`/api/v2/assets/${id}/license`), `${id}:${rev}`);
  const [err, setErr] = useState<string | null>(null);
  if (!info.data) return null;
  if (info.data.exportable) return <span className="caption" data-testid="media-license" data-exportable="true">{t('d4.media.exportable', { license: info.data.license ?? '' })}</span>;
  return (
    <label className="row" style={{ gap: 6 }} data-testid="media-license" data-exportable="false">
      <input type="checkbox" data-testid="media-own" onChange={async (e) => {
        if (!e.target.checked) return;
        setErr(null);
        try { await api.put(`/api/v2/assets/${id}/license`, { license: 'original' }); setRev((r) => r + 1); } catch (x) { setErr((x as Error).message); }
      }} />
      <span>{t('d4.media.own')}</span>
      <span className="caption">{err ?? t('d4.media.own_hint')}</span>
    </label>
  );
}

function Attachment({ a, slots, used, pack, onChange, onRemove }: {
  a: Att; slots: string[]; used: string[]; pack: PackItem[] | null; onChange: (next: Att) => void; onRemove: () => void;
}) {
  const t = useT();
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [broken, setBroken] = useState<string | null>(null);   // asset id whose file the store does not have
  const general = a.slot === 'icon' || a.slot === 'image';
  const kinds: ResKind[] = general ? ['image'] : ['sound', 'animation'];
  const fromPack = (pack ?? []).filter((p) => PACK_KINDS[a.kind].includes(p.kind));
  const isImg = a.id && (a.kind === 'image' || (pack ?? []).find((p) => p.id === a.id)?.mime.startsWith('image/'));
  return (
    <div className="attachment" data-testid="media-attachment">
      <div className="grid">
        <Field label={t('d4.media.slot')}>
          <select value={a.slot} data-testid="media-slot" onChange={(e) => {
            const slot = e.target.value;
            const g = slot === 'icon' || slot === 'image';
            onChange({ slot, kind: g ? 'image' : a.kind === 'image' ? 'sound' : a.kind, id: g === general ? a.id : null });
          }}>
            {slots.filter((s) => s === a.slot || !used.includes(s)).map((s) => <option key={s} value={s}>{slotLabel(t, s)}</option>)}
          </select>
        </Field>
        <Field label={t('d4.media.kind')}>
          <select value={a.kind} data-testid="media-kind" onChange={(e) => onChange({ ...a, kind: e.target.value as ResKind, id: null })}>
            {kinds.map((k) => <option key={k} value={k}>{t(`d4.media.kind.${k}`)}</option>)}
          </select>
        </Field>
      </div>
      {a.kind === 'image' && (
        <Field label={t('d4.media.file')} error={err}>
          <input type="file" accept="image/png,image/jpeg,image/webp" disabled={busy} data-testid="media-file" onChange={async (e) => {
            const f = e.target.files?.[0];
            if (!f) return;
            setBusy(true);
            setErr(null);
            try { onChange({ ...a, id: await upload(f) }); } catch (x) { setErr((x as Error).message); } finally { setBusy(false); }
          }} />
        </Field>
      )}
      {(a.kind !== 'image' || fromPack.length > 0) && (
        <Field label={t('d4.media.from_pack')} help={fromPack.length ? undefined : t(`d4.media.pack_empty.${a.kind}`)}>
          <select value={a.id && fromPack.some((p) => p.id === a.id) ? a.id : ''} disabled={!fromPack.length} data-testid="media-pack"
            onChange={(e) => onChange({ ...a, id: e.target.value || null })}>
            <option value="">{t('d4.choose')}</option>
            {fromPack.map((p) => <option key={p.id} value={p.id}>{(p.tags ?? []).join(', ') || p.kind} · {p.id.split('.').slice(-2).join(' ')}</option>)}
          </select>
        </Field>
      )}
      {a.id && isImg && broken !== a.id && <img className="mini-preview" src={imageSrc(a.id)} alt={t('d4.media.preview')} onError={() => setBroken(a.id)} data-testid="media-preview" />}
      {a.id && broken === a.id && <span className="pill warn" data-testid="media-missing">{t('d4.media.missing')}</span>}
      {a.id && a.kind === 'sound' && <audio controls src={imageSrc(a.id)} data-testid="media-audio" />}
      {a.id && broken !== a.id && <span className="caption">{t('d4.media.attached')}</span>}
      {a.id && broken !== a.id && /^[0-9a-f]{64}$/.test(a.id) && <OwnWork id={a.id} />}
      <button type="button" className="small danger" onClick={onRemove} data-testid="media-remove">{t('d4.media.remove')}</button>
    </div>
  );
}

export function MediaPart({ d, onChange }: { d: Rec; onChange: (d: Rec) => void }) {
  const t = useT();
  const media = (d.media ?? {}) as Media;
  const pack = useLoad((s) => api.get<{ media: PackItem[] }>('/api/v2/media', s).then((r) => r.media).catch(() => [] as PackItem[]), 'media-pack');
  const [pending, setPending] = useState<Att[]>([]);
  const atts = attachments(media);
  const slots = slotsOf(d);
  const used = [...atts, ...pending].map((a) => a.slot);
  const free = slots.find((s) => !used.includes(s));
  const set = (m: Media) => onChange({ ...d, media: m });
  // the states editor sets several fields in one go (states, initial state, blocking): accumulate them
  let acc = d;
  const setField = (name: string, v: unknown) => { acc = { ...acc, [name]: v }; onChange(acc); };
  return (
    <div className="stack" data-testid="media">
      {d.kind === 'world_object' && (
        <div className="stack" data-testid="states-part">
          <h3>{t('d4.media.states')}</h3>
          <p className="caption">{t('d4.media.states_lead')}</p>
          <StatesEditor def={d} set={setField} />
          <h3>{t('d4.media.actions')}</h3>
          <p className="caption">{t('d4.media.actions_lead')}</p>
          <InteractionsEditor value={d.interactions} states={(d.states as string[] | undefined) ?? ['default']}
            onChange={(v) => onChange({ ...d, interactions: v })} />
          <div className="line" />
        </div>
      )}
      <p className="caption">{t('d4.media.lead')}</p>
      {atts.map((a) => (
        <Attachment key={`${a.kind}:${a.slot}`} a={a} slots={slots} used={used} pack={pack.data ?? null}
          onChange={(n) => {
            const cleared = put(media, a, null);
            if (n.id) set(put(cleared, n, n.id));
            else { set(cleared); setPending([...pending, n]); }
          }}
          onRemove={() => set(put(media, a, null))} />
      ))}
      {pending.map((a, i) => (
        <Attachment key={`p${i}`} a={a} slots={slots} used={used} pack={pack.data ?? null}
          onChange={(n) => {
            if (n.id) { set(put(media, n, n.id)); setPending(pending.filter((_, j) => j !== i)); }
            else setPending(pending.map((x, j) => (j === i ? n : x)));
          }}
          onRemove={() => setPending(pending.filter((_, j) => j !== i))} />
      ))}
      <button type="button" className="block" disabled={!free} data-testid="add-media"
        onClick={() => free && setPending([...pending, { slot: free, kind: free === 'icon' || free === 'image' ? 'image' : 'sound', id: null }])}>
        + {t('d4.media.add')}
      </button>
    </div>
  );
}
