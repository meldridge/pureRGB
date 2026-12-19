#!/usr/bin/env python3
"""Rough damage table between a trainer's team and the player's, for R4 balance.

Each side is a list of SPECIES:LEVEL. Moves are what the game gives at that
level (as rosters_survey.py lists them) unless given as SPECIES:LEVEL:MOVE/MOVE.
For every pair it prints who moves first and the best hit each way, as the
share of the target's HP a maximum non-critical roll takes. Stats use PureRGB
base stats with no stat experience: DVs 9/8/8/8 for the trainer, 8 for the
player. Physical or special follows the move's type, as PureRGB does; Ghost
uses the higher of the user's Attack and Special. Moves count by the power
and type in data/moves/moves.asm (PureRGB changes many), fixed damage only
where the engine applies it. Status moves, accuracy aside, multiple hits and
side effects are ignored: read the table as a first look, not a verdict.

Usage: tools/randogen/matchups.py THEM US
  e.g. matchups.py GEODUDE:12,ONIX:14 CHARMANDER:13,SQUIRTLE:13,BULBASAUR:13
       matchups.py --pewter-starters 13
  The second form pits every starter any seed can give against every Pewter
  Gym lineup in tools/randogen/rosters.py.
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import generate_species_pool as gen  # noqa: E402
from randogen.rosters_survey import moves_at  # noqa: E402

SPECIAL_FROM = "FIRE"  # constants/type_constants.asm: types from FIRE on are special
TYPE_ORDER = re.findall(r"^\s*const (\w+)", (gen.ROOT / "constants/type_constants.asm").read_text(), re.M)
# engine/battle/core.asm .specialDamage: only SPECIAL_DAMAGE_EFFECT moves deal
# fixed damage, Seismic Toss and Night Shade the user's level, Sonicboom 20
FIXED = {"SONICBOOM": 20}
BY_LEVEL = {"SEISMIC_TOSS", "NIGHT_SHADE"}


def load():
    files = gen.parse_base_stat_files()
    species = {}
    for path in files.values():
        text = path.read_text()
        name = re.search(r"db\s+DEX_([A-Z0-9_]+)", text).group(1)
        stats = [int(v) for v in re.search(
            r"^\s*db\s+(\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+)\s*$", text, re.M
        ).group(1).split(",")]
        species[name] = stats
    moves = {}
    for m in re.finditer(r"^\s*move\s+(\w+)\s*,\s*(\w+)\s*,\s*(\d+)\s*,\s*(\w+)\s*,\s*(\d+)",
                         gen.MOVES.read_text(), re.M):
        moves[m.group(1)] = (m.group(2), int(m.group(3)), m.group(4), int(m.group(5)))
    return (species, gen.parse_species_types(files), gen.parse_level1_moves(files),
            gen.parse_learnsets(), moves, gen.parse_type_chart())


def stats(base, level, dvs):
    atk, df, spd, spc = dvs
    hp_dv = ((atk & 1) << 3) | ((df & 1) << 2) | ((spd & 1) << 1) | (spc & 1)
    hp = ((base[0] + hp_dv) * 2 * level) // 100 + level + 10
    rest = [((b + d) * 2 * level) // 100 + 5 for b, d in zip(base[1:], dvs)]
    return [hp] + rest


class Mon:
    def __init__(self, spec, data, dvs):
        species, types, level1, learnsets, _, _ = data
        parts = spec.split(":")
        self.name, self.level = parts[0].upper(), int(parts[1])
        self.types = types[self.name]
        self.moves = parts[2].split("/") if len(parts) > 2 else moves_at(
            level1.get(self.name, []), learnsets.get(self.name, []), self.level)
        self.stats = stats(species[self.name], self.level, dvs)
        self.base = species[self.name]


def best_hit(a, d, moves, chart):
    """(share of d's HP, move) for a's strongest move against d."""
    best = (0.0, "-")
    for name in a.moves:
        effect, power, mtype, acc = moves[name]
        if effect == "SPECIAL_DAMAGE_EFFECT":
            dmg = a.level if name in BY_LEVEL else FIXED.get(name, 0)
        elif effect == "SUPER_FANG_EFFECT":
            dmg = d.stats[0] * 2 // 3
        elif power <= 1:
            continue
        else:
            special = TYPE_ORDER.index(mtype) >= TYPE_ORDER.index(SPECIAL_FROM) or (
                mtype == "GHOST" and a.base[4] > a.base[1])
            atk = a.stats[4] if special else a.stats[1]
            df = d.stats[4] if special else d.stats[2]
            dmg = ((2 * a.level // 5 + 2) * power * atk // df) // 50 + 2
            if mtype in a.types:
                dmg = dmg * 3 // 2
            for t in dict.fromkeys(d.types):
                dmg = int(dmg * chart.get((mtype, t), 1))
        share = dmg / d.stats[0] * (acc / 100)
        if share > best[0]:
            best = (share, name)
    return best


def hp_spent(us, team, moves, chart):
    """The share of us's HP gone after beating team one by one with its best
    hit, or None if it can't damage one of them. Each foe gets one hit fewer
    when us moves first; healing, misses and switching are ignored."""
    spent = 0.0
    for t in team:
        give, _ = best_hit(us, t, moves, chart)
        if give <= 0:
            return None
        hits = -(-100 // max(1, int(give * 100)))  # ceiling, in whole percent
        take, _ = best_hit(t, us, moves, chart)
        spent += take * (hits - (1 if us.stats[3] > t.stats[3] else 0))
    return spent


def starters_report(level):
    """Every starter any seed can hand out, at level, against every Pewter
    Gym lineup: how much HP beating it alone costs."""
    from randogen import rosters
    data = load()
    moves, chart = data[4], data[5]
    pool = (gen.ROOT / "data/randomizer/species_pool.asm").read_text()
    triples = pool.split("RandoStarterTriples::")[1].split("\n\n")[0]
    starters = sorted({sp for line in re.findall(r"^\tdb ([A-Z_, ]+?)\s*(?:;|$)", triples, re.M)
                       for sp in (s.strip() for s in line.split(","))})
    parties = rosters.parse_parties()
    print(f"starters at level {level} (DVs 8) against Pewter Gym, one on one; "
          f"HP spent beating the whole lineup, x = can't hurt one")
    for enc in rosters.ENCOUNTERS:
        if not any(k[0] == "PEWTER_GYM" for k in enc["keys"]):
            continue
        _, cls, number, _ = enc["keys"][0]
        own = parties[(cls, number)].mons
        # the party's own lineup first, as the baseline
        for o in map(rosters.option, [(None,) * len(own)] + enc["options"]):
            team = [Mon(f"{sp or orig}:{lv}", data, (9, 8, 8, 8)) for sp, (lv, orig) in zip(o["slots"], own)]
            costs = {}
            for s in starters:
                spent = hp_spent(Mon(f"{s}:{level}", data, (8, 8, 8, 8)), team, moves, chart)
                costs[s] = spent
            lost = sorted((s for s, c in costs.items() if c is None or c >= 1), key=lambda s: -(costs[s] or 9))
            print(f"  {enc['name']:<20} {'/'.join(t.name for t in team):<22} "
                  f"loses {len(lost):>2} of {len(starters)}: "
                  + ", ".join(f"{s} {'x' if costs[s] is None else f'{costs[s]:.0%}'}" for s in lost))


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--pewter-starters":
        return starters_report(int(sys.argv[2]))
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    data = load()
    moves, chart = data[4], data[5]
    them = [Mon(s, data, (9, 8, 8, 8)) for s in sys.argv[1].split(",")]
    us = [Mon(s, data, (8, 8, 8, 8)) for s in sys.argv[2].split(",")]
    for t in them:
        print(f"{t.name} {t.level} ({'/'.join(dict.fromkeys(t.types))}, HP {t.stats[0]}, "
              f"Spe {t.stats[3]}): {', '.join(t.moves)}")
        for u in us:
            out, how = best_hit(t, u, moves, chart)
            back, how_back = best_hit(u, t, moves, chart)
            first = "them" if t.stats[3] > u.stats[3] else "us" if u.stats[3] > t.stats[3] else "tie"
            print(f"   vs {u.name} {u.level} (HP {u.stats[0]}, Spe {u.stats[3]}): "
                  f"first {first:<4}  takes {out:4.0%} with {how:<13} gives {back:4.0%} with {how_back}")


if __name__ == "__main__":
    main()
