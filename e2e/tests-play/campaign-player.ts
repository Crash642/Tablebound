import { expect, type APIRequestContext, type Locator, type Page } from '@playwright/test';
import { spawn, type ChildProcessWithoutNullStreams } from 'node:child_process';
import { createInterface, type Interface } from 'node:readline';
import { resolve } from 'node:path';
import { clickCell, openSection, shot, tapCell } from './helpers';

/**
 * Task §11: a shipped campaign played to its end THROUGH THE INTERFACE. The decisions come from the balance auto-player
 * (tools/balance/agent.py, the player-observable kind) running in `campaign_oracle.py`: it reads the hero view the test
 * fetched from the server (GET /view — reading only) and names one command at a time; this file performs that command
 * the way a player does — a click on the field, then the button of the panel («Идти сюда», «Открыть», «Поговорить»,
 * an answer, «Завершить ход», the dice faces of a physical roll, «Продолжить» under a narration). Nothing is posted to
 * the play API by the test; every command the server receives comes from the page.
 */

type Json = Record<string, unknown>;
/** `by`: who answered — the page itself (a disabled control, nothing sent), the server, or nobody (the control is missing). */
type Done = { ok: boolean; code: string | null; sent: Json; by?: 'page' | 'server' | 'ui' };
export type Cmd = Json & { type: string };
export type Pending = { check: string; hero: string; kind: string; stat: string | null; target: number; modifier: number; dice: string };
type Pos = { scene?: string | null; x: number | null; y: number | null };
type Char = { id: string; alive: boolean; pos: Pos; hp: number; max_hp: number; name?: string };
export type View = Json & {
  heroes: Char[]; enemies: Char[]; npcs: Char[];
  objects: (Json & { id: string; x: number | null; y: number | null; state: string })[];
  exits: (Json & { transition: string; x: number | null; y: number | null })[];
  scene: (Json & { id: string; name: string }) | null;
  turn: { active: string | null; side: string; acted?: boolean };
  pause: { id: string; kind: string; awaiting: string[] } | null;
  pending: Pending | null;
  outcome: string | null; combat: unknown; round: number;
  quests: (Json & { id: string; name?: string; status?: string })[];
  world?: { dialogue?: (Json & { hero: string; options: Json[] }) | null } | null;
};

/** The dice a player puts on the table for a physical check: `ok` = the smallest honest faces that reach the target
 *  (never a double one), `fail` = faces below it (two ones only when every other result would still succeed). */
export function faces(p: Pending, want: 'ok' | 'fail'): number[] {
  const [n, s] = p.dice.split('d').map(Number);
  const need = p.target - p.modifier;
  if (want === 'fail') {
    const f = Array.from({ length: n }, (_, i) => (i === 0 ? 2 : 1));
    return f.reduce((a, b) => a + b, 0) < need ? f : Array.from({ length: n }, () => 1);
  }
  const f = Array.from({ length: n }, () => 2);
  for (let i = 0; f.reduce((a, b) => a + b, 0) < need && i < n * s; i++) {
    const j = i % n;
    if (f[j] < s) f[j] += 1;
  }
  return f;
}

/** The oracle process (python, the project's own venv) and its line protocol. */
class Oracle {
  private proc: ChildProcessWithoutNullStreams;
  private lines: Interface;
  private queue: string[] = [];
  private waiters: ((s: string) => void)[] = [];
  stderr = '';

  /** «Седьмая ложка» is told in conversations: the balance auto-player stops there, so a story player decides instead. */
  constructor(campaign: string) {
    const root = resolve(process.cwd(), '..');
    const py = process.env.TABLETOP_PYTHON
      ?? resolve(root, 'backend', '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python');
    // the regression campaigns are test fixtures: the oracle reads them from where the server under test does
    const env = { ...process.env, TABLETOP_EXTRA_CAMPAIGNS: resolve(root, 'backend', 'tests', 'fixtures', 'campaigns') };
    this.proc = spawn(py, ['-X', 'utf8', resolve(root, 'e2e', 'tests-play', campaign === 'witches_spoon' ? 'spoon_oracle.py' : 'campaign_oracle.py')], { cwd: root, env });
    this.proc.stderr.on('data', (d) => { this.stderr = (this.stderr + String(d)).slice(-4000); });
    this.lines = createInterface({ input: this.proc.stdout });
    this.lines.on('line', (l) => {
      const w = this.waiters.shift();
      if (w) w(l); else this.queue.push(l);
    });
  }

