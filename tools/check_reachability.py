#!/usr/bin/env python3
"""Check the HM gate assumptions in generate_species_pool.py against the maps.

The generator proves each seed has HM learners among the species catchable in
its gate areas. That proof assumes the player can reach those areas, and fish
the ocean Good Rod table, before needing the HM. This walks the overworld from
Pallet Town with the field moves each stage allows and reports, per gate map,
how many steps that can start an encounter are reachable, and for the ocean
maps, how many reachable steps face fishable water.

Movement follows the game's rules: a step is passable when the lower-left tile
of its 2x2 square is in the tileset's collision list (or is a cut tree, once
Cut is allowed), cave elevation pairs block crossing, ledges carry the player
two steps, and warps and map connections join the maps. Stationary NPCs and
boulders are walls, which can only under-count what is reachable. Story
blockers (CLEARED_BY) are walls until the walk reaches the map that clears
them; the walk repeats until nothing more opens.

Usage: tools/check_reachability.py
"""
import re
import sys
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from generate_species_pool import CUT_GATE_MAPS, SURF_GATE_MAPS, SURF_GATE_TABLES  # noqa: E402

CUT_TREE_TILES = {"OVERWORLD": 0x3D, "GYM": 0x50}  # engine/overworld/cut.asm
FOREST_EXTRA_GRASS = 0x34  # TestGrassTile2
DIRS = {"up": (0, -1), "down": (0, 1), "left": (-1, 0), "right": (1, 0)}
CONNECTION_OF = {"up": "north", "down": "south", "left": "west", "right": "east"}
LEDGE_DIRS = {"SPRITE_FACING_DOWN": "down", "SPRITE_FACING_LEFT": "left",
              "SPRITE_FACING_RIGHT": "right", "SPRITE_FACING_UP": "up"}

# Squares that block the player until the walk reaches the map that clears them.
# (map label, x, y): (map that clears it, why)
CLEARED_BY = {
    ("MtMoonB2F", 12, 6): ("MtMoonB2F", "fossil: the player takes one, the Super Nerd the other"),
    ("MtMoonB2F", 13, 6): ("MtMoonB2F", "fossil: the player takes one, the Super Nerd the other"),
    ("CeruleanCity", 27, 12): ("BillsHouse", "guard at the trashed house: leaves when Bill "
                                             "gives the S.S. Ticket"),
    ("CeruleanCity", 30, 8): ("CeruleanTrashedHouse", "Rocket thief in the yard behind the "
                                                      "trashed house: leaves once beaten"),
}
# The Saffron gate guards turn the player back until given a drink from the
# Celadon Mart roof (scripts/Route5Gate.asm SaffronGatesDefaultScript).
for _gate, _squares in {"Route5Gate": [(3, 3), (4, 3)], "Route6Gate": [(3, 2), (4, 2)],
                        "Route7Gate": [(3, 3), (3, 4)], "Route8Gate": [(2, 3), (2, 4)]}.items():
    for _x, _y in _squares:
        CLEARED_BY[(_gate, _x, _y)] = ("CeladonMartRoof", "Saffron gate guard: wants a drink")

# Each stage: name, Cut allowed, gate maps, gate tables, and maps the walk
# must not reach (a check that the HM really does block it).
STAGES = [
    ("before Cut", False, CUT_GATE_MAPS, [], ["LavenderTown", "CeladonCity"]),
    ("before Surf and Strength", True, SURF_GATE_MAPS, SURF_GATE_TABLES,
     ["CinnabarIsland", "IndigoPlateau", "SeafoamIslands1F"]),
]


def read(path):
    return (ROOT / path).read_text()


def code_lines(text):
    """Lines without comments, with backslash continuations joined."""
    held = ""
    for line in text.splitlines():
        line = held + line.split(";")[0].strip()
        if line.endswith("\\"):
            held = line[:-1]
            continue
        held = ""
        if line:
            yield line


def num(s):
    s = s.strip()
    return int(s[1:], 16) if s.startswith("$") else int(s)


