"""Themed trainer teams for R4's TRAINERS setting: emits data/randomizer/rosters.asm.

Each encounter lists the map/class/party fights it covers and its options. A
game with TRAINERS on picks one option per encounter from the seed (stream 8,
keyed by the encounter's id), so the same fight always fields the same team.

An option gives a species per party slot, or KEEP for the original, and may
author four moves for a slot. Levels, palette flags and party size stay the
party's own. In a party with a custom moveset ($FD), a slot that keeps its
species keeps its custom moves; a changed slot keeps the moves the game gave
the new species, unless the option authors them. The rival's and Oak's starter
slots stay with STARTERS: an option leaves them as KEEP, and the ROM passes over
any option that already fields the species the starter has become.

Ids key the random stream: never renumber them.
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/randomizer/rosters.asm"
PARTIES = ROOT / "data/trainers/parties.asm"
KEEP = None

# theme: the default type the team is built on; rule: "all" (every slot, the
# default) or "core" (the ace and at least three slots, the rest support).
# starter: whose starter sits in the party, "rival" or "oak" (his remaining ball)
ENCOUNTERS = [
    {"id": 1, "name": "Pewter Gym trainer", "theme": "ROCK",
     "keys": [("PEWTER_GYM", "JR_TRAINER_M", 1)],
     # Rock at 11 hits Charmander about as hard as the original Sandshrew;
     # no Onix, so no pair repeats one of Brock's
     "options": [("GEODUDE", "RHYHORN"), ("OMANYTE", "GEODUDE"), ("RHYHORN", "OMANYTE")]},
    {"id": 2, "name": "Brock", "theme": "ROCK",
     "keys": [("PEWTER_GYM", "BROCK", 1)],
     # Onix stays the ace: every other Rock ace at 14 takes most of a level-13
     # Charmander's HP per hit; the lead varies
     "options": [("GEODUDE", "ONIX"), ("KABUTO", "ONIX"), ("RHYHORN", "ONIX"), ("OMANYTE", "ONIX")]},
    {"id": 3, "name": "Lance", "theme": "DRAGON", "rule": "core",
     "keys": [("LANCES_ROOM", "LANCE", 1)],
     # four Dragon types (all the ordinary ones fit for level 66 up) and
     # Dragonite as ace
     "options": [
         {"slots": (KEEP, KEEP, KEEP, "VICTREEBEL", KEEP, KEEP),
          "moves": {3: ("RAZOR_LEAF", "DRAGON_RAGE", "SLEEP_POWDER", "SLAM")}},
         {"slots": ("VICTREEBEL", "SEADRA", "CHARIZARD", "DRAGONAIR", "GYARADOS", KEEP),
          "moves": {0: ("RAZOR_LEAF", "DRAGON_RAGE", "SLEEP_POWDER", "SLAM")}},
         {"slots": ("AERODACTYL", "VICTREEBEL", "DRAGONAIR", "SEADRA", "CHARIZARD", KEEP),
          "moves": {1: ("RAZOR_LEAF", "DRAGON_RAGE", "SLEEP_POWDER", "SLAM")}},
     ]},
    {"id": 4, "name": "Champion", "theme": None, "starter": "rival",
     "keys": [("CHAMPIONS_ROOM", "RIVAL3", 1), ("CHAMPIONS_ROOM", "RIVAL3", 2),
              ("CHAMPIONS_ROOM", "RIVAL3", 3)],
     # his bird and his starter stay; four supporting sets, shared by all three
     "options": [
         (KEEP, "ALAKAZAM", "RHYDON", "EXEGGUTOR", "SNORLAX", KEEP),
         (KEEP, "ALAKAZAM", "RHYDON", "TAUROS", "GENGAR", KEEP),
         (KEEP, "ALAKAZAM", "KINGLER", "RHYDON", "GYARADOS", KEEP),
         (KEEP, "JOLTEON", "MACHAMP", "LAPRAS", "ARCANINE", KEEP),
         (KEEP, "STARMIE", "NIDOKING", "GENGAR", "TAUROS", KEEP),
     ]},
]
STARTER_KINDS = {None: 0, "rival": 1, "oak": 2}


def option(o):
    return o if isinstance(o, dict) else {"slots": tuple(o), "moves": {}}


def parse_parties():
    """(class, party number) -> (first byte, [(level text, species)]), from parties.asm."""
    text = PARTIES.read_text()
    labels = re.findall(r"^\tdw (\w+)$", text.split("TrainerDataPointers:")[1].split("\n\n")[0], re.M)
    classes = re.findall(r"trainer_const (\w+)",
                         (ROOT / "constants/trainer_constants.asm").read_text())[1:]
    blocks = dict(re.findall(r"^(\w+Data):\n(.*?)(?=^\w+Data:|\Z)", text, re.M | re.S))
    parties = {}
    for cls, label in zip(classes, labels):
        for number, line in enumerate(re.findall(r"^\tdb ([^;\n]*)", blocks[label], re.M), 1):
            items = [i.strip() for i in line.split(",") if i.strip()]
            if items[-1] == "0":
                items = items[:-1]
            if items[0] in ("$FF", "$FE", "$FD"):
                body = items[2:] if items[0] == "$FD" else items[1:]
                # a level as written: it may be a constant, or carry "+ 128"
                mons = list(zip(body[::2], body[1::2]))
            else:
                mons = [(items[0], sp) for sp in items[1:]]
            parties[(cls, number)] = (items[0], mons)
    return parties


def check():
    """Problems with ENCOUNTERS, as strings; empty when all is well."""
    import sys
    sys.path.insert(0, str(ROOT / "tools"))
    import generate_species_pool as gen
    files = gen.parse_base_stat_files()
    types = gen.parse_species_types(files)
    moves = gen.parse_moves()
    parties = parse_parties()
    problems, ids, keys = [], set(), set()
    for enc in ENCOUNTERS:
        where = f"{enc['name']} (id {enc['id']})"
        if enc["id"] in ids or not 0 < enc["id"] < 256:
            problems.append(f"{where}: id reused or out of range")
        ids.add(enc["id"])
        if not enc["options"]:
            problems.append(f"{where}: no options")
        for k in enc["keys"]:
            if k in keys:
                problems.append(f"{where}: {k} is in two encounters")
            keys.add(k)
            if k[1:] not in parties:
                problems.append(f"{where}: no party {k[1]} {k[2]}")
                continue
            form, party = parties[k[1:]]
            for n, o in enumerate(map(option, enc["options"]), 1):
                slots = o["slots"]
                if len(slots) != len(party):
                    problems.append(f"{where} option {n}: {len(slots)} slots for {k}'s {len(party)}")
                    continue
                final = [sp or orig for sp, (_, orig) in zip(slots, party)]
                for sp in slots:
                    if sp is not None and sp not in types:
                        problems.append(f"{where} option {n}: {sp} is no ordinary species")
                theme = enc.get("theme")
                typed = [theme in types.get(sp, ()) for sp in final]
                if theme and enc.get("rule", "all") == "all" and not all(typed):
                    problems.append(f"{where} option {n}: not all {theme} in {k}: {final}")
                if theme and enc.get("rule") == "core" and not (typed[-1] and sum(typed) >= 3):
                    problems.append(f"{where} option {n}: no {theme} ace and three {theme} "
                                    f"slots in {k}: {final}")
                if len(set(final)) != len(final):
                    problems.append(f"{where} option {n}: a species twice in {k}: {final}")
                if o["moves"] and form != "$FD":
                    # RandoRestoreKeptMoves writes them, in the custom moveset pass
                    problems.append(f"{where} option {n}: authored moves need a $FD party")
                for slot, ms in o["moves"].items():
                    if len(ms) != 4 or any(m not in moves for m in ms) or slots[slot] is None:
                        problems.append(f"{where} option {n}: bad moves for slot {slot + 1}")
    return problems


def emit():
    problems = check()
    if problems:
        raise SystemExit("rosters:\n  " + "\n  ".join(problems))
    lines = [
        "; Generated by tools/generate_species_pool.py from tools/randogen/rosters.py",
        "; -- do not edit by hand. Themed teams for TRAINERS: see RandoSelectRoster.",
        "",
        "; map, class, party number, encounter id; $FF ends the list",
        "RandoRosterKeys:",
    ]
    for enc in ENCOUNTERS:
        for m, cls, party in enc["keys"]:
            lines.append(f"\tdb {m}, {cls}, {party}, {enc['id']}")
    lines += ["\tdb $FF", "",
              "; by encounter id: its options and whose starter it holds (1 rival, 2 Oak)",
              "RandoRosterEncounters:", "\ttable_width 3"]
    by_id = {enc["id"]: enc for enc in ENCOUNTERS}
    for i in range(max(by_id) + 1):
        enc = by_id.get(i)
        lines.append(f"\tdw RandoRosterOptions{i}\n\tdb {STARTER_KINDS[enc.get('starter')]} ; {enc['name']}"
                     if enc else "\tdw 0\n\tdb 0")
    lines += [f"\tassert_table_length {max(by_id) + 1}",
              f"DEF RANDO_NUM_ROSTER_ENCOUNTERS EQU {max(by_id) + 1}", ""]
    for enc in ENCOUNTERS:
        lines += [f"RandoRosterOptions{enc['id']}: ; {enc['name']}",
                  f"\tdb {len(enc['options'])}"]
        lines += [f"\tdw RandoRoster{enc['id']}_{n}" for n in range(len(enc["options"]))]
    lines += ["",
              "; a lineup: slot count, a species per slot (0 keeps the party's own), a",
              "; mask of slots with authored moves, then four moves for each of those"]
    for enc in ENCOUNTERS:
        for n, o in enumerate(map(option, enc["options"])):
            mask = sum(1 << s for s in o["moves"])
            lines += [f"RandoRoster{enc['id']}_{n}:",
                      f"\tdb {len(o['slots'])}, " + ", ".join(sp or "0" for sp in o["slots"]),
                      f"\tdb %{mask:06b}"]
            lines += [f"\tdb {', '.join(o['moves'][s])}" for s in sorted(o["moves"])]
    lines.append("")
    return "\n".join(lines)