  send(msg: Json) { this.proc.stdin.write(`${JSON.stringify(msg)}\n`); }

  async next(timeout = 60_000): Promise<Json> {
    const line = this.queue.shift() ?? await new Promise<string>((res, rej) => {
      const t = setTimeout(() => rej(new Error(`oracle silent for ${timeout} ms; stderr: ${this.stderr}`)), timeout);
      this.waiters.push((s) => { clearTimeout(t); res(s); });
    });
    return JSON.parse(line) as Json;
  }

  close() { this.proc.kill(); }
}

export interface PlayOptions {
  /** 'field' = the solo PC's big shared field (click), 'personal' = the phone's own map (tap) */
  board: 'field' | 'personal';
  /** the dice for a physical check (default: the smallest faces that succeed) */
  dice?: (p: Pending, n: number) => 'ok' | 'fail';
  /** a bearer token when the page is a paired phone (reads its own view) */
  token?: string;
  /** called after every performed command (checkpoints of the test: save/continue, a failed check…) */
  after?: (ctx: { cmd: Cmd; ok: boolean; view: View; step: number }) => Promise<void>;
  /** a GM page that closes the pauses awaiting the GM (GM mode) */
  gm?: Page;
  budget?: number;
  /** which of several equally good answers the story player takes */
  seed?: number;
  /** stop playing (a partial walkthrough) once this holds for the settled view */
  stopWhen?: (v: View) => boolean;
  /** a name for the screenshots of scene changes */
  tag: string;
}

export interface PlayResult {
  done: { outcome: string | null; unfinished: string | null; detail: string | null };
  tail: string[]; notes: Json; steps: number; scenes: string[]; checks: number; failedOnPurpose: number;
  uiMisses: string[]; rejected: string[]; ms: number;
  /** F20: refusals the page made itself (disabled control, nothing sent), each checked against the server's verdict */
  refusedByPage: string[];
}

export class UiPlayer {
  checks = 0;
  failedOnPurpose = 0;
  uiMisses: string[] = [];
  rejected: string[] = [];
  refusedByPage: string[] = [];
  scenes: string[] = [];
  constructor(private page: Page, private request: APIRequestContext, private pid: string, private o: PlayOptions) {}

  async view(): Promise<View> {
    const r = await this.request.get(`/api/v2/play/${this.pid}/view`, this.o.token ? { headers: { Authorization: `Bearer ${this.o.token}` } } : {});
    expect(r.status(), await r.text()).toBe(200);
    return ((await r.json()) as { view: View }).view;
  }

  private board(): Locator { return this.page.getByTestId(this.o.board === 'field' ? 'field-board' : 'board'); }

  private async select(x: number, y: number) {
    if (this.o.board === 'personal' && await this.page.getByTestId('ptab-map').isVisible() && (await this.page.getByTestId('phone-hero').getAttribute('data-tab')) !== 'map') {
      await this.page.getByTestId('ptab-map').click();
    }
    if (this.o.board === 'field') {
      await clickCell(this.board(), x, y);
      return;
    }
    // the action sheet lies over the lower part of the map (and its zoom buttons): fold it first to reach a cell
    // under it (it opens again by itself when a cell is chosen)
    const handle = this.page.getByTestId('pp-sheet-handle');
    if (await handle.getAttribute('aria-expanded') === 'true') {
      await handle.click({ timeout: 5_000 });
      await expect(handle).toHaveAttribute('aria-expanded', 'false');
    }
    // the phone's map frames the hero's surroundings; a farther target is chosen on the whole location (⤢)
    const fit = this.page.getByTestId('board-fit');
    for (let i = 0; i < 2 && await fit.getAttribute('data-whole') !== '1'; i++) await fit.click({ timeout: 5_000 });   // a panned map: fit first
    await expect(fit).toHaveAttribute('data-whole', '1');
    await tapCell(this.board(), x, y);
  }

  /** The phone's action sheet folded to one line: open it to see the dock (the solo PC has no sheet). */
  private async openSheet() {
    if (this.o.board !== 'personal') return;
    const handle = this.page.getByTestId('pp-sheet-handle');
    if (await handle.getAttribute('aria-expanded') === 'false') await handle.click({ timeout: 5_000 });
  }

  private panel(): Locator { return this.page.getByTestId(this.o.board === 'field' ? 'player-panel' : 'phone-hero'); }

