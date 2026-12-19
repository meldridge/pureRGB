"""Trainer rosters: the fights R4 gives themed teams, and the ones it must not touch.

Every fight runs through the game's own ReadTrainer with the values its script
sets: map, opponent, party number, leader number and both starter balls. The
result (party count and species, each Pokemon's whole party struct, and the
payout) is compared with what released R3 built, frozen in r3_rosters.json.

R4 expectations that R3 does not meet yet are listed in PENDING: they print as
TODO instead of failing, and fail once they pass, so the list stays honest.

Freeze the fixture once, from the released R3 ROM:
  cd tools && python3 -m randotest.rosters --freeze ../path/to/r3/pokered.gbc
"""

import hashlib
import json
import sys
from pathlib import Path

from .harness import *  # noqa: F401,F403

FIXTURE = Path(__file__).with_name("r3_rosters.json")
SEED = "AAAA"
# randomizer settings off in each state; None for an ordinary game
STATES = {"ordinary": None, "on": (), "no STARTERS": ("RANDO_STARTERS",),
          "no TRAINERS": ("RANDO_TRAINERS",), "neither": ("RANDO_TRAINERS", "RANDO_STARTERS")}
# states where R4 must build exactly what R3 did, for every fight
TRAINERS_OFF = ("ordinary", "no TRAINERS", "neither")
# seeds for checking variety across games
VARIETY_SEEDS = ("AAAA", "GREEN", "B", "ZZZZZZZZ", "SEED1", "PEWTER", "LANCE", "Q7")

# The eight badge Gyms: map, leader number, default type, leader party, others.
GYMS = [
    ("PEWTER_GYM", 1, "ROCK", ("BROCK", 1), [("JR_TRAINER_M", 1)]),
    ("CERULEAN_GYM", 2, "WATER", ("MISTY", 1), [("JR_TRAINER_F", 1), ("SWIMMER", 1)]),
    ("VERMILION_GYM", 3, "ELECTRIC", ("LT_SURGE", 1),
     [("SOLDIER", 1), ("SOLDIER", 2), ("ROCKER", 1)]),
    ("CELADON_GYM", 4, "GRASS", ("ERIKA", 1),
     [("LASS", 17), ("LASS", 18), ("BEAUTY", 1), ("BEAUTY", 2), ("BEAUTY", 3),
      ("JR_TRAINER_F", 11), ("COOLTRAINER_F", 1)]),
    ("FUCHSIA_GYM", 5, "POISON", ("KOGA", 1),
     [("JUGGLER", 3), ("JUGGLER", 4), ("JUGGLER", 7), ("JUGGLER", 8), ("TAMER", 1), ("TAMER", 2)]),
    ("SAFFRON_GYM", 6, "PSYCHIC_TYPE", ("SABRINA", 1),
     [("CHANNELER", 22), ("CHANNELER", 23), ("CHANNELER", 24), ("PSYCHIC_TR", 1),
      ("PSYCHIC_TR", 2), ("PSYCHIC_TR", 3), ("PSYCHIC_TR", 4)]),
    ("CINNABAR_GYM", 7, "FIRE", ("BLAINE", 1),
     [("SUPER_NERD", 9), ("SUPER_NERD", 10), ("BURGLAR", 4), ("BURGLAR", 5), ("BURGLAR", 6),
      ("FIREFIGHTER", 1), ("FIREFIGHTER", 2)]),
    ("VIRIDIAN_GYM", 8, "GROUND", ("GIOVANNI", 3),
     [("COOLTRAINER_M", 1), ("COOLTRAINER_M", 9), ("COOLTRAINER_M", 10), ("BLACKBELT", 6),
      ("BLACKBELT", 7), ("BLACKBELT", 8), ("TAMER", 3), ("TAMER", 4)]),
]
GYM_OBJECT_FILES = {"PEWTER_GYM": "PewterGym", "CERULEAN_GYM": "CeruleanGym",
                    "VERMILION_GYM": "VermilionGym", "CELADON_GYM": "CeladonGym",
                    "FUCHSIA_GYM": "FuchsiaGym", "SAFFRON_GYM": "SaffronGym",
                    "CINNABAR_GYM": "CinnabarGym", "VIRIDIAN_GYM": "ViridianGym"}
