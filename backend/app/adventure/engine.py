"""Pure adventure rules (G1.1, docs/G1_RULES.md). No database, no network.

Every public function mutates the given AdventureState in place and returns an
Outcome with the map changes the command handler must apply in the same transaction.
Dice come in through ``roll(label, modifier) -> ([d1, d2], roll_id)`` so tests can force any result.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Callable

from app.adventure.model import (
    LOG_MAX, STAT_NAMES, AdventureState, AdventureView, CheckRoll, HeroState, LogEntry, ViewCheck, ViewChoice,
    ViewEnding, ViewHero, ViewItem,
)
from app.adventure.scenario import (
    Choice, Cond, EFlag, EGive, EGoto, EHp, EMap, EPlace, ETake, ETextE, Scenario,
)

BONUS_CAP = 2
Roll = Callable[[str, int], tuple[list[int], str]]  # (label, modifier) -> (two d6 values, roll id)


class EngineError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code, self.message = code, message


@dataclass
class Outcome:
    """Map side effects, in order. ``ops`` items: ("action", Action) | ("place", EPlace)."""

    ops: list[tuple[str, Any]] = field(default_factory=list)


# --- helpers ----------------------------------------------------------------------------------

def _log(st: AdventureState, kind: str, text: str, hero: str | None = None, roll: CheckRoll | None = None) -> None:
    st.seq += 1
    st.log.append(LogEntry(n=st.seq, kind=kind, text=text, hero=hero, roll=roll))
    if len(st.log) > LOG_MAX:
        del st.log[: len(st.log) - LOG_MAX]


def _able(st: AdventureState) -> list[str]:
    return [h for h, hs in st.heroes.items() if hs.hp > 0]


def holder(st: AdventureState, item: str) -> str | None:
    return next((h for h, hs in st.heroes.items() if item in hs.items), None)


def cond_ok(st: AdventureState, c: Cond) -> bool:
    if c.flag is not None:
        return st.flags.get(c.flag) == c.equals
    if c.no_flag is not None:
        return not st.flags.get(c.no_flag)
    if c.item is not None:
        return holder(st, c.item) is not None
    return holder(st, c.no_item or "") is None


def choice_key(node_id: str, choice_id: str) -> str:
    return f"{node_id}/{choice_id}"


def available(scn: Scenario, st: AdventureState) -> list[Choice]:
    """Choices the players can see right now. Locked and spent ones are not shown at all."""
    if st.status != "playing":
        return []
    node = scn.node[st.node_id]
    return [c for c in node.choices
            if not (c.once and choice_key(node.id, c.id) in st.used) and all(cond_ok(st, r) for r in c.requires)]


def check_bonus(scn: Scenario, st: AdventureState, hero: str, stat: str) -> int:
    gear = sum(scn.item[i].bonus.value for i in st.heroes[hero].items
               if scn.item[i].bonus is not None and scn.item[i].bonus.stat == stat)
    return scn.hero[hero].stat(stat) + min(BONUS_CAP, gear)


def resolve(values: list[int], bonus: int, dc: int) -> tuple[int, bool]:
    total = sum(values) + bonus
    if values == [6, 6]:
        return total, True
    if values == [1, 1]:
        return total, False
    return total, total >= dc


def _targets(st: AdventureState, to: str, actor: str) -> list[str]:
    if to == "all":
        return list(st.heroes)
    return [actor if to == "actor" else to]


def _run(scn: Scenario, st: AdventureState, effects: list, actor: str, out: Outcome) -> str | None:
    """Applies effects in order; returns the goto target (validated to be last) if any."""
    for e in effects:
        if isinstance(e, ETextE):
            _log(st, "effect", e.text, actor)
        elif isinstance(e, EFlag):
            st.flags[e.name] = e.value
        elif isinstance(e, EGive):
            who = _targets(st, e.to, actor)[0]
            if holder(st, e.item) is None:  # an item exists once
                st.heroes[who].items.append(e.item)
                _log(st, "effect", f"{scn.hero[who].name} получает: {scn.item[e.item].name}.", who)
        elif isinstance(e, ETake):
            h = holder(st, e.item)
            if h is not None:
                st.heroes[h].items.remove(e.item)
                _log(st, "effect", f"{scn.hero[h].name} отдаёт: {scn.item[e.item].name}.", h)
        elif isinstance(e, EHp):
            for h in _targets(st, e.to, actor):
                hs, mx = st.heroes[h], scn.hero[h].hp
                before = hs.hp
                hs.hp = max(0, hs.hp - e.amount) if e.do == "damage" else min(mx, hs.hp + e.amount)
                if hs.hp != before:
                    verb = "теряет" if e.do == "damage" else "восстанавливает"
                    _log(st, "effect", f"{scn.hero[h].name} {verb} {abs(hs.hp - before)} здоровья ({hs.hp}/{mx}).", h)
                if before > 0 and hs.hp == 0:
                    _log(st, "effect", f"{scn.hero[h].name} без сил.", h)
        elif isinstance(e, EMap):
            out.ops.append(("action", e.action))
        elif isinstance(e, EPlace):
            out.ops.append(("place", e))
        elif isinstance(e, EGoto):
            return e.node
    return None


def _enter(scn: Scenario, st: AdventureState, node_id: str, out: Outcome, rest: bool = True) -> None:
    """rest=False: waking up after a defeat. The checkpoint stays a checkpoint, but its full
    heal is the reward for reaching it, not for losing (G1_RULES: recovery gives half HP)."""
    node = scn.node[node_id]
    st.node_id = node_id
    if node.map is not None:
        from app.domain.state import ActPublish
        out.ops.append(("action", ActPublish(type="scene.publish", scene_id=node.map)))
    _log(st, "story", f"{node.title}. {node.text}")
    if node_id not in st.visited:
        st.visited.append(node_id)
        _run(scn, st, list(node.on_enter), st.active, out)
    if node.rest:
        st.checkpoint = node_id
    if node.rest and rest:
        if any(hs.hp < scn.hero[h].hp for h, hs in st.heroes.items()):
            for h, hs in st.heroes.items():
                hs.hp = scn.hero[h].hp
            _log(st, "system", "Место отдыха: здоровье героев восстановлено.")
    if node.ending is not None:
        st.status, st.ending = "ended", node_id
        _log(st, "system", f"Конец: {node.ending.title}.")


def _after_action(scn: Scenario, st: AdventureState, actor: str) -> None:
    able = _able(st)
    if not able:
        if st.status == "playing":
            st.status = "defeated"
            _log(st, "system", "Оба героя без сил. Поражение — но это ещё не конец.")
        return
    if st.mode == "turns":
        order = list(st.heroes)
        i = order.index(actor)
        nxt = order[(i + 1) % len(order)]
        st.active = nxt if nxt in able else (actor if actor in able else able[0])
    elif st.active not in able:
        st.active = able[0]


def _actor(scn: Scenario, st: AdventureState, hero: str) -> None:
    if st.status == "defeated":
        raise EngineError("defeated", "Герои без сил: сначала поднимитесь у места отдыха")
    if st.status != "playing":
        raise EngineError("ended", "Приключение завершено")
    if hero not in st.heroes:
        raise EngineError("unknown_hero", "Герой не найден")
    if st.heroes[hero].hp <= 0:
        raise EngineError("hero_down", f"{scn.hero[hero].name} без сил и не может действовать")
    if st.mode == "turns" and hero != st.active:
        raise EngineError("not_your_turn", f"Сейчас ход: {scn.hero[st.active].name}")


# --- public API -------------------------------------------------------------------------------

def check_actor(scn: Scenario, st: AdventureState, hero: str) -> None:
    """May this hero act now? (follow-up E4: checked before a choice is queued or waits for dice)"""
    _actor(scn, st, hero)


def start(scn: Scenario, mode: str) -> tuple[AdventureState, Outcome]:
    st = AdventureState(
        scenario_id=scn.id, mode=mode, node_id=scn.start, checkpoint=scn.start, active=scn.heroes[0].id,
        heroes={h.id: HeroState(hp=h.hp, items=list(h.items)) for h in scn.heroes},
    )
    out = Outcome()
    _log(st, "story", scn.intro)
    _enter(scn, st, scn.start, out)
    return st, out


def choose(scn: Scenario, st: AdventureState, choice_id: str, hero: str, roll: Roll) -> Outcome:
    _actor(scn, st, hero)
    c = next((x for x in available(scn, st) if x.id == choice_id), None)
    if c is None:
        raise EngineError("unknown_choice", "Это действие сейчас недоступно")
    node_id, out = st.node_id, Outcome()
    name = scn.hero[hero].name
    if c.once:
        st.used.append(choice_key(node_id, c.id))
    if c.check is None:
        _log(st, "action", f"{name}: {c.label}", hero)
        target = _run(scn, st, list(c.effects), hero, out)
    else:
        stat, dc = c.check.stat, c.check.dc
        bonus = check_bonus(scn, st, hero, stat)
        values, roll_id = roll(f"{name}: {STAT_NAMES[stat]} против {dc}", bonus)
        total, ok = resolve(values, bonus, dc)
        r = CheckRoll(roll_id=roll_id, hero=hero, stat=stat, values=values, bonus=bonus, total=total, dc=dc,
                      success=ok)
        verdict = "успех" if ok else "провал"
        if values == [6, 6]:
            verdict = "две шестёрки — успех"
        elif values == [1, 1]:
            verdict = "две единицы — провал"
        _log(st, "check", f"{name}: {c.label}. {STAT_NAMES[stat]}: кубики {values[0]} и {values[1]}, бонус {bonus:+d}, "
                          f"итог {total} против {dc} — {verdict}.", hero, r)
        target = _run(scn, st, list(c.success if ok else c.failure), hero, out)
    if target is not None and _able(st):
        _enter(scn, st, target, out)
    _after_action(scn, st, hero)
    return out


def use_item(scn: Scenario, st: AdventureState, hero: str, item: str, target: str | None) -> Outcome:
    _actor(scn, st, hero)
    if item not in st.heroes[hero].items:
        raise EngineError("no_item", "У героя нет этого предмета")
    d = scn.item[item]
    if d.kind != "consumable":
        raise EngineError("not_usable", "Этот предмет нельзя использовать сам по себе")
    to = target or hero
    if to not in st.heroes:
        raise EngineError("unknown_hero", "Герой не найден")
    st.heroes[hero].items.remove(item)
    hs, mx = st.heroes[to], scn.hero[to].hp
    before = hs.hp
    hs.hp = min(mx, hs.hp + (d.heal or 0))
    _log(st, "action", f"{scn.hero[hero].name} использует {d.name}: {scn.hero[to].name} "
                       f"+{hs.hp - before} здоровья ({hs.hp}/{mx}).", hero)
    _after_action(scn, st, hero)
    return Outcome()


def give(scn: Scenario, st: AdventureState, hero: str, item: str, to: str) -> None:
    """Free action: does not pass the turn. A downed hero can still receive."""
    if st.status != "playing":
        raise EngineError("not_playing", "Сейчас нельзя передавать предметы")
    if hero not in st.heroes or to not in st.heroes or hero == to:
        raise EngineError("unknown_hero", "Герой не найден")
    if item not in st.heroes[hero].items:
        raise EngineError("no_item", "У героя нет этого предмета")
    if st.heroes[hero].hp <= 0:
        raise EngineError("hero_down", f"{scn.hero[hero].name} без сил")
    st.heroes[hero].items.remove(item)
    st.heroes[to].items.append(item)
    _log(st, "action", f"{scn.hero[hero].name} передаёт {scn.item[item].name} → {scn.hero[to].name}.", hero)


def recover(scn: Scenario, st: AdventureState) -> Outcome:
    if st.status != "defeated":
        raise EngineError("not_defeated", "Герои не повержены")
    st.defeats += 1
    for h, hs in st.heroes.items():
        hs.hp = math.ceil(scn.hero[h].hp / 2)
    st.status = "playing"
    st.active = scn.heroes[0].id
    _log(st, "system", "Герои приходят в себя у места отдыха.")
    out = Outcome()
    node = scn.node[st.checkpoint]
    if node.map is not None:  # back to the checkpoint's starting places (on_enter runs only once)
        spawn = scn.map[node.map].tokens
        for h in st.heroes:
            if h in spawn:
                out.ops.append(("place", EPlace(do="place", map=node.map, token=h, x=spawn[h].x, y=spawn[h].y)))
    _enter(scn, st, st.checkpoint, out, rest=False)
    return out


def view(scn: Scenario, st: AdventureState, revision: int) -> AdventureView:
    node = scn.node[st.node_id]
    end = scn.node[st.ending].ending if st.ending else None
    return AdventureView(
        revision=revision, scenario_title=scn.title, mode=st.mode, status=st.status,
        node_id=node.id, node_title=node.title, node_text=node.text,
        choices=[ViewChoice(id=c.id, label=c.label, kind=c.kind,
                            check=ViewCheck(stat=c.check.stat, stat_name=STAT_NAMES[c.check.stat], dc=c.check.dc)
                            if c.check else None)
                 for c in available(scn, st)],
        heroes=[ViewHero(
            id=h.id, name=h.name, title=h.title, stats={"sila": h.sila, "lovk": h.lovk, "razum": h.razum},
            hp=st.heroes[h.id].hp, max_hp=h.hp, down=st.heroes[h.id].hp <= 0,
            items=[ViewItem(id=i, name=scn.item[i].name, desc=scn.item[i].desc, kind=scn.item[i].kind,
                            usable=scn.item[i].kind == "consumable") for i in st.heroes[h.id].items],
        ) for h in scn.heroes],
        active=st.active, log=st.log[-40:],
        ending=ViewEnding(title=end.title, text=node.text, kind=end.kind) if end else None,
        defeats=st.defeats,
    )
