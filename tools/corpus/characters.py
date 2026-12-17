"""Abilities, classes, hero templates, enemies (+ loot groups)."""

from __future__ import annotations

from .core import STATS, Registry
from .effects import STAT_RU

# ------------------------------------------------------------------ abilities


def _atk(name, stat, rng, dmg, acc=0, on_hit=None):
    return {"name": name, "stat": stat, "range": rng, "damage": dmg, "accuracy": acc, "on_hit": on_hit or []}


def _context(reg: Registry, body: dict) -> str:
    """D15: the same structural rule as app.game.catalog.ability_context (never the localized name): passive ->
    passive; an attack or only combat modifiers (damage/defense) -> combat; heals, cleanses, stat or movement
    buffs -> any (usable in and out of combat)."""
    if body["passive"]:
        return "passive"
    if body.get("attack"):
        return "combat"
    effs = []
    for op in body["ops"]:
        if op.get("op") != "apply_effect":
            return "any"
        effs.append(reg.records[op["effect"]]["effect"])
    if effs and all(e["mode"] == "modifier" and not e.get("stat_mods") and not e.get("movement_mod")
                    and (e.get("damage_mod") or e.get("defense_mod")) for e in effs):
        return "combat"
    return "any"


def build_abilities(reg: Registry, E: dict) -> dict:
    A = {}

    def ab(fam, var, name, desc, target, rng, *, attack=None, ops=None, cd=0, passive=False, check=None, status="supported", reason=""):
        body = {"target": target, "range": rng, "ops": ops or [], "cooldown_turns": cd, "passive": passive}
        if attack:
            body["attack"] = attack
        if check:
            body["check"] = check
        body["context"] = _context(reg, body)
        body["version"] = 2          # stabilization D15: the explicit context field was added
        A[(fam, var)] = reg.add("ability", fam, var, name, origin="builtin", description=desc, status=status, reason=reason, **body)

    eff = lambda k, t: {"op": "apply_effect", "effect": E[k], "target": t}  # noqa: E731
    onh = lambda k: [{"op": "apply_effect", "effect": E[k], "target": "enemy"}]  # noqa: E731
    cdtxt = lambda n: f" Перезарядка {n} х." if n else ""  # noqa: E731

    rows = [
        # family(class), var, name, target, range, attack|None, ops, cd, desc
        ("warrior", "power_strike", "Мощный удар", "enemy", 1, _atk("Мощный удар", "strength", 1, 4, -1), [], 1,
         "Атака силой: урон 4, точность −1."),
        ("warrior", "battle_cry", "Боевой клич", "self", 0, None, [eff(("might", "weak"), "self")], 3, "Себе: «Прилив сил» (урон +1, 3 х)."),
        ("guardian", "shield_bash", "Удар щитом", "enemy", 1, _atk("Удар щитом", "strength", 1, 1, 0, onh(("stun", "weak"))), [], 3,
         "Атака силой: урон 1 и «Шок» (оглушение, выход — лёгкая проверка)."),
        ("guardian", "stance", "Защитная стойка", "self", 0, None, [eff(("guarded", "std"), "self")], 3, "Себе: «Стойкость» (защита +2, 2 х)."),
        ("guardian", "cover", "Прикрыть союзника", "ally", 1, None, [eff(("guarded", "weak"), "ally")], 2,
         "Союзнику рядом: «Осторожность» (защита +1, 3 х)."),
        ("ranger", "aimed_shot", "Прицельный выстрел", "enemy", 8, _atk("Прицельный выстрел", "perception", 8, 3, 2), [], 2,
         "Атака восприятием: дальность 8, урон 3, точность +2."),
        ("ranger", "pinning_shot", "Пригвождающий выстрел", "enemy", 6, _atk("Пригвождающий выстрел", "dexterity", 6, 1, 0, onh(("root", "weak"))), [], 3,
         "Атака ловкостью: урон 1 и «Подсечка» (обездвиживание 1 х)."),
        ("ranger", "keen_eye", "Взгляд следопыта", "self", 0, None, [eff(("keen", "weak"), "self")], 3, "Себе: «Острый глаз» (восприятие +1, 3 х)."),
        ("rogue", "backstab", "Удар исподтишка", "enemy", 1, _atk("Удар исподтишка", "dexterity", 1, 3, 0, onh(("bleed", "weak"))), [], 2,
         "Атака ловкостью: урон 3 и «Царапина» (кровотечение)."),
        ("rogue", "evade", "Ускользнуть", "self", 0, None, [eff(("haste", "weak"), "self")], 2, "Себе: «Лёгкий шаг» (движение +1, 3 х)."),
        ("rogue", "sand", "Бросок песка", "enemy", 2, _atk("Бросок песка", "dexterity", 2, 0, 1, onh(("blind", "weak"))), [], 2,
         "Атака ловкостью: без урона, «Пыль в глазах» (восприятие −2)."),
        ("mage", "fire_bolt", "Огненная стрела", "enemy", 6, _atk("Огненная стрела", "intellect", 6, 3, 0, onh(("burn", "weak"))), [], 1,
         "Атака интеллектом: дальность 6, урон 3 и «Ожог»."),
        ("mage", "frost_chains", "Ледяные оковы", "enemy", 5, _atk("Ледяные оковы", "intellect", 5, 1, 0, onh(("slow", "std"))), [], 2,
         "Атака интеллектом: урон 1 и «Замедление» (движение −2)."),
        ("mage", "lightning", "Цепная молния", "enemy", 7, _atk("Цепная молния", "intellect", 7, 5, -1), [], 3,
         "Атака интеллектом: дальность 7, урон 5, точность −1."),
        ("healer", "prayer", "Исцеляющая молитва", "ally", 3, None, [eff(("heal", "std"), "ally")], 2, "Союзнику в 3 клетках: восстановить 5 ОЗ."),
        ("healer", "blessing", "Благословение", "ally", 3, None, [eff(("fortune", "weak"), "ally")], 3, "Союзнику: «Попутный ветер» (удача +1, 3 х)."),
        ("healer", "lift_curse", "Изгнание порчи", "ally", 3, None, [eff(("cleanse", "ward"), "ally")], 2, "Союзнику: снять проклятие и слабость."),
        ("fortune_seeker", "throw_vial", "Счастливый бросок", "enemy", 4, _atk("Счастливый бросок", "luck", 4, 3, 0, onh(("exposed", "weak"))), [], 2,
         "Атака удачей: урон 3 и «Открытая стойка» (защита −1)."),
        ("fortune_seeker", "draught", "Целебный настой", "ally", 1, None, [{"op": "heal", "amount": 3, "target": "ally"}], 2,
         "Союзнику рядом: восстановить 3 ОЗ."),
        ("fortune_seeker", "antidote", "Быстрое противоядие", "ally", 1, None, [eff(("cleanse", "purify"), "ally")], 3,
         "Союзнику рядом: снять яд, кровотечение, горение и недуг."),
        ("envoy", "inspire", "Вдохновляющая песня", "ally", 4, None, [eff(("might", "weak"), "ally")], 3, "Союзнику в 4 клетках: «Прилив сил»."),
        ("envoy", "mock", "Насмешка", "enemy", 4, _atk("Насмешка", "luck", 4, 0, 1, onh(("daze", "weak"))), [], 2,
         "Атака удачей: без урона, «Рассеянность» (интеллект −1)."),
        ("envoy", "rest_song", "Песнь отдыха", "party", 0, None, [{"op": "heal", "amount": 2, "target": "party"}], 4, "Вся партия восстанавливает 2 ОЗ."),
        ("berserker", "rage", "Ярость", "self", 0, None, [eff(("might", "std"), "self")], 4, "Себе: «Мощь» (урон +2, 2 х)."),
        ("berserker", "crush", "Сокрушительный удар", "enemy", 1, _atk("Сокрушительный удар", "strength", 1, 5, -2), [], 2,
         "Атака силой: урон 5, точность −2."),
        ("berserker", "roar", "Устрашающий рёв", "enemy", 2, _atk("Устрашающий рёв", "strength", 2, 0, 0, onh(("weakness", "weak"))), [], 3,
         "Атака силой: без урона, «Усталость» (урон цели −1)."),
        ("scout", "flurry", "Меткий бросок", "enemy", 5, _atk("Меткий бросок", "perception", 5, 3, 1), [], 1, "Атака восприятием: дальность 5, урон 3, точность +1."),
        ("scout", "sweep", "Подсечка ногой", "enemy", 1, _atk("Подсечка ногой", "dexterity", 1, 1, 0, onh(("root", "weak"))), [], 3,
         "Атака ловкостью: урон 1 и обездвиживание на 1 х."),
        ("scout", "inner_calm", "Внутренний покой", "self", 0, None, [eff(("cleanse", "release"), "self")], 3,
         "Себе: снять обездвиживание, немоту и замедление."),
        ("paladin", "smite", "Карающий удар", "enemy", 1, _atk("Карающий удар", "strength", 1, 4, 0, onh(("exposed", "weak"))), [], 2,
         "Атака силой: урон 4 и «Открытая стойка»."),
        ("paladin", "banish", "Печать изгнания", "enemy", 4, _atk("Печать изгнания", "intellect", 4, 2, 0, onh(("silence", "weak"))), [], 3,
         "Атака интеллектом: урон 2 и «Сбитое дыхание» (немота 1 х)."),
        ("paladin", "consecrate", "Освятить оружие", "self", 0, None, [eff(("might", "weak"), "self")], 2, "Себе: «Прилив сил»."),
        ("wanderer", "second_wind", "Второе дыхание", "self", 0, None, [{"op": "heal", "amount": 3, "target": "self"}], 3, "Себе: восстановить 3 ОЗ."),
        ("wanderer", "quick_wits", "Смекалка", "self", 0, None, [eff(("nimble", "weak"), "self")], 3, "Себе: «Гибкость» (ловкость +1, 3 х)."),
        ("wanderer", "precise_hit", "Точный удар", "enemy", 1, _atk("Точный удар", "dexterity", 1, 2, 2), [], 2, "Атака ловкостью: урон 2, точность +2."),
        # enemy abilities
        ("enemy", "mend_kin", "Лечение сородича", "ally", 3, None, [{"op": "heal", "amount": 4, "target": "ally"}], 2, "Союзнику в 3 клетках: 4 ОЗ."),
        ("enemy", "war_drum", "Боевой барабан", "ally", 3, None, [eff(("might", "weak"), "ally")], 2, "Союзнику: «Прилив сил»."),
        ("enemy", "dark_curse", "Тёмное проклятие", "enemy", 5, _atk("Тёмное проклятие", "intellect", 5, 1, 0, onh(("curse", "std"))), [], 3,
         "Атака интеллектом: урон 1 и «Проклятие» (удача −2)."),
        ("enemy", "chill", "Дыхание холода", "enemy", 4, _atk("Дыхание холода", "intellect", 4, 1, 0, onh(("slow", "std"))), [], 2,
         "Атака интеллектом: урон 1 и «Замедление»."),
        ("enemy", "fireball", "Огненный шар", "area", 5, _atk("Огненный шар", "intellect", 5, 3, -1, onh(("burn", "weak"))), [], 3,
         "Атака интеллектом по области: урон 3 и «Ожог»."),
        ("enemy", "howl", "Леденящий вой", "enemy", 3, _atk("Леденящий вой", "intellect", 3, 0, 0, onh(("weakness", "weak"))), [], 3,
         "Атака интеллектом: без урона, «Усталость»."),
        ("enemy", "harden", "Окаменение", "self", 0, None, [eff(("guarded", "std"), "self")], 4, "Себе: «Стойкость»."),
        ("enemy", "web", "Липкая паутина", "enemy", 3, _atk("Липкая паутина", "dexterity", 3, 0, 0, onh(("root", "std"))), [], 3,
         "Атака ловкостью: «Сети» (обездвиживание 2 х)."),
        ("enemy", "drain", "Высасывание жизни", "enemy", 1,
         _atk("Высасывание жизни", "intellect", 1, 3, 0, [{"op": "heal", "amount": 2, "target": "self"}]), [], 2,
         "Атака интеллектом: урон 3, при попадании восстанавливает себе 2 ОЗ."),
        ("enemy", "ward_ritual", "Защитный ритуал", "ally", 3, None, [eff(("guarded", "weak"), "ally")], 2, "Союзнику: «Осторожность»."),
        ("enemy", "stun_slam", "Оглушающий удар", "enemy", 1, _atk("Оглушающий удар", "strength", 1, 3, -1, onh(("stun", "std"))), [], 4,
         "Атака силой: урон 3 и «Оглушение» (выход — обычная проверка)."),
    ]
    for fam, var, name, target, rng, attack, ops, cd, desc in rows:
        ab(fam, var, name, desc + cdtxt(cd), target, rng, attack=attack, ops=ops, cd=cd)
    # passive traits: permanent properties (engine maps a passive self apply_effect of a modifier to permanent_effects)
    for fam, var, name, key, txt in (
        ("warrior", "hardened", "Закалка бойца", ("guarded", "weak"), "защита +1"),
        ("ranger", "trailwise", "Чутьё следопыта", ("keen", "weak"), "восприятие +1"),
        ("wanderer", "jack", "Мастер на все руки", ("fortune", "weak"), "удача +1"),
    ):
        ab(fam, var, name, f"Пассивно: постоянно {txt} (не занимает слот усиления).", "self", 0, ops=[eff(key, "self")], passive=True)
    return A


