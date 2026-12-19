#!/usr/bin/env python3
"""Generate data/randomizer/species_pool.asm.

The randomizer shuffles internal species indices, but not every index is a real
Pokemon: pureRGB adds variants (HARDENED_ONIX, ARMORED_MEWTWO, the spirits, ...)
plus MissingNo and the sprite-only fossil pseudo-mons. Shuffling those in would
spawn MissingNo and corrupt saves.

Rather than hand-maintaining a blocklist, we exploit the fact that every variant
aliases onto the dex number of the species it is a variant of. So for each dex
number we keep exactly one internal index -- the one whose constant name matches
the dex constant name -- and drop the rest. NO_MON and DEX_MISSINGNO are dropped
outright.

The surviving pool is sorted by base-stat total, and each entry records the range
of positions it may be exchanged with, so the runtime shuffle keeps replacements
roughly power-matched.

Starters are not shuffled. They come from a fixed list of sets, mostly generated
here as type cycles -- A beats B beats C beats A -- plus a few hand-written ones.
"""

import argparse
import binascii
import difflib
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# Replacements must be within this fraction of the original's base stat total,
# measured against the smaller of the two so the relation is symmetric.
BST_TOLERANCE = 0.10

# The tolerance is proportional, so at the ends of the range it reaches very few
# species: unwidened, the five weakest only ever swap among each other, which
# reads as the randomizer having done nothing. Widening applies only where the
# tolerance falls short of this, leaving the middle of the pool untouched.
MIN_WINDOW = 16

# Dex numbers the Universal Pokemon Randomizer treats as legendary. Kept out of
# the pool entirely, so they are never handed out and never replaced.
LEGENDARY_DEX = {144, 145, 146, 150, 151}

CONSTANTS = ROOT / "constants/pokemon_constants.asm"
DEX_ORDER = ROOT / "data/pokemon/dex_order.asm"
BASE_STATS = ROOT / "data/pokemon/base_stats.asm"
EVOS_MOVES = ROOT / "data/pokemon/evos_moves.asm"
TYPE_MATCHUPS = ROOT / "data/types/type_matchups.asm"
MOVES = ROOT / "data/moves/moves.asm"
OUT = ROOT / "data/randomizer/species_pool.asm"
OUT_CONSTANTS = ROOT / "constants/randomizer_constants.asm"

# How many starter sets to emit, hand-written ones included.
TOTAL_STARTER_SETS = 151

# Allowed as starters despite being evolutions.
EEVEELUTIONS = {"FLAREON", "VAPOREON", "JOLTEON"}

# Transform is all it ever knows, so it cannot function as a sole starter.
UNPLAYABLE_STARTERS = {"DITTO"}

# Oak's Lab hands starters out at this level.
STARTER_LEVEL = 5

# Every line must end at least this strong. Butterfree, the weakest final stage
# among the starters, has 357.
MIN_STARTER_FINAL_BST = 350

# Themes, exempt from the cycle rule but not from the starter checks.
STARTER_SET_PIECES = [
    ("Eeveelutions", ("FLAREON", "VAPOREON", "JOLTEON")),
    ("Vanilla", ("CHARMANDER", "SQUIRTLE", "BULBASAUR")),
    ("Team Rocket", ("EKANS", "KOFFING", "MEOWTH")),
    ("Fossils", ("OMANYTE", "KABUTO", "AERODACTYL")),
    ("Titans", ("LAPRAS", "SNORLAX", "AERODACTYL")),
    ("Hard mode", ("MAGIKARP", "CATERPIE", "WEEDLE")),
]

EFFECTIVENESS = {
    "SUPER_EFFECTIVE": 2.0,
    "NOT_VERY_EFFECTIVE": 0.5,
    "NO_EFFECT": 0.0,
}


def parse_species_constants():
    """Internal index -> species constant name, from the const_def list."""
    names = {}
    index = None
    for line in CONSTANTS.read_text().splitlines():
        line = line.split(";")[0].strip()
        if line.startswith("const_def"):
            index = 0
            continue
        if index is None:
            continue
        m = re.match(r"^const\s+([A-Z0-9_]+)$", line)
        if m:
            names[index] = m.group(1)
            index += 1
            continue
        m = re.match(r"^const_skip\s*(\d*)$", line)
        if m:
            index += int(m.group(1) or 1)
            continue
        if line.startswith("DEF NUM_POKEMON_INDEXES"):
            break
    return names


def parse_dex_order():
    """Internal index -> DEX_ constant name (index 1 is the first db).

    Unused internal indices are written as a bare `db 0` rather than
    `db DEX_MISSINGNO`, and they still occupy a slot -- skipping them would
    shift every index after them.
    """
    order = {}
    index = 1
    for line in DEX_ORDER.read_text().splitlines():
        line = line.split(";")[0].strip()
        m = re.match(r"^db\s+(DEX_[A-Z0-9_]+|0)$", line)
        if m:
            value = m.group(1)
            order[index] = "DEX_MISSINGNO" if value == "0" else value
            index += 1
    return order


