import { useT } from '../i18n';

/** `/` — start page: what to open on which screen, in plain words. */
export function HomePage() {
  const t = useT();
  const openDisplay = () => window.open('/display', 'tabletop-display', 'popup,width=960,height=540');
  return (
    <div className="home">
      <h1>{t('app.name')}</h1>
      <p className="lead">{t('home.lead')}</p>
      <div className="card play-card">
        <strong>{t('home.play.title')}</strong> — {t('home.play.text')}
        <div><a className="button primary" href="/play" data-testid="open-play">{t('home.play.button')}</a></div>
      </div>
      <h3>{t('home.gm.heading')}</h3>
      <ol className="steps">
        <li>
          <strong>{t('home.gm.step1.title')}</strong> — {t('home.gm.step1.text')}
          <div><a className="button primary" href="/gm" data-testid="open-gm">{t('home.gm.step1.button')}</a></div>
        </li>
        <li>
          <strong>{t('home.gm.step2.title')}</strong> {t('home.gm.step2.text')}
          <div><button onClick={openDisplay}>{t('home.gm.step2.button')}</button></div>
        </li>
        <li>
          <strong>{t('home.gm.step3.title')}</strong> {t('home.gm.step3.text')}
        </li>
        <li>
          <strong>{t('home.gm.step4.title')}</strong>: {t('home.gm.step4.text')}
        </li>
      </ol>
      <p className="hint">{t('home.offline')}</p>
    </div>
  );
}
