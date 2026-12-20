"""Reproducible balance matrix of the shipped story campaigns (rework task §9, audit GPT-06).

Every composition — each ready-made hero alone, every pair of the ten heroes, a fixed set of varied trios — plays
each campaign on the real engine with a fixed list of seeds, once with the player-observable agent and once with
the omniscient debug agent (tools/balance/agent.py). The two are reported side by side and never pooled.

    python -X utf8 tools/balance/matrix.py --out-dir DIR [--knowledge observable,omniscient]
        [--solo-seeds 8] [--pair-seeds 4] [--trio-seeds 4] [--campaigns witches_spoon,shadow_kingdom] [--workers N]
    python -X utf8 tools/balance/matrix.py --report DIR/matrix.json      # re-render matrix.md from saved runs

Writes ``matrix.json`` (meta: git revision and whether the tree was clean, content hash, seeds, budgets, timing;
every run) and ``matrix.md`` (tables). Unfinished runs (the auto-player stopped: budget, nothing to do, a party that
could not gather, combat with an enemy nobody can reach) are neither wins nor losses and are listed apart. No target
win rate exists; the numbers are measurements of two scripted players, not of people.
"""

from __future__ import annotations

import argparse
import hashlib
import itertools
import json
import os
import platform
import statistics
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "backend"), str(ROOT / "backend" / "tests")]

CAMPAIGNS = ("witches_spoon", "shadow_kingdom")
HEROES = (
    "hero_template.berserker.raging", "hero_template.envoy.skald", "hero_template.guardian.bulwark",
    "hero_template.healer.field_medic", "hero_template.mage.cryomancer", "hero_template.paladin.crusader",
    "hero_template.ranger.pathfinder", "hero_template.scout.outrider", "hero_template.wanderer.drifter",
    "hero_template.warrior.veteran",
)
SHORT = {h: h.split(".")[1] for h in HEROES}
# varied trios: fragile, all ranged, all melee, no healer, no veteran — the veteran+healer pair only once, as a reference
TRIOS = (
    ("mage", "scout", "envoy"), ("guardian", "healer", "mage"), ("berserker", "paladin", "ranger"),
    ("wanderer", "scout", "healer"), ("envoy", "ranger", "berserker"), ("guardian", "wanderer", "mage"),
    ("paladin", "healer", "scout"), ("warrior", "envoy", "mage"), ("ranger", "scout", "mage"),
    ("berserker", "guardian", "paladin"), ("warrior", "healer", "guardian"), ("wanderer", "paladin", "envoy"),
)
SEEDS = (1101, 2203, 3307, 4409, 5501, 6607, 7703, 8807, 9901, 10103, 11113, 12211)
BUDGET = 3000          # hero turns per run
RU = {"witches_spoon": "Ведьмы. Седьмая ложка", "witches": "Ведьмы", "shadow_kingdom": "Царство теней"}


def by_short(s: str) -> str:
    return next(h for h in HEROES if SHORT[h] == s)


def compositions(solo_seeds: int, pair_seeds: int, trio_seeds: int) -> list[tuple[str, tuple[str, ...], int]]:
    out = [("solo", (h,), s) for h in HEROES for s in SEEDS[:solo_seeds]]
    out += [("pair", p, s) for p in itertools.combinations(HEROES, 2) for s in SEEDS[:pair_seeds]]
    out += [("trio", tuple(by_short(x) for x in t), s) for t in TRIOS for s in SEEDS[:trio_seeds]]
    return out


def _version(cid: str):
    from app.game.builtin_campaigns import load_builtin, publish_builtin
    cache = _version.__dict__.setdefault("cache", {})
    if cid not in cache:
        cache[cid] = publish_builtin(load_builtin(cid))
    return cache[cid]


def run_one(job: tuple[str, str, str, tuple[str, ...], int, int]) -> dict:
    cid, knowledge, kind, party, seed, budget = job
    from tools.balance.agent import PartyAgent, run_metrics
    t = time.perf_counter()
    base = {"campaign": cid, "knowledge": knowledge, "kind": kind, "party": list(party), "seed": seed}
    try:
        a = PartyAgent(_version(cid), list(party), seed=seed, knowledge=knowledge)
        r = a.play(budget)
        m = run_metrics(a, r)
        return base | m | {"crashed": False, "seconds": round(time.perf_counter() - t, 2)}
    except Exception as e:                              # a broken run is a finding, not the end of the matrix
        return base | {"outcome": None, "unfinished": "crash", "detail": f"{type(e).__name__}: {e}"[:300],
                       "crashed": True, "seconds": round(time.perf_counter() - t, 2), "heroes": {}}