# ------------------------------------------------------------------ classes & heroes
# id, name, stat mods, weapon cats, abilities, hp_bonus, starting items (keys into W/G/C/T), description
FREE_POINTS = {"wanderer": 1}
CLASSES = [  # stat mods / hp bonus / attack modes follow research candidate-1 (12-class table, model-only)
    ("warrior", "Воин", {"strength": 2, "endurance": 1, "intellect": -1, "luck": -1}, ["melee", "ranged"], ["power_strike", "battle_cry", "hardened"], 2,
     [("w", "sword", "base"), ("g", "chain", "base"), ("c", "healing_potion", "minor")], "Мастер ближнего боя в тяжёлой броне."),
    ("guardian", "Страж", {"endurance": 2, "strength": 1, "dexterity": -1, "intellect": -1}, ["melee"], ["shield_bash", "stance", "cover"], 4,
     [("w", "mace", "base"), ("g", "round", "base"), ("g", "chain", "base")], "Живой щит партии: много здоровья, медлительный."),
    ("berserker", "Берсерк", {"strength": 2, "endurance": 1, "perception": -1, "intellect": -1}, ["melee"], ["rage", "crush", "roar"], 3,
     [("w", "axe", "base"), ("g", "padded", "base"), ("c", "food", "jerky")], "Рискованный боец: огромный урон, слабая защита."),
    ("ranger", "Следопыт", {"perception": 2, "dexterity": 1, "intellect": -1, "luck": -1}, ["ranged", "melee"], ["aimed_shot", "pinning_shot", "keen_eye", "trailwise"], 1,
     [("w", "longbow", "base"), ("g", "leather", "base"), ("t", "climb", "rope")], "Стрелок и разведчик дикой местности."),
    ("rogue", "Плут", {"dexterity": 2, "luck": 1, "endurance": -1, "strength": -1}, ["melee", "ranged"], ["backstab", "evade", "sand"], 0,
     [("w", "dagger", "base"), ("g", "leather", "base"), ("t", "lockpick", "simple")], "Замки, ловушки и удары исподтишка."),
    ("scout", "Разведчик", {"dexterity": 2, "perception": 1, "strength": -1, "endurance": -1}, ["ranged", "melee"], ["flurry", "sweep", "inner_calm"], 0,
     [("w", "knives", "base"), ("g", "boots", "soft"), ("c", "cleanser", "bandage")], "Быстрый лёгкий боец: метательное оружие и подсечки."),
    ("mage", "Маг", {"intellect": 2, "perception": 1, "endurance": -1, "strength": -1}, ["magic"], ["fire_bolt", "frost_chains", "lightning"], 0,
     [("w", "staff", "base"), ("g", "robe", "base"), ("c", "scroll", "warding")], "Сильная магия на расстоянии, хрупкий вблизи."),
    ("healer", "Целитель", {"intellect": 2, "endurance": 1, "dexterity": -1, "strength": -1}, ["magic", "melee"], ["prayer", "blessing", "lift_curse"], 1,
     [("w", "mace", "base"), ("g", "heater", "base"), ("t", "holy", "symbol")], "Лечит и снимает порчу."),
    ("paladin", "Паладин", {"strength": 1, "endurance": 1, "intellect": 1, "luck": -1, "dexterity": -1}, ["melee"], ["smite", "banish", "consecrate"], 2,
     [("w", "sword", "base"), ("g", "chain", "base"), ("t", "holy", "symbol")], "Святой воин: тяжёлая броня, печати против нечисти."),
    ("envoy", "Посланник", {"intellect": 2, "luck": 1, "strength": -1, "endurance": -1}, ["magic", "melee"], ["inspire", "mock", "rest_song"], 0,
     [("w", "rapier", "base"), ("g", "padded", "base"), ("i", "document", "song")], "Слово и песня: поддержка партии, острый язык."),
    ("fortune_seeker", "Искатель удачи", {"luck": 2, "perception": 1, "endurance": -1, "strength": -1}, ["ranged", "melee"], ["throw_vial", "draught", "antidote"], 0,
     [("w", "sling", "base"), ("c", "throwable", "fire_flask"), ("c", "cleanser", "antidote")], "Живёт удачей: находки, склянки, рискованные броски."),
    ("wanderer", "Странник", {}, ["melee", "ranged", "magic"], ["second_wind", "quick_wits", "precise_hit", "jack"], 1,
     [("w", "spear", "base"), ("g", "leather", "base"), ("t", "climb", "rope"), ("t", "lockpick", "simple"), ("c", "healing_potion", "minor")],
     "Универсал без слабых мест и без пиков: 1 свободное очко характеристики при создании героя."),
]