def parse_base_stat_files():
    """Dex number -> base stats file path, from the dex-ordered INCLUDE list.

    Only the includes before NonDexMonsBaseStats are dex-ordered; the ones after
    it are the pureRGB specials and are indexed separately.
    """
    files = {}
    dex = 1
    for line in BASE_STATS.read_text().splitlines():
        if "NonDexMonsBaseStats" in line:
            break
        m = re.match(r'^INCLUDE\s+"(.*base_stats/.*\.asm)"', line.strip())
        if m:
            files[dex] = ROOT / m.group(1)
            dex += 1
    return files


WILD_MAPS = ROOT / "data/wild/maps"
GOOD_ROD = ROOT / "data/wild/good_rod.asm"
SUPER_ROD = ROOT / "data/wild/super_rod.asm"
ITEM_EFFECTS = ROOT / "engine/items/item_effects.asm"

# Special locations rather than ordinary sources: the wild shuffle leaves their
# species out of its pool, so the ordinary wild species stay exactly the set the
# game already offers.
SPECIAL_WILD_MAPS = {"BillsGarden", "CinnabarVolcano"}

# Land encounters certain to be reachable before the first Cut tree.
CUT_GATE_MAPS = [
    "Route1", "Route2", "Route3", "Route4", "Route5", "Route6",
    "Route22", "Route24", "Route25", "ViridianForest",
    "MtMoon1F", "MtMoonB1F", "MtMoonB2F",
]
# Added before Surf or Strength is needed. Leaving reachable sources out only
# weakens the bound, so the lists stay short of everything reachable.
SURF_GATE_MAPS = CUT_GATE_MAPS + [
    "Route7", "Route8", "Route9", "Route10", "Route11",
    "RockTunnel1F", "RockTunnelB1F", "DiglettsCave",
]
# Land encounters each in-game trade may ask for, in TradeMons order, by the
# map the trader stands in. tools/check_reachability.py proves the player can
# walk from the trader to each of them and back at the trader's story state.
# Kept to nearby routes; left out although reachable: Route 17 (it needs the
# bike), the Safari Zone, and the Mansion basement (behind its switches).
MANSION = ["PokemonMansion1F", "PokemonMansion2F", "PokemonMansion3F"]
TRADE_REQUEST_SOURCES = [
    ("Route11Gate2F", ["Route11", "Route6", "DiglettsCave"]),
    ("Route2TradeHouse", ["DiglettsCave", "Route11", "Route6"]),
    ("CeruleanRocketHouseB1F", ["Route24", "Route25", "Route4", "Route5"]),
    ("CinnabarLabFossilRoom", MANSION),
    ("VermilionTradeHouse", ["Route6", "Route11", "DiglettsCave", "Route5"]),
    ("Route18Gate2F", ["Route18", "Route15", "Route14", "Route13", "Route12"]),
    ("CeruleanTradeHouse", ["Route24", "Route25", "Route4"]),
    ("CinnabarLabTradeRoom", MANSION),
    ("CinnabarLabTradeRoom", MANSION),
    ("UndergroundPathRoute5", ["Route5", "Route6", "Route24", "Route25"]),
]
# A request is never the trade's own reward or one of the seed's starters, so
# each pool needs one more species than those four: WILD is a permutation, so
# it can turn at most one candidate into each. The original requests are kept
# out too where the pool leaves room; tools/test_randomizer.py measures how
# often it doesn't.
TRADE_REQUEST_MIN_POOL = 5
# The Good Rod comes from Vermilion, whose docks fish the ocean table.
SURF_GATE_TABLES = ["GoodRodMonsOcean"]

HM_MOVES = ["CUT", "SURF", "STRENGTH"]
HM_GATES = [
    ("CUT", CUT_GATE_MAPS, []),
    ("SURF", SURF_GATE_MAPS, SURF_GATE_TABLES),
    ("STRENGTH", SURF_GATE_MAPS, SURF_GATE_TABLES),
]


def parse_tmhm_moves(text):
    """Move names passed to the tmhm macro, following its line continuations."""
    moves = set()
    continued = False
    for line in text.splitlines():
        code = line.split(";")[0].strip()
        if not continued:
            if not re.match(r"tmhm\b", code):
                continue
            code = code[len("tmhm"):]
        continued = code.endswith("\\")
        moves |= {m.strip() for m in code.rstrip("\\").split(",") if m.strip()}
        if not continued:
            break
    return moves


def parse_hm_learners(stat_files, names_to_index):
    """Species internal index -> bitmask of which field moves it can learn."""
    learners = {}
    for dex, path in stat_files.items():
        text = path.read_text()
        m = re.search(r"^\s*db\s+(DEX_[A-Z0-9_]+)", text, re.M)
        if not m:
            continue
        species_name = m.group(1)[len("DEX_"):]
        index = names_to_index.get(species_name)
        if index is None:
            continue
        moves = parse_tmhm_moves(text)
        bits = 0
        for i, move in enumerate(HM_MOVES):
            if move in moves:
                bits |= 1 << i
        learners[index] = bits
    return learners


def level_species(line):
    """The species in a `db level, SPECIES` line, or None."""
    m = re.match(r"^db\s+-?\d+\s*,\s*([A-Z][A-Z0-9_]*)$", line.split(";")[0].strip())
    return m.group(1) if m else None


