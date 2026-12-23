"""Read-only product audit by the local model (llama-server, the same endpoint as the content pipeline).

The audit is split into tasks: each one gives the model one area, a short brief of what the product promises, and a
bundle of source files with line numbers that fits the context window. The model answers with findings in a fixed JSON
shape (file, line, a verbatim quote, the problem, how to reproduce). The model never writes code or files: this script
only stores its answers, untouched, under test-results/audit/local/, and marks for each finding whether the quoted text
really is in the named file near the named line ("grounded") — a mechanical check, not a verdict.

    python -X utf8 -m tools.llm.audit [--only id,id] [--list] [--out DIR]
"""

from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path

from tools.llm import client

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "test-results" / "audit" / "local"
BUDGET = 21_000            # estimated tokens of numbered source per request (32k window: + brief + 6k answer)
# measured on gemma4 with /tokenize: code ≈ 2.7 characters per token, Russian JSON content ≈ 2.0
def _cost(rel: str, line: str) -> float:
    return (len(line) + 1) / (2.0 if rel.endswith(".json") else 2.6)


AREAS = {
    "code": "архитектура и исходный код",
    "mechanics": "игровые механики и математический баланс",
    "story": "сюжеты, диалоги, задания и связи между сущностями",
    "passability": "проходимость кампаний и возможные сюжетные тупики",
    "spec": "соответствие реализованной функциональности продуктовой спецификации",
    "tests": "полнота тестового покрытия и отсутствующие негативные сценарии",
    "stability": "стабильность, производительность и потенциальные проблемы безопасности",
}

PRODUCT = (
    "Продукт Tablebound — локальная настольная ролевая игра для компании за одним столом: компьютер (FastAPI + React) "
    "показывает поле на экране/проекторе, игроки подключаются телефонами по локальной сети (QR-код/PIN). Режимы: с "
    "ведущим (gm), без ведущего, соло, тестовый запуск. Движок пошаговый: перемещение + одно действие за ход, проверки "
    "2d6 + модификатор против сложности, бой, эффекты, предметы, двери/контейнеры, триггеры, повествовательные точки, "
    "диалоги, задания, переходы между сценами (весь отряд должен собраться у выхода). Кампании собираются в Мастерской "
    "(редактор карт, определений, сцен, событий) и публикуются после валидации; опубликованная версия закрепляет "
    "снимок правил и определений. Поставляются две сюжетные кампании («Ведьмы», «Царство теней») и свободный стол. "
    "Сервер — единственный источник истины: телефон игрока не должен видеть секретов ведущего, повторный ответ на "
    "один запрос отклоняется, команда чужого героя отклоняется. Озвучка повествования — заранее записанные OGG, "
    "текст показывается всегда. Целевая машина — слабый ПК, приложение ставится установщиком Windows."
)

SYSTEM = (
    "Ты — независимый аудитор программного продукта. Ты только читаешь и сообщаешь о проблемах; ты не исправляешь "
    "код и не предлагаешь патчи целиком. Отвечай по-русски.\n"
    "Требования к каждой находке:\n"
    "- file — путь ровно так, как он указан в заголовке файла; line — номер строки из нумерации слева;\n"
    "- quote — дословная цитата (одна строка или её часть) из этой строки, без номера; без цитаты находка не принимается;\n"
    "- problem — что именно не так и почему это дефект (а не вкус);\n"
    "- reproduce — конкретный способ воспроизвести: входные данные, последовательность действий или команд, ожидаемый "
    "и фактический результат; если воспроизведение только мысленное — так и напиши;\n"
    "- severity — critical / high / medium / low; confidence — high / medium / low.\n"
    "Не выдумывай код, которого нет в показанных файлах; если вывод зависит от непоказанного кода — снизь confidence и "
    "скажи, что нужно проверить. Лучше 3 точные находки, чем 15 общих. Если проблем нет — пустой список."
)

FINDINGS = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "title": {"type": "string"},
                    "severity": {"type": "string", "enum": ["critical", "high", "medium", "low"]},
                    "confidence": {"type": "string", "enum": ["high", "medium", "low"]},
                    "file": {"type": "string"},
                    "line": {"type": "integer"},
                    "quote": {"type": "string"},
                    "problem": {"type": "string"},
                    "reproduce": {"type": "string"},
                },
                "required": ["title", "severity", "confidence", "file", "line", "quote", "problem", "reproduce"],
            },
        },
    },
    "required": ["summary", "findings"],
}


