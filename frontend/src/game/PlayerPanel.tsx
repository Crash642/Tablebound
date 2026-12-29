/**
 * ONE personal player interface for the phone (full screen) and the solo PC (the right ~25 % column): the same
 * components, the same state (`GameHandle`), one command contract.
 *
 * Night task §1.2 — a game HUD, not a long web page. The panel is one box of the available height (the visible
 * viewport on a phone) split into fixed rows: a compact hero line, the personal map, the action dock under it, the
 * turn bar (what is happening now + «end turn») and an even tab bar. The page itself never scrolls; only the dock
 * and the section sheets scroll inside. The map and the dock keep fixed shares of the height (a bigger dock while a
 * roll, a pause or a conversation needs reading), so choosing a cell never moves the map under the finger.
 * Private data comes only from this client's own view; nothing here reaches the shared field.
 */
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useFullscreen } from '../app/fullscreen';
import { useBack } from '../app/router';
import { errorText, useT } from '../i18n';
import { aimsOf, verdictOf } from './aims';
import { Board, type Highlight } from './Board';
import { attackOf, CombatCards, foesOf, rivalOf } from './combat';
import { useDefs } from './names';
import {
  Abilities, answerDue, CellActions, ChallengesPanel, charName, CombatOrder, deadNotice, DialoguePanel, ErrorLine, exitAvailability, goThenDo, HeroSheet, Inventory, LogList, OutcomeCard, ownTalk, PausePanel, standingWords,
  QuestList, Statuses, TeamList, TurnBanner, turnState, CLOSES_PANEL, type Defer,
} from './panels';
import { heroUrl } from './heroLook';
import { HeroToken } from './Icon';
import { RecapCard, RecapLines, useRecap } from './recap';
import { PhysicalRoll, ROLLING_COMMANDS } from './rolls';
import { isMinor, PASSIVE_COMMANDS, ResultQueue, useResultQueue } from './results';
import { useShownLogs } from './rollStage';
import { useScene } from './scene/useScene';
import { defIds, myHeroes } from './heroes';
import type { GameView, MeView } from './types';
import { isLive, type GameHandle } from './useGame';
import './player.css';

export type PanelTab = 'map' | 'hero' | 'items' | 'quests' | 'journal' | 'team';
type Cell = { x: number; y: number } | null;
type T = ReturnType<typeof useT>;

/** The scene's last line keeps to three lines, so the map keeps its room; a longer one says that it goes on and opens where
 *  it stands. The next line starts folded again. */
function SceneCopy({ text }: { text: string }) {
  const t = useT();
  const ref = useRef<HTMLParagraphElement>(null);
  const [opened, setOpened] = useState<string | null>(null);
  const [long, setLong] = useState(false);
  const open = opened === text;
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el || open) return;
    const measure = () => setLong(el.scrollHeight > el.clientHeight + 2);
    measure();
    const seen = new ResizeObserver(measure);
    seen.observe(el);
    return () => seen.disconnect();
  }, [text, open]);
  return (
    <div className="pp-scene-box">
      <p ref={ref} className={`pp-scene-copy${open ? ' open' : ''}`} data-testid="pp-scene-text" title={t('pp.scene_text')}>{text}</p>
      {long && <button type="button" className="pp-scene-more" aria-expanded={open} onClick={() => setOpened(open ? null : text)}
        data-testid="pp-scene-more">{t(open ? 'pp.scene_less' : 'pp.scene_more')}</button>}
    </div>
  );
}

function NavIcon({ k }: { k: PanelTab }) {
  const p = { stroke: 'currentColor', strokeWidth: 1.8, fill: 'none', strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const };
  return (
    <svg viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
      {k === 'map' && <><path {...p} d="M3 6l6-2 6 2 6-2v14l-6 2-6-2-6 2Z" /><path {...p} d="M9 4v14M15 6v14" /></>}
      {k === 'hero' && <><circle {...p} cx="12" cy="8" r="4" /><path {...p} d="M4 21c1-5 4-7 8-7s7 2 8 7" /></>}
      {k === 'items' && <><path {...p} d="M6 9h12l1 11H5Z" /><path {...p} d="M9 9V7a3 3 0 0 1 6 0v2" /><path {...p} d="M9 13h6" /></>}
      {k === 'quests' && <><path {...p} d="M6 3h12v18l-6-4-6 4Z" /></>}
      {k === 'journal' && <><path {...p} d="M4 5c3-1 6-1 8 1v14c-2-2-5-2-8-1Z" /><path {...p} d="M20 5c-3-1-6-1-8 1v14c2-2 5-2 8-1Z" /></>}
      {k === 'team' && <><circle {...p} cx="9" cy="8" r="3.5" /><circle {...p} cx="17" cy="9" r="2.8" /><path {...p} d="M3 20c1-4 3-6 6-6s5 2 6 6M15 15c3 0 5 2 6 5" /></>}
    </svg>
  );
}

/** The visible viewport (Safari's collapsing toolbar, the on-screen keyboard, orientation) as CSS variables for the
 * phone layout. Only while the page is not pinch-zoomed (then the layout keeps its size). */