ELITE_FOUR = [("LORELEIS_ROOM", 9, "LORELEI"), ("BRUNOS_ROOM", 10, "BRUNO"),
              ("AGATHAS_ROOM", 11, "AGATHA"), ("LANCES_ROOM", 12, "LANCE")]
ARENA_LEADERS = {"BROCK": 1, "MISTY": 2, "LT_SURGE": 3, "ERIKA": 4, "KOGA": 5, "SABRINA": 6,
                 "BLAINE": 7, "LORELEI": 9, "BRUNO": 10, "AGATHA": 11, "LANCE": 12}


def fight(map_const, cls, party, leader=0, player=1, rival=2):
    """One fight as its script sets it up; balls are STARTER1-3 by number."""
    return {"map": map_const, "class": cls, "party": party, "leader": leader,
            "player": player, "rival": rival}


def key(f):
    return f"{f['map']}:{f['class']}:{f['party']}"


def rival_balls(party):
    """(player, rival) for the rival's party n: he holds STARTER n, the ball
    that beats the player's."""
    rival = (party - 1) % 3 + 1
    return {1: 3, 2: 1, 3: 2}[rival], rival


def oak_balls(party):
    """(player, rival) for Oak's party n: the player holds STARTER n."""
    return party, {1: 2, 2: 3, 3: 1}[party]


def targets():
    """The 62 map/class/party fights R4 selects teams for."""
    out = []
    for map_const, leader, _, (cls, party), others in GYMS:
        out.append(fight(map_const, cls, party, leader))
        out += [fight(map_const, c, p) for c, p in others]
    out += [fight(m, cls, 1, leader) for m, leader, cls in ELITE_FOUR]
    for party in (1, 2, 3):
        player, rival = rival_balls(party)
        out.append(fight("CHAMPIONS_ROOM", "RIVAL3", party, 0, player, rival))
    out += [fight("ROCKET_HIDEOUT_B4F", "GIOVANNI", 1), fight("SILPH_CO_11F", "GIOVANNI", 2)]
    for party in (1, 2, 3):
        player, rival = oak_balls(party)
        out.append(fight("CERULEAN_CAVE_2F", "PROF_OAK", party, 0, player, rival))
    out.append(fight("SECRET_LAB", "CHIEF", 1, 13))
    return out


def controls():
    """Fights R4 leaves as R3 builds them in every state."""
    out = []
    for cls, leader in ARENA_LEADERS.items():
        out += [fight("CHAMP_ARENA", cls, p, leader) for p in (2, 3)]
    out += [fight("CHAMP_ARENA", "GIOVANNI", 4, 8)]  # unused, the Gym's leader number
    out += [fight("CHAMP_ARENA", "GYM_GUIDE", p, 13) for p in (1, 2)]  # the Chief's number
    for party in range(4, 10):
        player, rival = rival_balls(party)
        out.append(fight("CHAMP_ARENA", "RIVAL3", party, 0, player, rival))
    for party in (1, 2, 3):
        player, rival = rival_balls(party)
        out.append(fight("OAKS_LAB", "RIVAL1", party, 0, player, rival))
        out.append(fight("SS_ANNE_2F", "RIVAL2", party, 0, player, rival))
    out += [
        fight("ROUTE_12", "GAMBLER", 9),         # the Metronome-only fight
        fight("ROUTE_12", "JR_TRAINER_M", 9),    # a Gym class outside its Gym
        fight("ROUTE_3", "LASS", 1),
        fight("FIGHTING_DOJO", "BLACKBELT", 1),  # an ordinary Dojo fight
        fight("ROCKET_HIDEOUT_B4F", "ROCKET", 16),
        fight("SECRET_LAB", "SOLDIER", 5),
        fight("ROUTE_3", "JR_TRAINER_M", 1),     # a Gym party out of its Gym: the map decides
    ]
    return out


