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
import math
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
# (seed, state) games the themed checks look at
THEMED_GAMES = ([(s, "on") for s in VARIETY_SEEDS]
                + [(s, "no STARTERS") for s in VARIETY_SEEDS[:3]])
# with the variety seeds, these field every option of every themed fight
# (TRAINERS and STARTERS on); found with --option-seeds
# more seeds for joint_variety_test
JOINT_SEEDS = tuple(f"J{n}" for n in range(1, 20))
OPTION_SEEDS = ("OPT2", "OPT3", "OPT4", "OPT8", "OPT11")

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
        self.themed_cache = {}

    def themed(self, f, seed, state="on"):
        """The party bytes for fight f with TRAINERS on; kept, since several
        tests look at the same games."""
        k = (key(f), seed, state)
        if k not in self.themed_cache:
            self.themed_cache[k] = self.run(f, state, seed)[0]
        return self.themed_cache[k]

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


# Training sessions: map, then the opponents its script picks from (party 1)
TRAINING = [("VERMILION_FITNESS_CLUB", ("FITNESS_GIRL", "SPRINTER", "SAILOR", "BEAUTY")),
            ("CELADON_BACK_ALLEY", ("BIKER", "CUE_BALL", "ROCKER", "GAMBLER")),
            ("FIGHTING_DOJO", ("BLACKBELT", "FIST_FIGHTER", "TAMER", "COOLTRAINER_F"))]


def exclusions_test(r, check):
    """Training sessions, link battles and wild battles stay as R3 has them
    with TRAINERS on: R4 picks no lineup and changes nothing."""
    from emutest.helpers import parse_asm_constants
    s = r.syms
    event = parse_asm_constants("constants/event_constants.asm")["EVENT_IN_FITNESS_BATTLE"]
    flag = s["wEventFlags"][1] + event // 8

    def run(f, state, training=False, link=0):
        cpu = Cpu(r.rom, s["ReadTrainer"][0])
        cpu.ram[:] = r.template(state).ram
        r.setup(cpu, f)
        cpu.ram[s["wLinkState"][1]] = link
        if training:
            cpu.ram[flag] |= 1 << event % 8
            cpu.ram[s["wFitnessOpponentLevel"][1]] = 40
            cpu.ram[s["wFitnessOpponentMonCount"][1]] = 3
        cpu.ram[s["sRandoRoster"][1]:s["sRandoRoster"][1] + 2] = b"\xAB\xCD"
        cpu.run(s["ReadTrainer"][1])
        roster = cpu.ram[s["sRandoRoster"][1]:s["sRandoRoster"][1] + 2]
        return r.party(cpu), bytes(roster)

    def allowed(label):
        bank, addr = s[label]
        at = bank * 0x4000 + addr - 0x4000
        return set(r.rom[at:at + 32])

    # Training picks its Pokemon with Random, which on binjgb reads the
    # divider, so the check is what R3 does rather than the same bytes: no
    # lineup, and only the site's own Pokemon, unchanged, at the chosen level.
    sites = {"VERMILION_FITNESS_CLUB": "VermilionFitnessClubAllowedPokemon",
             "CELADON_BACK_ALLEY": "CeladonBackAlleyAllowedPokemon"}
    changed = []
    sessions = [fight(m, c, 1) for m, classes in TRAINING for c in classes]
    # Celadon Gym's Beauty 1 is a themed fight: as a training opponent on the
    # Gym's own map only the training check keeps it out
    for f in sessions + [fight("CELADON_GYM", "BEAUTY", 1)]:
        data, roster = run(f, "on", training=True)
        mons = r.mons(data)
        pool = allowed(sites.get(f["map"], "FightingDojoAllowedPokemon"))
        if (roster != b"\0\0" or len(mons) != 3
                or any(sp not in pool or lv != 40 for sp, lv, _, _ in mons)):
            changed.append(f"{key(f)}: {r.describe(data)}")
    check(f"rosters: {len(sessions) + 1} training sessions pick no lineup and field their own Pokemon",
          not changed, "; ".join(changed[:4]))
    _, roster = run(fight("CELADON_GYM", "BEAUTY", 1), "on")
    check("rosters: the same Beauty outside training does pick a lineup", roster != b"\0\0")

    brock = fight("PEWTER_GYM", "BROCK", 1, 1)
    on, roster = run(brock, "on", link=1)
    off, _ = run(brock, "no TRAINERS", link=1)
    check("rosters: a link battle reads no trainer party, TRAINERS on or off",
          on == off and roster == b"\xAB\xCD")

    callers = [str(p.relative_to(ROOT)) for p in ROOT.glob("**/*.asm")
               if "RandoRemapPartySpecies" in p.read_text(errors="ignore")
               and p.name not in ("trainers.asm",)]
    check("rosters: only ReadTrainer remaps party species, so wild battles never see a lineup",
          callers == ["engine/battle/read_trainer_party.asm"], f"{callers}")