def _t(tid: str, area: str, focus: str, files: list[str]) -> dict:
    return {"id": tid, "area": area, "focus": focus, "files": files}


B, F, C = "backend/app/", "frontend/src/", "backend/content/campaigns/"
TASKS: list[dict] = [
    # architecture and code
    _t("code-engine", "code", "Корректность ядра движка: порядок фаз хода, обработка отклонённых команд, инварианты "
       "состояния, ошибки на краях (пустые списки, None, герой без позиции, конец сцены во время боя).",
       [B + "game/engine.py"]),
    _t("code-state-world", "code", "Модели состояния и мира: сериализация, значения по умолчанию, изменяемые значения "
       "по умолчанию, рассогласование типов, что теряется при сохранении/загрузке.",
       [B + "game/state.py", B + "game/world.py", B + "game/world_ops.py", B + "game/catalog.py"]),
    _t("code-store", "code", "Хранилище: транзакции SQLite, гонки, атомарность сохранения прохождения, миграции, "
       "закрепление версий кампаний.", [B + "store/db.py", B + "store/playthroughs.py", B + "store/campaigns.py"]),
    _t("code-api", "code", "HTTP API: валидация входа, коды ошибок, проверка прав (кто может вызвать), утечки "
       "внутренних данных в ответах.", [B + "api/play.py", B + "api/v2.py"]),
    _t("code-frontend-game", "code", "Клиент игры (React): гонки состояний, устаревшие замыкания в эффектах, утечки "
       "подписок/таймеров, обработка разрыва WebSocket, двойные отправки.",
       [F + "game/panels.tsx", F + "game/api.ts"]),
    _t("code-frontend-board", "code", "Поле и экран ведущего: отрисовка, пересчёт при каждом кадре, утечки, "
       "показ секретов ведущего в публичных режимах.", [F + "game/Board.tsx", F + "game/GmScreen.tsx"]),
    # mechanics and balance
    _t("mech-rules-combat", "mechanics", "Математика правил: формулы проверок, урона, защиты, хода; граничные значения; "
       "несоответствие формул в коде и в данных правил; бесконечные циклы боя; кто ходит первым.",
       [B + "game/rules.py", B + "game/combat.py", B + "game/enemy_ai.py", B + "game/data/ruleset_candidate_1.json"]),
    _t("mech-effects-challenges", "mechanics", "Эффекты и испытания: стакание, длительность, снятие, отрицательные "
       "значения, эффекты на павших, проверка навыков.", [B + "game/effects.py", B + "game/challenges.py"]),
    _t("mech-autobalance", "mechanics", "Автобаланс встреч: корректность оценки силы отряда, деление на ноль, "
       "монотонность, масштабирование под размер отряда.", [B + "game/autobalance.py"]),
    _t("mech-balance-doc", "mechanics", "Сопоставь задокументированный баланс с инструментом, который его меряет: "
       "методологические ошибки (выборка, сиды, смещение автоигрока), выводы, которые данные не поддерживают.",
       ["docs/BALANCE.md", "tools/balance/campaigns.py", "tools/llm/playtest.py"]),
    # story and links (content)
    _t("story-witches", "story", "Кампания «Ведьмы. Седьмая ложка»: логика сюжета, диалоги (варианты, условия, последствия), задания "
       "(цели достижимы? награды осмысленны?), ссылки на несуществующие сущности, противоречия текста и механики.",
       [C + "witches_spoon/campaign.json", C + "witches_spoon/defs.json"]),
    _t("story-shadow", "story", "Кампания «Царство теней»: то же — сюжет, диалоги, задания, связи сущностей, "
       "противоречия текста и механики.", [C + "shadow_kingdom/campaign.json", C + "shadow_kingdom/defs.json"]),
    # passability
    _t("pass-witches", "passability", "Проходимость «Ведьм»: можно ли из каждой сцены дойти до финала; переходы, "
       "условия которых нельзя выполнить; предметы/флаги, которые требуются, но не выдаются; ловушки без выхода; "
       "повествовательные точки, требующие собрать весь отряд в узком месте.",
       [C + "witches_spoon/campaign.json", C + "witches_spoon/defs.json", C + "witches_spoon/maps/sp.map.wood.n33.json",
        C + "witches_spoon/maps/sp.map.hill.n33.json"]),
    _t("pass-shadow", "passability", "Проходимость «Царства теней»: то же самое.",
       [C + "shadow_kingdom/campaign.json", C + "shadow_kingdom/defs.json", C + "shadow_kingdom/maps/sk.map.garden.json",
        C + "shadow_kingdom/maps/sk.map.hall.json"]),
    _t("pass-engine", "passability", "Механизмы, от которых зависит проходимость: триггеры, повествование, диалоги, "
       "задания — условия, которые могут никогда не сработать или сработать дважды.",
       [B + "game/triggers.py", B + "game/narrative.py", B + "game/dialogue.py", B + "game/quests.py"]),
    # spec conformance
    _t("spec-lobby-views", "spec", "Лобби и представления: телефон игрока не должен видеть секретов ведущего; "
       "повторный ответ отклоняется; места и готовность; режимы gm/no_gm/solo.",
       [B + "play/lobby.py", B + "game/views.py"]),
    _t("spec-principal-hub", "spec", "Роли и доступ: кто кем является в партии, переподключение, команды от чужого "
       "героя, WebSocket-рассылка по ролям.", [B + "play/principal.py", B + "play/hub.py", B + "services/commands.py"]),
    _t("spec-validate", "spec", "Валидация публикации: что валидатор обещает и что пропускает (кампания проходит "
       "валидацию, но в игре ломается).", [B + "game/validate.py"]),
    # tests
    _t("tests-play", "tests", "Покрытие тестами партии и лобби: каких негативных сценариев не хватает (чужой токен, "
       "повтор, гонка двух телефонов, истёкший PIN, неверный формат), какие тесты проверяют слишком слабо.",
       ["backend/tests/play/test_start_matrix.py", "backend/tests/play/conftest.py",
        "backend/tests/game/test_campaigns_shipped.py", "backend/tests/game/campaign_driver.py"]),
    _t("tests-e2e", "tests", "Сквозные тесты интерфейса: что они реально проверяют, ложноположительные проверки, "
       "нестабильные ожидания, отсутствующие сценарии.",
       ["e2e/tests-play/gm-d3.spec.ts", "e2e/tests-play/voice.spec.ts", "e2e/tests-play/evidence.spec.ts"]),
    # stability, performance, security
    _t("sec-lan-firewall", "stability", "Безопасность локальной сети: привязка интерфейсов, PIN/QR, перебор, "
       "правила брандмауэра, что доступно без сопряжения.", [B + "services/lan.py", B + "services/firewall.py",
                                                            B + "main.py"]),
    _t("sec-media-transfer", "stability", "Импорт/экспорт: обход путей (path traversal), zip-бомбы, размеры файлов, "
       "доверие к манифестам, лицензии ресурсов.", [B + "store/media.py", B + "store/transfer.py"]),
    _t("perf-voice-audio", "stability", "Озвучка и звук в клиенте: утечки Audio-объектов, автозапуск в Safari, "
       "громкость, затухание при смене сцены, поведение без файла.",
       [F + "game/useNarrationVoice.ts", F + "game/BoardFx.tsx", "tools/llm/voice.py"]),
]


