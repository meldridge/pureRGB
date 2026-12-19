"""Themed trainer teams for R4's TRAINERS setting: emits data/randomizer/rosters.asm.

Each encounter lists the map/class/party fights it covers and its options. A
game with TRAINERS on picks one option per encounter from the seed (stream 8,
keyed by the encounter's id), so the same fight always fields the same team.

An option gives a species per party slot, or KEEP for the original. Levels,
palette flags and party size stay the party's own. A changed slot gets the
moves the game gives its species at that level; an option authors four moves
for a slot only where those are clearly poor. In a party with a custom
moveset ($FD), a slot that keeps its species keeps its custom moves. The
rival's and Oak's starter slots stay with STARTERS: an option leaves them as
KEEP, and the ROM passes over any option that already fields the species the
starter has become.

Each key records the party as reviewed, so an upstream change to it (a
renumbered trainer, a new slot, other levels) stops the build until someone
looks at the lineups again. Ids key the random stream: never renumber them.
"""
import re
import sys
from collections import namedtuple
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/randomizer/rosters.asm"
PARTIES = ROOT / "data/trainers/parties.asm"
SPECIAL_MOVES = ROOT / "data/trainers/special_moves.asm"
KEEP = None
PARTY_LENGTH = 6

# theme: the default type the team is built on; rule: "all" (every slot, the
# default) or "core" (the ace and at least three slots, the rest support).
# leader: the wGymLeaderNo its script sets, if any (LoneMoves 1-8).
# starter: whose starter sits in the party, "rival" or "oak" (his remaining ball).
# keys: map, class, party number, and the party as reviewed.
# An option is a tuple of slots, or {"slots": ..., "moves": {slot: four moves}},
# with "unlearnable": a reason, if authored moves aren't all learnable.
ENCOUNTERS = [
    {"id": 1, "name": "Pewter Gym trainer", "theme": "ROCK",
     "keys": [("PEWTER_GYM", "JR_TRAINER_M", 1, "11, DIGLETT, SANDSHREW")],
     # Rock at 11 hits Charmander about as hard as the original Sandshrew;
     # no Onix, so no pair repeats one of Brock's
     "options": [("GEODUDE", "RHYHORN"), ("OMANYTE", "GEODUDE"), ("RHYHORN", "OMANYTE")]},
    {"id": 2, "name": "Brock", "theme": "ROCK", "leader": 1,
     "keys": [("PEWTER_GYM", "BROCK", 1, "$FF, 12, GEODUDE, 14, ONIX")],
     # Onix stays the ace: every other Rock ace at 14 takes most of a level-13
     # Charmander's HP per hit; the lead varies, harder than Geodude by design
     "options": [("GEODUDE", "ONIX"), ("KABUTO", "ONIX"), ("RHYHORN", "ONIX"), ("OMANYTE", "ONIX")]},
    {"id": 3, "name": "Lance", "theme": "DRAGON", "rule": "core", "leader": 12,
     "keys": [("LANCES_ROOM", "LANCE", 1,
               "$FD, ELITE_FOUR_LANCE_MOVESET, 66, GYARADOS, 66, DRAGONAIR, 67, SEADRA, "
               "68 + 128, DRAGONITE, 67, AERODACTYL, 69, DRAGONITE")],
     # four Dragon types (all the ordinary ones fit for level 66 up) and
     # Dragonite as ace. Victreebel's own moves carry Egg Bomb, a Dragon move
     # in PureRGB, so it needs no authored set
     "options": [
         (KEEP, KEEP, KEEP, "VICTREEBEL", KEEP, KEEP),
         ("VICTREEBEL", "SEADRA", "CHARIZARD", "DRAGONAIR", "GYARADOS", KEEP),
         ("AERODACTYL", "VICTREEBEL", "DRAGONAIR", "SEADRA", "CHARIZARD", KEEP),
     ]},
    {"id": 4, "name": "Champion", "theme": None, "starter": "rival",
     "keys": [("CHAMPIONS_ROOM", "RIVAL3", 1,
               "$FD, ELITE_FOUR_RIVAL1_MOVESET, 69, ARTICUNO, 68, ALAKAZAM, 68, RHYDON, "
               "68, EXEGGUTOR, 69, SNORLAX, 72, CHARIZARD"),
              ("CHAMPIONS_ROOM", "RIVAL3", 2,
               "$FD, ELITE_FOUR_RIVAL2_MOVESET, 69, MOLTRES, 68, ALAKAZAM, 68, RHYDON, "
               "68, TAUROS, 69, GENGAR, 72, BLASTOISE"),
              ("CHAMPIONS_ROOM", "RIVAL3", 3,
               "$FD, ELITE_FOUR_RIVAL3_MOVESET, 69, ZAPDOS, 68, ALAKAZAM, 68, KINGLER, "
               "68, RHYDON, 69, GYARADOS, 72, VENUSAUR")],
     # his bird and his starter stay; five supporting sets, shared by all three
     "options": [
         (KEEP, "ALAKAZAM", "RHYDON", "EXEGGUTOR", "SNORLAX", KEEP),
         (KEEP, "ALAKAZAM", "RHYDON", "TAUROS", "GENGAR", KEEP),
         (KEEP, "ALAKAZAM", "KINGLER", "RHYDON", "GYARADOS", KEEP),
         (KEEP, "JOLTEON", "MACHAMP", "LAPRAS", "ARCANINE", KEEP),
         (KEEP, "STARMIE", "NIDOKING", "GENGAR", "TAUROS", KEEP),
     ]},
]
STARTER_KINDS = {None: 0, "rival": 1, "oak": 2}
# R3 leaves custom moveset parties alone; only these may take a themed lineup
CUSTOM_PARTY_KEYS = {("LANCES_ROOM", "LANCE", 1)} | {("CHAMPIONS_ROOM", "RIVAL3", n) for n in (1, 2, 3)}

