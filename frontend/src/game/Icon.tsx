/**
 * Icon of a definition: the media asset named by `view.names[ref].icon` when the local media pack has it,
 * otherwise a letter placeholder. Never a path or URL from content — only a media id.
 */
import { useEffect, useState } from 'react';
import { mediaObjectUrl } from './api';

export function DefIcon({ name, icon, className = 'g-item-icon' }: { name: string; icon?: string | null; className?: string }) {
  const [src, setSrc] = useState<{ id: string; url: string | null } | null>(null);
  useEffect(() => {
    if (!icon) return;
    let live = true;
    void mediaObjectUrl(icon).then((url) => live && setSrc({ id: icon, url }));
    return () => {
      live = false;
    };
  }, [icon]);
  const url = icon && src?.id === icon ? src.url : null;
  if (url) return <img className={className} src={url} alt="" aria-hidden="true" data-testid="def-icon-img" />;
  return <span className={className} aria-hidden="true" data-testid="def-icon-ph">{(name[0] ?? '?').toUpperCase()}</span>;
}