def _git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return ""


def meta(args, seconds: float, n: int) -> dict:
    h = hashlib.sha256()
    for sub in ("backend/app/game", "backend/content/campaigns/witches_spoon", "backend/content/campaigns/shadow_kingdom",
                "backend/content/library", "tools/balance/agent.py", "backend/tests/game/campaign_driver.py"):
        p = ROOT / sub
        files = sorted(p.rglob("*")) if p.is_dir() else [p]
        for f in files:
            if f.is_file() and f.suffix in (".py", ".json") and "__pycache__" not in f.parts:
                h.update(f.relative_to(ROOT).as_posix().encode())
                h.update(f.read_bytes().replace(b"\r\n", b"\n"))
    dirty = _git("status", "--porcelain", "--", "backend/app", "backend/content", "tools/balance",
                 "backend/tests/game/campaign_driver.py")
    return {"git_sha": _git("rev-parse", "HEAD"), "git_dirty_files": dirty.splitlines(),
            "content_and_engine_hash": h.hexdigest()[:16],
            "seeds": {"solo": list(SEEDS[:args.solo_seeds]), "pair": list(SEEDS[:args.pair_seeds]),
                      "trio": list(SEEDS[:args.trio_seeds])},
            "trios": [list(t) for t in TRIOS], "heroes": list(HEROES), "campaigns": args.campaigns.split(","),
            "knowledge": args.knowledge.split(","), "budget_hero_turns": args.budget, "runs": n,
            "wall_seconds": round(seconds, 1), "workers": args.workers, "python": platform.python_version(),
            "death_mode": "permadeath", "dice": "digital (server RNG, CounterRng seeded per run)"}


# ====================================================================== report
def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return 0.0, 0.0
    p = k / n
    d = 1 + z * z / n
    mid = (p + z * z / (2 * n)) / d
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return max(0.0, mid - half), min(1.0, mid + half)


def _cell(rs: list[dict]) -> str:
    fin = [r for r in rs if r.get("unfinished") is None]
    w = sum(r["outcome"] == "victory" for r in fin)
    u = len(rs) - len(fin)
    return f"{w}/{len(fin)}" + (f" u{u}" if u else "")


def _pct(k: int, n: int) -> str:
    return "—" if n == 0 else f"{100 * k / n:.0f}%"


def _med(xs) -> str:
    xs = list(xs)
    return "—" if not xs else f"{statistics.median(xs):g}"


def report(data: dict) -> str:
    runs, m = data["runs"], data["meta"]
    L: list[str] = []
    w = L.append
    w("# Матрица баланса двух кампаний (§9 переработки 0.3.0)\n")
    w(f"Ревизия `{m['git_sha'][:12]}`" + (f", **рабочее дерево изменено** ({len(m['git_dirty_files'])} файлов, хэш "
      f"движка и контента `{m['content_and_engine_hash']}`)" if m["git_dirty_files"] else
      f", дерево чистое, хэш `{m['content_and_engine_hash']}`") + ".")
    w(f"Сиды: соло {m['seeds']['solo']}, пары {m['seeds']['pair']}, тройки {m['seeds']['trio']}. "
      f"Бюджет {m['budget_hero_turns']} ходов героев на партию. Смерть окончательная, кубики цифровые. "
      f"{m['runs']} партий за {m['wall_seconds']:.0f} с ({m['workers']} процессов).\n")
    w("Обозначения: `W/N` — победы всей партии из доигранных партий; `uK` — недоигранные (автоигрок остановился: "
      "это не победа и не поражение). Проценты считаются только внутри одной ревизии и одного агента. "
      "Целевых процентов нет; это замер двух скриптовых игроков, а не людей.\n")
    for kn in m["knowledge"]:
        rk = [r for r in runs if r["knowledge"] == kn]
        if not rk:
            continue
        title = ("Агент «наблюдаемый» (видит только то, что сервер показывает игроку)" if kn == "observable"
                 else "Агент «всевидящий» (отладочный: видит сквозь туман и скрытых врагов) — НЕ смешивать")
        w(f"\n## {title}\n")
        _totals(w, rk, m)
        _solo(w, rk, m)
        _pairs(w, rk, m)
        _trios(w, rk, m)
        _unfinished(w, rk, m)
        _story(w, rk, m)
        _misc(w, rk, m)
    if len(m["knowledge"]) > 1:
        _compare(w, runs, m)
    return "\n".join(L) + "\n"