  private async toTab(tab: 'map' | 'items') {
    const cur = await this.panel().getAttribute('data-tab');
    if (cur === tab) return;
    if (tab === 'items') await openSection(this.page, 'items');
    else await this.page.getByTestId('ptab-map').click();
    await expect(this.panel()).toHaveAttribute('data-tab', tab);
  }

  /** Click `button` and return the server's answer to the command the page sends for it. */
  private async commit(button: Locator, type: string): Promise<Done> {
    // A disabled button is the page refusing the move itself (e.g. an exit whose condition only another hero
    // meets): that is the refusal the oracle gets, with the reason the page shows — nothing is sent
    if (await button.isDisabled({ timeout: 5_000 }).catch(() => false)) {
      return { ok: false, code: (await button.getAttribute('data-reason')) ?? 'disabled', sent: {}, by: 'page' };
    }
    const resp = this.page.waitForResponse((r) => r.url().includes(`/play/${this.pid}/commands`) && r.request().method() === 'POST'
      && (r.request().postDataJSON() as { type?: string } | null)?.type === type, { timeout: 20_000 });
    await button.click({ timeout: 10_000 });
    const r = await resp;
    const body = await r.json().catch(() => ({})) as { status?: string; error?: { code?: string }; code?: string };
    const ok = r.status() === 200 && body.status === 'committed';
    const sent = ((r.request().postDataJSON() as { payload?: Json } | null)?.payload ?? {}) as Json;
    return { ok, code: ok ? null : (body.error?.code ?? body.code ?? `http_${r.status()}`), sent, by: 'server' };
  }

  /** F20: a control the page disabled is checked against the server: an exit the server would let this hero take
   * (its own per-hero verdict) must not be disabled for the condition. A mismatch is a UI miss, not a refusal. */
  private async checkPageRefusal(r: Done, cmd: Cmd, v: View): Promise<void> {
    if (r.by !== 'page') return;
    this.refusedByPage.push(`${cmd.type}:${r.code} ${JSON.stringify(cmd)}`);
    if (cmd.type !== 'travel' || !['condition_unmet', 'exit_other_hero'].includes(String(r.code))) return;
    const fresh = await this.view();
    const e = (fresh.exits ?? []).find((x) => x.transition === cmd.transition) as (View['exits'][number] & { condition_met_by?: Record<string, boolean> }) | undefined;
    const serverSays = e?.condition_met_by?.[String(cmd.hero)] ?? e?.condition_met;
    if (serverSays) {
      this.uiMisses.push(`the page disabled travel ${String(cmd.transition)} for ${String(cmd.hero)} (${r.code}) but the server allows it (in ${v.scene?.id})`);
      await shot(this.page, `${this.o.tag}-miss-${this.uiMisses.length}`);
    }
  }

  /** The page sent the command for another target than the player meant (e.g. a heal meant for a companion). */
  private async sameTarget(r: Done, cmd: Cmd, v: View): Promise<Done> {
    const meant = cmd.target ?? null;
    const sent = r.sent.target ?? null;
    if (meant !== null && meant !== cmd.hero && sent !== meant) {
      this.uiMisses.push(`${cmd.type} ${String(cmd.ability ?? cmd.item)} meant for ${String(meant)}, the page sent target ${String(sent)} (in ${v.scene?.id})`);
      await shot(this.page, `${this.o.tag}-miss-${this.uiMisses.length}`);
    }
    return r;
  }

  /** A selected cell's action button; the cell is chosen again once if the panel did not show it yet. */
  private async cellButton(x: number, y: number, testId: string): Promise<Locator | null> {
    const b = this.page.getByTestId(testId);
    for (let i = 0; i < 2; i++) {
      await this.select(x, y);
      try {
        await expect(b).toBeVisible({ timeout: 4_000 });
        return b;
      } catch { /* the click toggled an already selected cell off, or the view was refreshing: once more */ }
    }
    return null;
  }

  private where(id: string, v: View): Pos | null {
    const c = [...v.heroes, ...v.enemies, ...v.npcs].find((ch) => ch.id === id);
    return c?.pos ?? null;
  }