def determinism_test(r, fixture, check):
    """A seed fields the same teams however the game reaches the fight: each
    fight twice in a row, all of them in reverse order on one machine with
    an Arena fight after each, after the cached tables are thrown away, and
    with each unrelated setting changed."""
    s = r.syms

    def read(data):
        """The bytes the game reads: a bigger party before leaves its
        species past the list's terminator, as in the ordinary game."""
        end = 2 + data[0]
        return data[:end] + bytes(8 - end) + data[8:]

    fights = targets()
    fresh = {key(f): r.themed(f, SEED) for f in fights}
    arena = [f for f in controls() if f["map"] == "CHAMP_ARENA"]
    differ, cpu = [], None
    for i, f in enumerate(reversed(fights)):
        for _ in range(2):
            data, cpu = r.run(f, "on", SEED, cpu)
            if read(data) != read(fresh[key(f)]):
                differ.append(key(f))
        a = arena[i % len(arena)]
        data, cpu = r.run(a, "on", SEED, cpu)
        if digest(read(data)) != fixture["parties"][key(a)]["on"]:
            differ.append(key(a))
    check("rosters: on one machine, each fight twice in reverse order with Arena fights "
          "between, all as on a fresh one", not differ, f"{differ[:6]}")

    def machine(template, change):
        cpu = Cpu(r.rom, s["ReadTrainer"][0])
        cpu.ram[:] = template.ram
        change(cpu)
        return cpu

    def same_teams(template, change):
        return [key(f) for f in fights
                if r.run(f, "on", SEED, machine(template, change))[0] != fresh[key(f)]]

    at = s["sRandoCacheKey"][1]
    cleared = same_teams(r.template("on"), lambda cpu: cpu.ram.__setitem__(slice(at, at + 11), bytes(11)))
    check("rosters: after the cached tables are thrown away, the same teams", not cleared, f"{cleared[:6]}")
    others = [name for name in RANDO_FLAG_BITS if name not in ("RANDO_TRAINERS", "RANDO_STARTERS")]
    for name in others:
        changed = same_teams(primed(r.rom, s, SEED, [name]), lambda cpu: None)
        check(f"rosters: with {name} off, the same teams", not changed, f"{changed[:6]}")
    flags2 = s["wRandoFlags2"][1]
    changed = same_teams(r.template("on"), lambda cpu: cpu.ram.__setitem__(flags2, SHOPS_BIT))
    check("rosters: with RANDO_SHOPS on, the same teams", not changed, f"{changed[:6]}")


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
        ("authored moves with one twice",
         {"encounters": edited(lance_moves(("RAZOR_LEAF", "RAZOR_LEAF", "SLUDGE", "NO_MOVE")))},
         "VICTREEBEL ends with a gap or a move twice"),
        ("authored moves past the sixth Pokemon",
         {"encounters": edited(lambda e: by_name(e, "Lance")["options"].__setitem__(0, {
             "slots": (None, None, None, "VICTREEBEL", None, None),
             "moves": {3: ("RAZOR_LEAF", "NO_MOVE", "NO_MOVE", "NO_MOVE"),
                       6: ("RAZOR_LEAF", "NO_MOVE", "NO_MOVE", "NO_MOVE")}}))},
         "authored moves for slots [6]"),
        ("a special move leaving a gap",  # Bide goes to Brock's ace's third move
         {"encounters": edited(lambda e: by_name(e, "Brock")["options"].append(("GEODUDE", "DITTO")))},
         "DITTO ends with a gap or a move twice"),
        ("a legendary",
         {"encounters": edited(lambda e: by_name(e, "Champion")["options"].append(
             (None, "MEWTWO", "RHYDON", "EXEGGUTOR", "SNORLAX", None)))},
         "MEWTWO is no ordinary species"),
        ("a change to the Champion's bird",
         {"encounters": edited(lambda e: by_name(e, "Champion")["options"].append(
             ("PIDGEOT", "ALAKAZAM", "RHYDON", "EXEGGUTOR", "SNORLAX", None)))},
         "slot 1: must be KEEP"),
        ("a change to the rival's starter",
         {"encounters": edited(lambda e: by_name(e, "Champion")["options"].append(
             (None, "ALAKAZAM", "RHYDON", "EXEGGUTOR", "SNORLAX", "RATICATE")))},
         "slot 6: must be KEEP"),
        ("a change to Oak's Magneton",
         {"encounters": edited(lambda e: by_name(e, "Prof. Oak")["options"].append(
             ("PIKACHU", "TAUROS", "EXEGGUTOR", "ARCANINE", None, "GYARADOS")))},
         "PROF_OAK 1 option 4 slot 1: must be KEEP"),
        ("the same option twice",
         {"encounters": edited(lambda e: by_name(e, "Brock")["options"].append(("GEODUDE", "ONIX")))},
         "the same option twice"),
        ("the same option twice, its moves listed in another order",
         {"encounters": edited(lambda e: by_name(e, "Lance")["options"].extend([
             {"slots": (None, None, None, "VICTREEBEL", "SEADRA", None),
              "moves": {3: ("RAZOR_LEAF", "NO_MOVE", "NO_MOVE", "NO_MOVE"),
                        4: ("SURF", "NO_MOVE", "NO_MOVE", "NO_MOVE")}},
             {"slots": (None, None, None, "VICTREEBEL", "SEADRA", None),
              "moves": {4: ("SURF", "NO_MOVE", "NO_MOVE", "NO_MOVE"),
                        3: ("RAZOR_LEAF", "NO_MOVE", "NO_MOVE", "NO_MOVE")}}]))},
         "the same option twice"),
        ("Brock's leader number on his junior trainer",
         {"encounters": edited(lambda e: (by_name(e, "Brock").pop("leader"),
                                          by_name(e, "Pewter Gym trainer").update(leader=1)))},
         "PEWTER_GYM JR_TRAINER_M: leader 1, which its script doesn't give JR_TRAINER_M"),
        ("a leader number the script doesn't set",
         {"encounters": edited(lambda e: by_name(e, "Brock").update(leader=2))},
         "PEWTER_GYM: encounters give leader [2], its script sets [1]"),
    ]
    for label, args, expected in cases:
        problems = source.check(**args)
        check(f"roster source refuses {label}", any(expected in p for p in problems),
              "; ".join(problems) or "no problems")
    check("roster source accepts learnable authored moves",
          not source.check(encounters=edited(lance_moves(("RAZOR_LEAF", "EGG_BOMB", "SLUDGE", "NO_MOVE")))))