def parse_wild_tables():
    """Species names by encounter table.

    Maps give "<Map>:grass" and "<Map>:water"; the rods give their own labels.
    Debug-only slots name no species and drop out.
    """
    tables = {}
    for path in sorted(WILD_MAPS.glob("*.asm")):
        current = None
        for line in path.read_text().splitlines():
            code = line.split(";")[0].strip()
            if code.startswith("def_grass_wildmons"):
                current = f"{path.stem}:grass"
            elif code.startswith("def_water_wildmons"):
                current = f"{path.stem}:water"
            elif code.startswith(("end_grass_wildmons", "end_water_wildmons")):
                current = None
            elif current and (species := level_species(code)):
                tables.setdefault(current, set()).add(species)
    for path in (GOOD_ROD, SUPER_ROD):
        current = None
        for line in path.read_text().splitlines():
            code = line.split(";")[0].strip()
            if m := re.match(r"^(\w+):", code):
                current = m.group(1)
            elif current and (species := level_species(code)):
                tables.setdefault(current, set()).add(species)
    old_rod = re.search(r"^ItemUseOldRod:(.*?)jp RodResponse", ITEM_EFFECTS.read_text(),
                        re.M | re.S)
    tables["OldRod"] = set(re.findall(r"lb bc, \d+, ([A-Z_]+)", old_rod.group(1)))
    return tables


def ordinary_wild_species(tables):
    """Species in every wild table except the special locations'."""
    return set().union(*(species for name, species in tables.items()
                         if name.split(":")[0] not in SPECIAL_WILD_MAPS))


def gate_sources(tables, maps, extra):
    """Species catchable on the land of these maps and in the extra tables."""
    found = set()
    for name in maps:
        if f"{name}:grass" not in tables:
            raise SystemExit(f"HM gate names {name}, which has no land encounters")
        found |= tables[f"{name}:grass"]
    for name in extra:
        found |= tables[name]
    return found


def max_matching(sources, targets_of):
    """Size of a maximum matching from sources to the targets each may take."""
    owner = {}

    def augment(s, seen):
        for t in targets_of(s):
            if t not in seen:
                seen.add(t)
                if t not in owner or augment(owner[t], seen):
                    owner[t] = s
                    return True
        return False

    return sum(1 for s in sources if augment(s, set()))


def flatten(name):
    """Evos/moves labels drop the underscores that species constants carry."""
    return name.replace("_", "")


def parse_evolutions():
    """Species constant name -> the species it evolves into, or None.

    Only the first evolution is taken, whatever its method: a stone or trade
    evolution is fine for the rival's starter. Records share tails --
    RhyhornEvosMoves falls through into RhydonEvosMoves -- so read from a label
    to the first terminator, ignoring any label lines in between.
    """
    evolves, current = {}, None
    for line in EVOS_MOVES.read_text().splitlines():
        line = line.split(";")[0].strip()
        m = re.match(r"^(\w+)EvosMoves:", line)
        if m:
            current = m.group(1).upper()
            continue
        if current is None:
            continue
        if line.startswith("db EVOLVE"):
            evolves.setdefault(current, line.split(",")[-1].strip())
        elif line == "db 0":
            evolves.setdefault(current, None)
            current = None
    return evolves






def parse_moves():
    """Move constant name -> (power, type)."""
    moves = {}
    for line in MOVES.read_text().splitlines():
        m = re.match(r"^\s*move\s+(\w+)\s*,\s*\w+\s*,\s*(\d+)\s*,\s*(\w+)", line)
        if m:
            moves[m.group(1)] = (int(m.group(2)), m.group(3))
    return moves


def parse_learnsets():
    """Flattened species name -> [(level, move)], the level-up moves.

    Each record lists evolutions to a terminator, then moves to a second one.
    Records share tails the same way parse_evolutions describes.
    """
    learnsets, current, past_evolutions = {}, None, False
    for line in EVOS_MOVES.read_text().splitlines():
        line = line.split(";")[0].strip()
        m = re.match(r"^(\w+)EvosMoves:", line)
        if m:
            if current is None:
                current, past_evolutions = [], False
            learnsets[m.group(1).upper()] = current
            continue
        if current is None:
            continue
        if line == "db 0":
            if past_evolutions:
                current, past_evolutions = None, False
            else:
                past_evolutions = True
            continue
        m = re.match(r"^db\s+(\d+)\s*,\s*(\w+)$", line)
        if past_evolutions and m:
            current.append((int(m.group(1)), m.group(2)))
    return learnsets


def parse_level1_moves(stat_files):
    """Species constant name -> the moves it starts with."""
    moves = {}
    for path in stat_files.values():
        text = path.read_text()
        dex = re.search(r"db\s+(DEX_[A-Z0-9_]+)", text)
        m = re.search(r"^\s*db\s+([^;\n]*);\s*level 1 learnset", text, re.M)
        if dex and m:
            moves[dex.group(1)[len("DEX_"):]] = [
                move.strip() for move in m.group(1).split(",") if move.strip() != "NO_MOVE"]
    return moves


def parse_species_types(stat_files):
    """Species constant name -> its two type constants."""
    types = {}
    for path in stat_files.values():
        text = path.read_text()
        dex = re.search(r"db\s+(DEX_[A-Z0-9_]+)", text)
        ty = re.search(r"db\s+([A-Z_]+)\s*,\s*([A-Z_]+)\s*;\s*type", text)
        if dex and ty:
            types[dex.group(1)[len("DEX_"):]] = (ty.group(1), ty.group(2))
    return types