def load():
    maps = {}  # const -> dict
    order = []
    first_indoor = None
    for line in code_lines(read("constants/map_constants.asm")):
        if m := re.match(r"map_const (\w+),\s*(\d+),\s*(\d+)", line):
            maps[m.group(1)] = {"const": m.group(1), "id": len(order),
                                "w": int(m.group(2)), "h": int(m.group(3))}
            order.append(m.group(1))
        elif line.startswith("DEF FIRST_INDOOR_MAP"):
            first_indoor = len(order)

    tileset_ids = [m.group(1) for line in code_lines(read("constants/tileset_constants.asm"))
                   if (m := re.match(r"const (\w+)", line))]
    tileset_names = {}
    grass = {}
    for line in code_lines(read("data/tilesets/tileset_headers.asm")):
        if m := re.match(r"tileset (\w+),\s*([^,]+),\s*([^,]+),\s*([^,]+),\s*([^,]+),", line):
            const = tileset_ids[len(tileset_names)]
            tileset_names[const] = m.group(1)
            grass[const] = None if m.group(5).strip() == "-1" else num(m.group(5))

    def labelled_incbins(text, suffix):
        out, pending = {}, []
        for line in code_lines(text):
            for label in re.findall(rf"(\w+){suffix}::?", line):
                pending.append(label)
            if m := re.search(r'INCBIN "([^"]+)"', line):
                for label in pending:
                    out[label] = m.group(1)
                pending = []
        return out

    blocks = labelled_incbins(read("maps.asm"), "_Blocks")
    blocksets = labelled_incbins(read("gfx/tilesets.asm"), "_Block")

    coll, pending = {}, []
    for line in code_lines(read("data/tilesets/collision_tile_ids.asm")):
        if m := re.match(r"(\w+)_Coll::", line):
            pending.append(m.group(1))
        elif line.startswith("coll_tiles") and pending:
            tiles = {num(t) for t in line[len("coll_tiles"):].split(",") if t.strip()}
            for name in pending:
                coll[name] = tiles
            pending = []

    pairs = set()
    for line in code_lines(read("data/tilesets/pair_collision_tile_ids.asm")):
        if line.startswith("TilePairCollisionsWater"):
            break
        if m := re.match(r"db (\w+),\s*(\$\w+),\s*(\$\w+)", line):
            pairs.add((m.group(1), num(m.group(2)), num(m.group(3))))
            pairs.add((m.group(1), num(m.group(3)), num(m.group(2))))

    ledges = set()
    for line in code_lines(read("data/tilesets/ledge_tiles.asm")):
        if m := re.match(r"db (\w+),\s*(\$\w+),\s*(\$\w+),", line):
            ledges.add((LEDGE_DIRS[m.group(1)], num(m.group(2)), num(m.group(3))))

    water_tilesets = {m.group(1) for line in code_lines(read("data/tilesets/water_tilesets.asm"))
                      if (m := re.match(r"db (\w+)", line)) and m.group(1) != "-1"}
    ocean = {m.group(1) for line in code_lines(read("data/maps/ocean_maps.asm"))
             if (m := re.match(r"db ([A-Z_]\w*)", line))}

    by_label = {}
    for path in sorted((ROOT / "data/maps/headers").glob("*.asm")):
        info, conns = None, {}
        for line in code_lines(path.read_text()):
            if m := re.match(r"map_header (\w+),\s*(\w+),\s*(\w+)", line):
                info = maps[m.group(2)]
                info.update(label=m.group(1), tileset=m.group(3))
            elif m := re.match(r"connection (\w+),\s*\w+,\s*(\w+),\s*(-?\d+)", line):
                conns[m.group(1)] = (m.group(2), int(m.group(3)))
        if info:
            info["conns"] = conns
            by_label[info["label"]] = info

    for info in by_label.values():
        name = tileset_names[info["tileset"]]
        bst = (ROOT / blocksets[name]).read_bytes()
        blk = (ROOT / blocks[info["label"]]).read_bytes()
        info.update(bst=bst, blk=blk, coll=coll[name], grass=grass[info["tileset"]],
                    indoor=info["id"] >= first_indoor, warps=[], sprites=[])
        objects = ROOT / f"data/maps/objects/{info['label']}.asm"
        for line in code_lines(objects.read_text()):
            if m := re.match(r"warp_event\s+(-?\d+),\s*(-?\d+),\s*(\w+),\s*(\d+)", line):
                info["warps"].append((int(m.group(1)), int(m.group(2)), m.group(3), int(m.group(4))))
            elif m := re.match(r"object_event\s+(-?\d+),\s*(-?\d+),\s*(\w+),\s*(\w+)", line):
                info["sprites"].append((int(m.group(1)), int(m.group(2)), m.group(3), m.group(4)))
    return maps, by_label, pairs, ledges, water_tilesets, ocean