def themed_test(r, check):
    """Every target fight, TRAINERS on, over the variety seeds with STARTERS
    on and some with it off: it fields one of its encounter's options (the
    starter slots aside), keeps the party's levels and palettes, has no
    species twice, still gets its leader's or class's special move, and
    varies between seeds."""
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
        for seed, state in THEMED_GAMES:
            mons = r.mons(r.themed(f, seed, state))
            names = [r.name.get(sp) for sp, _, _, _ in mons]
            seed = f"{seed} ({state})"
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
            # a changed slot never knows a move twice (Blaine's own Arcanine does)
            for i, (sp, _, _, mv) in enumerate(mons):
                named = [x for x in mv if x]
                if sp != ordinary[i][0] and len(set(named)) != len(named):
                    problems["moves"].append(f"{k} {seed}: {names[i]} knows a move twice")
            seen.add(tuple(names))
        if len(enc["options"]) > 1 and len(seen) < 2:
            problems["variety"].append(k)
    check("rosters: every themed fight fields one of its options", not problems["option"],
          "; ".join(problems["option"][:5]))
    check("rosters: every themed fight keeps its levels and palettes", not problems["shape"],
          "; ".join(problems["shape"][:5]))
    check("rosters: no themed fight fields a species twice", not problems["twice"],
          "; ".join(problems["twice"][:5]))
    check("rosters: leaders' and Agatha's special moves still land, never as a second copy",
          not problems["moves"],
          "; ".join(problems["moves"][:5]))
    check("rosters: every themed fight varies over the variety seeds", not problems["variety"],
          f"{problems['variety']}")


