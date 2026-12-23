/** «Седьмая ложка»: the portrait of a speaker by the name the campaign's lines carry (content keys, not interface text).
 *  The second edition (maps `.n33`) has two new faces; saves of the first one keep the old ones. */
const PORTRAITS: Record<string, string> = {
  Катруся: 'cat', Фёдор: 'fed', Герой: 'hero', Ланцюжиха: 'mother', Явдоха: 'yav',
  Леший: 'grove', Водяной: 'river', Горпина: 'hor', Остап: 'ost', Параска: 'para',
  Домовой: 'imp', Чёрный: 'bear', 'Вторая торговка': 'trade2', 'Первая торговка': 'trade1',
  Дунька: 'dun', Бес: 'devil',
};
const SECOND_EDITION: Record<string, string> = { Явдоха: 'n33yav', 'Первая торговка': 'n33trade1' };

export function portraitOf(speaker: string, second: boolean): string | undefined {
  return (second ? SECOND_EDITION[speaker] : undefined) ?? PORTRAITS[speaker];
}
