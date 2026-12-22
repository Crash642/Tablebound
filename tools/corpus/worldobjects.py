"""World objects: keys + open groups, doors, containers + fill groups, obstacles, mechanisms,
traps, transitions, story objects and environment.

State vocabulary used with `Interaction.from_states`/`to_state` (catalog contract):
doors locked/closed/open/broken (hidden for secret doors, barred for barricades);
containers locked/closed/open; traps armed/disarmed; obstacles blocked/cleared;
mechanisms up/down or ready/used."""

from __future__ import annotations

from .core import Registry

SFX_DOOR = {"open": "sfx.door.open", "close": "sfx.door.close", "unlock": "sfx.lock.click", "force": "sfx.hit.wood"}
SFX_CHEST = {"open": "sfx.lock.latch", "unlock": "sfx.lock.click"}

KEYS = [  # variant, name, open groups, campaign_bound
    ("iron", "Железный ключ", ["iron"], False),
    ("bronze", "Бронзовый ключ", ["bronze"], False),
    ("copper", "Медный ключ", ["copper"], False),
    ("rusty", "Ржавый ключ", ["old"], False),
    ("bone", "Костяной ключ", ["crypt"], False),
    ("rune", "Рунный ключ", ["rune"], False),
    ("cellar", "Ключ от погреба", ["cellar"], False),
    ("chapel", "Ключ от часовни", ["chapel"], False),
    ("cell", "Ключ от темницы", ["cell"], False),
    ("treasury", "Ключ от сокровищницы", ["treasury"], False),
    ("jailer", "Связка тюремщика", ["cell", "iron", "cellar"], False),
    ("warden_seal", "Печать хранителя склепа", ["crypt", "chapel"], False),
    ("black_tower", "Ключ от Чёрной башни", ["black_tower"], True),
]
LOCKS = {
    "iron": "Замки: железные", "bronze": "Замки: бронзовые", "copper": "Замки: медные", "old": "Замки: старые ржавые",
    "crypt": "Замки: склепы", "rune": "Замки: рунные", "cellar": "Замки: погреба", "chapel": "Замки: часовни",
    "cell": "Замки: темницы", "treasury": "Замки: сокровищницы", "black_tower": "Замок Чёрной башни (сюжет)",
}

DIFF_RU = {"trivial": "пустяковая", "easy": "лёгкая", "normal": "обычная", "hard": "сложная", "very_hard": "очень сложная",
           "heroic": "героическая"}


def chk(stat, diff, tool=None, required=False):
    c = {"stat": stat, "difficulty": diff}
    if tool:
        c["tool_group"] = tool
        if required:
            c["tool_required"] = True
    return c