def _totals(w, rk, m) -> None:
    w("### Итоги\n")
    w("| Кампания | Состав | Партий | Доиграно | Победы | 95% интервал | Все живы в победе | Недоиграно |")
    w("|---|---|---|---|---|---|---|---|")
    for cid in m["campaigns"]:
        for kind in ("solo", "pair", "trio"):
            rs = [r for r in rk if r["campaign"] == cid and r["kind"] == kind]
            if not rs:
                continue
            fin = [r for r in rs if r.get("unfinished") is None]
            wins = [r for r in fin if r["outcome"] == "victory"]
            lo, hi = wilson(len(wins), len(fin))
            alive = sum(1 for r in wins if r.get("all_alive"))
            w(f"| {RU.get(cid, cid)} | {kind} | {len(rs)} | {len(fin)} | {len(wins)} ({_pct(len(wins), len(fin))}) | "
              f"{lo:.0%}–{hi:.0%} | {alive}/{len(wins)} | {len(rs) - len(fin)} |")
    w("")


def _deaths(rs: list[dict], hero: str | None = None) -> str:
    c = Counter()
    for r in rs:
        for hid, h in (r.get("heroes") or {}).items():
            if (hero is None or h["template"] == hero) and h.get("died_scene"):
                c[h["died_scene"]] += 1
    return ", ".join(f"{k}×{v}" for k, v in c.most_common(3)) or "—"


def _solo(w, rk, m) -> None:
    w("### Соло: каждый герой один\n")
    w("| Герой | " + " | ".join(f"{RU.get(c, c)}: W/N · раунды (мед.) · зелий/партию · где гибнет" for c in m["campaigns"]) + " |")
    w("|---|" + "---|" * len(m["campaigns"]))
    for h in m["heroes"]:
        cells = []
        for cid in m["campaigns"]:
            rs = [r for r in rk if r["kind"] == "solo" and r["campaign"] == cid and r["party"] == [h]]
            if not rs:
                cells.append("—")
                continue
            cons = [sum(sum(x["consumables"].values()) for x in r["heroes"].values()) for r in rs if r.get("heroes")]
            cells.append(f"{_cell(rs)} · {_med(r['rounds'] for r in rs if 'rounds' in r)} · "
                         f"{statistics.mean(cons):.1f} · {_deaths(rs)}" if cons else _cell(rs))
        w(f"| {SHORT[h]} | " + " | ".join(cells) + " |")
    w("")


def _hero_rows(rs: list[dict], h: str) -> list[dict]:
    return [x for r in rs for x in (r.get("heroes") or {}).values() if x["template"] == h]


