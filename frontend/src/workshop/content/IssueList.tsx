/** Validation issues (campaign check, library dry run, autobalance) — Russian `text` when the server sent it. */
import type { ValidationReport } from '../../api/v2';
import { useT } from '../../i18n';

export function IssueList({ issues, onOpen }: { issues: ValidationReport['issues']; onOpen?: (i: ValidationReport['issues'][number]) => void }) {
  const t = useT();
  if (!issues.length) return <div className="notice ok">{t('ws.no_issues')}</div>;
  const order = { error: 0, warning: 1, ok: 2 } as const;
  return (
    <ul className="issues" data-testid="issues">
      {[...issues].sort((a, b) => order[a.level] - order[b.level]).map((i, n) => (
        <li key={n} className={`issue ${i.level}`}>
          <span className={`pill ${i.level === 'error' ? 'offline' : i.level === 'warning' ? 'warn' : 'ok'}`}>{t(`issue.${i.level}`)}</span>
          {onOpen && (i.scene || i.ref)
            ? <button className="link" onClick={() => onOpen(i)} data-testid="issue-open">{i.text || i.message}</button>
            : <span>{i.text || i.message}</span>}
          <span className="muted"> {i.code}{i.scene ? ` · ${i.scene}` : ''}{i.ref ? ` · ${i.ref}` : ''}</span>
        </li>
      ))}
    </ul>
  );
}