class Rosters:
    """Runs ReadTrainer for fights in the states above."""

    def __init__(self, rom, syms):
        self.rom, self.syms = rom, syms
        tc = (ROOT / "constants/trainer_constants.asm").read_text()
        offset = int(re.search(r"DEF OPP_ID_OFFSET\s+EQU\s+(\d+)", tc).group(1))
        self.opp = {name: offset + int(n, 16) for name, n in
                    re.findall(r"trainer_const (\w+)\s*;\s*\$([0-9A-Fa-f]+)", tc)}
        self.maps = {m: i for i, m in enumerate(re.findall(
            r"^\s*map_const (\w+),", (ROOT / "constants/map_constants.asm").read_text(), re.M))}
        self.index = {n: i for i, n in parse_species_constants().items()}
        self.name = parse_species_constants()
        self.templates = {}

    def template(self, state, seed=SEED):
        off = STATES[state]
        if off is None:
            return None
        if (seed, off) not in self.templates:
            self.templates[(seed, off)] = primed(self.rom, self.syms, seed, list(off) or None)
        return self.templates[(seed, off)]

    def setup(self, cpu, f):
        s, ram = self.syms, cpu.ram
        starters = (self.index["CHARMANDER"], self.index["SQUIRTLE"], self.index["BULBASAUR"])
        ram[s["hLoadedROMBank"][1]] = cpu.bank
        ram[s["wLinkState"][1]] = 0
        ram[s["wCurMap"][1]] = self.maps[f["map"]]
        ram[s["wCurOpponent"][1]] = self.opp[f["class"]]
        ram[s["wTrainerNo"][1]] = f["party"]
        ram[s["wGymLeaderNo"][1]] = f["leader"]
        ram[s["wPlayerStarter"][1]] = starters[f["player"] - 1]
        ram[s["wRivalStarter"][1]] = starters[f["rival"] - 1]
        base = s["wTrainerBaseMoney"][1]
        ram[base:base + 2] = b"\x12\x34"

    def party(self, cpu):
        s, ram = self.syms, cpu.ram
        count = s["wEnemyPartyCount"][1]
        n = ram[count]
        mons = s["wEnemyMon1"][1]
        money = s["wAmountMoneyWon"][1]
        # count and species list, each Pokemon's party struct, the payout
        return bytes(ram[count:count + 8]) + bytes(ram[mons:mons + 44 * n]) + bytes(ram[money:money + 3])

    def run(self, f, state, seed=SEED, cpu=None):
        """The party bytes for fight f; with cpu, on that machine as it stands."""
        if cpu is None:
            cpu = Cpu(self.rom, self.syms["ReadTrainer"][0])
            template = self.template(state, seed)
            if template is not None:
                cpu.ram[:] = template.ram
        self.setup(cpu, f)
        cpu.steps = 0
        cpu.run(self.syms["ReadTrainer"][1])
        return self.party(cpu), cpu

    def mons(self, data):
        """[(species, level, flags, moves)] from party bytes."""
        n = data[0]
        out = []
        for i in range(n):
            m = data[8 + 44 * i:8 + 44 * (i + 1)]
            out.append((m[0], m[33], m[7], tuple(m[8:12])))
        return out

    def describe(self, data):
        return ", ".join(f"{self.name.get(sp, sp)} {lv}" for sp, lv, _, _ in self.mons(data))


def digest(data):
    return hashlib.sha256(data).hexdigest()[:16]


def freeze(rom_path):
    if FIXTURE.exists():
        raise SystemExit(f"{FIXTURE.name} exists: the R3 baseline is frozen; never refresh it")
    rom = Path(rom_path).read_bytes()
    syms = load_symbols(Path(rom_path).with_suffix(".sym"))
    r = Rosters(rom, syms)
    out = {"rom": Path(rom_path).name, "seed": SEED, "parties": {}, "ordinary": {}}
    for f in targets() + controls():
        k = key(f)
        out["parties"][k] = {}
        for state in STATES:
            data, _ = r.run(f, state)
            out["parties"][k][state] = digest(data)
            if state == "ordinary":
                out["ordinary"][k] = r.describe(data)
    FIXTURE.write_text(json.dumps(out, indent=1, sort_keys=True) + "\n")
    print(f"froze {len(out['parties'])} fights in {len(STATES)} states")


def inventory_test(check):
    """The fight lists agree with the maps: every trainer in each Gym is listed,
    and the target count is the plan's 62."""
    problems = []
    for map_const, _, _, leader, others in GYMS:
        text = (ROOT / f"data/maps/objects/{GYM_OBJECT_FILES[map_const]}.asm").read_text()
        found = sorted((c, int(p)) for c, p in re.findall(r"OPP_(\w+),\s*(\d+)", text))
        if found != sorted([leader] + others):
            problems.append(f"{map_const}: maps have {found}")
    keys = [key(f) for f in targets()]
    check("rosters: each Gym's listed trainers are the ones on its map", not problems,
          "; ".join(problems))
    check("rosters: 62 distinct target fights, none also a control",
          len(keys) == len(set(keys)) == 62 and not set(keys) & {key(f) for f in controls()},
          f"{len(keys)} listed, {len(set(keys))} distinct")


