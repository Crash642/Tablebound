/**
 * Icon of a definition: the media asset named by `view.names[ref].icon` when the local media pack has it,
 * otherwise the game's own pictogram of its kind, otherwise a letter. Never a path or URL from content — only a media id.
 */
import { useEffect, useState } from 'react';
import { mediaObjectUrl } from './api';
import { ICONS, charGlyph, heroColor, itemIcon, type IconDef, type IconName } from './icons';
import type { DefInfo } from './names';

/** The game's own pictogram as inline SVG (same path data as the board canvas). */
export function IconSvg({ name, size = 24, cc = '#fff', bg = '#000', tint, className }: { name: IconName; size?: number; cc?: string; bg?: string; tint?: string; className?: string }) {
  const col = (c?: string) => (c === 'cc' ? cc : c === 'bg' ? bg : c === 'tint' ? tint ?? '#d0a640' : c);
  return (
    <svg className={className} viewBox="0 0 24 24" width={size} height={size} aria-hidden="true">
      {(ICONS[name] as IconDef).map((s, i) => (
        <path key={i} d={s.d} fill={col(s.fill) ?? 'none'} stroke={s.stroke ? col(s.stroke) : undefined} strokeWidth={s.stroke ? s.w ?? 1.5 : undefined}
          strokeLinecap="round" strokeLinejoin="round" />
      ))}
    </svg>
  );
}

/** A hero as on every map: the hero's own colour and the class silhouette. */
export function HeroToken({ index, classId, size = 40 }: { index: number; classId?: string | null; size?: number }) {
  const color = heroColor(index);
  const glyph = charGlyph({ side: 'hero', ref: '', class_id: classId });
  return (
    <span className="hero-token" style={{ width: size, height: size, background: color }} data-testid="hero-token" data-color={color}>
      {glyph && <IconSvg name={glyph} size={Math.round(size * 0.6)} bg={color} />}
    </span>
  );
}

export function DefIcon({ def, className = 'g-item-icon' }: { def: DefInfo; className?: string }) {
  const { name, icon } = def;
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
  const own = itemIcon(def);
  if (own) return <span className={className} aria-hidden="true" data-testid="def-icon-own"><IconSvg name={own.icon} size={26} cc="#efe6cf" tint={own.tint} /></span>;
  return <span className={className} aria-hidden="true" data-testid="def-icon-ph">{(name[0] ?? '?').toUpperCase()}</span>;
}