# per class: (variant, epithet, base stats (sum 10, 0..4), extra items, equipped override)
HEROES = {
    "warrior": [("veteran", "ветеран", {"strength": 4, "endurance": 3, "dexterity": 1, "perception": 1, "luck": 1, "intellect": 0}, [], None),
                ("mercenary", "наёмник", {"strength": 3, "endurance": 2, "dexterity": 2, "perception": 2, "luck": 1, "intellect": 0}, [("w", "crossbow", "base")], None),
                ("recruit", "новобранец", {"strength": 3, "endurance": 3, "dexterity": 2, "perception": 1, "luck": 1, "intellect": 0}, [("c", "food", "bread")], None),
                ("duelist", "дуэлянт", {"strength": 3, "dexterity": 3, "endurance": 2, "perception": 1, "luck": 1, "intellect": 0}, [], ("w", "sword", "precise"))],
    "guardian": [("sentinel", "часовой", {"endurance": 4, "strength": 3, "perception": 2, "dexterity": 0, "luck": 1, "intellect": 0}, [], None),
                 ("templar", "храмовник", {"endurance": 4, "strength": 2, "intellect": 2, "dexterity": 0, "perception": 1, "luck": 1}, [("t", "holy", "symbol")], None),
                 ("bulwark", "бастион", {"endurance": 4, "strength": 4, "dexterity": 0, "perception": 1, "luck": 1, "intellect": 0}, [], ("g", "tower", "base")),
                 ("warden", "смотритель", {"endurance": 3, "strength": 2, "perception": 3, "dexterity": 1, "luck": 1, "intellect": 0}, [("t", "light", "lantern")], None)],
    "ranger": [("scout", "разведчик", {"perception": 4, "dexterity": 3, "endurance": 1, "strength": 1, "luck": 1, "intellect": 0}, [], None),
               ("trapper", "зверолов", {"perception": 3, "dexterity": 3, "strength": 2, "endurance": 1, "luck": 1, "intellect": 0}, [("c", "throwable", "net")], None),
               ("sniper", "снайпер", {"perception": 4, "dexterity": 4, "endurance": 1, "strength": 0, "luck": 1, "intellect": 0}, [], ("w", "longbow", "precise")),
               ("pathfinder", "проводник", {"perception": 3, "endurance": 3, "dexterity": 2, "strength": 1, "luck": 1, "intellect": 0}, [("t", "light", "lantern")], None)],
    "rogue": [("burglar", "взломщик", {"dexterity": 4, "perception": 3, "luck": 2, "strength": 0, "endurance": 1, "intellect": 0}, [("t", "pry", "crowbar")], None),
              ("pickpocket", "карманник", {"dexterity": 4, "luck": 3, "perception": 2, "endurance": 1, "strength": 0, "intellect": 0}, [], None),
              ("acrobat", "акробат", {"dexterity": 4, "endurance": 2, "perception": 2, "luck": 2, "strength": 0, "intellect": 0}, [("t", "climb", "hook")], None),
              ("poisoner", "отравитель", {"dexterity": 3, "intellect": 3, "perception": 2, "luck": 1, "endurance": 1, "strength": 0}, [("c", "cleanser", "antidote")],
               ("w", "dagger", "poisoned"))],
    "mage": [("pyromancer", "пиромант", {"intellect": 4, "perception": 2, "endurance": 2, "luck": 1, "dexterity": 1, "strength": 0}, [], ("w", "staff", "flaming")),
             ("cryomancer", "криомант", {"intellect": 4, "endurance": 3, "perception": 2, "luck": 1, "dexterity": 0, "strength": 0}, [], ("w", "staff", "frost")),
             ("scholar", "книжник", {"intellect": 4, "perception": 3, "luck": 2, "endurance": 1, "dexterity": 0, "strength": 0}, [("t", "lore", "lexicon")], ("w", "grimoire", "base")),
             ("hexer", "ведун", {"intellect": 3, "luck": 3, "perception": 2, "endurance": 2, "dexterity": 0, "strength": 0}, [], ("w", "wand", "hexing"))],
    "healer": [("herbal", "травница", {"intellect": 3, "endurance": 3, "perception": 2, "luck": 1, "strength": 1, "dexterity": 0}, [("c", "herb", "healing")], None),
               ("exorcist", "экзорцист", {"intellect": 4, "endurance": 2, "luck": 2, "perception": 1, "strength": 1, "dexterity": 0}, [("t", "holy", "incense")], None),
               ("pilgrim", "паломник", {"endurance": 3, "intellect": 3, "luck": 2, "perception": 2, "strength": 0, "dexterity": 0}, [("c", "food", "bread")], None),
               ("field_medic", "полевой лекарь", {"intellect": 4, "endurance": 3, "perception": 2, "luck": 1, "strength": 0, "dexterity": 0}, [("c", "cleanser", "bandage")], None)],
    "fortune_seeker": [("gambler", "игрок в кости", {"luck": 4, "perception": 3, "dexterity": 2, "intellect": 1, "endurance": 0, "strength": 0}, [("c", "throwable", "blasting_pot")], None),
                       ("treasure_hunter", "кладоискатель", {"luck": 4, "perception": 3, "strength": 1, "endurance": 1, "dexterity": 1, "intellect": 0}, [("t", "dig", "shovel")], None),
                       ("trickster", "ловкач", {"luck": 3, "dexterity": 3, "perception": 2, "intellect": 1, "endurance": 1, "strength": 0}, [("c", "throwable", "smoke_bomb")], None),
                       ("vagabond", "бродячий счастливчик", {"luck": 3, "perception": 3, "endurance": 2, "dexterity": 1, "intellect": 1, "strength": 0}, [("c", "herb", "mushroom")], None)],
    "envoy": [("minstrel", "менестрель", {"luck": 4, "dexterity": 2, "intellect": 2, "perception": 1, "endurance": 1, "strength": 0}, [], None),
             ("storyteller", "сказитель", {"luck": 3, "intellect": 3, "perception": 2, "endurance": 1, "dexterity": 1, "strength": 0}, [("i", "document", "diary")], None),
             ("jester", "шут", {"luck": 4, "dexterity": 3, "perception": 1, "endurance": 1, "intellect": 1, "strength": 0}, [("c", "throwable", "pepper")], None),
             ("skald", "скальд", {"luck": 3, "strength": 2, "endurance": 2, "dexterity": 2, "perception": 1, "intellect": 0}, [], ("w", "axe", "base"))],
    "berserker": [("raging", "неистовый", {"strength": 4, "endurance": 4, "dexterity": 1, "luck": 1, "perception": 0, "intellect": 0}, [("c", "elixir", "berserk")], None),
                  ("tribal", "соплеменник", {"strength": 4, "endurance": 3, "perception": 2, "dexterity": 1, "luck": 0, "intellect": 0}, [("w", "javelin", "base")], None),
                  ("reaver", "разоритель", {"strength": 4, "dexterity": 3, "endurance": 2, "luck": 1, "perception": 0, "intellect": 0}, [], ("w", "greatsword", "base")),
                  ("hillman", "горец", {"strength": 3, "endurance": 4, "perception": 2, "dexterity": 1, "luck": 0, "intellect": 0}, [("t", "climb", "rope")], None)],
    "scout": [("outrider", "дозорный", {"dexterity": 4, "perception": 3, "endurance": 2, "luck": 1, "strength": 0, "intellect": 0}, [], None),
              ("knife_thrower", "метатель ножей", {"dexterity": 4, "perception": 4, "luck": 1, "endurance": 1, "strength": 0, "intellect": 0}, [], ("w", "knives", "poisoned")),
              ("tracker", "лазутчик", {"dexterity": 3, "perception": 3, "endurance": 2, "luck": 2, "strength": 0, "intellect": 0}, [("t", "light", "hooded_lantern")], None),
              ("slinger", "пращник", {"dexterity": 3, "perception": 4, "endurance": 2, "luck": 1, "strength": 0, "intellect": 0}, [], ("w", "sling", "base"))],
    "paladin": [("crusader", "крестоносец", {"strength": 3, "endurance": 3, "intellect": 2, "perception": 1, "dexterity": 1, "luck": 0}, [], None),
                ("gravewarden", "страж погоста", {"endurance": 3, "strength": 3, "intellect": 2, "perception": 2, "dexterity": 0, "luck": 0}, [("t", "dig", "shovel")], None),
                ("inquisitor", "дознаватель", {"intellect": 3, "strength": 3, "endurance": 2, "perception": 2, "dexterity": 0, "luck": 0}, [("t", "holy", "relic")], None),
                ("slayer", "истребитель нечисти", {"strength": 4, "endurance": 3, "intellect": 2, "perception": 1, "dexterity": 0, "luck": 0}, [], ("w", "warhammer", "base"))],
    "wanderer": [("drifter", "бродяга", {"strength": 2, "dexterity": 2, "endurance": 2, "perception": 2, "luck": 1, "intellect": 1}, [], None),
                 ("explorer", "исследователь", {"perception": 2, "intellect": 2, "dexterity": 2, "endurance": 2, "luck": 1, "strength": 1}, [("t", "light", "lantern")], None),
                 ("sellsword", "вольный клинок", {"strength": 2, "dexterity": 2, "endurance": 2, "luck": 2, "perception": 1, "intellect": 1}, [], ("w", "sword", "base")),
                 ("courier", "гонец", {"dexterity": 2, "endurance": 2, "perception": 2, "luck": 2, "intellect": 1, "strength": 1}, [("i", "document", "letter")], None),
                 ("hedge_mage", "самоучка", {"intellect": 2, "perception": 2, "luck": 2, "dexterity": 2, "endurance": 1, "strength": 1}, [], ("w", "wand", "base")),
                 ("smuggler", "контрабандист", {"dexterity": 2, "luck": 2, "perception": 2, "intellect": 2, "endurance": 1, "strength": 1}, [("t", "lockpick", "fine")], None)],
}