def joint_variety_test(r, check):
    """Teams vary together, not just fight by fight: over these seeds no
    fight's team decides another's. (A selector that shifts every fight's
    draw by a constant passes the per-fight checks, but then Brock's lead
    fixes every later four-option fight.) The Champion and Oak are left
    out: their starter slots vary on their own, and each shares one pick
    across its three parties. With independent picks and about eight
    seeds behind each team, a fight looking decided by chance is
    vanishingly unlikely."""
    seeds = VARIETY_SEEDS + OPTION_SEEDS + JOINT_SEEDS
    fights = [f for f in targets() if f["class"] not in ("RIVAL3", "PROF_OAK")]
    picks = {key(f): [tuple(sp for sp, _, _, _ in r.mons(r.themed(f, s))) for s in seeds]
             for f in fights}
    varied = [k for k, p in picks.items() if len(set(p)) > 1]
    decided = []
    for a in varied:
        for b in varied:
            if a != b:
                follows = {}
                for x, y in zip(picks[a], picks[b]):
                    follows.setdefault(x, set()).add(y)
                if all(len(ys) == 1 for ys in follows.values()):
                    decided.append(f"{a} decides {b}")
    check(f"rosters: over {len(seeds)} seeds, no themed fight's team decides another's",
          not decided, f"{len(decided)} pairs: " + "; ".join(decided[:4]))


def starter_slot_test(r, check):
    """In the themed Champion and Oak fights, the starter slot is the
    seed's starter for the right ball, at the stage the party has there,
    with STARTERS on; with it off, the party's own species."""
    import generate_species_pool as gen
    evolves = gen.parse_evolutions()

    def evolve(species, times):
        name = r.name[species]
        for _ in range(times):
            name = evolves.get(gen.flatten(name)) or name
        return r.index[name]

    base = {r.index[n]: (r.index[n], 0) for n in ("CHARMANDER", "SQUIRTLE", "BULBASAUR")}
    for sp, _ in list(base.values()):
        for stage in (1, 2):
            base[evolve(sp, stage)] = (sp, stage)
    wrong, seen = [], 0
    for f in targets():
        if f["class"] == "RIVAL3":
            slot, ball = None, f["rival"]
        elif f["class"] == "PROF_OAK":
            slot, ball = 4, 6 - f["player"] - f["rival"]
        else:
            continue
        ordinary = r.mons(r.run(f, "ordinary")[0])
        slot = len(ordinary) - 1 if slot is None else slot
        _, stage = base[ordinary[slot][0]]
        for seed, state in THEMED_GAMES:
            got = r.mons(r.themed(f, seed, state))[slot][0]
            if state == "on":
                at = r.syms["sRandoStarters"][1]
                starters = r.template("on", seed).ram[at:at + 3]
                want = evolve(starters[ball - 1], stage)
            else:
                want = ordinary[slot][0]
            seen += 1
            if got != want:
                wrong.append(f"{key(f)} {seed} ({state}): {r.name.get(got)}, not {r.name.get(want)}")
    check(f"rosters: themed Champion and Oak fields his starter at its stage ({seen} games)",
          seen and not wrong, "; ".join(wrong[:5]))