  /** Perform one command of the oracle through the interface. */
  async perform(cmd: Cmd, v: View): Promise<Done> {
    const miss = async (what: string) => {
      this.uiMisses.push(`${what} (${JSON.stringify(cmd)}) in ${v.scene?.id}`);
      await shot(this.page, `${this.o.tag}-miss-${this.uiMisses.length}`);
      return { ok: false, code: 'ui_missing', sent: {} } as Done;
    };
    const at = async (x: number | null | undefined, y: number | null | undefined, testId: string) => {
      if (x == null || y == null) return miss(`no cell for ${testId}`);
      const b = await this.cellButton(x, y, testId);
      return b ? this.commit(b, cmd.type) : miss(testId);
    };
    switch (cmd.type) {
      case 'move': return at(cmd.x as number, cmd.y as number, 'act-move');
      case 'interact': {
        const o = v.objects.find((ob) => ob.id === cmd.object);
        return at(o?.x, o?.y, `act-${cmd.action}-${cmd.object}`);
      }
      case 'take_item': {
        const o = v.objects.find((ob) => ob.id === cmd.object);
        return at(o?.x, o?.y, `act-take-${cmd.object}-${cmd.item}`);
      }
      case 'dialogue_start': {
        const p = this.where(String(cmd.npc), v);
        return at(p?.x, p?.y, `act-talk-${cmd.npc}`);
      }
      case 'attack': {
        const p = this.where(String(cmd.target), v);
        return at(p?.x, p?.y, `act-${cmd.unarmed ? 'unarmed' : 'attack'}-${cmd.target}`);
      }
      case 'revive': {
        const p = this.where(String(cmd.target), v);
        return at(p?.x, p?.y, `act-revive-${cmd.target}`);
      }
      case 'travel': {
        const e = v.exits.find((ex) => ex.transition === cmd.transition);
        return at(e?.x, e?.y, `act-travel-${cmd.transition}`);
      }
      case 'use_ability': {
        await this.toTab('map');
        const b = this.page.getByTestId(`ability-${cmd.ability}`).first();
        const p = cmd.target ? this.where(String(cmd.target), v) : null;
        // the target is chosen on the map (a second tap on an already chosen cell un-chooses it: then once more)
        for (let i = 0; i < 2; i++) {
          if (p?.x != null && p?.y != null) await this.select(p.x, p.y);
          else await this.openSheet();
          try {   // the panel re-renders after the tap: give it a moment
            await expect(b).toBeVisible({ timeout: 3_000 });
            if (cmd.target) await expect(b).toBeEnabled({ timeout: 3_000 });
            break;
          } catch { /* not chosen (yet): once more */ }
        }
        if (!(await b.isVisible().catch(() => false))) return miss(`ability-${cmd.ability}`);
        if (cmd.target && !(await b.isEnabled())) return miss(`ability-${cmd.ability} has no target ${cmd.target}`);
        return this.sameTarget(await this.commit(b, cmd.type), cmd, v);
      }
      case 'use_item':
      case 'equip': {
        if (cmd.target && cmd.target !== cmd.hero) {
          const p = this.where(String(cmd.target), v);
          if (p?.x != null && p?.y != null) await this.select(p.x, p.y);
        }
        await this.toTab('items');
        const b = this.page.getByTestId(`item-${cmd.item}`).first().getByTestId(cmd.type === 'equip' ? 'item-equip' : 'item-use').first();
        if (!(await b.isVisible().catch(() => false))) { await this.toTab('map'); return miss(`item ${cmd.item} ${cmd.type}`); }
        const r = await this.sameTarget(await this.commit(b, cmd.type), cmd, v);
        if (await this.panel().getAttribute('data-tab') !== 'map') await this.toTab('map');
        return r;
      }
      // an answer may itself be called «leave» (its button is then dlg-leave too): answers live in the list,
      // the panel's own «end the conversation» button follows the list
      case 'dialogue_choose': if (cmd.option === '@more') return this.commit(this.page.getByTestId('dlg-more'), cmd.type);   // U1: go on in the same window
        return this.commit(this.page.locator('[data-testid="dialogue"] ol.dialogue-options').getByTestId(`dlg-${cmd.option}`), cmd.type);
      case 'dialogue_leave': return this.commit(this.page.locator('[data-testid="dialogue"] > [data-testid="dlg-leave"]'), cmd.type);
      case 'end_turn': return this.commit(this.page.getByTestId('end-turn'), cmd.type);
      default: return miss(`unknown command ${cmd.type}`);
    }
  }