def tile(info, x, y, right=False):
    """The lower-left (or lower-right) tile of step (x, y)."""
    block = info["blk"][(y // 2) * info["w"] + x // 2]
    row, col = (y % 2) * 2 + 1, (x % 2) * 2 + (1 if right else 0)
    return info["bst"][block * 16 + row * 4 + col]


def explore(maps, by_label, pairs, ledges, cut):
    """Walk, clear what the reached maps clear, and walk again until nothing opens."""
    cleared = set()
    while True:
        seen = walk(maps, by_label, pairs, ledges, cut, cleared)
        reached = {label for label, _, _ in seen}
        now = {square for square, (by, _) in CLEARED_BY.items() if by in reached}
        if now == cleared:
            return seen
        cleared = now


def walk(maps, by_label, pairs, ledges, cut, cleared):
    const_label = {info["const"]: label for label, info in by_label.items()}
    # A LAST_MAP warp returns to the map the player came from, at that map's
    # warp numbered by idx. The maps that come here through this warp are the
    # ones with a warp leading onto it.
    entering = {}
    for label, info in by_label.items():
        for x, y, dest, idx in info["warps"]:
            if dest != "LAST_MAP" and dest in const_label:
                entering.setdefault((const_label[dest], idx - 1), []).append(label)

    walls = {}
    for label, info in by_label.items():
        walls[label] = {(x, y) for x, y, sprite, move in info["sprites"]
                        if move == "STAY" and sprite != "SPRITE_POKE_BALL"}
    for label, x, y in CLEARED_BY:
        walls[label].add((x, y))
    for label, x, y in cleared:
        walls[label].discard((x, y))

    def inside(info, x, y):
        return 0 <= x < info["w"] * 2 and 0 <= y < info["h"] * 2

    def passable(label, x, y, from_tile=None):
        info = by_label[label]
        if not inside(info, x, y) or (x, y) in walls[label]:
            return False
        t = tile(info, x, y)
        if from_tile is not None and (info["tileset"], from_tile, t) in pairs:
            return False
        return t in info["coll"] or (cut and CUT_TREE_TILES.get(info["tileset"]) == t)

    def arrive(label, x, y):
        """Where standing on (x, y) leaves the player: the warp's far side too."""
        out = [(label, x, y)]
        for i, (wx, wy, dest, idx) in enumerate(by_label[label]["warps"]):
            if (wx, wy) != (x, y):
                continue
            if dest == "LAST_MAP":
                for back in entering.get((label, i), []):
                    warps = by_label[back]["warps"]
                    if idx - 1 < len(warps):
                        out.append((back, warps[idx - 1][0], warps[idx - 1][1]))
            elif dest in const_label:
                target = by_label[const_label[dest]]
                if idx - 1 < len(target["warps"]):
                    tx, ty, _, _ = target["warps"][idx - 1]
                    out.append((target["label"], tx, ty))
        return out

    start = ("PalletTown", 5, 6)  # outside Red's house
    seen = {start: None}  # each state's predecessor, for tracing a route
    queue = deque([start])
    while queue:
        label, x, y = queue.popleft()
        info = by_label[label]
        here = tile(info, x, y)
        for d, (dx, dy) in DIRS.items():
            nx, ny = x + dx, y + dy
            nexts = []
            if inside(info, nx, ny):
                ahead = tile(info, nx, ny)
                if (d, here, ahead) in ledges:
                    nexts.append((label, nx + dx, ny + dy))
                elif passable(label, nx, ny, here):
                    nexts.append((label, nx, ny))
            elif CONNECTION_OF[d] in info["conns"]:
                tconst, off = info["conns"][CONNECTION_OF[d]]
                target = by_label[const_label[tconst]]
                if d in ("up", "down"):
                    tx, ty = nx - 2 * off, (target["h"] * 2 - 1 if d == "up" else 0)
                else:
                    tx, ty = (target["w"] * 2 - 1 if d == "left" else 0), ny - 2 * off
                if passable(target["label"], tx, ty):
                    nexts.append((target["label"], tx, ty))
            for step in nexts:
                for state in arrive(*step):
                    if state not in seen and inside(by_label[state[0]], state[1], state[2]):
                        seen[state] = (label, x, y)
                        queue.append(state)
    return seen


def route_to(seen, label):
    """The maps passed through on the way to the first state found in label."""
    state = next((s for s in seen if s[0] == label), None)
    path = []
    while state:
        if not path or path[-1] != state[0]:
            path.append(state[0])
        state = seen[state]
    return path[::-1]


def encounter_steps(info, steps):
    warps = {(x, y) for x, y, _, _ in info["warps"]}
    count = 0
    for x, y in steps:
        if (x, y) in warps:
            continue
        t = tile(info, x, y, right=True)
        if info["grass"] is not None and t == info["grass"]:
            count += 1
        elif info["tileset"] == "FOREST" and t == FOREST_EXTRA_GRASS:
            count += 1
        elif info["indoor"] and info["tileset"] not in ("FOREST", "VOLCANO"):
            count += 1
    return count


def fishing_steps(info, steps, water_tilesets):
    if info["tileset"] not in water_tilesets:
        return 0
    water = {0x14}
    if info["tileset"] not in ("SHIP_PORT", "FACILITY", "CAVERN", "VOLCANO"):
        water |= {0x32, 0x48}
    count = 0
    for x, y in steps:
        for dx, dy in DIRS.values():
            nx, ny = x + dx, y + dy
            if 0 <= nx < info["w"] * 2 and 0 <= ny < info["h"] * 2 and tile(info, nx, ny) in water:
                count += 1
                break
    return count


def main():
    maps, by_label, pairs, ledges, water_tilesets, ocean = load()
    failed = False
    for stage, cut, gate_maps, gate_tables, beyond in STAGES:
        seen = explore(maps, by_label, pairs, ledges, cut)
        per_map = {}
        for label, x, y in seen:
            per_map.setdefault(label, set()).add((x, y))
        print(f"{stage}: {len(per_map)} maps reachable")
        for label in gate_maps:
            n = encounter_steps(by_label[label], per_map.get(label, set()))
            print(f"  {'ok  ' if n else 'FAIL'} {label:<16} {n:>4} encounter steps")
            failed |= n == 0
        if gate_tables:
            fishable = {label: fishing_steps(by_label[label], per_map.get(label, set()), water_tilesets)
                        for label, info in by_label.items() if info["const"] in ocean}
            spots = {label: n for label, n in fishable.items() if n}
            print(f"  {'ok  ' if spots else 'FAIL'} ocean Good Rod: "
                  + ", ".join(f"{label} {n}" for label, n in sorted(spots.items())))
            failed |= not spots
        for label in beyond:
            leaked = label in per_map
            print(f"  {'FAIL' if leaked else 'ok  '} {label} out of reach"
                  + (": " + " > ".join(route_to(seen, label)) if leaked else ""))
            failed |= leaked
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