def parse_type_chart():
    """(attacking type, defending type) -> multiplier, for the listed pairs."""
    chart = {}
    for line in TYPE_MATCHUPS.read_text().splitlines():
        m = re.match(r"\s*db\s+([A-Z_]+)\s*,\s*([A-Z_]+)\s*,\s*([A-Z_]+)", line)
        if m and m.group(3) in EFFECTIVENESS:
            chart[(m.group(1), m.group(2))] = EFFECTIVENESS[m.group(3)]
    return chart


def make_beats(types, chart):
    """A beats B when its better type is super effective on B's full typing.

    Effectiveness multiplies across both of the defender's types, so this cannot
    be decided on single types alone: Grass is 2x on Rock but 0.5x on Flying, so
    a Grass attacker is exactly neutral into Rock/Flying.
    """
    def effectiveness(attacking, defender):
        product = 1.0
        for defending in set(types[defender]):
            product *= chart.get((attacking, defending), 1.0)
        return product

    def beats(a, b):
        return max(effectiveness(t, b) for t in set(types[a])) > 1.0

    return beats


def make_starter_check(types, evolves, stat_files):
    """A function giving what is wrong with a starter set, if anything.

    Each member needs a damaging move by level 5. For every rotation -- the
    player's pick against the rival's, the next one along -- each side must be
    able to hurt the other with those moves: Pikachu with only Thundershock
    can't touch Cubone. And each member's line must end somewhere usable.
    """
    moves, learnsets = parse_moves(), parse_learnsets()
    level1 = parse_level1_moves(stat_files)
    chart = parse_type_chart()
    bst = {}
    for path in stat_files.values():
        dex = re.search(r"db\s+(DEX_[A-Z0-9_]+)", path.read_text())
        if dex:
            bst[dex.group(1)[len("DEX_"):]] = base_stat_total(path)
    by_flat = {flatten(n): n for n in types}

    def damaging(s):
        known = level1.get(s, []) + [m for level, m in learnsets.get(flatten(s), [])
                                     if level <= STARTER_LEVEL]
        return [m for m in known if moves[m][0] > 0]

    def can_hurt(attacker, defender):
        for m in damaging(attacker):
            product = 1.0
            for defending in set(types[defender]):
                product *= chart.get((moves[m][1], defending), 1.0)
            if product > 0:
                return True
        return False

    def final_stage(s):
        while evolves.get(flatten(s)):
            s = by_flat[flatten(evolves[flatten(s)])]
        return s

    def problems(triple):
        found = [f"{s} has no damaging move by level {STARTER_LEVEL}"
                 for s in triple if not damaging(s)]
        for i in range(3):
            player, rival = triple[i], triple[(i + 1) % 3]
            found += [f"{a} can't hurt {b}" for a, b in ((player, rival), (rival, player))
                      if damaging(a) and not can_hurt(a, b)]
        found += [f"{s} ends as {final_stage(s)}, base stat total {bst[final_stage(s)]}"
                  for s in triple if bst[final_stage(s)] < MIN_STARTER_FINAL_BST]
        return found

    return problems


def build_starter_sets(types, evolves, legendaries, print_report, problems):
    """The fixed list of starter sets: hand-written ones, then type cycles.

    Sets are chosen so no pair of species appears in two of them, which stops
    the list filling up with near-duplicates.
    """
    evolved = {flatten(v) for v in evolves.values() if v}
    candidates = sorted(
        s for s in types
        if s not in UNPLAYABLE_STARTERS
        and s not in legendaries
        and (flatten(s) not in evolved or s in EEVEELUTIONS)
    )
    beats = make_beats(types, parse_type_chart())
    # Oak's Lab gives the rival the next slot along -- take STARTER1 and he
    # takes STARTER2, take STARTER3 and he takes STARTER1 -- and he is supposed
    # to end up with the advantage. So each member must be beaten by the one
    # after it, which is the opposite direction to the obvious "a beats b".
    loses = {a: {b for b in candidates if b != a and beats(b, a)} for a in candidates}
    cycles = [(a, b, c) for a in candidates for b in sorted(loses[a])
              for c in sorted(loses[b]) if c != a and a in loses[c]]
    unfair = sum(1 for t in cycles if problems(t))
    cycles = [t for t in cycles if not problems(t)]

    used_pairs, uses, sets = set(), {}, []

    def take(members, label):
        for i in range(3):
            for j in range(i + 1, 3):
                used_pairs.add(frozenset((members[i], members[j])))
        for s in members:
            uses[s] = uses.get(s, 0) + 1
        sets.append((label, members))

    for label, members in STARTER_SET_PIECES:
        if problems(members):
            raise SystemExit(f"starter set {label}: {'; '.join(problems(members))}")
        take(members, label)

    def free(triple):
        return not any(frozenset((triple[i], triple[j])) in used_pairs
                       for i in range(3) for j in range(i + 1, 3))

    while len(sets) < TOTAL_STARTER_SETS:
        pick = min((t for t in cycles if free(t)),
                   key=lambda t: (sum(uses.get(s, 0) for s in t), t), default=None)
        if pick is None:
            break
        take(pick, "cycle")

    print_report(f"starter sets: {len(sets)} of {TOTAL_STARTER_SETS} "
                 f"({len(STARTER_SET_PIECES)} hand written), "
                 f"{len(cycles)} cycles available, {unfair} failed the checks, "
                 f"{len(uses)} of {len(candidates)} species used")
    if len(sets) < TOTAL_STARTER_SETS:
        raise SystemExit("ran out of cycles that share no pair with an existing set")

    for label, (a, b, c) in sets:
        if label != "cycle":
            continue  # the hand written sets are themes, not cycles
        assert beats(b, a) and beats(c, b) and beats(a, c), \
            f"cycle ({a}, {b}, {c}) runs the wrong way for Oak's Lab"
    return sets