function useVisualViewport(active: boolean) {
  useEffect(() => {
    const vv = window.visualViewport;
    if (!active || !vv) return;
    const root = document.documentElement;
    // applied in the event itself (resize events already come at most once a frame): the HUD never lags a frame behind
    const apply = () => {
      if (vv.scale > 1.01) return;
      root.style.setProperty('--app-h', `${Math.round(vv.height)}px`);
      root.style.setProperty('--app-top', `${Math.round(vv.offsetTop)}px`);
    };
    apply();
    vv.addEventListener('resize', apply);
    vv.addEventListener('scroll', apply);
    // some engines resize the layout viewport (toolbar, rotation) without a visualViewport event
    window.addEventListener('resize', apply);
    window.addEventListener('orientationchange', apply);
    return () => {
      vv.removeEventListener('resize', apply);
      vv.removeEventListener('scroll', apply);
      window.removeEventListener('resize', apply);
      window.removeEventListener('orientationchange', apply);
      root.style.removeProperty('--app-h');
      root.style.removeProperty('--app-top');
    };
  }, [active]);
}

/** Whom the one who acts now may strike on this cell: an enemy, or the rival of a training bout. */
const enemyAt = (view: GameView, c: { x: number; y: number }) => view.enemies.find((e) => e.pos.x === c.x && e.pos.y === c.y && e.alive)
  ?? foesOf(view, view.turn.active).find((e) => e.pos.x === c.x && e.pos.y === c.y);

export interface HudState { key: string; tone: 'go' | 'wait' | 'act' | 'warn' | 'err' | 'done'; title: string; sub?: string }

/** What is happening right now, for THIS player, from the server's state (never a guess): one line + a detail. */
export function hudState(view: GameView, heroIds: string[], heroId: string | null, live: GameHandle['live'], t: T): HudState {
  if (live === 'offline') return { key: 'offline', tone: 'err', title: t('hud.offline'), sub: t('hud.offline_sub') };
  if (view.outcome) return { key: 'outcome', tone: view.outcome === 'defeat' ? 'err' : 'done', title: t(`play.outcome.${view.outcome}`) };
  const names = (ids: string[]) => ids.map((a) => (a === 'gm' ? t('play.gm') : charName(view, a))).join(', ');
  if (view.pending) {
    return heroIds.includes(view.pending.hero) ? { key: 'roll', tone: 'act', title: t('hud.roll_mine'), sub: t('hud.roll_mine_sub') }
      : { key: 'roll_wait', tone: 'wait', title: t('hud.roll_wait', { name: charName(view, view.pending.hero) }) };
  }
  if (view.pause) {
    const mine = heroIds.some((h) => view.pause!.awaiting.includes(h));
    return mine ? { key: 'confirm', tone: 'act', title: t('hud.confirm_mine'), sub: t(`hud.confirm_sub.${view.pause.kind === 'transition' ? 'transition' : 'narrative'}`) }
      : { key: 'confirm_wait', tone: 'wait', title: t('hud.confirm_wait'), sub: names(view.pause.awaiting) || undefined };
  }
  const dlg = view.world?.dialogue;
  if (dlg) {
    if (dlg.party) {
      const p = dlg.party, left = p.heroes.filter((h) => !p.voted.includes(h));
      return answerDue(dlg, heroIds) ? { key: 'dialogue', tone: 'act', title: t(p.mode === 'vote' ? 'hud.party_vote' : 'hud.party_any'), sub: charName(view, dlg.npc) }
        : { key: 'dialogue_wait', tone: 'wait', title: p.dispute ? t('hud.party_dispute') : t('hud.party_wait', { name: names(p.mode === 'vote' ? left : p.heroes) }) };
    }
    return heroIds.includes(dlg.hero) ? { key: 'dialogue', tone: 'act', title: t('hud.dialogue_mine'), sub: charName(view, dlg.npc) }
      : { key: 'dialogue_wait', tone: 'wait', title: t('hud.dialogue_wait', { name: charName(view, dlg.hero) }) };
  }
  const active = view.turn.active;
  if (heroId && active === heroId && view.turn.side === 'heroes') {
    if (view.turn.acted) return { key: 'ending', tone: 'wait', title: t('hud.turn_ending') };
    const n = view.turn.movement_left ?? 0;
    return { key: 'mine', tone: 'go', title: t('play.your_turn'), sub: t(n > 0 ? 'hud.mine_sub' : 'hud.mine_sub_nomove', { n }) };
  }
  const ring = view.world?.spar;
  if (ring && !heroIds.some((h) => ring.fighters.includes(h))) {
    return { key: 'spar_watch', tone: 'wait', title: t('spar.watch', { who: names([...ring.fighters, ...(ring.foe ? [ring.foe] : [])]) }),
      sub: t(ring.bout < ring.bouts ? 'spar.watch_next' : 'spar.watch_sub') };
  }
  if (view.turn.side === 'enemies') return { key: 'enemies', tone: 'warn', title: t('hud.enemies'), sub: active && active !== 'hidden' ? charName(view, active) : undefined };
  if (active && active !== 'hidden') return { key: 'other', tone: 'wait', title: t('hud.turn_of', { name: charName(view, active) }), sub: heroIds.includes(active) ? undefined : t('hud.other_sub') };
  if (active === 'hidden') return { key: 'hidden', tone: 'wait', title: t('hud.turn_hidden') };
  return { key: 'idle', tone: 'wait', title: t('hud.idle') };
}