# The ten ready-made heroes offered first in the lobby: different roles, chosen by seeded runs of «Чёрная башня»
# (docs/BALANCE.md, tools/balance/heroes.py). "solo" — finishes the tower alone even by fighting; "party" — does
# better with a companion (alone only by sneaking past the guards). Players read the flavour, never the numbers.
RECOMMENDED = {
    ("warrior", "veteran"): ("solo", "Прошёл не одну войну и знает, что щит товарища дороже золота. Держит удар, "
                                     "бьёт сильно и прощает ошибки — лучший выбор для первой игры."),
    ("guardian", "bulwark"): ("solo", "Живая стена с башенным щитом: принимает на себя удары и прикрывает "
                                      "остальных. Медленный, но выстоит там, где другие падут."),
    ("paladin", "crusader"): ("solo", "Воин веры в кольчуге: крепко бьёт мечом, а печатью изгнания заставляет "
                                      "врагов умолкнуть. Надёжен и в одиночку, и в отряде."),
    ("berserker", "raging"): ("solo", "Врывается в самую гущу боя с топором и не думает об отступлении. "
                                      "Чем жарче схватка, тем он опаснее."),
    ("ranger", "pathfinder"): ("solo", "Видит следы там, где другие видят траву, и бьёт из лука издалека. "
                                       "Держитесь на расстоянии от врагов — и они не дойдут до вас."),
    ("wanderer", "drifter"): ("solo", "Повидал все дороги и умеет понемногу всё: драться копьём, лазать, "
                                      "открывать замки. Гибкий герой для тех, кто любит исследовать."),
    ("mage", "cryomancer"): ("party", "Сковывает врагов холодом и бьёт посохом издалека. Хрупок вблизи: "
                                      "лучше рядом с бойцом, в одиночку — только осторожно и скрытно."),
    ("healer", "field_medic"): ("party", "Лечит раны молитвой прямо под ударами. Сам дерётся слабо, зато "
                                         "отряд с ним выдержит вдвое больше."),
    ("envoy", "skald"): ("party", "Поёт так, что спутники забывают усталость, а враги — зачем пришли. "
                                  "Мастер разговоров и поддержки, в бою — рядом с товарищем."),
    ("scout", "outrider"): ("party", "Быстрый и незаметный, видит засаду раньше, чем она его. Хорош в разведке "
                                     "и обходах; в открытом бою ему нужен напарник."),
}