def baseline_test(r, fixture, check):
    """With TRAINERS off, every fight is as R3 built it; the controls are as R3
    built them in every state."""
    parties = fixture["parties"]
    missing = [key(f) for f in targets() + controls() if key(f) not in parties]
    check("rosters: the R3 fixture covers every fight", not missing, f"{missing}")
    if missing:
        return
    for label, fights, states in (("target", targets(), TRAINERS_OFF),
                                  ("control", controls(), tuple(STATES))):
        for state in states:
            changed = [key(f) for f in fights if digest(r.run(f, state)[0]) != parties[key(f)][state]]
            check(f"rosters: every {label} fight in state '{state}' is as R3 built it",
                  not changed, f"{changed}")


def leak_test(r, fixture, check):
    """A themed fight leaves nothing behind: the Arena fight after it, on the
    same machine, is as R3 built it."""
    parties = fixture["parties"]
    for first, then in ((fight("CHAMPIONS_ROOM", "RIVAL3", 1, 0, 3, 1),
                         fight("CHAMP_ARENA", "RIVAL3", 4, 0, 3, 1)),
                        (fight("LANCES_ROOM", "LANCE", 1, 12), fight("CHAMP_ARENA", "LANCE", 2, 12)),
                        (fight("PEWTER_GYM", "BROCK", 1, 1), fight("CHAMP_ARENA", "BROCK", 2, 1))):
        _, cpu = r.run(first, "on")
        data, _ = r.run(then, "on", cpu=cpu)
        check(f"rosters: after {key(first)}, {key(then)} is as R3 built it",
              digest(data) == parties[key(then)]["on"], r.describe(data))


# R4 expectations the ROM doesn't meet yet: TODO until they pass.
PENDING = set()