Party = namedtuple("Party", "items form moveset mons")  # mons: [(level or None, species)]


def option(o):
    return o if isinstance(o, dict) else {"slots": tuple(o), "moves": {}}


def parse_parties(text=None):
    """(class, party number) -> Party, from parties.asm."""
    text = PARTIES.read_text() if text is None else text
    labels = re.findall(r"^\tdw (\w+)$", text.split("TrainerDataPointers:")[1].split("\n\n")[0], re.M)
    classes = re.findall(r"trainer_const (\w+)",
                         (ROOT / "constants/trainer_constants.asm").read_text())[1:]
    blocks = dict(re.findall(r"^(\w+Data):\n(.*?)(?=^\w+Data:|\Z)", text, re.M | re.S))

    def level(text):  # a constant gives None; "+ 128" is the alternate palette flag
        try:
            return int(text.split("+")[0])
        except ValueError:
            return None

    parties = {}
    for cls, label in zip(classes, labels):
        for number, line in enumerate(re.findall(r"^\tdb ([^;\n]*)", blocks[label], re.M), 1):
            items = [" ".join(i.split()) for i in line.split(",") if i.strip()]
            if items[-1] == "0":
                items = items[:-1]
            form, moveset = items[0], None
            if form in ("$FF", "$FE", "$FD"):
                body = items[1:]
                if form == "$FD":
                    moveset, body = body[0], body[1:]
                mons = [(level(lv), sp) for lv, sp in zip(body[::2], body[1::2])]
            else:
                form = "level"
                mons = [(level(items[0]), sp) for sp in items[1:]]
            parties[(cls, number)] = Party(", ".join(items), form, moveset, mons)
    return parties


def parse_special_moves(text=None):
    """(LoneMoves [(slot, move index, move)] by leader 1-8, TeamMoves {class: move})."""
    text = SPECIAL_MOVES.read_text() if text is None else text
    lone_text, team_text = text.split("TeamMoves:")
    lone = [(int(s), int(i), m) for s, i, m in
            re.findall(r"^\tdb (\d+), (\d+), (\w+)", lone_text.split("LoneMoves:")[1], re.M)]
    team = dict(re.findall(r"^\tdb (\w+),\s*(\w+)", team_text, re.M))
    return lone, team


def map_sources(overrides=None):
    """Lower-case map name without underscores -> (objects text, script text)."""
    sources = {}
    for path in (ROOT / "data/maps/objects").glob("*.asm"):
        script = ROOT / "scripts" / path.name
        sources[path.stem.lower()] = (path.read_text(), script.read_text() if script.exists() else "")
    sources.update(overrides or {})
    return sources


