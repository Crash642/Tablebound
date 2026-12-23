/**
 * `/workshop/...` — the Workshop, laid out as the approved D4 v3 reference: a header (TABLE BOUND · Мастерская,
 * the draft state and «В главное меню» always top right), a sidebar with ONLY the three sections, the
 * «Текущая работа» card with the way back from a nested editor, and export / import at the bottom of the
 * sidebar. Content categories live in the catalogue window itself, never in the sidebar. Leaving an editor
 * with unsaved changes asks inside the app: save and go back, go back without saving, or stay.
 */
import { useEffect, useState } from 'react';
import { v2 } from '../api/v2';
import { linkTo, navigate, useRoute } from '../app/router';
import { LoadState, useLoad } from '../app/ui';
import { useT } from '../i18n';
import { ImportPanel } from './ImportPanel';
import { answerLeave, titleOf, useWorkshopSession } from './session';
import { ExportPreview, startDownload } from './transfer';
import { Dialog, Toast } from './ui';
import './workshop.css';
import { CampaignsSection } from './campaigns/CampaignsSection';
import { ContentSection } from './content/ContentSection';
import { MapsSection } from './maps/MapsSection';

const SECTIONS = ['campaigns', 'maps', 'content'] as const;
type Section = (typeof SECTIONS)[number];
const ICON: Record<Section, string> = { campaigns: '▤', maps: '▧', content: '⚒' };

export function WorkshopPage() {
  const t = useT();
  const route = useRoute();
  const section = route.parts[1] as Section | undefined;
  const [transfer, setTransfer] = useState<'import' | 'export' | null>(null);
  const [reload, setReload] = useState(0);
  const { work } = useWorkshopSession();
  useEffect(() => {
    if (!section || !SECTIONS.includes(section)) navigate('/workshop/campaigns', true);
  }, [section]);
  if (!section || !SECTIONS.includes(section)) return null;
  // the map editor and the scene editor fit the window: the page itself never scrolls in two axes (U01)
  const fit = (section === 'maps' && !!route.parts[2]) || (section === 'campaigns' && !!route.parts[2] && !!route.query.get('scene_map'));
  return (
    <div className="wsx" data-testid="workshop">
      <header className="header">
        <a className="brand" href="/" onClick={linkTo('/')} title={t('menu.to_menu')}>TABLE BOUND</a>
        <div className="bar" />
        <div className="appname">{t('menu.workshop')}</div>
        <div className="head-right">
          <span className="caption hide-small" data-testid="ws-save-status">
            {work ? (work.dirty ? t('d4.status.dirty') : t('d4.status.saved')) : t('d4.status.local')}
          </span>
          <a className="menu-link" href="/" onClick={linkTo('/')} data-testid="ws-to-menu">{t('menu.to_menu')}</a>
        </div>
      </header>
      <aside className="sidebar" aria-label={t('menu.workshop')}>
        <nav className="stack" style={{ gap: 5 }}>
          {SECTIONS.map((s) => (
            <a key={s} href={`/workshop/${s}`} onClick={linkTo(`/workshop/${s}`)} className={`navbtn${s === section ? ' active' : ''}`}
              aria-current={s === section ? 'page' : undefined} data-testid={`ws-section-${s}`}>
              <span className="sideglyph" aria-hidden="true">{ICON[s]}</span><span>{t(`ws.section.${s}`)}</span>
            </a>
          ))}
        </nav>
        <WorkBox />
        <div className="sidefoot">
          <span className="caption">{t('d4.transfer_caption')}</span>
          <button className="block" onClick={() => setTransfer('export')} data-testid="ws-export">↓ {t('ws.export_data')}</button>
          <button className="block import-btn" onClick={() => setTransfer('import')} data-testid="ws-import">↑ {t('ws.import_data')}</button>
        </div>
      </aside>
      <main className={`main${fit ? ' fit' : ''}`} key={reload} data-testid="ws-main">
        {section === 'campaigns' && <CampaignsSection />}
        {section === 'maps' && <MapsSection />}
        {section === 'content' && <ContentSection />}
      </main>
      {/* a fresh catalogue shows what was imported; an open editor with unsaved work must not be built anew: it would come back empty */}
      {transfer && <TransferDialog mode={transfer} onClose={(changed) => { setTransfer(null); if (changed && !work?.dirty) setReload((n) => n + 1); }}
        onOpen={(to) => { setTransfer(null); navigate(to); if (!work?.dirty) setReload((n) => n + 1); }} />}
      <LeaveDialog />
      <Toast />
    </div>
  );
}