def cover_class_penalty(stats: dict, mods: dict) -> dict:
    """Stabilization D13: a class penalty is paid from the template's own budget (base >= -modifier), so no effective
    stat is negative and no point is added. Points move one at a time from a stat the class neither boosts nor
    penalises (the template's signature stats stay intact), the highest such first (ties: alphabetical); only if
    there is none, from a boosted stat. The sum stays 10."""
    out = dict(stats)
    for s in sorted(mods):
        while out[s] + mods[s] < 0:
            donors = [k for k in out if k != s and out[k] > 0 and out[k] - 1 + mods.get(k, 0) >= 0
                      and mods.get(k, 0) >= 0]
            donor = sorted(donors, key=lambda k: (mods.get(k, 0) > 0, -out[k], k))[0]
            out[donor] -= 1
            out[s] += 1
    assert sum(out.values()) == sum(stats.values())
    return out


def build_classes_heroes(reg: Registry, A: dict, Wp: dict, Gr: dict, Cn: dict, Tl: dict, It: dict) -> dict:
    lookup = {"w": Wp, "g": Gr, "c": Cn, "t": Tl, "i": It}
    R = lambda k: lookup[k[0]][(k[1], k[2])]  # noqa: E731
    out = {}
    for cid, name, mods, cats, abil, hpb, start, desc in CLASSES:
        mods_txt = ", ".join(f"{STAT_RU[k]} {v:+d}" for k, v in sorted(mods.items()))
        out[cid] = reg.add("class", "class", cid, name, origin="builtin", stat_mods=mods, weapon_categories=cats,
                           abilities=[A[(cid, a)] for a in abil], starting_items=[R(s) for s in start], hp_bonus=hpb,
                           **({"free_points": FREE_POINTS[cid]} if cid in FREE_POINTS else {}),
                           description=f"{desc} Модификаторы: {mods_txt}; ОЗ {hpb:+d}.")
    for cid, name, _mods, cats, _abil, _hpb, start, _desc in CLASSES:
        for var, epithet, stats0, extra, eq_override in HEROES[cid]:
            assert sum(stats0.values()) == 10 and set(stats0) == set(STATS), (cid, var)
            stats = cover_class_penalty(stats0, _mods)
            # corpus revisions: 2 = D13 stat fix; +1 = recommended (tags + flavour), so an existing store upgrades it
            # +1 = the class kit's consumables written out twice (see `items` below), so an existing store upgrades it
            rev = (2 if stats != stats0 else 1) + ((cid, var) in RECOMMENDED) + any(s[0] == "c" for s in start)
            fixed = {"version": rev} if rev > 1 else {}
            rec = RECOMMENDED.get((cid, var))
            if rec:
                fixed.update(tags=["recommended", rec[0]], flavor=rec[1])
            items = [R(s) for s in start + extra]
            weapon = next((s for s in start if s[0] == "w"), None)
            gear = [s for s in start if s[0] == "g"]
            if eq_override and eq_override[0] == "w":
                weapon = eq_override
                items = [i for i in items if reg.records[i]["kind"] != "weapon" or i == R(eq_override)]
                if R(eq_override) not in items:
                    items.append(R(eq_override))
            if eq_override and eq_override[0] == "g":
                gear = [g for g in gear if Gr[(g[1], g[2])] and reg.records[Gr[(g[1], g[2])]]["slot"] != reg.records[R(eq_override)]["slot"]]
                gear.append(eq_override)
                if R(eq_override) not in items:
                    items.append(R(eq_override))
            w_rec = reg.records[R(weapon)]
            assert w_rec["category"] in cats, (cid, var)
            equipped = [R(weapon)] + [R(g) for g in gear]
            if w_rec["two_handed"]:
                equipped = [e for e in equipped if reg.records[e]["kind"] != "gear" or reg.records[e]["slot"] != "shield"]
            # a template's items are the hero's whole starting kit (the engine does not add the class kit to it).
            # The class consumables come twice: the balance of the built-in campaigns was measured with that kit.
            items = list(dict.fromkeys(items)) + [R(s) for s in start if s[0] == "c"]
            top = sorted(stats.items(), key=lambda kv: (-kv[1], kv[0]))[:2]
            hero_name = f"{name}-{epithet}" if " " not in name else epithet[:1].upper() + epithet[1:]
            out[(cid, var)] = reg.add(
                "hero_template", cid, var, hero_name, class_id=out[cid], base_stats=stats, items=items, equipped=equipped,
                **fixed,
                description=(f"Готовый герой класса «{name}». Сильные стороны: " + ", ".join(f"{STAT_RU[k]} {v}" for k, v in top)
                             + f". Оружие: {w_rec['name']}."))
    return out