  /** Whatever the table waits for before the next decision: a physical roll (the dice faces), a narration or a move
   *  to the next scene to confirm (as the heroes of this device; the GM page answers the GM's part). */
  async settle(): Promise<View> {
    for (let i = 0; i < 40; i++) {
      const v = await this.view();
      const mine = new Set(v.heroes.map((h) => h.id));
      if (v.pending && mine.has(v.pending.hero)) {
        this.checks += 1;
        const want = this.o.dice?.(v.pending, this.checks) ?? 'ok';
        if (want === 'fail') this.failedOnPurpose += 1;
        const card = this.page.getByTestId('pending-check');
        await expect(card).toBeVisible();
        const f = faces(v.pending, want);
        for (let d = 0; d < f.length; d++) await card.getByTestId(`face-${d}-${f[d]}`).click();
        const r = await this.commit(card.getByTestId('roll-submit'), 'roll');
        expect(r.ok, `roll refused: ${r.code}`).toBe(true);
        continue;
      }
      if (v.pause) {
        const ack = this.page.getByTestId('pause-ack');
        if (v.pause.awaiting.some((a) => mine.has(a)) && await ack.isVisible().catch(() => false)) {
          await this.commit(ack, 'ack');
          continue;
        }
        if (v.pause.awaiting.includes('gm') && this.o.gm) {
          const gack = this.o.gm.getByTestId('pause-ack').first();
          // the GM workspace shows the pause in the event context, otherwise under «Действия»
          if (!(await gack.isVisible().catch(() => false))) await this.o.gm.getByTestId('gm-right').getByRole('tab', { name: 'Действия' }).click().catch(() => null);
          await expect(gack).toBeVisible();
          await gack.click();
          await expect.poll(async () => (await this.view()).pause?.id !== v.pause!.id || !(await this.view()).pause?.awaiting.includes('gm')).toBe(true);
          continue;
        }
        if (v.pause.awaiting.some((a) => mine.has(a))) {        // the panel is still catching up with the view
          await this.page.waitForTimeout(250);
          continue;
        }
      }
      // a roll card (an own result, an enemy's turn) is put away so it does not stack in the dock
      const next = this.page.getByTestId('roll-next').first();
      if (await next.isVisible().catch(() => false)) await next.click().catch(() => null);
      return v;
    }
    throw new Error('the table kept waiting (a pause or a roll that never closed)');
  }

  /** Play until the oracle says the game is over (or gives up). */
  async play(campaign: string): Promise<PlayResult> {
    const t0 = Date.now();
    const oracle = new Oracle(campaign);
    let steps = 0;
    try {
      let v = await this.settle();
      this.scenes.push(v.scene?.id ?? '?');
      oracle.send({ campaign, view: v, budget: this.o.budget ?? 3000, seed: this.o.seed });
      for (;;) {
        const msg = await oracle.next();
        if (msg.done) {
          return { done: msg.done as PlayResult['done'], tail: msg.tail as string[], notes: msg.notes as Json, steps, scenes: this.scenes,
            checks: this.checks, failedOnPurpose: this.failedOnPurpose, uiMisses: this.uiMisses, rejected: this.rejected, refusedByPage: this.refusedByPage, ms: Date.now() - t0 };
        }
        const cmd = msg.cmd as Cmd;
        steps += 1;
        if (steps % 100 === 0) console.log(`  [${this.o.tag}] ${steps} commands, scene ${v.scene?.id}, ${((Date.now() - t0) / 1000).toFixed(0)} s`);
        const r = await this.perform(cmd, v);
        await this.checkPageRefusal(r, cmd, v);
        if (!r.ok && r.by === 'server') this.rejected.push(`${cmd.type}:${r.code} ${JSON.stringify(cmd)} sent ${JSON.stringify(r.sent)}`);
        v = await this.settle();
        const sc = v.scene?.id ?? '?';
        if (sc !== this.scenes[this.scenes.length - 1]) {
          this.scenes.push(sc);
          await shot(this.page, `${this.o.tag}-scene-${String(this.scenes.length).padStart(2, '0')}-${sc}`);
        }
        if (this.o.after) {
          await this.o.after({ cmd, ok: r.ok, view: v, step: steps });
          v = await this.settle();
        }
        if (this.o.stopWhen?.(v)) {
          return { done: { outcome: v.outcome, unfinished: 'stopped', detail: null }, tail: [], notes: {}, steps, scenes: this.scenes,
            checks: this.checks, failedOnPurpose: this.failedOnPurpose, uiMisses: this.uiMisses, rejected: this.rejected, refusedByPage: this.refusedByPage, ms: Date.now() - t0 };
        }
        oracle.send({ ok: r.ok, code: r.code, view: v });
      }
    } finally {
      oracle.close();
    }
  }
}
