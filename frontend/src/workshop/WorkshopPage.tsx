/**
 * `/workshop/...` — the Workshop (D4 v3): a sidebar with the three sections only (Кампании / Карты и сцены /
 * Игровой контент), the «Текущая работа» box with the way back from nested editors, and large import /
 * export buttons. Content categories live in the catalogue itself, never in the sidebar. Leaving an
 * editor with unsaved changes asks inside the app: save, discard or stay.
 */
import { useEffect, useState } from 'react';
import { v2 } from '../api/v2';
import { linkTo, navigate, useRoute } from '../app/router';
import { LoadState, useLoad } from '../app/ui';
import { useT } from '../i18n';
import { ImportPanel } from './ImportPanel';
import { answerLeave, titleOf, useWorkshopSession } from './session';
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
  useEffect(() => {
    if (!section || !SECTIONS.includes(section)) navigate('/workshop/campaigns', true);
  }, [section]);
  if (!section || !SECTIONS.includes(section)) return null;
  return (
    <div className="ws" data-testid="workshop">
      <header className="ws-top">
        <a className="ws-brand" href="/" onClick={linkTo('/')} title={t('menu.to_menu')}>TABLE BOUND</a>
        <span className="ws-top-sep" aria-hidden="true" />
        <h1 className="ws-top-title">{t('menu.workshop')}</h1>
        <span className="grow" />
        <a className="ws-top-link" href="/" onClick={linkTo('/')} data-testid="ws-to-menu">{t('menu.to_menu')}</a>
      </header>
      <aside className="ws-side" aria-label={t('menu.workshop')}>
        <nav className="ws-nav">
          {SECTIONS.map((s) => (
            <a key={s} href={`/workshop/${s}`} onClick={linkTo(`/workshop/${s}`)} className={`ws-nav-item${s === section ? ' on' : ''}`}
              aria-current={s === section ? 'page' : undefined} data-testid={`ws-section-${s}`}>
              <span className="ws-nav-icon" aria-hidden="true">{ICON[s]}</span>{t(`ws.section.${s}`)}
            </a>
          ))}
        </nav>
        <WorkBox />
        <span className="grow" />
        <div className="ws-transfer">
          <button className="ws-big" onClick={() => setTransfer('export')} data-testid="ws-export">↓ {t('ws.export_data')}</button>
          <button className="ws-big" onClick={() => setTransfer('import')} data-testid="ws-import">↑ {t('ws.import_data')}</button>
        </div>
      </aside>
      <main className="ws-main" key={reload}>
        {section === 'campaigns' && <CampaignsSection />}
        {section === 'maps' && <MapsSection />}
        {section === 'content' && <ContentSection />}
      </main>
      {transfer && <TransferDialog mode={transfer} onClose={(changed) => { setTransfer(null); if (changed) setReload((n) => n + 1); }} />}
      <LeaveDialog />
    </div>
  );
}

/** «Текущая работа»: the open editor, and the draft a nested editor returns to. */
function WorkBox() {
  const t = useT();
  const route = useRoute();
  const { work } = useWorkshopSession();
  const ret = route.query.get('return');
  if (!work && !ret) return null;
  const section = route.parts[1];
  const back = `/workshop/${section}`;
  return (
    <section className="ws-work" aria-label={t('ws.current_work')} data-testid="ws-work">
      <div className="ws-work-label">{t('ws.current_work')}</div>
      {work && <div className="ws-work-title" data-testid="ws-work-title">{work.title || t('ws.untitled')}</div>}
      {work && <div className="ws-work-state">{work.what} · {work.dirty ? t('ws.changes_in_draft') : t('ws.state_saved')}</div>}
      {ret && (
        <a className="ws-work-link" href={ret} onClick={linkTo(ret)} data-testid="ws-work-return">
          ‹ {t('ws.return_to', { name: titleOf(ret) ?? t('ws.the_draft') })}
        </a>
      )}
      {!ret && route.parts[2] && <a className="ws-work-link" href={back} onClick={linkTo(back)} data-testid="ws-work-catalog">‹ {t('ws.to_catalog')}</a>}
    </section>
  );
}