# ------------------------------------------------------------------ enemies

# Enemy tiers follow research S3 (model-only): the former "hard" tier is the STANDARD tier
# (soldier: attack +4, damage 5, HP 18, DEF 9); minions sit at the old normal tier, elites/bosses above.
# Attack bonus = attack stat + accuracy; DEF = 7 + floor(DEX/4 + END/4) under candidate-1.
ROLE = {  # stats, hp, dmg, acc, range, profile, weights
    "minion": ({"strength": 3, "dexterity": 2, "intellect": 0, "endurance": 2, "perception": 2, "luck": 0}, 8, 3, 0, 1, "aggressive",
               {"attack": 0.6, "advance": 0.35, "hold": 0.05}),
    "brute": ({"strength": 4, "dexterity": 1, "intellect": 0, "endurance": 5, "perception": 1, "luck": 0}, 26, 6, 0, 1, "aggressive",
              {"attack": 0.6, "advance": 0.35, "hold": 0.05}),
    "skirmisher": ({"strength": 2, "dexterity": 5, "intellect": 0, "endurance": 4, "perception": 3, "luck": 1}, 14, 4, 0, 1, "cautious",
                   {"attack": 0.5, "advance": 0.2, "retreat": 0.25, "hold": 0.05}),
    "archer": ({"strength": 1, "dexterity": 4, "intellect": 0, "endurance": 3, "perception": 4, "luck": 0}, 14, 5, 0, 6, "cautious",
               {"attack": 0.6, "retreat": 0.25, "hold": 0.1, "advance": 0.05}),
    "caster": ({"strength": 0, "dexterity": 2, "intellect": 5, "endurance": 2, "perception": 3, "luck": 0}, 12, 5, 0, 5, "defensive",
               {"attack": 0.4, "ability": 0.35, "retreat": 0.15, "hold": 0.1}),
    "support": ({"strength": 1, "dexterity": 2, "intellect": 4, "endurance": 4, "perception": 2, "luck": 1}, 16, 3, 0, 1, "support",
                {"support": 0.45, "ability": 0.15, "attack": 0.2, "retreat": 0.1, "hold": 0.1}),
    "elite": ({"strength": 5, "dexterity": 4, "intellect": 2, "endurance": 5, "perception": 3, "luck": 1}, 32, 6, 1, 1, "aggressive",
              {"attack": 0.55, "ability": 0.2, "advance": 0.2, "hold": 0.05}),
    "boss": ({"strength": 6, "dexterity": 4, "intellect": 5, "endurance": 6, "perception": 4, "luck": 3}, 60, 7, 1, 1, "boss",
             {"attack": 0.45, "ability": 0.3, "advance": 0.15, "hold": 0.1}),
}
ROLE_RU = {"minion": "рядовой", "brute": "громила", "skirmisher": "застрельщик", "archer": "стрелок", "caster": "заклинатель",
           "support": "поддержка", "elite": "элита", "boss": "босс"}
PROFILE_RU = {"aggressive": "агрессивный", "defensive": "держит дистанцию", "cautious": "осторожный, отступает", "support": "поддерживает своих",
              "boss": "босс"}

