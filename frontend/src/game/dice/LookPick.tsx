/** B5.1: which dice the shared screens throw: three sets, one lying die of each. A choice of looks, not a roll. */
import { useT } from '../../i18n';
import { LAST, LOOKS, type DiceLook } from './cast';
import { sheetUrl } from './sheets';
import './dice.css';

export function LookPick({ value, onPick, disabled }: { value: DiceLook; onPick: (look: DiceLook) => void; disabled?: boolean }) {
  const t = useT();
  return (
    <div className="dice-looks" role="radiogroup" aria-label={t('settings.gameplay.dice_look')} data-testid="dice-looks" data-look={value}>
      {LOOKS.map((k) => (
        <label key={k} className="dice-look">
          <input type="radio" name="dice-look" value={k} checked={k === value} disabled={disabled} onChange={() => onPick(k)} data-testid={`dice-look-${k}`} />
          <i aria-hidden="true" style={{ backgroundImage: `url(${sheetUrl(k, LAST)})` }} />
          {t(`dice.look.${k}`)}
        </label>
      ))}
    </div>
  );
}