/** «Текущая работа»: the open editor, its state, and the way back (to the parent draft or to the catalogue). */
function WorkBox() {
  const t = useT();
  const route = useRoute();
  const { work } = useWorkshopSession();
  const ret = route.query.get('return');
  if (!work && !ret && !route.parts[2]) return null;
  const back = ret ?? `/workshop/${route.parts[1]}`;
  return (
    <div className="card" style={{ padding: 12 }} data-testid="ws-work">
      <div className="caption">{t('ws.current_work')}</div>
      <b data-testid="ws-work-title">{work?.title || t('ws.untitled')}</b>
      <p className="tiny muted" style={{ marginTop: 5 }}>{work ? `${work.what} · ${work.dirty ? t('ws.changes_in_draft') : t('ws.state_saved')}` : ''}</p>
      <a className="btnlink small" style={{ marginTop: 6, minHeight: 30, fontSize: 12, justifyContent: 'flex-start' }} href={back} onClick={linkTo(back)}
        data-testid={ret ? 'ws-work-return' : 'ws-work-catalog'}>
        ‹ {ret ? t('ws.return_to', { name: titleOf(ret) ?? t('ws.the_draft') }) : t('ws.to_catalog')}
      </a>
    </div>
  );
}

/** The in-app «unsaved changes» question (no native confirm), as in the reference. */
function LeaveDialog() {
  const t = useT();
  const { pending } = useWorkshopSession();
  const [busy, setBusy] = useState(false);
  if (!pending) return null;
  const answer = async (c: 'save' | 'discard' | 'stay') => {
    setBusy(true);
    try { await answerLeave(c); } finally { setBusy(false); }
  };
  return (
    <Dialog title={t('ws.leave.title')} onClose={() => void answer('stay')} testId="leave-dialog">
      <div className="stack">
        <p>{t('ws.leave.text', { name: pending.title || t('ws.untitled') })}</p>
        <div className="row" style={{ justifyContent: 'flex-end', marginTop: 12 }}>
          <button disabled={busy} onClick={() => void answer('stay')} data-testid="leave-stay">{t('ws.leave.stay')}</button>
          <button className="primary" disabled={busy} onClick={() => void answer('discard')} data-testid="leave-discard">{t('d4.leave.discard')}</button>
        </div>
        <button className="primary block" disabled={busy} onClick={() => void answer('save')} data-testid="leave-save" autoFocus>{t('d4.leave.save')}</button>
      </div>
    </Dialog>
  );
}

/** Export of a campaign or a map as a package, and import of a package (with conflict resolution). */
function TransferDialog({ mode, onClose, onOpen }: { mode: 'import' | 'export'; onClose: (changed: boolean) => void; onOpen: (to: string) => void }) {
  const t = useT();
  const [changed, setChanged] = useState(false);
  return (
    <Dialog title={mode === 'import' ? t('ws.import_data') : t('ws.export_data')} onClose={() => onClose(changed)} testId={`transfer-${mode}`} wide>
      {mode === 'import' ? <ImportPanel onDone={() => setChanged(true)} onOpen={onOpen} /> : <ExportList />}
    </Dialog>
  );
}

function ExportList() {
  const t = useT();
  const campaigns = useLoad((s) => v2.campaigns.list(s), 'export-campaigns');
  const maps = useLoad((s) => v2.maps.list(s), 'export-maps');
  const [open, setOpen] = useState<string | null>(null);
  // the package is described first and downloaded second: what stays behind must not be a surprise on the other side
  const row = (kind: 'campaign' | 'map', id: string, name: string, href: string) => {
    const key = `${kind}:${id}`;
    return (
      <div key={key} className="export-row" data-testid="export-row">
        <div className="list-row">
          <span className="name grow">{name}</span>
          <button className="small" aria-expanded={open === key} onClick={() => setOpen(open === key ? null : key)} data-testid="export-look">{t('ws.export_look')}</button>
        </div>
        {open === key && (
          <div className="sub-card">
            <ExportPreview kind={kind} id={id} />
            <button className="primary" onClick={() => startDownload(href)} data-testid="export-one">{t('ws.export_one')}</button>
          </div>
        )}
      </div>
    );
  };
  return (
    <div className="stack">
      <p className="caption">{t('ws.export_hint')}</p>
      <h3>{t('ws.section.campaigns')}</h3>
      <LoadState value={campaigns} testId="export-campaigns">
        {(list) => <div className="stack" style={{ gap: 6 }}>{list.map((c) => row('campaign', c.id, c.name, v2.campaigns.exportUrl(c.id)))}</div>}
      </LoadState>
      <h3>{t('ws.section.maps')}</h3>
      <LoadState value={maps} testId="export-maps">
        {(list) => <div className="stack" style={{ gap: 6 }}>{list.map((m) => row('map', m.id, m.name, v2.mapExportUrl(m.id)))}</div>}
      </LoadState>
    </div>
  );
}