export function PlayerPanel({ g, layout, sel: picked, setSel, menu, extra, title, shared = false }: {
  g: GameHandle;
  layout: 'phone' | 'side';
  /** the selected cell is shared with the solo PC's field (a click there selects here) */
  sel: Cell;
  setSel: (c: Cell | ((cur: Cell) => Cell)) => void;
  /** session menu / extra controls of the host device (solo PC) — never on the shared field */
  menu?: ReactNode;
  /** host-device cards above the dock (solo PC: placing physical figures) */
  extra?: ReactNode;
  title?: string;
  /** the computer of a party with phones, playing a hero whose phone is gone: everybody looks at this screen */
  shared?: boolean;
}) {
  const t = useT();
  const view = g.data!.state!;
  const mine = useMemo(() => myHeroes(view), [view]);
  const [tab, setTab] = useState<PanelTab>('map');
  const [focusId, setFocusId] = useState<string | null>(null);
  const [rolling, setRolling] = useState<false | 'sent' | 'thrown'>(false);
  // U19: an action waiting for a narration pause to close (one gesture: walk → storyteller → the action itself)
  // U05: on a phone the dock is a sheet OVER the personal map; the player may fold it to one line (it opens by itself
  // when something needs them: a roll, a pause, a conversation, a newly selected cell)
  const [sheetMin, setSheetMin] = useState(false);
  const [intent, setIntent] = useState<{ type: string; payload: Record<string, unknown>; scene: string | null; hero: string; walkOn: boolean } | null>(null);
  useVisualViewport(layout === 'phone');
  // U8: an enemy chosen for one's own turn is over with that turn, and any chosen enemy once it has left the cell or
  // fallen (a held target is selected again where it stands now). A chosen chest stays: its contents may come next.
  const turnId = `${view.round}|${view.turn.side}|${view.turn.active}`;
  const pickedAt = useRef<{ cell: Cell; scene?: string; turn: string; foe: string | null }>({ cell: null, turn: '', foe: null });
  if (pickedAt.current.cell !== picked) {
    const own = view.turn.side === 'heroes' && mine.some((m) => m.id === view.turn.active);
    pickedAt.current = { cell: picked, scene: view.scene?.id, turn: own ? turnId : '', foe: (picked && enemyAt(view, picked)?.id) || null };
  }
  const at = pickedAt.current;
  const over = !!picked && (at.scene !== view.scene?.id || (!!at.foe && ((at.turn !== '' && at.turn !== turnId) || enemyAt(view, picked)?.id !== at.foe)));
  const sel = over ? null : picked;
  useEffect(() => { if (over) setSel((cur) => (cur === picked ? null : cur)); }, [over, picked, setSel]);
  // S3: the system «Back» first closes what lies over the map, then the chosen cell; the game's own screen comes last
  useBack(!!sel, () => setSel(null));
  useBack(tab !== 'map', () => setTab('map'));

  const activeMine = mine.find((m) => m.id === view.turn.active && m.alive) ?? null;
  const hero: MeView | null = activeMine ?? mine.find((m) => m.id === focusId) ?? mine[0] ?? null;
  const nameOf = useDefs(defIds(view, mine), view.names);
  const ts = turnState(view, activeMine?.id ?? (layout === 'phone' && hero?.alive ? hero.id : null), g.busy);
  const myTurn = !!ts.myTurn;
  const canAct = !!ts.canAct;
  const heroIds = useMemo(() => mine.map((m) => m.id), [mine]);
  const hud = hudState(view, heroIds, activeMine?.id ?? hero?.id ?? null, g.live, t);
  // per controlled hero when the view carries it (legal_moves_by_hero), else the single viewer's list
  const reachable = useMemo<[number, number][]>(() => {
    if (!myTurn || !hero) return [];
    if (view.legal_moves_by_hero?.[hero.id]) return view.legal_moves_by_hero[hero.id];
    return view.legal_moves && (view.viewer === hero.id || layout === 'phone') ? view.legal_moves : [];
  }, [myTurn, hero, view, layout]);
  const blockedOthers = !!view.pause || !!view.pending || !!view.world?.dialogue || !!view.outcome;
  // D19: the setting hides only the highlight; a tap on a reachable cell still offers "move". U6: while a pause, a roll or
  // a talk is open nobody walks: the map promises no step
  const legal = view.display?.show_moves === false || blockedOthers ? [] : reachable;
  const isLegal = canAct && !!sel && reachable.some(([x, y]) => x === sel.x && y === sel.y);
  const target = sel ? enemyAt(view, sel)?.id ?? null : null;
  // a hero on the selected cell (a companion or oneself): the target of an ally ability or item
  // (in a training bout the one across the ring is no ally, and those who watch are left alone)
  const ally = sel ? view.heroes.find((h) => h.alive && (!view.world?.spar || h.id === view.turn.active) && h.pos.scene === view.scene?.id && h.pos.x === sel.x && h.pos.y === sel.y)?.id ?? null : null;
  // B5.2: the targets of the ability under the pointer or opened by a tap: marked on the personal map only, the table shows nothing
  const [aim, setAim] = useState<string | null>(null);
  const aims = useCallback((a: string) => aimsOf(view, hero?.id, a), [view, hero]);
  const marked = useMemo<Highlight[]>(() => (aim && canAct && hero && hero.id === activeMine?.id
    ? aims(aim).map((x) => ({ x: x.x, y: x.y, until: Infinity, kind: x.ready ? 'aim' as const : 'aimfar' as const, hero: x.id })) : []),
  [aim, aims, canAct, hero, activeMine]);
  const focus = useMemo<[number, number][]>(() => {
    const cells: [number, number][] = [...reachable];
    if (hero && hero.pos.x != null && hero.pos.y != null && hero.pos.scene === view.scene?.id) cells.push([hero.pos.x, hero.pos.y]);
    return cells;
  }, [reachable, hero, view.scene?.id]);

  useEffect(() => {
    if (activeMine) setFocusId(activeMine.id);
  }, [activeMine]);
  useEffect(() => {
    if (layout === 'phone' && myTurn && 'vibrate' in navigator) navigator.vibrate?.(80);
  }, [myTurn, layout]);

  const told = useShownLogs(g.logs);                    // U3: the journal and the scene's words follow the dice too
  const recap = useRecap(view, heroIds.join('+') || layout);
  // §2/§3.1, U2: one card with what the server confirmed last (hero → enemy turn → …). F04: its state lives here, in the
  // panel that stays mounted, and is kept per playthrough + viewer: the map tab only shows it
  const scene = useScene(view, { audience: 'player', epoch: g.logCursor.epoch, where: 'phone', off: layout !== 'phone' });
  const queue = useResultQueue(view.id, view.viewer ?? (heroIds.length ? [...heroIds].sort().join('+') : 'none'), view, g.logs, heroIds, nameOf, g.logCursor);
  // S4: after a break the recap is the one card about the past
  // … about what was known when it opened: the result of the first action after a load comes under it and must stay
  const closeCard = useRef(queue.close);
  closeCard.current = queue.close;
  useEffect(() => { if (recap.show) closeCard.current(); }, [recap.show]);
  // P6: a committed map action closes the cell panel it came from — only THAT panel (a late answer must not wipe
  // the next cell the player picked meanwhile)
  const cmd = async (type: string, payload?: Record<string, unknown>, opts?: { keepPanel?: boolean }) => {
    const from = sel;
    const rolls = ROLLING_COMMANDS.has(type);
    const before = queue.end;
    // digital dice: a plain answer of a talk throws none, and real dice have been thrown already when their sum is sent
    const asked = view.world?.dialogue, own = asked?.party?.seats.find((s) => s.hero === payload?.hero)?.options ?? asked?.options;
    const thrown = type === 'dialogue_choose' ? !!own?.find((o) => o.id === payload?.option)?.risky : type !== 'roll';
    if (rolls) setRolling(thrown ? 'thrown' : 'sent');
    try {
      const r = await g.command(type, payload);
      if (r?.status === 'committed') recap.dismiss();            // S4: the player is back in the game
      if (r?.status === 'committed' && !PASSIVE_COMMANDS.has(type)) queue.moveOn(before);      // U2: … and what they knew is history
      if (r?.status === 'committed' && CLOSES_PANEL.has(type) && !opts?.keepPanel) setSel((cur) => (cur === from ? null : cur));
      if (r?.status === 'committed' && type !== 'move' && tab !== 'map' && rolls) setTab('map');   // the result is on the map screen
      return r;
    } finally {
      if (rolls) setRolling(false);
    }
  };
  // U19: the deferred action runs once the pause is closed, if this hero still has the turn in the same scene; any
  // other change (turn passed, scene changed, a check or a talk opened) drops it — the server judges the command anyway
  useEffect(() => {
    if (!intent || view.pause || g.busy) return;
    const stillMine = view.turn.active === intent.hero && view.scene?.id === intent.scene && !view.pending && !view.world?.dialogue && !view.outcome;
    setIntent(null);
    if (!stillMine) return;
    // A3-WALK-01: the story may have stopped the hero half way: what is left is asked of the server's view first
    const now = verdictOf(view, intent.hero, intent.type, intent.payload);
    if (!now || now.available) void cmd(intent.type, intent.payload);
    else if (now.approach && intent.walkOn) void goThenDo(cmd, intent.hero, now.approach, intent.type, intent.payload, defer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [intent, view.pause, g.busy, view.turn.active, view.scene?.id]);
  const cls = hero?.class_id ? nameOf(hero.class_id).name : null;
  const pct = hero && hero.max_hp > 0 ? Math.max(0, Math.min(100, (100 * hero.hp) / hero.max_hp)) : 0;
  // D2 «один экран на одну задачу»: the map is the main screen; ONE «Hero» button in the bottom area opens the
  // personal sections (the approved D2 sheets), each section is one screen, the bottom then switches between them
  const tabs: PanelTab[] = ['hero', 'items', 'team', 'quests', 'journal'];

  // the dock: what needs the player now comes first; the map stays above it
  const myPending = !!view.pending && heroIds.includes(view.pending.hero);
  const myPause = !!view.pause && heroIds.some((h) => view.pause!.awaiting.includes(h));
  const myDialogue = ownTalk(view.world?.dialogue, heroIds);
  const rollQueue = <ResultQueue view={view} logs={g.logs} heroIds={heroIds} nameOf={nameOf} waiting={!!rolling && !view.pending} thrown={rolling === 'thrown'} queue={queue} />;
  const unreadResults = queue.shown.filter((b) => !isMinor(b)).length;
  const interactions = (
    <>
      <ErrorLine err={g.lastError} onClose={g.clearError} />
      {recap.show && <RecapCard view={view} nameOf={nameOf} onClose={recap.dismiss} />}
      {rollQueue}
      <PhysicalRoll view={view} heroIds={heroIds} cmd={cmd} />
      {view.pause && <PausePanel view={view} heroIds={heroIds} cmd={cmd} logs={g.logs} host={layout === 'side'} busy={g.busy} />}
      {view.outcome && !view.pause && <OutcomeCard view={view} logs={g.logs} host={layout === 'side'} saved={!isLive(g)} />}
      <DialoguePanel view={view} logs={g.logs} heroIds={heroIds} host={layout === 'side'} shared={shared} cmd={cmd} busy={g.busy} />
      <ChallengesPanel view={view} heroIds={heroIds} cmd={cmd} busy={g.busy} />
    </>
  );
  const busyDock = myPending || myPause || myDialogue || !!view.pause || !!view.world?.dialogue;
  // the sheet opens by itself for something new to read or a newly chosen cell; U6: folded by the player it stays folded,
  // whatever is going on (what needs their answer stays one tap away in the bottom bar)
  useEffect(() => { if (busyDock) setSheetMin(false); }, [busyDock]);
  useEffect(() => { if (sel && !busyDock) setSheetMin(false); }, [sel]); // eslint-disable-line react-hooks/exhaustive-deps
  // a new (or closed) cell and a new pause start the dock from its top: an attack clicked deep in the dock closes its
  // panel, and its result card must not stay scrolled out of sight (never on every log line: a click may be under way)
  const dockRef = useRef<HTMLElement>(null);
  useEffect(() => { dockRef.current?.scrollTo({ top: 0 }); }, [sel, busyDock]);
  // a result card (a roll, an enemy's turn) appears at the top of the dock: if the dock was scrolled down to the button
  // that caused it, bring the card into sight — only for result cards, so an ordinary «take» never moves the buttons
  const logCount = g.logs.length;
  const cardShown = rolling ? 0 : queue.shown[0]?.id ?? 0;          // the card replaces the dice in the air after the log came
  useEffect(() => {
    const dock = dockRef.current;
    const card = dock?.querySelector<HTMLElement>('[data-testid="beat-card"]');
    if (!dock || !card) return;
    const over = dock.getBoundingClientRect().top - card.getBoundingClientRect().top;
    if (over > 0) dock.scrollTop -= over + 8;
  }, [logCount, cardShown]);
  // V14: the sheet of a phone grows with the result card, as far as the card is read whole (player.css keeps a strip of the map)
  useLayoutEffect(() => {
    const dock = dockRef.current, card = dock?.querySelector<HTMLElement>('[data-testid="beat-card"]');
    if (layout !== 'phone' || !dock || !card) return;
    const fit = () => dock.style.setProperty('--card-need', `${Math.ceil(card.getBoundingClientRect().bottom - dock.getBoundingClientRect().top + dock.scrollTop) + 8}px`);
    fit();
    const seen = new ResizeObserver(fit);
    seen.observe(card);
    return () => { seen.disconnect(); dock.style.removeProperty('--card-need'); };
  }, [cardShown, tab, layout]);
  // a roll card fits the normal dock: the map keeps its size when a result appears (it never jumps under a finger)
  const dockMode = busyDock ? 'focus' : 'play';
  const phase = view.world?.dialogue ? 'dialogue' : view.combat ? 'combat' : 'explore';
  // the scene's own words under the map while nothing else needs the space (the latest narration this client heard)
  const sceneText = !busyDock && !sel && !view.outcome && !view.combat ? standingWords(view, told) : null;
  // an object, a dialogue, an event or a choice of THIS player is a screen of its own over the (still mounted) map:
  // the text scrolls, the actions stay at the bottom; «to the map» peeks at the map without losing the choice
  const myEvent = myPending || myPause || myDialogue;
  const eventKey = myEvent ? `${hud.key}:${view.world?.dialogue?.session ?? ''}:${view.world?.dialogue?.step ?? ''}:${view.pause?.kind ?? ''}:${view.pause?.id ?? ''}` : '';
  const [peek, setPeek] = useState<string | null>(null);
  useEffect(() => { if (!myEvent) setPeek(null); }, [myEvent]);       // the look at the map was about that event, not about the next one
  const screen: string = tab !== 'map' ? tab : myEvent && peek !== eventKey ? 'event' : 'map';
  // «Перейти в …»: an exit this hero stands at, its own command next to «end turn» (not hidden in a cell panel and
  // still there after a declined proposal, without choosing the hero again); the server judges `travel` (F20)
  const travelExits = activeMine && !blockedOthers ? (view.exits ?? []).filter((e) => (e.party_near ?? []).includes(activeMine.id)) : [];
  const endReason = ts.reason && ts.reason !== 'over' && ts.reason !== 'not_your_turn' && hud.key === 'mine' ? ts.reason : null;
  const showEnd = !!hero && !view.outcome && (myTurn || hud.key === 'mine');
  // U4: in a fight the main command stands in the common bottom area (no scrolling to it): the chosen enemy, in reach or a
  // step away, else the reason; with nobody chosen it says so. Choosing and tapping stay the player's own.
  const defer: Defer = (type, payload, walkOn = true) => { if (activeMine) setIntent({ type, payload, scene: view.scene?.id ?? null, hero: activeMine.id, walkOn }); };
  const strike = activeMine && myTurn && view.combat && !blockedOthers && !view.turn.acted
    && (view.enemies.some((e) => e.alive && e.pos.scene === view.scene?.id) || !!rivalOf(view, activeMine.id)) ? { a: target ? attackOf(view, activeMine.id, target) : null } : null;
  const strikeWhy = !strike ? '' : !target ? t('play.ability_pick_target')
    : !strike.a ? t('combat.no_attack') : strike.a.available || strike.a.approach ? '' : errorText({ code: `play.${strike.a.reason}`, message: strike.a.reason ?? '' });
  const sheet = sheetMin && screen !== 'event' ? 'min' : 'open';
  const strip = view.combat && !!view.turn.order?.length && !view.outcome;

  return (
    <div className={`pp pp-${layout}`} data-testid={layout === 'phone' ? 'phone-hero' : 'player-panel'} data-hero={hero?.id} data-dock={dockMode} data-tab={tab}>
      <header className="pp-top">
        <div className="pp-head">
          <div className={`pp-campaign ${(title ?? '').length > 36 ? 'long' : ''}`} title={title}>{title ?? view.scene?.name ?? ''}</div>
          <div className={`pp-state tone-${hud.tone}`} data-testid="phone-turn" data-state={hud.key} role="status" aria-live="polite">
            <strong data-testid={hud.key === 'offline' ? 'phone-offline' : undefined}>{hud.tone === 'go' && <span className="pp-dot" aria-hidden="true" />}{hud.title}</strong>
            {!view.outcome && hud.key !== 'offline' && <span className="pp-phase">{blockedOthers ? '' : `${t(`pp.phase.${phase}`)} · `}{t('log.round_header', { n: view.round })}</span>}
          </div>
          <TurnBanner view={view} />
        </div>
        <span className={`pp-live live-${g.live}`} title={t(`play.live.${g.live}`)} data-testid="live-status" role="img" aria-label={t(`play.live.${g.live}`)}>
          <span className="pp-live-dot" aria-hidden="true" />{g.live !== 'live' && <span className="pp-live-text">{t(`play.live.${g.live}`)}</span>}
        </span>
        {layout === 'phone' && <PhoneFullscreen />}
        {menu}
      </header>

      <div className="pp-hero-row">
        {hero ? (
          <div className="pp-me" data-testid="pp-hero-card">
            <span className="pp-portrait" aria-hidden="true"><HeroToken index={view.heroes.findIndex((h) => h.id === hero.id)} classId={hero.class_id} look={hero.look} size={heroUrl(hero.look, true) ? 52 : 44} /></span>
            <span className="pp-me-text">
              <strong className="pp-me-name" data-testid="phone-hero-name">{hero.name}</strong>
              {cls && <span className="pp-me-class">{cls}</span>}
              <span className={`pp-hp ${pct <= 30 ? 'low' : ''}`}>
                <span className="pp-hp-bar" aria-hidden="true"><span style={{ width: `${pct}%` }} /></span>
                <span className="pp-hp-text" data-testid="hero-hp">{t('play.hp_value', { hp: hero.hp, max: hero.max_hp })}</span>
              </span>
            </span>
          </div>
        ) : <span className="pp-me-none">{t('phone.no_hero')}</span>}
      </div>
      {mine.length > 1 && (
        <div className="pp-switch hero-switch" role="group" aria-label={t('play.my_heroes')}>
          {mine.map((m) => (
            <button key={m.id} className={m.id === hero?.id ? 'active' : ''} aria-pressed={m.id === hero?.id} onClick={() => setFocusId(m.id)}>
              <HeroToken index={view.heroes.findIndex((h) => h.id === m.id)} classId={m.class_id} look={m.look} size={heroUrl(m.look, true) ? 26 : 22} />
              {m.name}{m.id === view.turn.active ? ' ●' : ''}
            </button>
          ))}
        </div>
      )}
      {tab === 'map' && hero && hero.statuses.length > 0 && <div className="pp-states"><Statuses list={hero.statuses} nameOf={nameOf} /></div>}
      {/* the scene is the page's one h1: shown over the map, kept for screen readers on the other tabs */}
      {view.scene && <h1 className={tab === 'map' ? 'pp-where' : 'g-sr'} data-testid="pp-where">{view.scene.name}</h1>}

      <div className="pp-main" data-tab={tab} data-screen={screen}>
        {/* the map stays mounted under every other screen: its camera (position, zoom) survives a section or an event */}
        <div className="pp-mapbox" aria-hidden={screen !== 'map' || undefined} inert={screen !== 'map' || undefined}>
          <Board view={view} legal={legal} selected={sel} activeId={view.turn.active} meId={hero?.id} focus={focus} highlights={marked}
            onCell={(x, y) => setSel((cur) => (cur && cur.x === x && cur.y === y ? null : { x, y }))} className="pp-map" gutterTop={strip ? 52 : 0} scene={scene} logs={g.logs} />
          <CombatOrder view={view} nameOf={nameOf} />
        </div>
        {tab === 'map' ? (
          <>
            <section className="pp-dock" ref={dockRef} data-testid="pp-dock" aria-label={screen === 'event' ? hud.title : t('hud.dock')}
              data-sheet={sheet} data-event={screen === 'event' ? '1' : '0'}>
              {screen === 'event' && (
                <header className="pp-event-head" data-testid="pp-event-screen">
                  <h2>{hud.title}</h2>
                  <button type="button" className="pp-event-map" onClick={() => { setPeek(eventKey); setSheetMin(true); }} data-testid="pp-event-map">
                    <NavIcon k="map" /><span>{t('pp.to_map')}</span>
                  </button>
                </header>
              )}
              {layout === 'phone' && screen !== 'event' && (
                <button className="pp-sheet-handle" onClick={() => setSheetMin((v) => !v)} aria-expanded={sheet === 'open'}
                  aria-label={t(sheetMin ? 'hud.sheet_open' : 'hud.sheet_fold')} data-testid="pp-sheet-handle"><span aria-hidden="true" /></button>
              )}
              {blockedOthers && hud.sub && <p className="pp-context-top pp-context-solo"><span className="pp-state-sub" data-testid="phone-turn-sub">{hud.sub}</span></p>}
              {sceneText && <SceneCopy text={sceneText} />}
              {extra}
              {hero && !hero.alive && !view.outcome && (() => {
                // F07: «can be revived» only when the server says a revive is possible now; otherwise why not
                const d = deadNotice(hero, view.death_mode, t);
                return <div className="notice err" data-testid="phone-dead" data-revivable={d.revivable ? '1' : '0'} data-reason={d.reason ?? ''}>{d.text}</div>;
              })()}
              {interactions}
              {!blockedOthers && (
                <section className="pp-context" aria-label={t('pp.actions')}>
                  <div className="pp-context-top">
                    <span>{t('pp.actions')}</span>
                    {hud.sub && <span className="pp-state-sub" data-testid="phone-turn-sub">{hud.sub}</span>}
                  </div>
                  <CombatCards view={view} heroId={activeMine?.id ?? hero?.id ?? null} myTurn={myTurn} sel={sel} setSel={(c) => setSel(c)} nameOf={nameOf} />
                  {sel ? <CellActions view={view} hero={activeMine} cell={sel} legal={isLegal} cmd={cmd} canAct={canAct} nameOf={nameOf} onClose={() => setSel(null)}
                    onDefer={defer} />
                    : <p className="pp-hint" data-testid="cell-actions-empty">{t(myTurn ? (reachable.length ? 'hud.hint_pick' : 'hud.hint_pick_nomove') : 'hud.hint_wait')}</p>}
                  {hero && <Abilities me={hero} nameOf={nameOf} cmd={cmd} canAct={canAct && hero.id === activeMine?.id} target={target} ally={ally} compact
                    verdicts={view.actions_by_hero?.[hero.id]?.abilities} onDefer={defer} aims={aims} onAim={setAim}
                    enemiesInSight={view.enemies.some((e) => e.alive && e.pos.scene === view.scene?.id) || !!rivalOf(view, hero.id)} />}
                </section>
              )}
            </section>
          </>
        ) : (
          <section className="pp-sheet" data-testid={`pp-screen-${tab}`} aria-label={t(`pp.tab.${tab}`)}>
            <header className="pp-sheet-head">
              <h2>{t(`pp.tab.${tab}`)}</h2>
              <button className="pp-quiet" onClick={() => setTab('map')} data-testid="ptab-map" aria-label={t('pp.back')} title={t('pp.back')}>
                <svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18" stroke="currentColor" strokeWidth="1.8" fill="none" strokeLinecap="round" /></svg>
              </button>
            </header>
            <div className="pp-sheet-body">
              {(myPending || myPause || myDialogue) && (
                <button className="pp-needs" onClick={() => setTab('map')} data-testid="pp-needs-you">{hud.title} — {t('hud.open')}</button>
              )}
              {hud.key === 'mine' && !(myPending || myPause || myDialogue) && (
                <button className="pp-needs" onClick={() => setTab('map')} data-testid="pp-turn-waiting">{hud.title} — {t('pp.to_map')}</button>
              )}
              {unreadResults > 0 && !(myPending || myPause || myDialogue) && (
                <button className="pp-needs" onClick={() => setTab('map')} data-testid="pp-results-waiting">{t('hud.results_waiting', { n: unreadResults })} — {t('hud.open')}</button>
              )}
              {tab === 'hero' && hero && <><HeroSheet me={hero} nameOf={nameOf} /><Abilities me={hero} nameOf={nameOf} cmd={cmd} canAct={canAct && hero.id === activeMine?.id} target={target} ally={ally}
                verdicts={view.actions_by_hero?.[hero.id]?.abilities} onDefer={defer} aims={aims} /></>}
              {tab === 'items' && hero && <Inventory me={hero} nameOf={nameOf} cmd={cmd} canAct={canAct && hero.id === activeMine?.id} big={layout === 'phone'} target={target} ally={ally} />}
              {tab === 'quests' && <QuestList view={view} me={hero?.id} canAct={canAct && !!hero && hero.id === activeMine?.id}
                onDeliver={(q) => { if (hero) void cmd('quest_deliver', { hero: hero.id, quest: q }); }} />}
              {tab === 'journal' && <><section className="recap plain"><RecapLines view={view} nameOf={nameOf} /></section><LogList view={view} logs={told} nameOf={nameOf} /></>}
              {tab === 'team' && <TeamList view={view} nameOf={nameOf} />}
            </div>
          </section>
        )}
      </div>

      <footer className={`pp-bar tone-${hud.tone}`} data-state={hud.key} data-screen={screen}>
        {tab === 'map' && myEvent && screen === 'map' && (
          <button type="button" className="pp-needs pp-event-back" onClick={() => setPeek(null)} data-testid="pp-event-back">{hud.title} — {t('hud.open')}</button>
        )}
        {tab === 'map' && travelExits.map((e) => {
          const a = exitAvailability(e, activeMine!.id, !!view.combat);
          return (
            <div className="pp-travel" key={e.transition}>
              <button type="button" className="pp-travel-btn" disabled={!canAct || !a.available} data-testid={`pp-travel-${e.transition}`} data-reason={a.reason ?? ''}
                onClick={() => void cmd('travel', { hero: activeMine!.id, transition: e.transition })}>
                {e.to_scene_name ? t('play.act.travel_to', { name: e.to_scene_name }) : t('play.act.travel')}
              </button>
              {!a.available && a.reason && <span className="pp-end-why" data-testid={`pp-travel-why-${e.transition}`}>{errorText({ code: `play.${a.reason}`, message: a.reason })}</span>}
            </div>
          );
        })}
        {tab === 'map' && strike && (
          <div className="pp-strike">
            <button type="button" className="pp-strike-btn" disabled={!canAct || !!strikeWhy} data-testid="pp-attack" data-target={target ?? ''} data-reason={strike.a?.reason ?? ''}
              data-approach={strike.a && !strike.a.available ? strike.a.approach?.join(',') : undefined}
              onClick={() => {
                const a = strike.a!, H = activeMine!.id, payload = { hero: H, target, ...(a.type === 'unarmed' ? { unarmed: true } : {}) };
                void (a.available ? cmd('attack', payload) : goThenDo(cmd, H, a.approach!, 'attack', payload, defer));
              }}>
              <span>{strike.a && !strike.a.available && strike.a.approach && t('play.act.approach')}
                {target ? t(strike.a?.type === 'unarmed' ? 'combat.strike_unarmed' : 'combat.strike', { name: charName(view, target) }) : t('play.act.attack')}</span>
              {strikeWhy && <small data-testid="pp-attack-why">{strikeWhy}</small>}
            </button>
          </div>
        )}
        <div className="pp-bar-row">
        {tab === 'map' && (
          <nav className="pp-nav pp-nav-main" aria-label={t('phone.sections')}>
            <button type="button" onClick={() => setTab('hero')} data-testid="pp-hero-btn" aria-label={t('pp.tab.hero')}>
              <NavIcon k="hero" /><span>{t('pp.tab.hero')}</span>
              {unreadResults > 0 && <span className="pp-badge" aria-hidden="true" />}
            </button>
          </nav>
        )}
        {tab === 'map' && showEnd && (
          <div className="pp-end">
            {endReason && <span className="pp-end-why" data-testid="end-blocked">{t(`play.end_blocked.${endReason}`)}</span>}
            <button className="pp-end-btn" disabled={!ts.canEnd} onClick={() => void cmd('end_turn', { hero: (activeMine ?? hero).id })} data-testid="end-turn"
              title={ts.reason ? t(`play.end_blocked.${ts.reason}`) : undefined}>
              {t('hud.end_turn')}
              <svg viewBox="0 0 24 24" width="20" height="20" aria-hidden="true"><path d="M4 12h15m-6-6 6 6-6 6" stroke="currentColor" strokeWidth="2" fill="none" strokeLinecap="round" strokeLinejoin="round" /></svg>
            </button>
          </div>
        )}
        {tab !== 'map' && (
          <nav className="pp-nav" role="tablist" aria-label={t('phone.sections')} style={{ gridTemplateColumns: `repeat(${tabs.length + 1}, minmax(0, 1fr))` }}>
            <button role="tab" aria-selected={false} onClick={() => setTab('map')} data-testid="pnav-map" aria-label={t('pp.tab.map')}>
              <NavIcon k="map" /><span>{t('pp.tab.map')}</span>
            </button>
            {tabs.map((k) => (
              <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? 'active' : ''} onClick={() => setTab(k)} data-testid={`ptab-${k}`} aria-label={t(`pp.tab.${k}`)}>
                <NavIcon k={k} /><span>{t(`pp.tab.${k}`)}</span>
              </button>
            ))}
          </nav>
        )}
        </div>
      </footer>
    </div>
  );
}

/** U09: the phone may fill its screen where the browser allows it (Android Chrome); where it does not (iPhone Safari)
 * the button is not shown and the normal full-height layout stays — nothing promises to hide the browser bars. */
function PhoneFullscreen() {
  const t = useT();
  const fs = useFullscreen();
  if (!fs.available) return null;
  return (
    <button type="button" className="pp-fs" onClick={fs.toggle} aria-pressed={fs.on} data-testid="phone-fullscreen"
      aria-label={t(fs.on ? 'menu.fullscreen_off' : 'menu.fullscreen_on')} title={t(fs.on ? 'menu.fullscreen_off' : 'menu.fullscreen_on')}>
      <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d={fs.on ? 'M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5' : 'M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5'} fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /></svg>
    </button>
  );
}