def prototype_test(r, check):
    """What the Pewter, Lance and Champion prototypes must deliver with
    TRAINERS on, whatever STARTERS is."""
    from generate_species_pool import parse_base_stat_files, parse_species_types
    types = parse_species_types(parse_base_stat_files())

    def typed(species, t):
        return t in types.get(r.name.get(species), ())

    def expect(label, ok, detail=""):
        if label in PENDING:
            if ok:
                check(f"{label} (now passes: take it out of PENDING)", False)
            else:
                print(f"  [TODO] {label}")
        else:
            check(label, ok, detail)

    lineups = {}
    for f in (fight("PEWTER_GYM", "JR_TRAINER_M", 1), fight("PEWTER_GYM", "BROCK", 1, 1),
              fight("LANCES_ROOM", "LANCE", 1, 12)) + tuple(
              fight("CHAMPIONS_ROOM", "RIVAL3", p, 0, *rival_balls(p)) for p in (1, 2, 3)):
        ordinary = r.mons(r.run(f, "ordinary")[0])
        lineups[key(f)] = {"ordinary": ordinary, "games": []}
        for seed in VARIETY_SEEDS:
            for state in ("on", "no STARTERS"):
                lineups[key(f)]["games"].append((seed, state, r.mons(r.run(f, state, seed)[0])))

    def games(k):
        return lineups[k]["games"]

    def shape_kept(k):
        """Same levels and palette flags by slot as the ordinary game."""
        want = [(lv, fl) for _, lv, fl, _ in lineups[k]["ordinary"]]
        return all([(lv, fl) for _, lv, fl, _ in mons] == want for _, _, mons in games(k))

    def distinct(k):
        return all(len({sp for sp, _, _, _ in mons}) == len(mons) for _, _, mons in games(k))

    def varies(k, slots=None):
        picks = {tuple(mons[i][0] for i in (slots or range(len(mons))))
                 for _, _, mons in games(k)}
        return len(picks) >= 2

    for cls, party in (("JR_TRAINER_M", 1), ("BROCK", 1)):
        k = f"PEWTER_GYM:{cls}:{party}"
        expect(f"R4 Pewter: {cls} {party} keeps its levels and palettes, no species twice",
               shape_kept(k) and distinct(k))
        expect(f"R4 Pewter: {cls} {party} fields only Rock types",
               all(typed(sp, "ROCK") for _, _, mons in games(k) for sp, _, _, _ in mons))
        expect(f"R4 Pewter: {cls} {party} varies between seeds", varies(k))

    move = {name: int(n, 16) for name, n in re.findall(
        r"^\s*const (\w+)\s*;\s*([0-9a-fA-F]+)",
        (ROOT / "constants/move_constants.asm").read_text(), re.M)}
    expect("R4 Pewter: Brock's second slot still gets Bide",
           all(move["BIDE"] in mons[1][3] for _, _, mons in games("PEWTER_GYM:BROCK:1")))

    def moves_follow_species(k):
        """In a custom moveset party, a slot keeping its species keeps its
        custom moves; a slot that changed species never gets the old ones."""
        ordinary = lineups[k]["ordinary"]
        for _, _, mons in games(k):
            for (sp, _, _, ms), (osp, _, _, oms) in zip(mons, ordinary):
                if (sp == osp) != (ms == oms):
                    return False
        return True

    for k in ["LANCES_ROOM:LANCE:1"] + [f"CHAMPIONS_ROOM:RIVAL3:{p}" for p in (1, 2, 3)]:
        expect(f"R4 {k}: custom moves stay with the species they were written for",
               moves_follow_species(k))
    victreebel = [mons[i][3] for _, _, mons in games("LANCES_ROOM:LANCE:1")
                  for i in range(len(mons)) if r.name.get(mons[i][0]) == "VICTREEBEL"]
    expect("R4 Lance: Victreebel gets its own moves, not the slot's custom ones",
           victreebel and all(ms == tuple(move[m] for m in
                                         ("VICEGRIP", "EGG_BOMB", "SELFDESTRUCT", "GROWTH"))
                              for ms in victreebel), f"{len(victreebel)} seen")

    k = "LANCES_ROOM:LANCE:1"
    expect("R4 Lance: keeps his levels and slot four's palette", shape_kept(k))
    expect("R4 Lance: no species twice", distinct(k))
    expect("R4 Lance: a Dragon ace and at least three Dragon slots",
           all(typed(mons[-1][0], "DRAGON") and sum(typed(sp, "DRAGON") for sp, _, _, _ in mons) >= 3
               for _, _, mons in games(k)))
    expect("R4 Lance: varies between seeds", varies(k))

    champion = [f"CHAMPIONS_ROOM:RIVAL3:{p}" for p in (1, 2, 3)]
    expect("R4 Champion: keeps his levels and palettes", all(shape_kept(k) for k in champion))
    expect("R4 Champion: no species twice, whatever his starter becomes",
           all(distinct(k) for k in champion))
    expect("R4 Champion: slot 1 is still his bird",
           all(mons[0][0] == lineups[k]["ordinary"][0][0] for k in champion for _, _, mons in games(k)))
    expect("R4 Champion: slots 2-5 vary between seeds, for each of his three parties",
           all(varies(k, range(1, 5)) for k in champion))