class Expected:
    """A themed party's bytes as the sources say they should be, built
    without the ROM's selector. A slot keeping its species is the ordinary
    party's slot byte for byte. A changed slot keeps the ordinary slot's
    level, palette, DVs and stat experience, and takes its species' types,
    stats, experience and moves: the moves it knows at that level, with the
    leader's or class's special move written over them as ReadTrainer
    does, or swapped into place if the species already knows it."""

    def __init__(self, r):
        import generate_species_pool as gen
        from randogen import rosters as source
        from randogen.rosters_survey import moves_at
        self.r, self.moves_at, self.flatten = r, moves_at, gen.flatten
        files = gen.parse_base_stat_files()
        self.level1 = gen.parse_level1_moves(files)
        self.learnsets = gen.parse_learnsets()
        type_ids = {name: int(n, 16) for name, n in re.findall(
            r"^\s*const (\w+)\s*;\s*\$([0-9A-Fa-f]+)",
            (ROOT / "constants/type_constants.asm").read_text(), re.M)}
        growth = [tuple(int(n) for n in row) for row in re.findall(
            r"^\s*growth_rate\s+(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)",
            (ROOT / "data/growth_rates.asm").read_text(), re.M)]
        growth_ids = re.findall(r"^\s*const (GROWTH_\w+)",
                                (ROOT / "constants/pokemon_data_constants.asm").read_text(), re.M)
        self.base, self.types, self.growth = {}, {}, {}
        for path in files.values():
            text = path.read_text()
            dex = re.search(r"db\s+DEX_(\w+)", text).group(1)
            self.growth[dex] = growth[growth_ids.index(re.search(r"db\s+(GROWTH_\w+)", text).group(1))]
            self.base[dex] = [int(n) for n in re.search(
                r"^\s*db\s+(\d+),\s*(\d+),\s*(\d+),\s*(\d+),\s*(\d+)", text, re.M).groups()]
            t1, t2 = re.search(r"db\s+([A-Z_]+)\s*,\s*([A-Z_]+)\s*;\s*type", text).groups()
            self.types[dex] = (type_ids[t1], type_ids[t2])
        self.move = {name: int(n, 16) for name, n in re.findall(
            r"^\s*const (\w+)\s*;\s*([0-9a-fA-F]+)",
            (ROOT / "constants/move_constants.asm").read_text(), re.M)}
        self.pp = {self.move[name]: int(pp) for name, pp in re.findall(
            r"^\s*move\s+(\w+),\s*\w+,\s*\d+,\s*\w+,\s*\d+,\s*(\d+)",
            (ROOT / "data/moves/moves.asm").read_text(), re.M)}
        self.pp[0] = 0
        self.parties = source.parse_parties()
        self.lone, self.team = source.parse_special_moves()

    def special(self, f, slot):
        """(move index, move id) ReadTrainer writes over slot, or None."""
        if self.parties[(f["class"], f["party"])].form not in ("$FF", "$FE"):
            return None
        if 1 <= f["leader"] <= len(self.lone):
            s, index, m = self.lone[f["leader"] - 1]
        elif f["class"] in self.team:
            s, index, m = 5, 1, self.team[f["class"]]
        else:
            return None
        return (index, self.move[m]) if s == slot else None

    def slot(self, f, i, species, ordinary):
        """The 44 bytes slot i should hold with species in it; ordinary is
        that slot's bytes in the ordinary game."""
        name = self.r.name[species]
        if species == ordinary[0]:
            return bytes(ordinary)
        level = ordinary[33]
        moves = self.moves_at(self.level1.get(name, []), self.learnsets[self.flatten(name)], level)
        moves = [self.move[m] for m in moves] + [0] * (4 - len(moves))
        # the special move is written over a learned one but keeps its PP,
        # as in the ordinary game (battle reloads PP from the moves), unless
        # the species knows it already: then that copy and its PP move there
        pp = [self.pp[m] for m in moves]
        if special := self.special(f, i):
            index, m = special
            if m in moves:
                j = moves.index(m)
                moves[index], moves[j] = moves[j], moves[index]
                pp[index], pp[j] = pp[j], pp[index]
            else:
                moves[index] = m
        pp = bytes(pp)
        dvs = ordinary[27:29]
        dv = [dvs[0] >> 4, dvs[0] & 15, dvs[1] >> 4, dvs[1] & 15]  # atk def spd spc
        dv = [sum((d & 1) << (3 - n) for n, d in enumerate(dv))] + dv  # hp from the low bits
        stats = []
        for n, (base, d) in enumerate(zip(self.base[name], dv)):
            statexp = int.from_bytes(ordinary[17 + 2 * n:19 + 2 * n], "big")
            bonus = (math.isqrt(statexp - 1) + 1 if statexp else 0) // 4
            stat = ((base + d) * 2 + bonus) * level // 100
            stats.append(stat + (level + 10 if n == 0 else 5))
        a, b, c, d, e = self.growth[name]
        exp = a * level ** 3 // b + c * level ** 2 + d * level - e
        out = bytearray(ordinary)
        out[0] = species
        out[1:3] = stats[0].to_bytes(2, "big")
        out[5:7] = bytes(self.types[name])
        out[8:12] = bytes(moves)
        out[14:17] = exp.to_bytes(3, "big")
        out[29:33] = pp
        out[34:44] = b"".join(s.to_bytes(2, "big") for s in stats)
        return bytes(out)


def struct_fields(a, b):
    """Names of the party struct fields where a and b differ."""
    fields = (("species", 0, 1), ("hp", 1, 3), ("types", 5, 7), ("palette", 7, 8),
              ("moves", 8, 12), ("exp", 14, 17), ("statexp", 17, 27), ("dvs", 27, 29),
              ("pp", 29, 33), ("level", 33, 34), ("stats", 34, 44))
    covered = {i for _, lo, hi in fields for i in range(lo, hi)}
    out = [name for name, lo, hi in fields if a[lo:hi] != b[lo:hi]]
    out += [f"byte {i}" for i in range(44) if i not in covered and a[i] != b[i]]
    return out