def numbered(rel: str) -> str:
    text = (ROOT / rel).read_text(encoding="utf-8", errors="replace")
    strip = rel.endswith(".json")          # JSON indentation is most of its size; line numbers stay true
    return "\n".join(f"{i}|{ln.strip() if strip else ' ' + ln}" for i, ln in enumerate(text.splitlines(), 1))


def bundles(task: dict) -> list[list[tuple[str, str]]]:
    """Cut the task's files into parts that each fit BUDGET; a too-long file is cut on line boundaries."""
    parts: list[list[tuple[str, str]]] = [[]]
    size = 0.0
    for rel in task["files"]:
        lines = numbered(rel).split("\n")
        chunk: list[str] = []
        for ln in lines:
            if size + _cost(rel, ln) > BUDGET and (chunk or parts[-1]):
                if chunk:
                    parts[-1].append((rel, "\n".join(chunk)))
                parts.append([])
                chunk, size = [], 0.0
            chunk.append(ln)
            size += _cost(rel, ln)
        if chunk:
            parts[-1].append((rel, "\n".join(chunk)))
    return [p for p in parts if p]


def grounded(f: dict) -> bool:
    q = (f.get("quote") or "").strip()
    path = ROOT / (f.get("file") or "")
    if len(q) < 4 or not path.is_file():
        return False
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    n = int(f.get("line") or 0)
    window = lines[max(0, n - 6): n + 5]
    norm = lambda s: re.sub(r"\s+", " ", s).strip()
    return any(norm(q) in norm(x) or norm(x) and norm(x) in norm(q) for x in window)