def _pairs(w, rk, m) -> None:
    pr = [r for r in rk if r["kind"] == "pair"]
    if not pr:
        return
    w("### Пары: все 45 сочетаний, свод по герою\n")
    w("Для каждого героя — все партии пар, где он участвует (9 напарников × сиды). «Победа партии» — партия дошла до "
      "финала; «выжил» — этот герой жив в конце доигранной партии; «в победе жив» — среди побед.\n")
    w("| Герой | Кампания | Победа партии | Выжил | В победе жив | Урон/партию | Лечение другим/партию | "
      "Проверок (успех) | Зелий/партию | Раундов зрителем (мед., у погибших) | Где гибнет |")
    w("|---|---|---|---|---|---|---|---|---|---|---|")
    for h in m["heroes"]:
        for cid in m["campaigns"]:
            rs = [r for r in pr if r["campaign"] == cid and h in r["party"] and r.get("unfinished") is None]
            allr = [r for r in pr if r["campaign"] == cid and h in r["party"]]
            if not allr:
                continue
            xs = _hero_rows(rs, h)
            wins = [r for r in rs if r["outcome"] == "victory"]
            xw = _hero_rows(wins, h)
            alive = sum(x["alive"] for x in xs)
            spect = [x["spectator_rounds"] for x in xs if not x["alive"]]
            n = max(1, len(xs))
            w(f"| {SHORT[h]} | {RU.get(cid, cid)} | {len(wins)}/{len(rs)}" + (f" u{len(allr) - len(rs)}" if len(allr) > len(rs) else "")
              + f" | {_pct(alive, len(xs))} | {_pct(sum(x['alive'] for x in xw), len(xw))} | "
              f"{sum(x['damage_dealt'] for x in xs) / n:.1f} | {sum(x['heal_given'] for x in xs) / n:.1f} | "
              f"{sum(x['checks'] for x in xs) / n:.1f} ({_pct(sum(x['checks_passed'] for x in xs), sum(x['checks'] for x in xs))}) | "
              f"{sum(sum(x['consumables'].values()) for x in xs) / n:.1f} | {_med(spect)} | {_deaths(rs, h)} |")
    w("")
    for cid in m["campaigns"]:
        w(f"#### {RU.get(cid, cid)}: таблица пар (победы / доиграно, uK — недоиграно)\n")
        hs = m["heroes"]
        w("| | " + " | ".join(SHORT[h][:6] for h in hs) + " |")
        w("|---|" + "---|" * len(hs))
        for a in hs:
            row = []
            for b in hs:
                if a == b:
                    row.append("·")
                    continue
                rs = [r for r in pr if r["campaign"] == cid and set(r["party"]) == {a, b}]
                row.append(_cell(rs) if rs else "")
            w(f"| {SHORT[a]} | " + " | ".join(row) + " |")
        w("")


def _trios(w, rk, m) -> None:
    tr = [r for r in rk if r["kind"] == "trio"]
    if not tr:
        return
    w("### Тройки разного состава\n")
    w("| Состав | " + " | ".join(f"{RU.get(c, c)}: W/N · все живы · где гибнут" for c in m["campaigns"]) + " |")
    w("|---|" + "---|" * len(m["campaigns"]))
    for t in m["trios"]:
        party = {by_short(x) for x in t}
        cells = []
        for cid in m["campaigns"]:
            rs = [r for r in tr if r["campaign"] == cid and set(r["party"]) == party]
            wins = [r for r in rs if r.get("unfinished") is None and r["outcome"] == "victory"]
            cells.append(f"{_cell(rs)} · {sum(1 for r in wins if r.get('all_alive'))} · {_deaths(rs)}")
        w(f"| {' + '.join(t)} | " + " | ".join(cells) + " |")
    w("")


def _unfinished(w, rk, m) -> None:
    un = [r for r in rk if r.get("unfinished") is not None]
    w("### Недоигранные партии (отдельно от побед и поражений)\n")
    if not un:
        w("Нет.\n")
        return
    c = Counter((r["campaign"], r["kind"], r["unfinished"], r.get("last_scene")) for r in un)
    w(f"{len(un)} из {len(rk)} ({_pct(len(un), len(rk))}).\n")
    w("| Кампания | Состав | Причина | Сцена | Партий |")
    w("|---|---|---|---|---|")
    for (cid, kind, why, sc), n in sorted(c.items(), key=lambda x: -x[1]):
        w(f"| {RU.get(cid, cid)} | {kind} | {why} | {sc} | {n} |")
    early = sum(1 for r in un if len(r.get("scenes") or []) <= 2)
    w(f"\nРанние (застряли в первых двух сценах): {early}; поздние: {len(un) - early}.\n")
    ex = [r for r in un if r["unfinished"] != "crash"][:3]
    for r in ex:
        w(f"- {RU.get(r['campaign'])} {'+'.join(SHORT[p] for p in r['party'])} сид {r['seed']}: {r['detail']}")
    cr = [r for r in un if r["unfinished"] == "crash"]
    for r in cr[:5]:
        w(f"- падение инструмента: {r['campaign']} {r['party']} {r['seed']}: {r['detail']}")
    w("")


def _story(w, rk, m) -> None:
    w("### Проходимость сюжетного пути (отдельно от баланса)\n")
    w("Доигранной считается партия, которая закончилась победой или поражением. Сюжетный путь проходим, если хотя бы "
      "одна партия дошла до победы; «дальше всех» — последняя сцена, до которой дошли партии.\n")
    w("| Кампания | Доиграно | Хоть одна победа | Сцены, до которых доходили (последняя сцена: партий) |")
    w("|---|---|---|---|")
    for cid in m["campaigns"]:
        rs = [r for r in rk if r["campaign"] == cid]
        fin = [r for r in rs if r.get("unfinished") is None]
        last = Counter(r.get("last_scene") for r in rs)
        w(f"| {RU.get(cid, cid)} | {_pct(len(fin), len(rs))} | {'да' if any(r['outcome'] == 'victory' for r in rs) else 'нет'} | "
          + ", ".join(f"{k}: {v}" for k, v in last.most_common()) + " |")
    w("")