def build(reg: Registry, E: dict, items: dict, cons: dict, weapons: dict, gear: dict, tools: dict) -> dict:
    W: dict = {}
    TG = {k[1]: v for k, v in tools.items() if k[0] == "group"}

    # ---------------------------------------------------------------- keys and open groups
    key_ids = {}
    for var, name, groups, bound in KEYS:
        locks = ", ".join(LOCKS[g].split(": ")[-1] for g in groups)
        key_ids[var] = reg.add("world_object", "key", var, name, origin="builtin", subtype="key", portable=True,
                               campaign_bound=bound, media={"icon": "icon.item.keyring" if len(groups) > 1 else "icon.item.key"},
                               description=f"Ключ. Открывает замки группы: {locks}. Не расходуется.",
                               sets=["story"] if bound else [], interactions=[{"action": "take"}])
    OG = {}
    for g, gname in LOCKS.items():
        members = [key_ids[v] for v, _n, gs, _b in KEYS if g in gs]
        OG[g] = reg.add("group", "open", g, gname, origin="builtin", purpose="open", members=members,
                        sets=["story"] if g == "black_tower" else [],
                        description="Владение любым ключом группы позволяет отпереть замок (комбинация: любой).")

    # ---------------------------------------------------------------- fill / reward groups
    def ids(d, keys):
        return [d[k] for k in keys]

    FILL = {
        "supplies": ("Наполнение: припасы", ids(cons, [("food", "bread"), ("food", "jerky"), ("healing_potion", "minor"),
                                                       ("cleanser", "bandage"), ("herb", "healing")])
                     + ids(tools, [("light", "torch"), ("climb", "rope"), ("light", "candle")]) + [items[("valuable", "coins")]]),
        "treasure": ("Наполнение: сокровища", ids(items, [("valuable", v) for v in ("goblet", "pearl", "ruby", "jade", "ring", "crown", "amber")])
                     + ids(cons, [("cleanser", "balm"), ("healing_potion", "fizzing"), ("healing_potion", "major")])
                     + ids(gear, [("ring", "luck"), ("amulet", "warding")])),
        "alchemist": ("Наполнение: полка алхимика", ids(cons, [("cleanser", v) for v in ("antidote", "salve", "salts", "purgative", "tea")]
                                                         + [("elixir", f"{c}_{t}") for c in ("might", "guarded", "focus", "keen") for t in ("weak", "std")]
                                                         + [("throwable", v) for v in ("fire_flask", "frost_flask", "acid_flask", "smoke_bomb")])),
        "weapons": ("Наполнение: оружейная стойка", [v for k, v in weapons.items() if k[1] == "base"]),
        "armor": ("Наполнение: доспешная стойка", [v for k, v in gear.items() if k[1] == "base" and k[0] in
                                                   ("padded", "leather", "brigandine", "chain", "buckler", "round", "heater")]),
        "crypt": ("Наполнение: подношения склепа", ids(items, [("trophy", "skull"), ("trophy", "ectoplasm"), ("valuable", "idol"),
                                                               ("document", "prayer")])
                  + ids(cons, [("cleanser", "holy_oil"), ("throwable", "holy_water")]) + ids(tools, [("holy", "incense"), ("light", "candle")])),
        "bandit": ("Наполнение: разбойничий тайник", ids(items, [("valuable", "coins"), ("document", "receipt"), ("trophy", "bandit_badge"),
                                                                 ("valuable", "brooch")])
                   + ids(cons, [("throwable", "poison_dart"), ("food", "jerky"), ("throwable", "pepper")]) + ids(tools, [("lockpick", "simple")])),
        "library": ("Наполнение: книжные полки", ids(items, [("document", v) for v in ("diary", "map", "ledger", "song", "decree", "prayer")])
                    + ids(cons, [("scroll", v) for v in ("healing", "warding", "release")]) + ids(tools, [("lore", "magnifier"), ("lore", "chart")])),
        "tools": ("Наполнение: инструменты", ids(tools, [("lockpick", "simple"), ("pry", "crowbar"), ("climb", "rope"), ("light", "lantern"),
                                                         ("trap", "pliers"), ("dig", "shovel"), ("cut", "machete"), ("pry", "chisel")])),
        "herbs": ("Наполнение: травы", ids(cons, [("herb", "healing"), ("herb", "mushroom"), ("cleanser", "tea"), ("cleanser", "antidote"),
                                                  ("tonic", "regen_weak")])),
        "trophies": ("Наполнение: кости и трофеи", ids(items, [("trophy", v) for v in ("skull", "bear_claw", "orc_tusk", "wolf_pelt", "goblin_charm")])
                     + [items[("household", "comb")]]),
        "jewelry": ("Наполнение: шкатулка с украшениями", ids(items, [("valuable", v) for v in ("pearl", "ring", "brooch", "amber")])
                    + ids(gear, [("ring", v) for v in ("strength", "dexterity", "intellect", "endurance", "perception")])),
        "kitchen": ("Наполнение: кухня и кладовая", ids(cons, [("food", "bread"), ("food", "cheese"), ("food", "jerky")])
                    + ids(items, [("household", "mug"), ("household", "spoon"), ("document", "recipe")])),
        "household": ("Наполнение: домашний скарб", ids(items, [("household", v) for v in ("mug", "comb", "pipe", "blanket", "bell", "doll", "cards", "mirror")])),
    }
    FG = {}
    for k, (gname, members) in FILL.items():
        FG[k] = reg.add("group", "fill", k, gname, origin="builtin", purpose="fill", members=members,
                        description="Содержимое контейнеров разрешается из этой группы при подготовке кампании (seed фиксирует состав).")
    REWARD = {
        "small": ("Награды: малые", ids(cons, [("healing_potion", "minor"), ("food", "bread"), ("cleanser", "bandage"), ("herb", "healing")])
                  + [items[("valuable", "coins")]]),
        "medium": ("Награды: средние", ids(cons, [("healing_potion", "std"), ("elixir", "might_weak"), ("elixir", "guarded_weak"),
                                                  ("cleanser", "antidote"), ("throwable", "fire_flask")])
                   + ids(tools, [("lockpick", "fine"), ("climb", "silk_rope")])),
        "large": ("Награды: крупные", ids(cons, [("healing_potion", "major"), ("cleanser", "balm"), ("scroll", "lightning")])
                  + ids(gear, [("amulet", "antivenom"), ("cloak", "shadow"), ("boots", "swift")]) + ids(items, [("valuable", "crown")])),
    }
    RG = {}
    for k, (gname, members) in REWARD.items():
        RG[k] = reg.add("group", "reward", k, gname, origin="builtin", purpose="reward", members=members,
                        description="Награда задания/события разрешается из группы при подготовке.")

    # ---------------------------------------------------------------- doors
    def lockable(lock, pick, force, read=None):
        it = [{"action": "unlock", "from_states": ["locked"], "open_group": OG[lock], "to_state": "closed"}]
        if pick:
            it.append({"action": "pick_lock", "from_states": ["locked"], "check": chk("dexterity", pick, TG["lockpick"]),
                       "to_state": "closed"})
        if read:
            it.append({"action": "read", "from_states": ["locked"], "check": chk("intellect", read, TG["lore"]),
                       "to_state": "closed"})
        if force:
            it.append({"action": "force", "from_states": ["locked", "closed"], "check": chk("strength", force, TG["pry"]),
                       "to_state": "broken"})
        return it

    def door(var, name, lock=None, pick=None, force=None, read=None, bound=False, desc_extra=""):
        states = ["locked", "closed", "open", "broken"] if lock else ["closed", "open", "broken"]
        inter = lockable(lock, pick, force, read) if lock else [
            {"action": "force", "from_states": ["closed"], "check": chk("strength", force or "easy", TG["pry"]), "to_state": "broken"}]
        inter += [{"action": "open", "from_states": ["closed"], "to_state": "open"},
                  {"action": "close", "from_states": ["open"], "to_state": "closed"}]
        parts = []
        if lock:
            parts.append(f"Заперта ({LOCKS[lock].split(': ')[-1]}): отпереть ключом группы")
            if pick:
                parts.append(f"вскрыть (ловкость, {DIFF_RU[pick]}, отмычки дают бонус)")
            if read:
                parts.append(f"разгадать руны (интеллект, {DIFF_RU[read]})")
        if force or not lock:
            parts.append(f"выломать (сила, {DIFF_RU[force or 'easy']}, лом даёт бонус)")
        desc = "Дверь. " + "; ".join(parts) + ". Закрытая и запертая преграждает путь." + desc_extra
        W[("door", var)] = reg.add("world_object", "door", var, name, subtype="door", states=states,
                                   initial_state="locked" if lock else "closed",
                                   blocks_movement={s: s in ("locked", "closed") for s in states}, interactions=inter,
                                   campaign_bound=bound, sets=["story"] if bound else [], description=desc,
                                   media={"icon": "object.door.closed", "sfx": SFX_DOOR})

    door("wooden", "Деревянная дверь", force="easy")
    door("old", "Старая дверь с ржавым замком", "old", "easy", "easy")
    door("cellar", "Дверь погреба", "cellar", "easy", "normal")
    door("copper", "Дверь с медным замком", "copper", "normal", "normal")
    door("ironbound", "Окованная дверь", "iron", "normal", "hard")
    door("ironbound_heavy", "Тяжёлая окованная дверь", "iron", "hard", "very_hard")
    door("bronze", "Бронзовые ворота", "bronze", "hard", "very_hard")
    door("cell", "Решётка темницы", "cell", "normal", "hard")
    door("crypt", "Каменная плита склепа", "crypt", "hard", "hard")
    door("rune", "Рунная дверь", "rune", None, None, read="hard")
    door("chapel", "Двери часовни", "chapel", "normal", "normal")
    door("treasury", "Дверь сокровищницы", "treasury", "very_hard", "heroic")
    door("black_tower", "Врата Чёрной башни", "black_tower", None, "heroic", bound=True,
         desc_extra=" Сюжетные врата конкретной кампании.")
    W[("door", "secret")] = reg.add(
        "world_object", "door", "secret", "Потайная дверь", subtype="door", states=["hidden", "closed", "open"],
        initial_state="hidden", blocks_movement={"hidden": True, "closed": True, "open": False},
        interactions=[{"action": "search", "from_states": ["hidden"], "check": chk("perception", "normal", TG["light"]), "to_state": "closed"},
                      {"action": "open", "from_states": ["closed"], "to_state": "open"},
                      {"action": "close", "from_states": ["open"], "to_state": "closed"}],
        description="Выглядит как стена. Обыскать (восприятие, обычная, свет даёт бонус) — дверь обнаружена; затем открыть.",
        media={"icon": "object.wall.secret"})
    W[("door", "barricade")] = reg.add(
        "world_object", "door", "barricade", "Заколоченная дверь", subtype="door", states=["barred", "open"],
        initial_state="barred", blocks_movement={"barred": True, "open": False},
        interactions=[{"action": "force", "from_states": ["barred"], "check": chk("strength", "normal", TG["pry"]), "to_state": "open"}],
        description="Доски крест-накрест. Выломать (сила, обычная, лом даёт бонус).", media={"icon": "object.door.closed"})
    COLORS = {"red": ("красной", "Красная"), "blue": ("синей", "Синяя"), "green": ("зелёной", "Зелёная"), "gold": ("золотой", "Золотая")}
    for c, (gen, _nom) in COLORS.items():
        W[("door", f"portcullis_{c}")] = reg.add(
            "world_object", "door", f"portcullis_{c}", f"Решётка с {gen} меткой", subtype="door", states=["closed", "open"],
            initial_state="closed", blocks_movement={"closed": True, "open": False},
            interactions=[{"action": "open", "from_states": ["closed"], "condition": {"flag": f"mech.{c}"}, "to_state": "open"},
                          {"action": "force", "from_states": ["closed"], "check": chk("strength", "very_hard", TG["pry"]), "to_state": "open"}],
            description=f"Поднимается, когда рычаг с {gen} меткой опущен (флаг mech.{c}); иначе только поднять силой (очень сложная).",
            media={"sfx": {"open": "sfx.door.creak"}})

    # ---------------------------------------------------------------- containers
    def container(var, name, fill, count, lock=None, pick=None, force=None, search=None, read=None, sealed=False,
                  icon="object.chest.closed", desc=""):
        if search:
            stat, diff, tool = search
            states = ["hidden", "open"]
            inter = [{"action": "search", "from_states": ["hidden"], "check": chk(stat, diff, TG[tool]), "to_state": "open"}]
            init = "hidden"
            how = f"Обыскать ({ {'perception': 'восприятие', 'intellect': 'интеллект', 'strength': 'сила'}[stat] }, {DIFF_RU[diff]})"
        elif sealed:
            states = ["closed", "open"]
            inter = [{"action": "force", "from_states": ["closed"], "check": chk("strength", force, TG["pry"]), "to_state": "open"}]
            init = "closed"
            how = f"Вскрыть силой (сила, {DIFF_RU[force]})"
        elif lock:
            states = ["locked", "closed", "open"]
            inter = lockable(lock, pick, None, read)
            if force:
                inter.append({"action": "force", "from_states": ["locked"], "check": chk("strength", force, TG["pry"]), "to_state": "open"})
            inter.append({"action": "open", "from_states": ["closed"], "to_state": "open"})
            init = "locked"
            how = f"Заперт ({LOCKS[lock].split(': ')[-1]}): ключ" + (f", вскрыть ({DIFF_RU[pick]})" if pick else "") + \
                  (f", руны ({DIFF_RU[read]})" if read else "") + (f", взломать ({DIFF_RU[force]})" if force else "")
        else:
            states = ["closed", "open"]
            inter = [{"action": "open", "from_states": ["closed"], "to_state": "open"}]
            init = "closed"
            how = "Открыть без проверки"
        W[("container", var)] = reg.add(
            "world_object", "container", var, name, subtype="container", states=states, initial_state=init,
            interactions=inter, fill_group=FG[fill], fill_count=count, media={"icon": icon, "sfx": SFX_CHEST} if icon else {},
            description=f"Контейнер. {how}. Содержимое ({count}) задаётся при подготовке из группы «{FILL[fill][0]}»; "
                        f"забрать его можно только после того, как контейнер открыт или найден.{desc}")

    container("chest", "Сундук", "supplies", 2)
    container("chest_locked", "Запертый сундук", "treasure", 2, "iron", "normal", "hard")
    container("chest_old", "Старый сундук", "supplies", 2, "old", "easy", "easy")
    container("chest_rune", "Сундук с рунами", "treasure", 3, "rune", None, None, read="normal")
    container("crate", "Ящик", "supplies", 1, icon="object.crate")
    container("crate_nailed", "Заколоченный ящик", "tools", 2, sealed=True, force="easy", icon="object.crate")
    container("barrel", "Бочка", "kitchen", 1, icon="object.barrel")
    container("sack", "Мешок", "household", 1, icon=None)
    container("coffer", "Шкатулка", "jewelry", 1, "bronze", "hard", None, icon=None)
    container("strongbox", "Железный ларец", "treasure", 1, "treasury", "very_hard", "very_hard", icon="icon.item.chest_locked")
    container("weapon_rack", "Оружейная стойка", "weapons", 1, icon=None)
    container("armor_stand", "Доспешная стойка", "armor", 1, icon=None)
    container("alchemist_shelf", "Полка алхимика", "alchemist", 2, icon=None)
    container("bookshelf", "Книжный шкаф", "library", 2, search=("intellect", "easy", "lore"), icon=None)
    container("sarcophagus", "Саркофаг", "crypt", 2, sealed=True, force="normal", icon="object.coffin")
    container("coffin", "Гроб", "crypt", 1, icon="object.coffin")
    container("bandit_stash", "Разбойничий тайник", "bandit", 2, search=("perception", "normal", "light"), icon=None)
    container("herb_basket", "Корзина трав", "herbs", 2, icon=None)
    container("bone_pile", "Куча костей", "trophies", 1, search=("strength", "easy", "dig"), icon=None)
    container("tool_chest", "Ящик с инструментами", "tools", 2, icon="object.crate_small")
    container("cupboard", "Кухонный шкаф", "kitchen", 2, icon=None)
    container("jailer_chest", "Сундук тюремщика", "supplies", 2, "cell", "normal", None)
    container("alms_box", "Ящик для подаяний", "jewelry", 1, "chapel", "normal", "normal", icon=None)
    container("grave", "Свежая могила", "crypt", 1, search=("strength", "normal", "dig"), icon=None)
    container("dresser", "Комод", "household", 2, icon=None)

    # ---------------------------------------------------------------- obstacles
    def obstacle(var, name, action, stat, diff, tool, required=False, to="cleared", desc="", condition=None, states=("blocked", "cleared")):
        it = {"action": action, "from_states": [states[0]], "to_state": states[1]}
        if stat:
            it["check"] = chk(stat, diff, TG[tool] if tool else None, required)
        if condition:
            it["condition"] = condition
        W[("obstacle", var)] = reg.add("world_object", "obstacle", var, name, subtype="obstacle", states=list(states),
                                       initial_state=states[0], blocks_movement={states[0]: True, states[1]: False},
                                       interactions=[it], description=desc)

    obstacle("rubble", "Завал", "force", "strength", "normal", "pry", desc="Преграда. Разобрать (сила, обычная, лом даёт бонус).")
    obstacle("cave_in", "Обвал", "force", "strength", "hard", "pry", desc="Преграда. Разобрать (сила, сложная, лом даёт бонус).")
    obstacle("thorns", "Колючие заросли", "force", "strength", "easy", "cut", desc="Преграда. Прорубиться (сила, лёгкая, тесак даёт бонус).")
    obstacle("web", "Густая паутина", "force", "strength", "easy", "light", desc="Преграда. Разорвать или выжечь (сила, лёгкая, факел/фонарь дают бонус).")
    obstacle("boulder", "Валун", "force", "strength", "hard", None, desc="Преграда. Откатить (сила, сложная).")
    obstacle("fallen_tree", "Упавшее дерево", "force", "strength", "normal", "cut", desc="Преграда. Распилить (сила, обычная, пила даёт бонус).")
    obstacle("palisade", "Частокол", "force", "strength", "easy", "pry", desc="Преграда. Проломить гнилые колья (сила, лёгкая, лом даёт бонус).")
    obstacle("chasm", "Расщелина", "use", "dexterity", "normal", "climb", required=True, states=("blocked", "bridged"),
             desc="Преграда. Закрепить верёвку и перебраться (ловкость, обычная; без инструмента лазания нельзя).")
    obstacle("cliff", "Обрыв", "use", "dexterity", "hard", "climb", required=True, states=("blocked", "roped"),
             desc="Преграда. Спуститься по верёвке (ловкость, сложная; нужен инструмент лазания).")
    obstacle("unholy_barrier", "Нечистый барьер", "use", "intellect", "normal", "holy", states=("blocked", "dispelled"),
             desc="Преграда. Развеять (интеллект, обычная, священный символ даёт бонус).")
    obstacle("drawbridge", "Поднятый мост", "use", None, None, None, condition={"flag": "mech.bridge"}, states=("raised", "lowered"),
             desc="Мост опускается, когда ворот подъёмного моста повёрнут (флаг mech.bridge).")
    obstacle("flooded", "Затопленный проход", "use", None, None, None, condition={"flag": "mech.drain"}, states=("flooded", "drained"),
             desc="Проход свободен, когда вода спущена вентилем (флаг mech.drain).")

    # ---------------------------------------------------------------- mechanisms
    for c, (gen, _nom) in COLORS.items():
        W[("mechanism", f"lever_{c}")] = reg.add(
            "world_object", "mechanism", f"lever_{c}", f"Рычаг с {gen} меткой", subtype="mechanism", states=["up", "down"],
            initial_state="up",
            interactions=[{"action": "pull", "from_states": ["up"], "to_state": "down", "ops": [{"op": "set_flag", "flag": f"mech.{c}", "value": True}]}],
            description=f"Опустить (простое действие, один раз): флаг mech.{c} поднимает решётку с {gen} меткой.")

    def mech(var, name, ops, check=None, desc="", states=("ready", "used")):
        it = {"action": "use", "from_states": [states[0]], "to_state": states[1], "ops": ops}
        if check:
            it["check"] = check
        W[("mechanism", var)] = reg.add("world_object", "mechanism", var, name, subtype="mechanism", states=list(states),
                                        initial_state=states[0], interactions=[it], description=desc)

    mech("plate", "Нажимная плита", [{"op": "set_flag", "flag": "mech.plate"}], desc="Встать и нажать: флаг mech.plate. Простое действие.")
    mech("winch", "Ворот подъёмного моста", [{"op": "set_flag", "flag": "mech.bridge"}], chk("strength", "normal"),
         "Повернуть (сила, обычная): флаг mech.bridge опускает мост.")
    mech("valve", "Вентиль затопленного зала", [{"op": "set_flag", "flag": "mech.drain"}], chk("strength", "easy"),
         "Повернуть (сила, лёгкая): флаг mech.drain спускает воду.")
    mech("crank", "Поворотный механизм", [{"op": "set_flag", "flag": "mech.rotate"}], chk("intellect", "normal"),
         "Разобраться и повернуть (интеллект, обычная): флаг mech.rotate.")
    mech("alarm_bell", "Сигнальный колокол", [{"op": "set_flag", "flag": "alarm.raised"},
                                              {"op": "spawn_encounter", "encounter": "encounter.bandit.patrol"}],
         desc="Ударить в колокол: флаг alarm.raised и появляется разбойничий дозор. Опасно.")

    # ---------------------------------------------------------------- traps
    def eff(k, t="any_character"):
        return {"op": "apply_effect", "effect": k, "target": t}

    TRAPS = [  # family, [(tier, name, ops, detect, disarm)], disarm stat, tool
        ("spikes", [("crude", "Яма с кольями", [{"op": "damage", "amount": 2, "target": "any_character"}, {"op": "end_turn"}], "easy", "easy"),
                    ("hidden", "Скрытая яма с кольями", [{"op": "damage", "amount": 4, "target": "any_character"}, {"op": "end_turn"}], "hard", "normal")],
         "dexterity", "trap", "object.trap.spikes"),
        ("needles", [("crude", "Ядовитые иглы", [eff(E[("poison", "weak")])], "easy", "easy"),
                     ("fine", "Иглы с чёрным ядом", [eff(E[("poison", "strong")])], "hard", "hard")], "dexterity", "trap", None),
        ("fire_plate", [("crude", "Огненная плита", [{"op": "damage", "amount": 1, "target": "any_character"}, eff(E[("burn", "weak")])], "normal", "normal"),
                        ("fine", "Пламенная печать", [{"op": "damage", "amount": 2, "target": "any_character"}, eff(E[("burn", "std")])], "hard", "hard")],
         "dexterity", "trap", None),
        ("rocks", [("crude", "Осыпь камней", [{"op": "damage", "amount": 3, "target": "any_character"}], "easy", "normal"),
                   ("fine", "Обрушивающийся свод", [{"op": "damage", "amount": 5, "target": "any_character"}, {"op": "end_turn"}], "hard", "hard")],
         "dexterity", "trap", None),
        ("net", [("crude", "Ловчая петля", [eff(E[("root", "weak")])], "easy", "easy"),
                 ("fine", "Падающая сеть", [eff(E[("root", "std")])], "normal", "normal")], "dexterity", "trap", None),
        ("darts", [("crude", "Дротиковая ловушка", [{"op": "damage", "amount": 1, "target": "any_character"}, eff(E[("poison", "weak")])], "normal", "easy"),
                   ("fine", "Стена дротиков", [{"op": "damage", "amount": 2, "target": "any_character"}, eff(E[("poison", "std")])], "hard", "normal")],
         "dexterity", "trap", "object.trap.wall"),
        ("blade", [("crude", "Маятник-лезвие", [{"op": "damage", "amount": 2, "target": "any_character"}, eff(E[("bleed", "std")])], "normal", "normal"),
                   ("fine", "Вращающиеся лезвия", [{"op": "damage", "amount": 3, "target": "any_character"}, eff(E[("bleed", "strong")])], "hard", "hard")],
         "dexterity", "trap", None),
        ("frost_rune", [("crude", "Руна холода", [eff(E[("slow", "std")])], "normal", "normal"),
                        ("fine", "Руна вечной зимы", [{"op": "damage", "amount": 2, "target": "any_character"}, eff(E[("slow", "strong")])], "hard", "hard")],
         "intellect", "holy", None),
        ("hex_glyph", [("crude", "Знак порчи", [eff(E[("curse", "std")])], "normal", "normal"),
                       ("fine", "Печать чёрного проклятия", [eff(E[("curse", "strong")])], "hard", "hard")], "intellect", "holy", None),
        ("thunder_rune", [("crude", "Громовая руна", [eff(E[("stun", "weak")])], "normal", "normal"),
                          ("fine", "Руна сокрушения", [{"op": "damage", "amount": 2, "target": "any_character"}, eff(E[("stun", "std")])], "hard", "hard")],
         "intellect", "holy", None),
        ("gas", [("crude", "Дурманящий газ", [eff(E[("daze", "std")], "any_character")], "normal", "easy"),
                 ("fine", "Удушливый газ", [eff(E[("sickness", "std")], "any_character"), eff(E[("blind", "weak")], "any_character")], "hard", "normal")],
         "dexterity", "trap", None),
        ("alarm", [("crude", "Сигнальная растяжка", [{"op": "set_flag", "flag": "alarm.raised"},
                                                     {"op": "spawn_encounter", "encounter": "encounter.bandit.patrol"}], "easy", "easy"),
                   ("fine", "Колокольцы на нити", [{"op": "set_flag", "flag": "alarm.raised"},
                                                   {"op": "spawn_encounter", "encounter": "encounter.goblin.ambush"}], "normal", "easy")],
         "dexterity", "trap", None),
    ]
    STAT_RU = {"dexterity": "ловкость", "intellect": "интеллект"}
    TRAP_SAVE = {  # character who triggers the trap: system save, success skips harm (not end_turn)
        "spikes": "dexterity", "needles": "luck", "fire_plate": "dexterity", "rocks": "perception", "net": "dexterity",
        "darts": "luck", "blade": "dexterity", "frost_rune": "luck", "hex_glyph": "luck", "thunder_rune": "endurance",
        "gas": "endurance", "alarm": "perception"}
    SAVE_RU = {"dexterity": "ловкость", "luck": "удача", "perception": "восприятие", "endurance": "выносливость"}
    for fam, tiers, dstat, tool, icon in TRAPS:
        for tier, name, ops, detect, disarm in tiers:
            sv_stat, sv_diff = TRAP_SAVE[fam], ("normal" if tier == "crude" else "hard")
            W[("trap", f"{fam}_{tier}")] = reg.add(
                "world_object", "trap", f"{fam}_{tier}", name, subtype="trap", states=["armed", "disarmed"],
                initial_state="armed", trap=ops, trap_detect=chk("perception", detect), trap_save=chk(sv_stat, sv_diff),
                interactions=[{"action": "disarm", "from_states": ["armed"], "check": chk(dstat, disarm, TG[tool]), "to_state": "disarmed"}],
                media={"icon": icon} if icon else {}, tags=["trap"],
                description=(f"Ловушка: срабатывает при входе в клетку. Обнаружение: восприятие ({DIFF_RU[detect]}). "
                             f"Спасбросок того, кто попал: {SAVE_RU[sv_stat]} ({DIFF_RU[sv_diff]}) — успех избавляет от вреда. "
                             f"Обезвредить: {STAT_RU[dstat]} ({DIFF_RU[disarm]}), инструменты дают бонус."))

    # ---------------------------------------------------------------- transitions
    def transition(var, name, desc, condition=None, check=None, icon=None, states=None):
        it = {"action": "travel"}
        if condition:
            it["condition"] = condition
        if check:
            it["check"] = check
        body = {}
        if states:
            body = {"states": states[0], "initial_state": states[1]}
            it["from_states"] = states[2]
        W[("transition", var)] = reg.add("world_object", "transition", var, name, subtype="transition", interactions=[it],
                                         description="Переход между сценами (точки связывает кампания). " + desc,
                                         media={"icon": icon} if icon else {}, **body)

    transition("stairs_down", "Лестница вниз", "Простое действие.", icon="object.stairs.down")
    transition("stairs_up", "Лестница наверх", "Простое действие.")
    transition("cave_mouth", "Вход в пещеру", "Простое действие.")
    transition("village_gate", "Ворота деревни", "Простое действие.")
    transition("forest_path", "Тропа в чащу", "Простое действие.")
    transition("crypt_exit", "Выход из склепа", "Простое действие.")
    transition("crawlway", "Лаз в стене", "Протиснуться (ловкость, лёгкая).", check=chk("dexterity", "easy"))
    transition("rope_descent", "Спуск в колодец", "Нужен инструмент лазания в инвентаре.",
               condition={"has_item_in_group": TG["climb"]})
    transition("rune_portal", "Рунический портал", "Активируется рунным ключом в инвентаре.", condition={"has_item_in_group": OG["rune"]})
    W[("transition", "trapdoor")] = reg.add(
        "world_object", "transition", "trapdoor", "Люк в подвал", subtype="transition", states=["locked", "closed", "open"],
        initial_state="locked", interactions=lockable("cellar", "easy", None) + [
            {"action": "open", "from_states": ["closed"], "to_state": "open"},
            {"action": "travel", "from_states": ["open"]}],
        description="Люк. Заперт (погреба): ключ или вскрыть (лёгкая); открыть и спуститься.",
        media={"icon": "object.trapdoor.square"})

    # ---------------------------------------------------------------- story objects
    def story(var, name, inter, desc, bound=False, portable=False, states=("ready", "used"), icon=None):
        W[("story", var)] = reg.add("world_object", "story", var, name, subtype="story_object", states=list(states),
                                    initial_state=states[0], interactions=inter, campaign_bound=bound, portable=portable,
                                    sets=["story"] if bound else [], description=desc, media={"icon": icon} if icon else {})

    party_eff = lambda k: {"op": "apply_effect", "effect": E[k], "target": "party"}  # noqa: E731
    story("altar_light", "Алтарь света", [{"action": "use", "from_states": ["ready"], "to_state": "used",
                                            "ops": [party_eff(("guarded", "weak")), {"op": "set_flag", "flag": "story.altar_light"}]}],
          "Помолиться: вся партия получает «Осторожность» (защита +1, 3 х), флаг story.altar_light. Один раз.")
    story("tome", "Древний фолиант", [{"action": "read", "from_states": ["ready"], "to_state": "used",
                                       "check": chk("intellect", "normal", TG["lore"]),
                                       "ops": [{"op": "set_flag", "flag": "lore.tome"}, {"op": "give_item", "item": cons[("scroll", "warding")]}]}],
          "Прочесть (интеллект, обычная): флаг lore.tome и Свиток защиты из закладки.", icon="icon.item.spellbook")
    story("statue", "Статуя с надписью", [{"action": "read", "from_states": ["ready"], "to_state": "used",
                                           "check": chk("intellect", "easy", TG["lore"]), "ops": [{"op": "set_flag", "flag": "lore.statue"}]}],
          "Прочесть надпись (интеллект, лёгкая): флаг lore.statue (ключ к заданиям и диалогам).")
    story("obelisk", "Обелиск предков", [{"action": "read", "from_states": ["ready"], "to_state": "used",
                                          "check": chk("intellect", "hard", TG["lore"]),
                                          "ops": [party_eff(("keen", "std")), {"op": "set_flag", "flag": "lore.obelisk"}]}],
          "Прочесть (интеллект, сложная): партия получает «Зоркость» (восприятие +2, 3 х), флаг lore.obelisk.")
    story("shrine_luck", "Святилище удачи", [{"action": "use", "from_states": ["ready"], "to_state": "used",
                                               "ops": [{"op": "apply_effect", "effect": E[("fortune", "std")], "target": "self"}]}],
          "Оставить подношение: «Благословение удачи» (удача +2, 3 х) тому, кто молился. Один раз.")
    story("hero_grave", "Могила героя", [{"action": "search", "from_states": ["ready"], "to_state": "used",
                                          "check": chk("perception", "normal", TG["dig"]),
                                          "ops": [{"op": "give_item", "group": FG["jewelry"]}, {"op": "apply_effect", "effect": E[("curse", "weak")], "target": "self"}]}],
          "Раскопать (восприятие, обычная): украшение из группы, но потревоживший получает «Дурной знак». Выбор за героем.")
    story("memorial", "Памятный камень", [{"action": "read", "from_states": ["ready"], "to_state": "used",
                                           "ops": [{"op": "set_flag", "flag": "lore.memorial"}]}],
          "Прочесть имена павших: флаг lore.memorial. Простое действие.")
    story("crystal", "Говорящий кристалл", [{"action": "talk", "from_states": ["ready"], "to_state": "used",
                                             "ops": [{"op": "set_flag", "flag": "story.crystal_woke"}, {"op": "start_quest", "quest": "quest.interact.altar_light"}]}],
          "Заговорить: кристалл просыпается (флаг story.crystal_woke) и просит зажечь алтарь света — начинается задание.")
    story("notice_board", "Доска объявлений", [{"action": "read", "ops": [{"op": "start_quest", "quest": "quest.defeat.goblin"}]}],
          "Прочесть объявление: начинается задание на гоблинов (повторное чтение задание не дублирует).", states=("default",))
    story("medallion", "Медальон пропавшей дочери", [{"action": "take", "from_states": ["ready"], "to_state": "used",
                                                       "ops": [{"op": "set_flag", "flag": "story.medallion_found"}]}],
          "Сюжетная вещь, переносится в инвентаре. Взять: флаг story.medallion_found.", portable=True, icon="icon.item.necklace")
    story("tower_heart", "Сердце Чёрной башни", [{"action": "use", "from_states": ["ready"], "to_state": "used",
                                                   "check": chk("intellect", "very_hard", TG["holy"]),
                                                   "ops": [{"op": "set_flag", "flag": "story.tower_heart_broken"}]}],
          "Сюжетный объект кампании: разрушить (интеллект, очень сложная, святыни дают бонус).", bound=True)
    story("tower_throne", "Трон Чёрной башни", [{"action": "use", "from_states": ["ready"], "to_state": "used",
                                                 "ops": [{"op": "set_flag", "flag": "story.throne_claimed"}]}],
          "Сюжетный объект кампании: занять трон — флаг story.throne_claimed.", bound=True)
    story("tower_seal", "Печать Хозяина башни", [{"action": "take", "from_states": ["ready"], "to_state": "used",
                                                  "ops": [{"op": "set_flag", "flag": "story.seal_taken"}]}],
          "Сюжетная переносимая печать кампании. Взять: флаг story.seal_taken.", bound=True, portable=True)

    # ---------------------------------------------------------------- environment
    def env(var, name, inter, desc, states=("ready", "used"), icon=None, blocks=None):
        body = {"blocks_movement": blocks} if blocks else {}
        W[("env", var)] = reg.add("world_object", "env", var, name, subtype="environment", states=list(states),
                                  initial_state=states[0], interactions=inter, description=desc,
                                  media={"icon": icon} if icon else {}, **body)

    once = lambda action, ops, check=None: [dict({"action": action, "from_states": ["ready"], "to_state": "used", "ops": ops},  # noqa: E731
                                                  **({"check": check} if check else {}))]
    env("campfire", "Костёр", once("use", [{"op": "heal", "amount": 2, "target": "party"}]),
        "Погреться: вся партия восстанавливает 2 ОЗ. Один раз, потом угли.", icon="object.campfire")
    env("well", "Колодец", once("use", [{"op": "apply_effect", "effect": E[("cleanse", "purify")], "target": "self"}]),
        "Напиться чистой воды: снимает яд, кровотечение, горение и недуг. Один раз.")
    env("fountain", "Чистый фонтан", once("use", [{"op": "apply_effect", "effect": E[("cleanse", "clarity")], "target": "self"}]),
        "Умыться: снимает ослепление и помутнение. Один раз.")
    env("spring", "Целебный ключ", once("use", [{"op": "heal", "amount": 4, "target": "self"}]),
        "Испить: восстановить 4 ОЗ. Один раз.")
    env("herb_bush", "Куст целебной травы", once("take", [{"op": "give_item", "item": cons[("herb", "healing")]}]),
        "Сорвать: Целебная трава в инвентарь. Один раз.", icon="object.plants")
    env("mushrooms", "Грибная поляна", once("take", [{"op": "give_item", "item": cons[("herb", "mushroom")], "count": 2}]),
        "Собрать: 2 Сомнительных гриба (рискованная еда). Один раз.")
    env("sconce", "Настенный факел", once("take", [{"op": "give_item", "item": tools[("light", "torch")]}]),
        "Снять со стены: Факел в инвентарь.", icon="icon.item.torch")
    env("crystal_vein", "Хрустальная жила", once("search", [{"op": "give_item", "item": items[("material", "crystal")]}],
                                                 chk("strength", "normal", TG["dig"])),
        "Выбить (сила, обычная, кирка даёт бонус): Друза горного хрусталя.")
    env("beehive", "Дикий улей", once("take", [{"op": "give_item", "item": items[("material", "wax")]},
                                               {"op": "damage", "amount": 1, "target": "self"}]),
        "Забрать воск: Брусок пчелиного воска, но пчёлы жалят (1 урона).")
    env("old_hearth", "Старое кострище", once("search", [{"op": "give_item", "group": FG["supplies"]}], chk("luck", "easy", TG["light"])),
        "Порыться в золе (удача, лёгкая): что-то из припасов.")
    env("haystack", "Стог сена", once("search", [{"op": "give_item", "group": FG["household"]}], chk("luck", "easy")),
        "Пошарить в сене (удача, лёгкая): что-то из домашнего скарба.")
    env("mossy_stone", "Мшистый камень", once("search", [{"op": "give_item", "group": FG["treasure"]}], chk("luck", "hard", TG["dig"])),
        "Под камнем может быть тайник (удача, сложная): что-то из сокровищ.")
    env("thick_brush", "Густой кустарник", [], "Окружение: не преграждает путь, укрытие только визуальное (без механики).",
        states=("default",))
    reg.records[W[("env", "thick_brush")]]["status"] = "research_candidate"
    reg.reasons[W[("env", "thick_brush")]] = "укрытие/видимость не поддерживаются движком; объект только декоративный"
    W["_groups"] = {"open": OG, "fill": FG, "reward": RG, "tool": TG}
    W["_keys"] = key_ids
    return W