def run(task: dict, out: Path) -> dict:
    res = {"id": task["id"], "area": task["area"], "focus": task["focus"], "files": task["files"], "parts": []}
    for i, part in enumerate(bundles(task), 1):
        src = "\n\n".join(f"===== FILE {rel} =====\n{body}" for rel, body in part)
        user = (f"{PRODUCT}\n\nОбласть аудита: {AREAS[task['area']]}.\nФокус: {task['focus']}\n"
                f"Часть {i}: показаны файлы с нумерацией строк.\n\n{src}\n\nНайди реальные дефекты в показанном коде.")
        t0 = time.time()
        try:
            ans = client.chat([{"role": "system", "content": SYSTEM}, {"role": "user", "content": user}],
                              schema=FINDINGS, temperature=0.2, max_tokens=6000, timeout=1200, seed=7)
            data = json.loads(ans.content)
            metrics = ans.metrics()
            err = None
        except Exception as e:      # an over-long part or a broken answer: recorded, never silently dropped
            data, metrics, err = {"summary": "", "findings": []}, {"wall_s": round(time.time() - t0, 2)}, str(e)[:500]
        for f in data.get("findings", []):
            f["grounded"] = grounded(f)
        res["parts"].append({"part": i, "files": [rel for rel, _ in part], "chars": len(src), "error": err,
                             "metrics": metrics, **data})
        print(f"  {task['id']} part {i}: {len(data.get('findings', []))} findings"
              + (f" ERROR {err[:80]}" if err else f" ({metrics.get('gen_tokens')} tok, {metrics.get('wall_s')} s)"),
              flush=True)
    (out / f"{task['id']}.json").write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res


def report(results: list[dict], out: Path) -> None:
    lines = ["# Аудит локальной модели (исходный, без правок)", "",
             "Модель отвечала только текстом; код не менялся. `grounded` — цитата найдена в файле рядом с указанной "
             "строкой (механическая проверка, не подтверждение дефекта).", ""]
    total = sum(len(p["findings"]) for r in results for p in r["parts"])
    good = sum(f["grounded"] for r in results for p in r["parts"] for f in p["findings"])
    lines += [f"Задач: {len(results)}; находок: {total}; с найденной цитатой: {good}.", ""]
    n = 0
    for r in results:
        lines += [f"## {r['id']} — {AREAS[r['area']]}", "", f"Фокус: {r['focus']}", ""]
        for p in r["parts"]:
            lines.append(f"Часть {p['part']} ({', '.join(p['files'])})"
                         + (f" — ОШИБКА: {p['error']}" if p["error"] else f" — {p['summary']}"))
            lines.append("")
            for f in p["findings"]:
                n += 1
                lines += [f"### L{n:03d}. [{f['severity']}/{f['confidence']}] {f['title']}",
                          f"- Где: `{f['file']}:{f['line']}` — цитата {'найдена' if f['grounded'] else 'НЕ найдена'}: "
                          f"`{f['quote'][:160]}`",
                          f"- Проблема: {f['problem']}", f"- Воспроизведение: {f['reproduce']}", ""]
    (out / "LOCAL_MODEL_AUDIT.md").write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--only", default="")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--out", default=str(OUT))
    a = ap.parse_args()
    tasks = [t for t in TASKS if not a.only or t["id"] in a.only.split(",")]
    if a.list:
        for t in tasks:
            print(t["id"], len(bundles(t)), "parts", sum(len(b) for p in bundles(t) for _, b in p), "chars")
        return
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    results = []
    for t in tasks:
        print(f"[{t['id']}]", flush=True)
        results.append(run(t, out))
    report(results, out)
    print(f"done: {out}")


if __name__ == "__main__":
    main()