def base_stat_total(path):
    """Sum the five stats. They are the first bare 5-value db in the record."""
    for line in path.read_text().splitlines():
        line = line.split(";")[0].strip()
        m = re.match(r"^db\s+(\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+)\s*$", line)
        if m:
            return sum(int(v) for v in m.group(1).split(","))
    raise ValueError(f"no stat line found in {path}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true",
                        help="diff generated output without writing files")
    args = parser.parse_args()
    names = parse_species_constants()
    dex_order = parse_dex_order()
    stat_files = parse_base_stat_files()
    names_to_index = {n: i for i, n in names.items()}
    NUM_INDEXES = max(dex_order)

    # dex constant name -> dex number, taken from the include order
    dex_name_of_number = {}
    for dex, path in stat_files.items():
        for line in path.read_text().splitlines():
            m = re.match(r"^\s*db\s+(DEX_[A-Z0-9_]+)", line)
            if m:
                dex_name_of_number[m.group(1)] = dex
                break

    # Group internal indices by the dex entry they claim.
    claims = {}
    for index, dex_name in dex_order.items():
        claims.setdefault(dex_name, []).append(index)

    pool = []
    dropped = []
    for dex_name, indices in sorted(claims.items()):
        if dex_name == "DEX_MISSINGNO":
            dropped += [(i, names.get(i, "?"), "missingno") for i in indices]
            continue
        dex_num = dex_name_of_number.get(dex_name)
        if dex_num is None:
            dropped += [(i, names.get(i, "?"), "no base stats") for i in indices]
            continue
        # Canonical index: constant name matches the dex constant name.
        canonical = [i for i in indices if names.get(i) == dex_name[len("DEX_"):]]
        if len(canonical) != 1:
            raise SystemExit(
                f"cannot resolve canonical index for {dex_name}: "
                f"{[(i, names.get(i)) for i in indices]}"
            )
        keep = canonical[0]
        if dex_num in LEGENDARY_DEX:
            dropped.append((keep, names[keep], "legendary"))
            dropped += [
                (i, names.get(i, "?"), f"variant of {dex_name}")
                for i in indices if i != keep
            ]
            continue
        pool.append((keep, names[keep], base_stat_total(stat_files[dex_num])))
        dropped += [
            (i, names.get(i, "?"), f"variant of {dex_name}")
            for i in indices if i != keep
        ]

    pool.sort(key=lambda e: e[2])

    print(f"pool: {len(pool)} species, dropped: {len(dropped)}")
    print(f"BST range: {pool[0][2]} ({pool[0][1]}) .. {pool[-1][2]} ({pool[-1][1]})")
    for index, name, why in sorted(dropped):
        print(f"  dropped ${index:02X} {name:<20} {why}")

    n = len(pool)
    window_lo, window_hi = make_windows([bst for _, _, bst in pool])
    widths = [window_hi[i] - window_lo[i] + 1 for i in range(n)]
    print(f"window sizes: min {min(widths)}, max {max(widths)}, "
          f"mean {sum(widths) / n:.1f}")

    # The wild shuffle permutes only the ordinary wild species, so it neither
    # adds nor removes anything from what is catchable. Its windows come from
    # the same rule applied to that subsequence, then point back into the pool;
    # every other position keeps only itself.
    tables = parse_wild_tables()
    wild_names = ordinary_wild_species(tables)
    wild_positions = [i for i, (_, name, _) in enumerate(pool) if name in wild_names]
    sub_lo, sub_hi = make_windows([pool[i][2] for i in wild_positions])
    wild_lo, wild_hi = list(range(n)), list(range(n))
    for k, i in enumerate(wild_positions):
        wild_lo[i], wild_hi[i] = wild_positions[sub_lo[k]], wild_positions[sub_hi[k]]
    print(f"wild pool: {len(wild_positions)} species")

    learners = parse_hm_learners(stat_files, names_to_index)
    print_hm_bounds(pool, wild_positions, sub_lo, sub_hi, tables, learners)

    lines = [
        "; Generated by tools/generate_species_pool.py -- do not edit by hand.",
        "; Valid randomizer species sorted by base-stat total, with the range of",
        "; positions each may be exchanged with.",
        "",
        "RandoPool::",
        "\ttable_width 1",
    ]
    lines += [f"\tdb {name} ; {bst}" for _, name, bst in pool]
    lines += [f"\tassert_table_length RANDO_POOL_SIZE", ""]

    # each Hi table directly follows its Lo, so one pointer selects a pair
    lines += ["; trainer windows, over the whole pool"]
    for label, table in (("RandoWindowLo", window_lo), ("RandoWindowHi", window_hi)):
        lines += [f"{label}::", "\ttable_width 1"]
        lines += [f"\tdb {v}" for v in table]
        lines += [f"\tassert_table_length RANDO_POOL_SIZE", ""]
    lines += ["; wild windows: only the ordinary wild species move"]
    for label, table in (("RandoWildWindowLo", wild_lo), ("RandoWildWindowHi", wild_hi)):
        lines += [f"{label}::", "\ttable_width 1"]
        lines += [f"\tdb {v}" for v in table]
        lines += [f"\tassert_table_length RANDO_POOL_SIZE", ""]
    lines += [
        "\tASSERT RandoWindowHi == RandoWindowLo + RANDO_POOL_SIZE",
        "\tASSERT RandoWildWindowHi == RandoWildWindowLo + RANDO_POOL_SIZE",
        "",
    ]

    # species index -> position in RandoPool, so a shuffled entry can be checked
    # against the window of wherever it has landed
    pos_of = {idx: i for i, (idx, _, _) in enumerate(pool)}
    lines += [
        "; position in RandoPool for each species index, 255 if not in the pool",
        "RandoPoolPos::",
        "\ttable_width 1",
    ]
    lines += [f"\tdb {pos_of.get(i, 255)}" for i in range(NUM_INDEXES + 1)]
    lines += [f"\tassert_table_length {NUM_INDEXES + 1}", ""]

    lines, starter_sets = emit_rest(lines, names, NUM_INDEXES, stat_files,
                                    dex_name_of_number)
    lines = emit_item_tiers(lines)
    return write_outputs(args, lines, pool, starter_sets)