def _misc(w, rk, m) -> None:
    w("### Длительность, решения, возвраты\n")
    w("| Кампания | Состав | Раунды (мед.) | Ходов героев (мед.) | Команд (мед.) | Содержательных решений (мед.) | "
      "Возвратов на карту (мед.) | Действий с видимым результатом / без (сумма) | Зелий и расходников (сумма) |")
    w("|---|---|---|---|---|---|---|---|---|")
    for cid in m["campaigns"]:
        for kind in ("solo", "pair", "trio"):
            rs = [r for r in rk if r["campaign"] == cid and r["kind"] == kind and not r.get("crashed")]
            if not rs:
                continue
            cons = sum(sum(sum(x["consumables"].values()) for x in r["heroes"].values()) for r in rs)
            w(f"| {RU.get(cid, cid)} | {kind} | {_med(r['rounds'] for r in rs)} | {_med(r['hero_turns'] for r in rs)} | "
              f"{_med(r['commands'] for r in rs)} | {_med(r['meaningful_decisions'] for r in rs)} | "
              f"{_med(r['map_revisits'] for r in rs)} | {sum(r['world_actions_with_change'] for r in rs)} / "
              f"{sum(r['world_actions_without_change'] for r in rs)} | {cons} |")
    dec = Counter()
    for r in rk:
        dec.update(r.get("decisions") or {})
    w("\nСодержательные решения по видам (сумма): " + ", ".join(f"{k} {v}" for k, v in dec.most_common()) + ".\n")


def _compare(w, runs, m) -> None:
    w("\n## Сравнение агентов (рядом, не смешивая)\n")
    w("| Кампания | Состав | Наблюдаемый: победы / доиграно | Всевидящий: победы / доиграно |")
    w("|---|---|---|---|")
    for cid in m["campaigns"]:
        for kind in ("solo", "pair", "trio"):
            cells = []
            for kn in ("observable", "omniscient"):
                rs = [r for r in runs if r["campaign"] == cid and r["kind"] == kind and r["knowledge"] == kn]
                cells.append(_cell(rs) if rs else "—")
            w(f"| {RU.get(cid, cid)} | {kind} | " + " | ".join(cells) + " |")
    w("")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out-dir", default="")
    ap.add_argument("--report", default="", help="re-render matrix.md from a saved matrix.json")
    ap.add_argument("--knowledge", default="observable,omniscient")
    ap.add_argument("--campaigns", default=",".join(CAMPAIGNS))
    ap.add_argument("--solo-seeds", type=int, default=8)
    ap.add_argument("--pair-seeds", type=int, default=4)
    ap.add_argument("--trio-seeds", type=int, default=4)
    ap.add_argument("--kinds", default="solo,pair,trio")
    ap.add_argument("--budget", type=int, default=BUDGET)
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a = ap.parse_args()
    if a.report:
        data = json.loads(Path(a.report).read_text(encoding="utf-8"))
        Path(a.report).with_name("matrix.md").write_text(report(data), encoding="utf-8")
        return
    out = Path(a.out_dir or ".")
    out.mkdir(parents=True, exist_ok=True)
    kinds = set(a.kinds.split(","))
    jobs = [(cid, kn, kind, party, seed, a.budget)
            for kn in a.knowledge.split(",") for cid in a.campaigns.split(",")
            for kind, party, seed in compositions(a.solo_seeds, a.pair_seeds, a.trio_seeds) if kind in kinds]
    t = time.perf_counter()
    with ProcessPoolExecutor(max_workers=a.workers) as ex:
        runs = list(ex.map(run_one, jobs, chunksize=2))
    data = {"meta": meta(a, time.perf_counter() - t, len(runs)), "runs": runs}
    (out / "matrix.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "matrix.md").write_text(report(data), encoding="utf-8")
    print(f"{len(runs)} runs in {data['meta']['wall_seconds']} s -> {out}")


if __name__ == "__main__":
    main()