def map_trainers(objects):
    return {(c, int(n)) for c, n in re.findall(r"OPP_(\w+),\s*(\d+)", objects)}


def check(encounters=None, parties_text=None, objects=None):
    """Problems with the encounters, as strings naming the encounter, option
    and slot; empty when all is well. The arguments stand in for the sources,
    for tests: objects maps a lower-case map name to (objects, script) text."""
    sys.path.insert(0, str(ROOT / "tools"))
    import generate_species_pool as gen
    from randogen.rosters_survey import moves_at
    encounters = ENCOUNTERS if encounters is None else encounters
    files = gen.parse_base_stat_files()
    types = gen.parse_species_types(files)
    moves = gen.parse_moves()
    level1 = gen.parse_level1_moves(files)
    learnsets = gen.parse_learnsets()
    tmhm = {}
    for path in files.values():
        text = path.read_text()
        tmhm[re.search(r"db\s+DEX_(\w+)", text).group(1)] = gen.parse_tmhm_moves(text)
    parties = parse_parties(parties_text)
    lone, team = parse_special_moves()
    maps = map_sources(objects)

    def learnset(sp):
        return learnsets.get(sp, learnsets.get(sp.replace("_", ""), []))

    def learnable(sp):
        return set(level1.get(sp, [])) | {m for _, m in learnset(sp)} | tmhm.get(sp, set())

    problems, ids, keys = [], set(), set()
    for enc in encounters:
        where = f"{enc['name']} (id {enc['id']})"
        if enc["id"] in ids or not 0 < enc["id"] < 256:
            problems.append(f"{where}: id reused or out of 1-255")
        ids.add(enc["id"])
        if not 0 < len(enc["options"]) < 256:
            problems.append(f"{where}: {len(enc['options'])} options, not 1-255")
        for m, cls, number, reviewed in enc["keys"]:
            k = (m, cls, number)
            fight = f"{where} {m} {cls} {number}"
            if k in keys:
                problems.append(f"{fight}: in two encounters")
            keys.add(k)
            source = maps.get(m.replace("_", "").lower())
            if source is None:
                problems.append(f"{fight}: no map {m}")
            elif (cls, number) not in map_trainers(source[0]) and f"OPP_{cls}" not in source[1]:
                problems.append(f"{fight}: the map has no such trainer")
            party = parties.get((cls, number))
            if party is None:
                problems.append(f"{fight}: no such party")
                continue
            if party.items != reviewed:
                problems.append(f"{fight}: the party is now '{party.items}', reviewed as "
                                f"'{reviewed}': review its lineups and update the key")
                continue
            if party.form == "$FD" and k not in CUSTOM_PARTY_KEYS:
                problems.append(f"{fight}: a custom moveset party, outside CUSTOM_PARTY_KEYS")
            # the move writes ReadTrainer makes after the party is built
            writes = {}
            leader = enc.get("leader", 0)
            if party.form in ("$FF", "$FE"):
                if 1 <= leader <= len(lone):
                    slot, index, move = lone[leader - 1]
                    if slot >= len(party.mons):
                        problems.append(f"{fight}: LoneMoves writes slot {slot + 1} of {len(party.mons)}")
                    writes[slot] = (index, move)
                elif cls in team:
                    if len(party.mons) != PARTY_LENGTH:
                        problems.append(f"{fight}: TeamMoves writes slot 6 of {len(party.mons)}")
                    writes[PARTY_LENGTH - 1] = (1, team[cls])
            for n, o in enumerate(map(option, enc["options"]), 1):
                slots = o["slots"]
                if len(slots) != len(party.mons):
                    problems.append(f"{fight} option {n}: {len(slots)} slots for {len(party.mons)}")
                    continue
                final = [sp or orig for sp, (_, orig) in zip(slots, party.mons)]
                theme = enc.get("theme")
                typed = [theme in types.get(sp, ()) for sp in final]
                if theme and enc.get("rule", "all") == "all" and not all(typed):
                    problems.append(f"{fight} option {n}: not all {theme}: {final}")
                if theme and enc.get("rule") == "core" and not (typed[-1] and sum(typed) >= 3):
                    problems.append(f"{fight} option {n}: no {theme} ace and three {theme} slots: {final}")
                if len(set(final)) != len(final):
                    problems.append(f"{fight} option {n}: a species twice: {final}")
                if o["moves"] and party.form != "$FD":
                    # RandoRestoreKeptMoves writes them, in the custom moveset pass
                    problems.append(f"{fight} option {n}: authored moves need a $FD party")
                for s, sp in enumerate(slots):
                    at = f"{fight} option {n} slot {s + 1}"
                    if sp is None:
                        if s in o["moves"]:
                            problems.append(f"{at}: authored moves on a kept slot")
                        continue
                    if sp not in types:
                        problems.append(f"{at}: {sp} is no ordinary species")
                        continue
                    if s in o["moves"]:
                        got = list(o["moves"][s])
                        named = [x for x in got if x != "NO_MOVE"]
                        if (len(got) != 4 or not named or got[:len(named)] != named
                                or any(x not in moves for x in named)):
                            problems.append(f"{at}: authored moves must be 1-4 known moves, "
                                            f"then NO_MOVE: {got}")
                            continue
                        if not set(named) <= learnable(sp) and not o.get("unlearnable"):
                            problems.append(f"{at}: {sp} can't learn {sorted(set(named) - learnable(sp))}")
                    else:
                        lv = party.mons[s][0]
                        if lv is None:
                            problems.append(f"{at}: a level the generator can't read")
                            continue
                        got = moves_at(level1.get(sp, []), learnset(sp), lv)
                        got += ["NO_MOVE"] * (4 - len(got))
                    if s in writes:
                        index, move = writes[s]
                        got[index] = move
                    if not any(moves.get(x, (0,))[0] > 0 for x in got):
                        problems.append(f"{at}: {sp} has no damaging move: {got}")
    # a Gym with any themed fight must theme all of them
    for m in {k[0] for k in keys if k[0].endswith("_GYM")}:
        source = maps.get(m.replace("_", "").lower())
        missing = sorted(t for t in map_trainers(source[0]) if (m, *t) not in keys) if source else []
        if missing:
            problems.append(f"{m}: trainers with no encounter: {missing}")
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
        for m, cls, party, _ in enc["keys"]:
            lines.append(f"\tdb {m}, {cls}, {party}, {enc['id']}")
    lines.append("\tdb $FF")

    def lineup(o):
        mask = sum(1 << s for s in o["moves"])
        return ((f"\tdb {len(o['slots'])}, " + ", ".join(sp or "0" for sp in o["slots"]),
                 f"\tdb %{mask:06b}")
                + tuple(f"\tdb {', '.join(o['moves'][s])}" for s in sorted(o["moves"])))

    # identical lineups and option lists are emitted once
    lineups, lineup_lines = {}, []
    for enc in ENCOUNTERS:
        for body in map(lineup, map(option, enc["options"])):
            if body not in lineups:
                lineups[body] = f"RandoRosterLineup{len(lineups)}"
                lineup_lines += [f"{lineups[body]}: ; {enc['name']}", *body]
    lists, list_lines, list_of = {}, [], {}
    for enc in ENCOUNTERS:
        labels = tuple(lineups[lineup(option(o))] for o in enc["options"])
        if labels not in lists:
            lists[labels] = f"RandoRosterOptions{enc['id']}"
            list_lines += [f"{lists[labels]}: ; {enc['name']}", f"\tdb {len(labels)}"]
            list_lines += [f"\tdw {label}" for label in labels]
        list_of[enc["id"]] = lists[labels]

    by_id = {enc["id"]: enc for enc in ENCOUNTERS}
    lines += ["", "; by encounter id: its options and whose starter it holds (1 rival, 2 Oak)",
              "RandoRosterEncounters:", "\ttable_width 3"]
    for i in range(max(by_id) + 1):
        enc = by_id.get(i)
        lines.append(f"\tdw {list_of[i]}\n\tdb {STARTER_KINDS[enc.get('starter')]} ; {enc['name']}"
                     if enc else "\tdw 0\n\tdb 0")
    lines += [f"\tassert_table_length {max(by_id) + 1}", ""] + list_lines
    lines += ["",
              "; a lineup: slot count, a species per slot (0 keeps the party's own), a",
              "; mask of slots with authored moves, then four moves for each of those"]
    lines += lineup_lines + [""]
    return "\n".join(lines)