def options_fielded(r, f, enc, data):
    """Indexes of enc's options that fight f's party bytes match, the
    starter slot aside."""
    from randogen import rosters as source
    own = [sp for _, sp in source.parse_parties()[(f["class"], f["party"])].mons]
    starter = {"rival": len(own) - 1, "oak": 4}.get(enc.get("starter"))
    names = [r.name.get(sp) for sp, _, _, _ in r.mons(data)]
    out = []
    for n, o in enumerate(map(source.option, enc["options"])):
        want = [sp or orig for sp, orig in zip(o["slots"], own)]
        if len(names) == len(want) and all(names[i] == want[i] for i in range(len(own)) if i != starter):
            out.append(n)
    return out


def options_test(r, check):
    """The variety and option seeds between them field every option of every
    themed fight, and each party is, byte for byte, what Expected builds
    from the option it fields."""
    from randogen import rosters as source
    exp = Expected(r)
    encounter = {f"{m}:{c}:{n}": enc for enc in source.ENCOUNTERS for m, c, n, _ in enc["keys"]}
    missing, wrong, ambiguous = [], [], []
    for f in targets():
        k = key(f)
        enc = encounter[k]
        ordinary = r.run(f, "ordinary")[0]
        reached = set()
        for seed, state in THEMED_GAMES + [(s, "on") for s in OPTION_SEEDS]:
            data = r.themed(f, seed, state)
            seed = f"{seed} ({state})"
            fielded = options_fielded(r, f, enc, data)
            if len(fielded) != 1:
                ambiguous.append(f"{k} {seed}: options {fielded}")
                continue
            reached.add(fielded[0])
            for i in range(data[0]):
                got = data[8 + 44 * i:8 + 44 * (i + 1)]
                want = exp.slot(f, i, got[0], ordinary[8 + 44 * i:8 + 44 * (i + 1)])
                if got != want:
                    wrong.append(f"{k} {seed} slot {i + 1} {r.name[got[0]]}: "
                                 + ", ".join(struct_fields(got, want)))
        missing += [f"{k} option {n + 1}" for n in range(len(enc["options"])) if n not in reached]
    check("rosters: each themed party fields exactly one of its options",
          not ambiguous, "; ".join(ambiguous[:5]))
    check("rosters: the seeds field every option of every themed fight",
          not missing, f"{len(missing)} not reached: " + "; ".join(missing[:8]))
    check("rosters: every themed party is byte for byte what its option says",
          not wrong, f"{len(wrong)} slots differ: " + "; ".join(wrong[:5]))


def find_option_seeds(rom_path):
    """Prints seeds that, with VARIETY_SEEDS, field every option."""
    from randogen import rosters as source
    rom = Path(rom_path).read_bytes()
    r = Rosters(rom, load_symbols(Path(rom_path).with_suffix(".sym")))
    encounter = {f"{m}:{c}:{n}": enc for enc in source.ENCOUNTERS for m, c, n, _ in enc["keys"]}
    fights = targets()

    def reached(seed):
        out = set()
        for f in fights:
            for n in options_fielded(r, f, encounter[key(f)], r.themed(f, seed)):
                out.add((key(f), n))
        return out

    want = {(key(f), n) for f in fights for n in range(len(encounter[key(f)]["options"]))}
    have = set().union(*(reached(s) for s in VARIETY_SEEDS))
    chosen, n = [], 0
    while want - have and n < 400:
        n += 1
        seed = f"OPT{n}"
        new = reached(seed) - have
        if new:
            chosen.append(seed)
            have |= new
            print(f"{seed}: +{len(new)}, {len(want - have)} left", flush=True)
    print("OPTION_SEEDS = (" + ", ".join(f'"{s}"' for s in chosen) + ")")
    if want - have:
        print("not reached:", sorted(want - have))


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
    exclusions_test(r, check)
    determinism_test(r, fixture, check)
    prototype_test(r, check)
    themed_test(r, check)
    joint_variety_test(r, check)
    starter_slot_test(r, check)
    options_test(r, check)
    authored_moves_test(r, check)
    print(f"  {len(PENDING)} R4 expectations pending")


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--freeze":
        freeze(sys.argv[2])
    elif len(sys.argv) == 3 and sys.argv[1] == "--option-seeds":
        find_option_seeds(sys.argv[2])
    else:
        raise SystemExit(__doc__)