/** The in-app «unsaved changes» question (no native confirm). */
function LeaveDialog() {
  const t = useT();
  const { pending } = useWorkshopSession();
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (!pending) return;
    const esc = (e: KeyboardEvent) => e.key === 'Escape' && void answerLeave('stay');
    window.addEventListener('keydown', esc);
    return () => window.removeEventListener('keydown', esc);
  }, [pending]);
  if (!pending) return null;
  const answer = async (c: 'save' | 'discard' | 'stay') => {
    setBusy(true);
    try { await answerLeave(c); } finally { setBusy(false); }
  };
  return (
    <div className="ws-modal-back" role="presentation">
      <div className="ws-modal" role="alertdialog" aria-modal="true" aria-labelledby="ws-leave-title" data-testid="leave-dialog">
        <h2 id="ws-leave-title">{t('ws.leave.title')}</h2>
        <p>{t('ws.leave.text', { name: pending.title || t('ws.untitled') })}</p>
        <div className="row ws-modal-actions">
          <button className="primary" disabled={busy} onClick={() => void answer('save')} data-testid="leave-save" autoFocus>{t('ws.leave.save')}</button>
          <button disabled={busy} onClick={() => void answer('discard')} data-testid="leave-discard">{t('ws.leave.discard')}</button>
          <button className="ghost" disabled={busy} onClick={() => void answer('stay')} data-testid="leave-stay">{t('ws.leave.stay')}</button>
        </div>
      </div>
    </div>
  );
}

/** Export of a campaign or a map as a package, and import of a package (with conflict resolution). */
function TransferDialog({ mode, onClose }: { mode: 'import' | 'export'; onClose: (changed: boolean) => void }) {
  const t = useT();
  const [changed, setChanged] = useState(false);
  return (
    <div className="ws-modal-back" role="presentation" onClick={(e) => e.target === e.currentTarget && onClose(changed)}>
      <div className="ws-modal wide" role="dialog" aria-modal="true" aria-labelledby="ws-transfer-title" data-testid={`transfer-${mode}`}>
        <div className="row">
          <h2 id="ws-transfer-title" className="grow">{mode === 'import' ? t('ws.import_data') : t('ws.export_data')}</h2>
          <button className="ghost" onClick={() => onClose(changed)} aria-label={t('common.close')} data-testid="transfer-close">✕</button>
        </div>
        {mode === 'import' ? <ImportPanel onDone={() => setChanged(true)} /> : <ExportList />}
      </div>
    </div>
  );
}

function ExportList() {
  const t = useT();
  const campaigns = useLoad((s) => v2.campaigns.list(s), 'export-campaigns');
  const maps = useLoad((s) => v2.maps.list(s), 'export-maps');
  return (
    <div className="ws-export">
      <p className="muted">{t('ws.export_hint')}</p>
      <h3>{t('ws.section.campaigns')}</h3>
      <LoadState value={campaigns} testId="export-campaigns">
        {(list) => (
          <ul className="ws-export-list">
            {list.map((c) => <li key={c.id}><span className="grow">{c.name}</span><a className="button" href={v2.campaigns.exportUrl(c.id)} download>{t('ws.export_one')}</a></li>)}
          </ul>
        )}
      </LoadState>
      <h3>{t('ws.section.maps')}</h3>
      <LoadState value={maps} testId="export-maps">
        {(list) => (
          <ul className="ws-export-list">
            {list.map((m) => <li key={m.id}><span className="grow">{m.name}</span><a className="button" href={v2.mapExportUrl(m.id)} download>{t('ws.export_one')}</a></li>)}
          </ul>
        )}
      </LoadState>
    </div>
  );
}