def make_windows(bsts):
    """Widest run of positions each sorted entry may exchange with.

    Sorted order makes these contiguous, and comparing against the smaller
    total keeps the relation mutual: j is in i's window exactly when i is in j's.
    """
    n = len(bsts)
    window_lo, window_hi = [], []
    for i, bst in enumerate(bsts):
        lo = i
        while lo > 0 and bst - bsts[lo - 1] <= BST_TOLERANCE * bsts[lo - 1]:
            lo -= 1
        hi = i
        while hi < n - 1 and bsts[hi + 1] - bst <= BST_TOLERANCE * bst:
            hi += 1
        window_lo.append(lo)
        window_hi.append(hi)

    for i in range(n):
        while window_hi[i] - window_lo[i] + 1 < MIN_WINDOW:
            below, above = window_lo[i] > 0, window_hi[i] < n - 1
            if not below and not above:
                break
            if below and (not above or i - window_lo[i] <= window_hi[i] - i):
                window_lo[i] -= 1
            else:
                window_hi[i] += 1

    # Widening one side has to be mirrored on the other. TryWindowSwap tests both
    # occupants, so a pairing only one of them allows is rejected, and the pool
    # would mix worse rather than better.
    changed = True
    while changed:
        changed = False
        for i in range(n):
            for j in range(window_lo[i], window_hi[i] + 1):
                if i < window_lo[j]:
                    window_lo[j], changed = i, True
                elif i > window_hi[j]:
                    window_hi[j], changed = i, True
    for i in range(n):
        for j in range(window_lo[i], window_hi[i] + 1):
            assert window_lo[j] <= i <= window_hi[j], \
                f"position {i} may take {j} but not the reverse"
    return window_lo, window_hi


def hm_bounds(pool, wild_positions, sub_lo, sub_hi, tables, learners):
    """For each field move: gate sources, most non-learners, guaranteed learners.

    Each source species is replaced by one inside its wild window, each
    replacement used once, and identity allowed. A maximum matching of sources
    to non-learners is the most sources any legal shuffle can leave without the
    move, so the rest must be learners in every shuffle.
    """
    k_of = {pool[i][1]: k for k, i in enumerate(wild_positions)}
    names = [pool[i][1] for i in wild_positions]
    index_of = {pool[i][1]: pool[i][0] for i in wild_positions}
    bounds = []
    for bit, (move, maps, extra) in enumerate(HM_GATES):
        sources = sorted(k_of[s] for s in gate_sources(tables, maps, extra) if s in k_of)
        def non_learners(k, bit=bit):
            return [j for j in range(sub_lo[k], sub_hi[k] + 1)
                    if not learners.get(index_of[names[j]], 0) & (1 << bit)]
        avoided = max_matching(sources, non_learners)
        bounds.append((move, len(sources), avoided, len(sources) - avoided))
    return bounds


def print_hm_bounds(pool, wild_positions, sub_lo, sub_hi, tables, learners):
    bounds = hm_bounds(pool, wild_positions, sub_lo, sub_hi, tables, learners)
    print("HM gates: sources, most non-learners, guaranteed learners")
    for move, sources, avoided, guaranteed in bounds:
        print(f"  {move:<9} {sources:>3} {avoided:>3} {guaranteed:>3}")
    zero = [move for move, _, _, guaranteed in bounds if guaranteed == 0]
    if zero:
        raise SystemExit(f"no learner guaranteed for {', '.join(zero)}: "
                         "review the gate sources or the windows")