def generator_test(check):
    """tools/randogen/rosters.py passes as written, and refuses an upstream
    change it hasn't reviewed or data the ROM can't use."""
    import copy
    from randogen import rosters as source
    check("roster source: no problems", not source.check(), "; ".join(source.check()))
    parties = source.PARTIES.read_text()
    pewter_objects, pewter_script = source.map_sources()["pewtergym"]
    base = copy.deepcopy(source.ENCOUNTERS)

    def edited(change):
        encounters = copy.deepcopy(base)
        change(encounters)
        return encounters

    def by_name(encounters, name):
        return next(e for e in encounters if e["name"] == name)

    def lance_moves(moves):
        def change(encounters):
            by_name(encounters, "Lance")["options"][0] = {
                "slots": (None, None, None, "VICTREEBEL", None, None), "moves": {3: moves}}
        return change

    arena_lance = source.parse_parties()[("LANCE", 2)].items
    cases = [
        ("a renumbered trainer",
         {"parties_text": parties.replace("; Pewter Gym\n\tdb 11, DIGLETT, SANDSHREW, 0\n", "; Pewter Gym\n", 1)},
         "PEWTER_GYM JR_TRAINER_M 1: the party is now"),
        ("a changed party length",
         {"parties_text": parties.replace("$FF, 12, GEODUDE, 14, ONIX, 0", "$FF, 12, GEODUDE, 14, ONIX, 14, RHYHORN, 0", 1)},
         "PEWTER_GYM BROCK 1: the party is now"),
        ("a new Gym trainer",
         {"objects": {"pewtergym": (pewter_objects + "\tobject_event 1, 1, SPRITE_X, STAY, DOWN, T, OPP_LASS, 9\n",
                                    pewter_script)}},
         "PEWTER_GYM: trainers with no encounter"),
        ("an id used twice",
         {"encounters": edited(lambda e: by_name(e, "Brock").update(id=1))}, "id reused"),
        ("more options than a byte holds",
         {"encounters": edited(lambda e: by_name(e, "Brock").update(options=[("GEODUDE", "ONIX")] * 256))},
         "256 options, not 1-255"),
        ("an Arena party",
         {"encounters": edited(lambda e: by_name(e, "Lance")["keys"].append(("CHAMP_ARENA", "LANCE", 2, arena_lance)))},
         "outside CUSTOM_PARTY_KEYS"),
        ("a species with no damaging move",
         {"encounters": edited(lambda e: by_name(e, "Pewter Gym trainer")["options"].append(("DITTO", "GEODUDE")))},
         "DITTO has no damaging move"),
        ("authored moves it can't learn",
         {"encounters": edited(lance_moves(("RAZOR_LEAF", "THUNDERBOLT", "NO_MOVE", "NO_MOVE")))},
         "VICTREEBEL can't learn ['THUNDERBOLT']"),
        ("authored moves with a gap",
         {"encounters": edited(lance_moves(("RAZOR_LEAF", "NO_MOVE", "SLAM", "NO_MOVE")))},
         "authored moves must be 1-4 known moves"),
    ]
    for label, args, expected in cases:
        problems = source.check(**args)
        check(f"roster source refuses {label}", any(expected in p for p in problems),
              "; ".join(problems) or "no problems")
    check("roster source accepts learnable authored moves",
          not source.check(encounters=edited(lance_moves(("RAZOR_LEAF", "EGG_BOMB", "SLUDGE", "NO_MOVE")))))


def themed_test(r, check):
    """Every target fight, TRAINERS on, over the variety seeds: it fields one
    of its encounter's options (the starter slots aside), keeps the party's
    levels and palettes, has no species twice, still gets its leader's or
    class's special move, and varies between seeds."""
    from randogen import rosters as source
    parties = source.parse_parties()
    lone, team = source.parse_special_moves()
    move = {name: int(n, 16) for name, n in re.findall(
        r"^\s*const (\w+)\s*;\s*([0-9a-fA-F]+)",
        (ROOT / "constants/move_constants.asm").read_text(), re.M)}
    fights = {key(f): f for f in targets()}
    encounter = {f"{m}:{c}:{n}": enc for enc in source.ENCOUNTERS for m, c, n, _ in enc["keys"]}
    check("rosters: every target fight has an encounter, and nothing else does",
          set(encounter) == set(fights), f"{sorted(set(encounter) ^ set(fights))}")
    problems = {"option": [], "shape": [], "twice": [], "moves": [], "variety": []}
    for k, f in fights.items():
        enc = encounter.get(k)
        if enc is None:
            continue
        own = [sp for _, sp in parties[(f["class"], f["party"])].mons]
        allowed = []
        for o in map(source.option, enc["options"]):
            allowed.append([sp or orig for sp, orig in zip(o["slots"], own)])
        ordinary = r.mons(r.run(f, "ordinary")[0])
        seen = set()
        for seed in VARIETY_SEEDS:
            mons = r.mons(r.run(f, "on", seed)[0])
            names = [r.name.get(sp) for sp, _, _, _ in mons]
            # the starter slot (the rival's last, Oak's fifth) follows STARTERS
            starter = {"rival": len(own) - 1, "oak": 4}.get(enc.get("starter"))
            fixed = [i for i in range(len(own)) if i != starter]
            if not any(all(names[i] == a[i] for i in fixed) for a in allowed):
                problems["option"].append(f"{k} {seed}: {names}")
            if [(lv, fl) for _, lv, fl, _ in mons] != [(lv, fl) for _, lv, fl, _ in ordinary]:
                problems["shape"].append(f"{k} {seed}")
            if len(set(names)) != len(names):
                problems["twice"].append(f"{k} {seed}: {names}")
            party = parties[(f["class"], f["party"])]
            if party.form in ("$FF", "$FE"):
                if 1 <= f["leader"] <= len(lone):
                    slot, index, m = lone[f["leader"] - 1]
                elif f["class"] in team:
                    slot, index, m = 5, 1, team[f["class"]]
                else:
                    slot = None
                if slot is not None and mons[slot][3][index] != move[m]:
                    problems["moves"].append(f"{k} {seed}: slot {slot + 1} lacks {m}")
            seen.add(tuple(names))
        if len(enc["options"]) > 1 and len(seen) < 2:
            problems["variety"].append(k)
    check("rosters: every themed fight fields one of its options", not problems["option"],
          "; ".join(problems["option"][:5]))
    check("rosters: every themed fight keeps its levels and palettes", not problems["shape"],
          "; ".join(problems["shape"][:5]))
    check("rosters: no themed fight fields a species twice", not problems["twice"],
          "; ".join(problems["twice"][:5]))
    check("rosters: leaders' and Agatha's special moves still land", not problems["moves"],
          "; ".join(problems["moves"][:5]))
    check("rosters: every themed fight varies over the variety seeds", not problems["variety"],
          f"{problems['variety']}")