# subtype, variant, name, role, stat mods, hp delta, dmg delta, range override, attack name, on_hit effect key, abilities, campaign_bound
ENEMIES = [
    ("skeleton", "warrior", "Скелет-воин", "minion", {"endurance": 1, "perception": -1}, 1, 0, None, "Ржавый меч", None, []),
    ("skeleton", "archer", "Скелет-лучник", "archer", {"endurance": 1}, 0, 0, None, "Костяная стрела", None, []),
    ("skeleton", "spearman", "Скелет-копейщик", "skirmisher", {}, 0, 0, 2, "Удар копьём", None, []),
    ("skeleton", "brute", "Скелет-громила", "brute", {"perception": -1}, 2, 0, None, "Удар костяной палицей", None, []),
    ("skeleton", "knight", "Скелет-рыцарь", "elite", {"endurance": 1}, 2, 0, None, "Удар проклятым клинком", ("bleed", "weak"), ["stun_slam"]),
    ("skeleton", "bonecaster", "Костяной колдун", "caster", {}, 0, 0, None, "Костяной осколок", None, ["dark_curse"]),
    ("skeleton", "crawler", "Ползущий костяк", "minion", {"dexterity": -1, "strength": 1}, -1, -1, None, "Хватка", ("slow", "weak"), []),
    ("goblin", "grunt", "Гоблин", "minion", {"dexterity": 1, "strength": -1}, -1, 0, None, "Удар тесаком", None, []),
    ("goblin", "raider", "Гоблин-налётчик", "skirmisher", {"luck": 1}, 0, 0, None, "Подлый удар", ("bleed", "weak"), []),
    ("goblin", "archer", "Гоблин-лучник", "archer", {"dexterity": 1}, -1, 0, None, "Кривая стрела", None, []),
    ("goblin", "shaman", "Гоблин-шаман", "caster", {"luck": 1}, 0, 0, None, "Вонючее зелье", ("sickness", "weak"), ["chill"]),
    ("goblin", "healer", "Гоблин-знахарь", "support", {}, 0, 0, None, "Посохом по голове", None, ["mend_kin"]),
    ("goblin", "guard", "Гоблин-страж", "brute", {"strength": -1, "dexterity": 1}, -3, -1, None, "Удар копьём", None, []),
    ("goblin", "boss", "Гоблин-вожак", "elite", {"luck": 1}, -2, 0, None, "Зазубренный ятаган", ("bleed", "weak"), ["war_drum"]),
    ("goblin", "trapper", "Гоблин-ловчий", "skirmisher", {"perception": 1}, 0, -1, 3, "Бросок сети", ("root", "weak"), []),
    ("orc", "grunt", "Орк", "minion", {"strength": 1, "intellect": -1}, 1, 0, None, "Удар топором", None, []),
    ("orc", "brute", "Орк-громила", "brute", {"strength": 1}, 2, 0, None, "Удар молотом", None, []),
    ("orc", "raider", "Орк-налётчик", "skirmisher", {"strength": 1}, 2, 0, None, "Удар ятаганом", None, []),
    ("orc", "thrower", "Орк-метатель", "archer", {"strength": 1}, 2, 1, 4, "Бросок дротика", None, []),
    ("orc", "shaman", "Орк-шаман", "caster", {"endurance": 1}, 1, 0, None, "Кровавое пламя", ("burn", "weak"), ["fireball"]),
    ("orc", "drummer", "Орк-барабанщик", "support", {"strength": 1}, 2, 0, None, "Удар колотушкой", None, ["war_drum"]),
    ("orc", "chief", "Орк-вождь", "elite", {"strength": 1}, 4, 1, None, "Сокрушающий удар", ("exposed", "weak"), ["stun_slam"]),
    ("undead", "zombie", "Зомби", "minion", {"dexterity": -1, "endurance": 2}, 3, 0, None, "Гнилой укус", ("sickness", "weak"), []),
    ("undead", "bloated", "Раздутый мертвец", "brute", {"dexterity": -1}, 2, -1, None, "Удар раздутой рукой", ("poison", "std"), []),
    ("undead", "ghoul", "Гуль", "skirmisher", {"strength": 1}, 0, 0, None, "Парализующие когти", ("slow", "std"), []),
    ("undead", "ghost", "Призрак", "caster", {"endurance": -1, "dexterity": 1}, -1, -1, 3, "Ледяное касание", ("weakness", "weak"), ["howl"]),
    ("undead", "mourner", "Плакальщица", "support", {"intellect": 1}, 0, 0, None, "Скорбный взгляд", ("daze", "weak"), ["ward_ritual"]),
    ("undead", "wight", "Умертвие", "elite", {"intellect": 1}, 0, 0, None, "Мертвящий клинок", ("weakness", "std"), ["drain"]),
    ("beast", "rat", "Гигантская крыса", "minion", {"dexterity": 1, "strength": -1}, -2, -1, None, "Укус", ("sickness", "weak"), []),
    ("beast", "wolf", "Волк", "skirmisher", {"strength": 1}, 0, 0, None, "Укус", None, []),
    ("beast", "bear", "Пещерный медведь", "brute", {"endurance": 1}, 4, 0, None, "Удар лапой", ("bleed", "weak"), []),
    ("beast", "spitter", "Плюющийся паук", "archer", {"perception": -1}, 0, -1, 3, "Ядовитый плевок", ("poison", "weak"), []),
    ("beast", "spider", "Пещерный паук", "skirmisher", {"perception": 1}, 0, -1, None, "Ядовитый укус", ("poison", "std"), ["web"]),
    ("beast", "alpha", "Вожак стаи", "elite", {"dexterity": 1}, -2, 0, None, "Рвущий укус", ("bleed", "std"), ["howl"]),
    ("beast", "boar", "Дикий вепрь", "brute", {"dexterity": 1, "endurance": -1}, -4, 0, None, "Удар клыками", ("exposed", "weak"), []),
    ("bandit", "thug", "Разбойник", "minion", {"luck": 1}, 1, 0, None, "Удар дубинкой", None, []),
    ("bandit", "cutthroat", "Разбойник-головорез", "skirmisher", {}, 0, 1, None, "Удар ножом", None, []),
    ("bandit", "crossbow", "Разбойник-арбалетчик", "archer", {}, 0, 1, None, "Выстрел из арбалета", None, []),
    ("bandit", "bruiser", "Разбойник-вышибала", "brute", {}, 0, 0, None, "Удар кистенём", ("stun", "weak"), []),
    ("bandit", "medic", "Разбойничий лекарь", "support", {}, 0, 0, None, "Удар ножом", None, ["mend_kin"]),
    ("bandit", "arsonist", "Разбойник-поджигатель", "archer", {"strength": 1, "perception": -1}, 0, 0, 4, "Бросок горящей склянки", ("burn", "weak"), []),
    ("bandit", "captain", "Атаман разбойников", "elite", {"luck": 1}, 0, 0, None, "Удар саблей", None, ["war_drum"]),
    ("cultist", "acolyte", "Культист-послушник", "minion", {"intellect": 1, "strength": -1}, 0, 0, None, "Ритуальный кинжал", None, []),
    ("cultist", "zealot", "Культист-фанатик", "skirmisher", {"endurance": 1}, 1, 0, None, "Серп", ("bleed", "weak"), []),
    ("cultist", "invoker", "Культист-заклинатель", "caster", {}, 0, 0, None, "Тёмная искра", ("curse", "weak"), ["dark_curse"]),
    ("cultist", "priest", "Культист-жрец", "support", {"intellect": 1}, 0, 0, None, "Удар жезлом", None, ["ward_ritual"]),
    ("cultist", "dark_priest", "Тёмный жрец", "elite", {"intellect": 2, "strength": -2}, -4, 0, 5, "Луч тьмы", ("curse", "std"), ["drain"]),
    ("mage", "apprentice", "Маг-недоучка", "minion", {"intellect": 2, "strength": -1}, 0, 0, 4, "Нестабильная искра", None, []),
    ("mage", "pyromancer", "Огненный маг", "caster", {}, 0, 0, None, "Огненная стрела", ("burn", "weak"), ["fireball"]),
    ("mage", "frost", "Ледяной маг", "caster", {"endurance": 1}, 1, -1, None, "Ледяной осколок", ("slow", "weak"), ["chill"]),
    ("mage", "warder", "Маг-защитник", "support", {"intellect": 1}, 0, 0, 3, "Толчок силы", None, ["ward_ritual"]),
    ("mage", "renegade", "Чародей-отступник", "elite", {"intellect": 3, "strength": -3}, -6, 0, 6, "Молния", ("stun", "weak"), ["fireball"]),
    ("elemental", "wisp", "Огненная искра", "minion", {"dexterity": 2}, -2, -1, None, "Обжигающее касание", ("burn", "weak"), []),
    ("elemental", "stone", "Каменный элементаль", "brute", {"endurance": 2, "dexterity": -1}, 6, 0, None, "Каменный кулак", None, ["harden"]),
    ("elemental", "air", "Воздушный элементаль", "skirmisher", {"dexterity": 1}, 0, 0, 2, "Режущий вихрь", ("slow", "weak"), []),
    ("elemental", "fire", "Огненный элементаль", "caster", {"endurance": 1}, 3, 0, 4, "Струя пламени", ("burn", "std"), []),
    ("elemental", "frost", "Ледяной элементаль", "elite", {"intellect": 1}, 0, -1, None, "Ледяной удар", ("slow", "std"), ["chill"]),
    ("mimic", "chest", "Мимик", "elite", {"perception": 1}, 0, 0, None, "Клейкий укус", ("root", "weak"), []),
    ("mimic", "small", "Малый мимик", "minion", {"perception": 1}, 1, 0, None, "Укус крышкой", None, []),
    ("slime", "ooze", "Слизень", "minion", {"dexterity": -1, "endurance": 2}, 2, -1, None, "Обволакивание", ("slow", "weak"), []),
    ("slime", "acid", "Кислотная слизь", "brute", {"dexterity": -1}, 0, -1, None, "Кислотный удар", ("exposed", "std"), []),
]
BOSSES = [  # campaign_bound bosses: values are research candidates (not validated in simulations)
    ("boss", "black_tower_master", "Хозяин Чёрной башни", "cultist", {"intellect": 2, "strength": -1}, 10, 0, 5, "Чёрное пламя", ("burn", "std"),
     ["dark_curse", "fireball", "drain"]),
    ("boss", "lich_king", "Король-лич", "undead", {"intellect": 2, "strength": -2}, 5, 0, 5, "Могильный холод", ("weakness", "std"), ["howl", "drain"]),
    ("boss", "spider_mother", "Матерь пауков", "beast", {"dexterity": 1}, 0, 0, None, "Ядовитые жвала", ("poison", "strong"), ["web"]),
    ("boss", "warlord", "Военачальник орды", "orc", {"strength": 2, "intellect": -2}, 10, 1, None, "Двуручная секира", ("bleed", "std"), ["stun_slam", "war_drum"]),
    ("boss", "grey_raven", "Атаман по прозвищу Седой Ворон", "bandit", {"luck": 2, "strength": -1}, 0, 0, None, "Удар двумя клинками", ("bleed", "weak"),
     ["war_drum"]),
    ("boss", "magma_lord", "Владыка магмы", "elemental", {"endurance": 2, "luck": -2}, 15, 1, 2, "Удар лавой", ("burn", "strong"), ["harden"]),
]
SUBTYPE_RU = {"skeleton": "скелет", "goblin": "гоблин", "orc": "орк", "undead": "нежить", "beast": "зверь", "bandit": "разбойник",
              "cultist": "культист", "mage": "маг", "elemental": "элементаль", "mimic": "мимик", "slime": "слизь"}