def emit_rest(lines, names, NUM_INDEXES, stat_files, dex_name_of_number):
    # what each species evolves into, for carrying the rival's starter forward
    evolves = parse_evolutions()
    lines += [
        "; what each species evolves into, 0 for none, by internal species index",
        "RandoEvolvesTo::",
        "\ttable_width 1",
    ]
    by_flat = {flatten(n): n for n in names.values()}
    for i in range(NUM_INDEXES + 1):
        target = evolves.get(flatten(names[i]), None) if i in names else None
        lines.append(f"\tdb {by_flat.get(flatten(target), 0) if target else 0}")
    lines += [f"\tassert_table_length {NUM_INDEXES + 1}", ""]

    types = parse_species_types(stat_files)
    legendaries = {n[len("DEX_"):] for n, d in dex_name_of_number.items()
                   if d in LEGENDARY_DEX}
    starter_sets = build_starter_sets(types, evolves, legendaries, print,
                                      make_starter_check(types, evolves, stat_files))
    lines += [
        "; Starter sets. The player takes one and the rival the next along, so the",
        "; order carries the matchup. All but the first few are type cycles: each",
        "; beats the next and loses to the one before.",
        "RandoStarterTriples::",
        "\ttable_width 3",
    ]
    for label, members in starter_sets:
        lines.append(f"\tdb {', '.join(members)} ; {label}")
    lines += ["\tassert_table_length RANDO_NUM_STARTER_SETS", ""]
    return lines, starter_sets


ITEM_CONSTANTS = ROOT / "constants/item_constants.asm"
ITEM_PRICES = ROOT / "data/items/prices.asm"
KEY_ITEMS = ROOT / "data/items/key_items.asm"
GROUND_ITEMS = ROOT / "data/maps/items/item_location_assignments.asm"
HIDDEN_ITEMS = ROOT / "data/maps/items/hidden_item_location_assignments.asm"
MAP_OBJECTS = ROOT / "data/maps/objects"
HIDDEN_EVENTS = ROOT / "data/events/hidden_events.asm"
# Upper price bounds of the cheaper tiers; the last tier takes the rest.
ITEM_TIER_BOUNDS = (1000, 4000)
# Items without a shop price, given a tier by hand: HYPER_BALL ranks with the
# mid-priced items, between GREAT_BALL and ULTRA_BALL.
ITEM_TIER_OVERRIDES = {"HYPER_BALL": 2}


def parse_item_ids():
    return {name: int(num, 16) for name, num in re.findall(
        r"^\s*const (\w+)\s*;\s*\$([0-9A-F]{2})", ITEM_CONSTANTS.read_text(), re.M)}


def pickup_items():
    """What every item ball and hidden spot holds, one entry per spot, read
    from where the maps place them. TMs are left out: the TM shuffle has them."""
    ids = parse_item_ids()
    named = dict(re.findall(r"^DEF ((?:HIDDEN_)?ITEM_\w+)\s+EQU\s+(\w+)",
                            GROUND_ITEMS.read_text() + HIDDEN_ITEMS.read_text(), re.M))

    def item_of(arg):
        item = named.get(arg, arg)
        return item if item in ids else None

    ground = []
    for path in sorted(MAP_OBJECTS.glob("*.asm")):
        for line in path.read_text().splitlines():
            line = line.split(";")[0]
            if line.strip().startswith("object_event") and "SPRITE_POKE_BALL" in line:
                item = item_of(line.split(",")[-1].strip())
                if item:
                    ground.append(item)
    # VolcanoHiddenItemInit hands over to HiddenItems as well
    hidden = [item_of(arg) for arg in re.findall(
        r"^\s*hidden_event\s+\d+,\s*\d+,\s*(?:HiddenItems\d?|VolcanoHiddenItemInit),\s*(\w+)",
        HIDDEN_EVENTS.read_text(), re.M)]
    assert None not in hidden, "a hidden item names no known item"
    return ground + hidden


def item_tiers():
    """Tier of each item a pickup may swap, by shop price. Key items stay out,
    so the spots holding them keep them."""
    prices = {name: int(price) for price, name in re.findall(
        r"^\s*bcd3 (\d+)\s*;\s*(\w+)", ITEM_PRICES.read_text(), re.M)}
    keys = set(re.findall(r"^\s*dbit TRUE\s*;\s*(\w+)", KEY_ITEMS.read_text(), re.M))
    tiers = {}
    for item in pickup_items():
        if item in keys:
            continue
        if item in ITEM_TIER_OVERRIDES:
            tiers[item] = ITEM_TIER_OVERRIDES[item]
        elif prices[item]:
            tiers[item] = 1 + sum(prices[item] >= b for b in ITEM_TIER_BOUNDS)
        else:
            raise SystemExit(f"{item} has no price: give it a tier in ITEM_TIER_OVERRIDES")
    return tiers