def authored_moves_test(r, check):
    """The ROM writes a lineup's authored moves, though no lineup has any yet:
    Lance's fight runs with sRandoRoster pointed at one made up in spare SRAM,
    Charizard in slot 2 with its own moves, Victreebel in slot 4 authored."""
    import generate_species_pool as gen
    from randogen.rosters_survey import moves_at
    move = {name: int(n, 16) for name, n in re.findall(
        r"^\s*const (\w+)\s*;\s*([0-9a-fA-F]+)",
        (ROOT / "constants/move_constants.asm").read_text(), re.M)}
    authored = ("RAZOR_LEAF", "EGG_BOMB", "SLUDGE", "NO_MOVE")
    s = r.syms
    lance = fight("LANCES_ROOM", "LANCE", 1, 12)
    ordinary = r.mons(r.run(lance, "ordinary")[0])
    lineup = (bytes([6, 0, r.index["CHARIZARD"], 0, r.index["VICTREEBEL"], 0, 0, 0b001000])
              + bytes(move[m] for m in authored))
    at = s["sRandoScratchEnd"][1] + 0x10
    cpu = Cpu(r.rom, s["ReadTrainer"][0])
    cpu.ram[:] = r.template("on").ram
    r.setup(cpu, lance)
    cpu.pc = s["ReadTrainer"][1]
    cpu.push(0xF000)
    planted = False
    while cpu.pc != 0xF000:
        if not planted and (cpu.bank, cpu.pc) == s["RandoRemapPartySpecies"]:
            cpu.ram[at:at + len(lineup)] = lineup
            cpu.ram[s["sRandoRoster"][1]:s["sRandoRoster"][1] + 2] = bytes([at & 0xFF, at >> 8])
            planted = True
        cpu.step()
    mons = r.mons(r.party(cpu))
    files = gen.parse_base_stat_files()
    natural = moves_at(gen.parse_level1_moves(files).get("CHARIZARD", []),
                       gen.parse_learnsets()["CHARIZARD"], mons[1][1])
    check("rosters: the planted lineup was used",
          planted and [r.name.get(m[0]) for m in mons][1:4:2] == ["CHARIZARD", "VICTREEBEL"],
          r.describe(r.party(cpu)))
    check("rosters: an authored slot gets the lineup's moves",
          mons[3][3] == tuple(move[m] for m in authored), f"{mons[3][3]}")
    check("rosters: a changed slot without authored moves gets its own",
          mons[1][3] == tuple(move[m] for m in natural + ["NO_MOVE"] * (4 - len(natural))),
          f"{mons[1][3]} vs {natural}")
    check("rosters: kept slots keep the party's custom moves",
          all(mons[i][3] == ordinary[i][3] for i in (0, 2, 4, 5)))


def run(ctx, check):
    print("rosters")
    inventory_test(check)
    generator_test(check)
    if not FIXTURE.exists():
        check("rosters: the R3 fixture exists", False, f"freeze {FIXTURE.name} from the R3 ROM")
        return
    fixture = json.loads(FIXTURE.read_text())
    r = Rosters(ctx.rom, ctx.syms)
    baseline_test(r, fixture, check)
    leak_test(r, fixture, check)
    prototype_test(r, check)
    themed_test(r, check)
    authored_moves_test(r, check)
    print(f"  {len(PENDING)} R4 expectations pending")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--freeze":
        freeze(sys.argv[2])
    else:
        raise SystemExit(__doc__)