ICONS = {"goblin": "icon.enemy.goblin", "orc": "icon.enemy.orc", "undead": "icon.enemy.ghost"}
ICON_OVERRIDE = {("beast", "wolf"): "icon.enemy.wolf", ("beast", "alpha"): "icon.enemy.wolf", ("beast", "rat"): "icon.enemy.rat",
                 ("beast", "spider"): "icon.enemy.spider", ("beast", "spitter"): "icon.enemy.spider",
                 ("boss", "spider_mother"): "icon.enemy.spider"}


def _clamp(v):
    return max(-2, min(8, v))   # candidate-1 effective range


def build_enemies(reg: Registry, E: dict, A: dict, items: dict, cons: dict, weapons: dict, tools: dict) -> dict:
    out = {}
    # loot groups per subtype
    LOOT = {
        "skeleton": [items[("trophy", "skull")], weapons[("sword", "base")], items[("valuable", "coins")]],
        "goblin": [items[("trophy", "goblin_charm")], cons[("herb", "mushroom")], items[("valuable", "coins")], tools[("lockpick", "wire")]],
        "orc": [items[("trophy", "orc_tusk")], cons[("food", "jerky")], weapons[("axe", "base")], cons[("elixir", "might_weak")]],
        "undead": [items[("trophy", "ectoplasm")], items[("trophy", "skull")], items[("valuable", "brooch")]],
        "beast": [items[("trophy", "wolf_pelt")], items[("trophy", "bear_claw")], items[("trophy", "spider_silk")]],
        "bandit": [items[("valuable", "coins")], items[("trophy", "bandit_badge")], cons[("cleanser", "bandage")], tools[("lockpick", "simple")]],
        "cultist": [items[("trophy", "cult_mask")], items[("document", "prayer")], cons[("scroll", "warding")]],
        "mage": [cons[("scroll", "lightning")], cons[("scroll", "healing")], items[("material", "silver_dust")]],
        "elemental": [items[("trophy", "ember_core")], items[("material", "crystal")]],
        "mimic": [items[("valuable", "pearl")], items[("valuable", "ring")], items[("valuable", "coins")]],
        "slime": [items[("trophy", "slime_gel")], items[("household", "spoon")]],
    }
    LG = {}
    for st, members in LOOT.items():
        LG[st] = reg.add("group", "loot", st, f"Добыча: {SUBTYPE_RU[st]}", origin="builtin", purpose="loot", members=members,
                         description="Выпадение с поверженного врага; конкретный предмет фиксируется при подготовке.")
    for row in ENEMIES + BOSSES:
        if row[0] == "boss":
            _f, var, name, subtype, mods, hpd, dmgd, rng_o, aname, on_hit, abil = row
            role, family, bound = "boss", "boss", True
        else:
            subtype, var, name, role, mods, hpd, dmgd, rng_o, aname, on_hit, abil = row
            family, bound = subtype, False
        base, hp, dmg, acc, rng_, profile, weights = ROLE[role]
        raw = {s: _clamp(base[s] + mods.get(s, 0)) for s in STATS}
        stats = {s: max(0, v) for s, v in raw.items()}          # D13: a creature's stats are never negative
        fixed_e = {"version": 2} if stats != raw else {}
        if rng_o:
            rng_ = rng_o
        stat = {"archer": "perception", "caster": "intellect", "support": "intellect"}.get(role, "strength" if stats["strength"] >= stats["dexterity"] else "dexterity")
        if rng_ > 1 and role not in ("archer", "caster", "support"):
            stat = "intellect" if stats["intellect"] >= stats["perception"] else "perception"
        oh = [{"op": "apply_effect", "effect": E[on_hit], "target": "enemy"}] if on_hit else []
        attack = {"name": aname, "stat": stat, "range": rng_, "damage": max(1, dmg + dmgd), "accuracy": acc, "on_hit": oh}
        w = dict(weights)
        if not abil:
            w.pop("ability", None)
            if role == "support":
                w["attack"] = w.get("attack", 0) + w.pop("support", 0)
        ab_ids = [A[("enemy", a)] for a in abil]
        hp_v = max(1, hp + round(hpd * 1.5))
        eff_txt = f" При попадании: «{reg.records[E[on_hit]]['name']}»." if on_hit else ""
        ab_txt = (" Способности: " + ", ".join(reg.records[a]["name"] for a in ab_ids) + ".") if ab_ids else ""
        desc = (f"{SUBTYPE_RU[subtype].capitalize()}, роль: {ROLE_RU[role]}; поведение: {PROFILE_RU[profile]}. ОЗ {hp_v}. "
                f"Атака «{aname}»: дальность {rng_}, урон {attack['damage']}.{eff_txt}{ab_txt}")
        status, reason = "supported", ""
        if bound:
            status, reason = "research_candidate", "босс: значения ОЗ/урона не проверены симуляциями"
            desc += " Сюжетный босс конкретной кампании."
        icon = ICON_OVERRIDE.get((family, var)) or ICONS.get(subtype)
        out[(family, var)] = reg.add(
            "enemy", family, var, name, status=status, reason=reason, subtype=subtype, role=role, campaign_bound=bound,
            body={"stats": stats, "hp": hp_v, "attacks": [attack], "abilities": ab_ids},
            behaviour={"profile": profile, "weights": w}, loot_group=LG[subtype], description=desc,
            media={"icon": icon} if icon else {}, sets=["story"] if bound else [], tags=[subtype, role], **fixed_e)
    out["_loot"] = LG
    return out


def threat(rec: dict) -> float:
    """Rough relative threat used for encounter difficulty labels (not autobalance)."""
    b = rec["body"]
    a = b["attacks"][0]
    return b["hp"] / 6 + a["damage"] * (1 + 0.1 * a["accuracy"]) + (1 if a["on_hit"] else 0) + 0.8 * len(b["abilities"]) \
        + (0.5 if a["range"] > 1 else 0)