def emit_item_tiers(lines):
    ids = parse_item_ids()
    tiers = item_tiers()
    spots = [item for item in pickup_items() if item in tiers]
    num_items = max(ids[item] for item in tiers) + 1
    lines += [
        "; Pickup tiers: each pickup's tier by item id, 0 to leave the spot alone.",
        "; A spot rolls from its tier's list, which holds one entry per spot",
        "; with that tier, so common pickups stay common.",
        "RandoItemTierOf::",
        "\ttable_width 1",
    ]
    by_id = {ids[item]: item for item in tiers}
    for i in range(num_items):
        lines.append(f"\tdb {tiers[by_id[i]]} ; {by_id[i]}" if i in by_id else "\tdb 0")
    lines += [f"\tassert_table_length {num_items}",
              f"DEF RANDO_ITEM_TIER_IDS EQU {num_items}", ""]
    tier_numbers = sorted(set(tiers.values()))
    assert tier_numbers == list(range(1, len(tier_numbers) + 1))
    lines += ["; each tier's list and its length, tier 1 first", "RandoItemTierLists::",
              "\ttable_width 3"]
    for tier in tier_numbers:
        lines += [f"\tdw RandoItemTier{tier}", f"\tdb RANDO_ITEM_TIER{tier}_SIZE"]
    lines += [f"\tassert_table_length {len(tier_numbers)}", ""]
    for tier in tier_numbers:
        members = sorted((item for item in spots if tiers[item] == tier), key=ids.get)
        lines += [f"RandoItemTier{tier}::", "\ttable_width 1"]
        lines += [f"\tdb {', '.join(members[i:i + 6])}" for i in range(0, len(members), 6)]
        lines += [f"\tassert_table_length {len(members)}",
                  f"DEF RANDO_ITEM_TIER{tier}_SIZE EQU {len(members)}", ""]
    return lines


TRADES = ROOT / "data/events/trades.asm"
OUT_TRADES = ROOT / "data/randomizer/trade_requests.asm"


def emit_trade_requests():
    """Each trade's request pool: the species of its listed land encounters."""
    trades = re.findall(r"^\s*npctrade (\w+),\s*(\w+)", TRADES.read_text(), re.M)
    if len(trades) != len(TRADE_REQUEST_SOURCES):
        raise SystemExit(f"{len(trades)} trades, but TRADE_REQUEST_SOURCES lists "
                         f"{len(TRADE_REQUEST_SOURCES)}")
    tables = parse_wild_tables()
    originals = sorted({give for give, _ in trades})
    lines = [
        "; Generated by tools/generate_species_pool.py -- do not edit by hand.",
        "; What each in-game trade may ask for with TRADES on, in TradeMons order:",
        "; the species of land encounters near the trader.",
        "",
        "RandoTradeRequestPools::",
        "\ttable_width 3",
    ]
    pools = []
    for n, (trader, maps) in enumerate(TRADE_REQUEST_SOURCES):
        pool = sorted(gate_sources(tables, maps, []))
        if len(pool) < TRADE_REQUEST_MIN_POOL:
            raise SystemExit(f"trade {n} ({trader}): only {len(pool)} species to ask for")
        pools.append(pool)
        lines += [f"\tdw RandoTradeRequests{n}", f"\tdb {len(pool)}"]
    lines += ["\tassert_table_length NUM_NPC_TRADES", ""]
    for n, pool in enumerate(pools):
        lines.append(f"RandoTradeRequests{n}: ; {TRADE_REQUEST_SOURCES[n][0]}")
        lines += [f"\tdb {', '.join(pool[i:i + 6])}" for i in range(0, len(pool), 6)]
    lines += ["", "; the original game's requests, which a request avoids while its pool",
              "; has room", "RandoTradeOriginalRequests::"]
    lines += [f"\tdb {', '.join(originals)}",
              f"DEF RANDO_NUM_TRADE_ORIGINALS EQU {len(originals)}", ""]
    return "\n".join(lines)


def write_outputs(args, lines, pool, starter_sets):
    tables = "\n".join(lines)
    constants = "\n".join([
        "; Generated by tools/generate_species_pool.py -- do not edit by hand.",
        "; Sizes of the randomizer species pool in data/randomizer/species_pool.asm.",
        "",
        f"DEF RANDO_POOL_SIZE EQU {len(pool)}",
        f"DEF RANDO_NUM_STARTER_SETS EQU {len(starter_sets)}",
        "; CRC of the generated tables, part of the cache key: changed data",
        "; rebuilds a save's cache even if RANDO_GEN_VERSION was not bumped",
        f"DEF RANDO_DATA_FINGERPRINT EQU ${binascii.crc_hqx(tables.encode(), 0):04X}",
        "",
    ])
    import rando_shops
    # shop stock isn't cached, so it stays out of the fingerprint
    outputs = {OUT: tables, OUT_CONSTANTS: constants, rando_shops.OUT: rando_shops.emit(),
               OUT_TRADES: emit_trade_requests()}
    mismatch = False
    for path, generated in outputs.items():
        if args.check:
            existing = path.read_text() if path.exists() else ""
            if existing != generated:
                mismatch = True
                sys.stdout.writelines(difflib.unified_diff(
                    existing.splitlines(keepends=True),
                    generated.splitlines(keepends=True),
                    fromfile=str(path.relative_to(ROOT)), tofile="generated"))
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(generated)
            print(f"wrote {path.relative_to(ROOT)}")
    return int(mismatch)



if __name__ == "__main__":
    sys.exit(main())
