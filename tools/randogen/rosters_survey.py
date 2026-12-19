#!/usr/bin/env python3
"""List the species a themed trainer team could use, for designing R4 rosters.

For a type and a level, prints every ordinary species whose PureRGB default
types include it (no legendaries, no special forms: only the dex-ordered base
stats), with its stats, the level its line first reaches it, and the four moves
the game would give it at that level: the level-1 moves, then each level-up
move up to that level, the oldest pushed out past four.

Usage: tools/randogen/rosters_survey.py TYPE LEVEL [--all]
  --all  also species whose line can't have reached them by that level
"""
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import generate_species_pool as gen  # noqa: E402


def reach_levels():
    """Species -> the lowest level its line reaches it by level-up, or the
    evolution method word ('stone', 'trade') for the first that needs one."""
    pre, current = {}, None
    # records fall through into the next label, which then owns what follows
    for line in gen.EVOS_MOVES.read_text().splitlines():
        line = line.split(";")[0].strip()
        if m := re.match(r"^(\w+)EvosMoves:", line):
            current = m.group(1).upper()
        elif current and (m := re.match(r"^db (EVOLVE_\w+),(.*)$", line)):
            parts = [a.strip() for a in m.group(2).split(",")]
            how = int(parts[0]) if m.group(1) == "EVOLVE_LEVEL" else (
                "stone" if m.group(1) == "EVOLVE_ITEM" else "trade")
            old = pre.get(parts[-1], (None, None))[1]
            if old is None or (isinstance(old, str) and not isinstance(how, str)):
                pre[parts[-1]] = (current, how)  # a level method wins over trade
        elif line == "db 0":
            current = None

    def level(species, seen=()):
        if species not in pre or species in seen:
            return 1
        parent, how = pre[species]
        below = level(parent, seen + (species,))
        if isinstance(how, str) or isinstance(below, str):
            return how if isinstance(how, str) else below
        return max(how, below)
    return level


def moves_at(level1, learnset, level):
    moves = list(level1)
    for lv, move in learnset:
        if lv <= level and move not in moves:
            moves.append(move)
            moves = moves[-4:]
    return moves


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if len(args) != 2:
        raise SystemExit(__doc__)
    want, level = args[0].upper(), int(args[1])
    files = gen.parse_base_stat_files()
    types = gen.parse_species_types(files)
    level1 = gen.parse_level1_moves(files)
    learnsets = gen.parse_learnsets()
    reach = reach_levels()
    rows = []
    for dex, path in files.items():
        if dex in gen.LEGENDARY_DEX:
            continue
        text = path.read_text()
        name = re.search(r"db\s+DEX_([A-Z0-9_]+)", text).group(1)
        if want not in types.get(name, ()):
            continue
        stats = [int(v) for v in re.search(
            r"^\s*db\s+(\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+)\s*$", text, re.M
        ).group(1).split(",")]
        r = reach(name)
        if "--all" not in sys.argv and (isinstance(r, str) or r > level):
            continue
        rows.append((sum(stats), name, types[name], stats, r,
                     moves_at(level1.get(name, []), learnsets.get(name, []), level)))
    print(f"{want} at level {level}: {len(rows)} species (hp atk def spd spc)")
    for bst, name, ty, stats, r, moves in sorted(rows):
        print(f"  {name:<12} {'/'.join(t for t in dict.fromkeys(ty)):<20} {bst:>3} "
              f"{' '.join(f'{s:>3}' for s in stats)}  from {r!s:<5} {', '.join(moves)}")


if __name__ == "__main__":
    main()
