"""Starters, the rival, trainer parties, and the hooks that present species."""

from .harness import *  # noqa: F401,F403


def starter_sets_test(rom, syms, seed, starters, check):
    """Re-derive the rules from the source data, not from the generator."""
    from generate_species_pool import (parse_base_stat_files, parse_species_types,
                                       parse_type_chart, make_beats, parse_evolutions,
                                       parse_species_constants, flatten,
                                       STARTER_SET_PIECES, EEVEELUTIONS)
    sets = parse_starter_sets()
    types = parse_species_types(parse_base_stat_files())
    beats = make_beats(types, parse_type_chart())
    evolved = {flatten(v) for v in parse_evolutions().values() if v}
    pieces = {tuple(m) for _, m in STARTER_SET_PIECES}
    generated = [s for s in sets if s not in pieces]
    legendary = {"MOLTRES", "ARTICUNO", "ZAPDOS", "MEWTWO", "MEW"}

    check("starters: 151 sets emitted", len(sets) == 151, f"got {len(sets)}")
    # Each slot must be beaten by the *next* one, because Oak's Lab hands the
    # rival the next slot along and he is meant to have the advantage.
    bad = [s for s in generated
           if not (beats(s[1], s[0]) and beats(s[2], s[1]) and beats(s[0], s[2]))]
    check("starters: every generated set is a cycle the rival wins", not bad,
          "; ".join(" < ".join(s) for s in bad[:3]))
    pairs = [frozenset((s[i], s[j])) for s in sets
             for i in range(3) for j in range(i + 1, 3)]
    check("starters: no pair of species repeats across sets",
          len(pairs) == len(set(pairs)))
    check("starters: no evolved species outside the Eeveelutions",
          all(flatten(x) not in evolved or x in EEVEELUTIONS
              for s in generated for x in s))
    check("starters: Ditto never appears", all("DITTO" not in s for s in sets))
    # the one set whose right answer is known independently of the type chart
    check("starters: the vanilla set keeps its original order",
          ("CHARMANDER", "SQUIRTLE", "BULBASAUR") in set(sets))
    check("starters: no legendaries", all(not (legendary & set(s)) for s in sets))

    # level 5 moves, from the data: both sides of every rotation can do damage
    from generate_species_pool import (parse_moves, parse_learnsets, parse_level1_moves,
                                       STARTER_LEVEL)
    moves, learnsets = parse_moves(), parse_learnsets()
    level1 = parse_level1_moves(parse_base_stat_files())
    chart = parse_type_chart()

    def hurts(a, b):
        known = level1[a] + [m for lv, m in learnsets[flatten(a)] if lv <= STARTER_LEVEL]
        return any(moves[m][0] and all(chart.get((moves[m][1], t), 1.0) for t in types[b])
                   for m in known)

    stuck = [(s[i], s[(i + 1) % 3]) for s in sets for i in range(3)
             if not hurts(s[i], s[(i + 1) % 3]) or not hurts(s[(i + 1) % 3], s[i])]
    check("starters: in every rotation, each side can hurt the other at level 5",
          not stuck, f"{stuck[:4]}")

    # and the set the rom actually chose is one of them
    name_of = parse_species_constants()
    index = {v: k for k, v in name_of.items()}
    chosen = tuple(name_of.get(b, f"?{b}") for b in starters)
    check("starters: the chosen set is one of the emitted sets", chosen in set(sets),
          " > ".join(chosen))
    check("starters: same seed picks the same set",
          generate(rom, syms, seed)[2] == starters)


def trainer_party_test(rom, syms, seed, trainer_map, check):
    """ReadTrainer changes only ordinary parties' species, and the teams it
    leaves alone keep their moves, bespoke ones included."""
    tc = (ROOT / "constants/trainer_constants.asm").read_text()
    off = int(re.search(r"DEF OPP_ID_OFFSET\s+EQU\s+(\d+)", tc).group(1))
    class_of = {name: int(n, 16) for name, n in
                re.findall(r"trainer_const (\w+)\s*;\s*\$([0-9A-Fa-f]+)", tc)}
    table = rom_offset(syms, "RandoOrdinaryTrainerClasses")
    ordinary = set(rom[table:rom.index(0xFF, table)])
    rivals = {class_of["RIVAL1"], class_of["RIVAL2"], class_of["RIVAL3"]}

    template = primed(rom, syms, seed)
    count = syms["wEnemyPartyCount"][1]
    moves = syms["wEnemyMon1Moves"][1]

    def read(state, class_id, number):
        cpu = Cpu(rom, syms["ReadTrainer"][0])
        if state is not None:
            cpu.ram[:] = state.ram
        cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
        cpu.ram[syms["wCurOpponent"][1]] = off + class_id
        cpu.ram[syms["wTrainerNo"][1]] = number
        cpu.ram[syms["wLinkState"][1]] = 0
        cpu.ram[syms["wLoneAttackNo"][1]] = 0
        cpu.run(syms["ReadTrainer"][1])
        n = cpu.ram[count]
        species = list(cpu.ram[count + 1:count + 1 + n])
        learned = [bytes(cpu.ram[moves + 44 * i:moves + 44 * i + 4]) for i in range(n)]
        return species, learned

    wrong_kept, wrong_changed, checked, movable = [], [], 0, 0
    for class_id, number, first in parse_trainer_parties():
        if class_id in rivals:
            continue  # rival_chain_test covers his starter slot
        exempt = class_id not in ordinary or first == "$FD"
        if not exempt and number > 2:
            continue  # a sample of each ordinary class keeps the run short
        vanilla = read(None, class_id, number)
        shuffled = read(template, class_id, number)
        checked += 1
        if exempt and shuffled != vanilla:
            wrong_changed.append((class_id, number))
        if exempt and any(trainer_map[s] != s for s in vanilla[0]):
            movable += 1
        if not exempt and shuffled[0] != [trainer_map[s] for s in vanilla[0]]:
            wrong_kept.append((class_id, number))
    check("trainers: bosses, custom movesets and other exempt parties stay vanilla",
          not wrong_changed and movable > 10,
          f"changed: {wrong_changed[:6]}; {movable} had species the table moves")
    check("trainers: ordinary parties map through the trainer table",
          not wrong_kept, f"not mapped: {wrong_kept[:6]} of {checked}")
    erika = [(c, n) for c, n, f in parse_trainer_parties() if c == class_of["ERIKA"]]
    check("trainers: Erika's parties, Arena ones included, are among those checked",
          erika and class_of["ERIKA"] not in ordinary)


def rival_chain_test(rom, syms, seed, starters, check):
    """The rival's starter must follow its own evolution line across his battles."""
    name_of = parse_species_constants()
    index = {v: k for k, v in name_of.items()}
    bank, entry = syms["RandoRemapPartySpecies"][0], syms["RandoRemapPartySpecies"][1]

    def call(species, opponent, rival_starter):
        cpu = Cpu(rom, bank)
        set_seed(cpu, syms, seed)
        cpu.ram[syms["hLoadedROMBank"][1]] = bank
        cpu.ram[syms["wCurOpponent"][1]] = opponent
        cpu.ram[syms["wRivalStarter"][1]] = rival_starter
        cpu.ram[syms["wCurPartySpecies"][1]] = species
        cpu.run(entry)
        return cpu.ram[syms["wCurPartySpecies"][1]]

    # trainer class ids from the constants, offset into opponent ids
    tc = (ROOT / "constants/trainer_constants.asm").read_text()
    off = int(re.search(r"DEF OPP_ID_OFFSET\s+EQU\s+(\d+)", tc).group(1))
    rival2 = off + int(re.search(r"trainer_const RIVAL2\s*;\s*\$([0-9A-Fa-f]+)", tc).group(1), 16)

    his = starters[0]  # the calls below say he took STARTER1
    stage1 = call(index["CHARMELEON"], rival2, index["CHARMANDER"])
    stage2 = call(index["CHARIZARD"], rival2, index["CHARMANDER"])
    base = call(index["CHARMANDER"], rival2, index["CHARMANDER"])

    evo = parse_starter_evolutions(rom, syms)
    check("rival: base stage is his starter", base == his,
          f"{name_of.get(base)} vs {name_of.get(his)}")
    check("rival: second stage is its evolution", stage1 == evo(his),
          f"{name_of.get(stage1)} vs {name_of.get(evo(his))}")
    check("rival: third stage is the one after", stage2 == evo(evo(his)),
          f"{name_of.get(stage2)} vs {name_of.get(evo(evo(his)))}")
    # a non-rival opponent must not get the substitution
    ordinary = call(index["CHARMELEON"], 0, index["CHARMANDER"])
    check("rival: ordinary trainers are unaffected", ordinary != stage1 or evo(his) == 0)

    # Oak fields the ball neither of them took: player STARTER1, rival STARTER2
    oak = off + int(re.search(r"trainer_const PROF_OAK\s*;\s*\$([0-9A-Fa-f]+)", tc).group(1), 16)
    cpu = Cpu(rom, bank)
    set_seed(cpu, syms, seed)
    cpu.ram[syms["hLoadedROMBank"][1]] = bank
    cpu.ram[syms["wCurOpponent"][1]] = oak
    cpu.ram[syms["wPlayerStarter"][1]] = index["CHARMANDER"]
    cpu.ram[syms["wRivalStarter"][1]] = index["SQUIRTLE"]
    cpu.ram[syms["wCurPartySpecies"][1]] = index["VENUSAUR"]
    cpu.run(entry)
    third = starters[2]
    check("Oak: his starter slot is the third ball's final stage",
          cpu.ram[syms["wCurPartySpecies"][1]] == evo(evo(third)),
          f"{name_of.get(cpu.ram[syms['wCurPartySpecies'][1]])} vs {name_of.get(evo(evo(third)))}")


def champion_moves_test(rom, syms, seed, check):
    """The champion's starter slot keeps the moves and PP of its new species
    through his custom moveset; his other slots still get theirs."""
    name_of = parse_species_constants()
    index = {v: k for k, v in name_of.items()}
    tc = (ROOT / "constants/trainer_constants.asm").read_text()
    off = int(re.search(r"DEF OPP_ID_OFFSET\s+EQU\s+(\d+)", tc).group(1))
    rival3 = off + int(re.search(r"trainer_const RIVAL3\s*;\s*\$([0-9A-Fa-f]+)", tc).group(1), 16)
    moves = syms["wEnemyMon1Moves"][1]
    pp = syms["wEnemyMon1PP"][1]
    count = syms["wEnemyPartyCount"][1]
    template = primed(rom, syms, seed)

    def read(state):
        cpu = Cpu(rom, syms["ReadTrainer"][0])
        if state is not None:
            cpu.ram[:] = state.ram
        cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
        cpu.ram[syms["wCurOpponent"][1]] = rival3
        cpu.ram[syms["wTrainerNo"][1]] = 1  # CHARIZARD last: he took STARTER1
        cpu.ram[syms["wRivalStarter"][1]] = index["CHARMANDER"]
        cpu.ram[syms["wLinkState"][1]] = 0
        before = None
        cpu.pc = syms["ReadTrainer"][1]
        cpu.push(0xF000)
        while cpu.pc != 0xF000:
            if (cpu.bank, cpu.pc) == syms["LoadTrainerMoveSet"]:
                before = bytes(cpu.ram[moves + 5 * 44:moves + 5 * 44 + 4] +
                               cpu.ram[pp + 5 * 44:pp + 5 * 44 + 4])
            cpu.step()
        n = cpu.ram[count]
        slots = [bytes(cpu.ram[moves + 44 * i:moves + 44 * i + 4] +
                       cpu.ram[pp + 44 * i:pp + 44 * i + 4]) for i in range(n)]
        return list(cpu.ram[count + 1:count + 1 + n]), slots, before

    vanilla_species, vanilla_slots, _ = read(None)
    species, slots, before = read(template)
    check("champion: his starter slot changed species",
          vanilla_species[5] == index["CHARIZARD"] and species[5] != vanilla_species[5],
          f"{name_of.get(species[5])}")
    check("champion: that slot keeps its own moves and PP",
          slots[5] == before and slots[5] != vanilla_slots[5],
          f"{slots[5].hex()} vs {before.hex() if before else None}")
    check("champion: the other slots keep the custom moveset",
          slots[:5] == vanilla_slots[:5] and species[:5] == vanilla_species[:5])


def species_hooks_test(rom, syms, check):
    """Run script paths up to their UI or party-allocation boundaries."""
    ids = {name: index for index, name in parse_species_constants().items()}
    template = primed(rom, syms, "HOOKTEST")
    species_map = generate(rom, syms, "HOOKTEST")[0]

    def fresh():
        cpu = Cpu(rom, 1)
        cpu.ram[:] = template.ram
        return cpu

    def until(cpu, entry, stop, ui=False):
        cpu.bank, cpu.pc = syms[entry]
        cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
        cpu.sp = 0xDFFF
        cpu.push(0xF000)
        for _ in range(100000):
            here = (0 if cpu.pc < 0x4000 else cpu.bank, cpu.pc)
            if here == syms[stop]:
                return
            if ui and here in (syms["DisplayPokedex"], syms["PrintText"], syms["YesNoChoice"]):
                if here == syms["DisplayPokedex"]:
                    cpu.ram[syms["wCurPartySpecies"][1]] = cpu.a
                if here == syms["YesNoChoice"]:
                    cpu.setf(z=True)
                cpu.pc = cpu.pop()
            else:
                cpu.step()
        raise AssertionError(f"{entry} never reached {stop}")

    for name in ("HITMONLEE", "HITMONCHAN"):
        cpu = fresh()
        until(cpu, f"FightingDojo{name.title()}PokeBallText.GetMon", "SetPokedexOwnedFlag", ui=True)
        check(f"gift: {name} preview and delivery agree",
              cpu.ram[syms["wCurPartySpecies"][1]] == species_map[ids[name]])

    for name in ("LAPRAS", "OMANYTE", "KABUTO", "AERODACTYL", "EEVEE", "MAGIKARP"):
        cpu = fresh()
        cpu.ram[syms["wPartyCount"][1]] = 6
        cpu.ram[syms["wBoxCount"][1]] = 20
        cpu.b, cpu.c = ids[name], 30
        until(cpu, "GivePokemon", "_GivePokemon.boxFull")
        check(f"gift: full box leaves {name} unmapped",
              cpu.ram[syms["wCurPartySpecies"][1]] == ids[name])
        cpu.ram[syms["wPartyCount"][1]] = 0
        cpu.b, cpu.c = ids[name], 30
        until(cpu, "GivePokemon", "SetPokedexOwnedFlag")
        check(f"gift: {name} retry maps once",
              cpu.ram[syms["wCurPartySpecies"][1]] == species_map[ids[name]])

    cpu = fresh()
    count = syms["wSuperRodCount"][1]
    entries = bytes((3, 10, ids["MAGIKARP"], 15, ids["POLIWAG"], 20, ids["GOLDEEN"]))
    cpu.ram[count:count + len(entries)] = entries
    cpu.bank = syms["RandoRemapSuperRodData"][0]
    cpu.run(syms["RandoRemapSuperRodData"][1])
    check("fishing: browser species map once and retain their levels",
          bytes(cpu.ram[count:count + 7]) == bytes((3, 10, species_map[ids["MAGIKARP"]],
                15, species_map[ids["POLIWAG"]], 20, species_map[ids["GOLDEEN"]])))


def encounter_rule_test(rom, syms, check):
    """Grass, water, rods and Power Plant statics map once; story battles and
    Bill's Garden pond don't; the AREA screen finds what the seed actually rolls."""
    ids = {name: index for index, name in parse_species_constants().items()}
    seed = "AAAA"
    template = primed(rom, syms, seed)
    species_map = generate(rom, syms, seed)[0]
    changed = [s for s in range(1, 191) if species_map[s] != s]
    moved = changed[0]

    def fresh():
        cpu = Cpu(rom, 1)
        cpu.ram[:] = template.ram
        return cpu

    def call(cpu, name):
        cpu.bank, entry = syms[name]
        cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
        cpu.steps = 0
        cpu.run(entry)

    # the map ids come from the code that tests them, so they can't drift
    bills_garden = rom[rom_offset(syms, "RandoRemapWildData") + 2]
    pond = rom_offset(syms, "BillsGardenPondHasMon")
    assert rom[pond] == 0xFA and rom[pond + 3] == 0xCB, "CheckEvent shape changed"
    champ_addr = rom[pond + 1] | rom[pond + 2] << 8
    champ_bit = (rom[pond + 4] >> 3) & 7

    grass = syms["wGrassMons"][1]
    cpu = fresh()
    cpu.ram[syms["wGrassRate"][1]] = 25
    cpu.ram[syms["wWaterRate"][1]] = 25
    pikachu = bytes(v for _ in range(20) for v in (30, ids["PIKACHU"]))
    cpu.ram[grass:grass + 20] = bytes((5, moved) * 10)
    cpu.ram[syms["wWaterMons"][1]:syms["wWaterMons"][1] + 20] = pikachu[:20]
    cpu.e = bills_garden
    call(cpu, "RandoRemapWildData")
    check("wild: Bill's Garden pond keeps its Pikachu and its other buffer",
          bytes(cpu.ram[syms["wWaterMons"][1]:syms["wWaterMons"][1] + 20]) == pikachu[:20]
          and bytes(cpu.ram[grass:grass + 20]) == bytes((5, moved) * 10))

    cpu = fresh()
    cpu.a, cpu.b, cpu.c = 1, 20, moved
    cpu.bank, cpu.pc = syms["RodResponse"]
    cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
    cpu.push(0xF000)
    while (cpu.bank if cpu.pc >= 0x4000 else 0, cpu.pc) != syms["RodResponse.next"]:
        cpu.step()
    check("fishing: a bite maps its species once and keeps its level",
          cpu.ram[syms["wCurOpponent"][1]] == species_map[moved]
          and cpu.ram[syms["wCurEnemyLevel"][1]] == 20)

    for name in ("VOLTORB", "ELECTRODE", "ZAPDOS"):
        cpu = fresh()
        cpu.ram[syms["wCurOpponent"][1]] = ids[name]
        call(cpu, "RandoRemapStaticOpponent")
        expected = species_map[ids[name]]
        check(f"static: Power Plant {name} maps through the wild table",
              cpu.ram[syms["wCurOpponent"][1]] == expected
              and cpu.ram[syms["wEnemyMonOrTrainerClass"][1]] == expected)
    check("static: legendaries stand", species_map[ids["ZAPDOS"]] == ids["ZAPDOS"])

    cpu = fresh()
    cpu.ram[syms["wCurOpponent"][1]] = moved
    cpu.bank, cpu.pc = syms["InitOpponent"]
    cpu.push(0xF000)
    while (cpu.bank, cpu.pc) != syms["InitBattleCommon"]:
        cpu.step()
    check("static: script battles keep the species they name",
          cpu.ram[syms["wCurPartySpecies"][1]] == moved)

    # AREA: what the seed rolls on each map, Bill's Garden pond left alone
    tables = rom_wild_tables(rom, syms)
    rolled = [tuple(set(t) if m == bills_garden else {species_map[s] for s in t}
                    for t in pair) for m, pair in enumerate(tables)]
    route23_grass = rolled[[m for m, pair in enumerate(tables)
                            if pair[0].count(ids["CHANSEY"]) == 7][0]][0]
    sample = sorted(route23_grass | {ids["PIKACHU"], species_map[ids["PIKACHU"]], moved})
    for champ in (False, True):
        wrong = []
        for shown in sample:
            expect = []
            for kind in (0, 1):
                maps = [m for m, pair in enumerate(rolled)
                        if shown in pair[kind] and (m != bills_garden or champ)]
                expect.append(maps)
            cpu = fresh()
            if champ:
                cpu.ram[champ_addr] |= 1 << champ_bit
            cpu.ram[syms["wPokedexNum"][1]] = shown
            call(cpu, "RandoUnmapPokedexNum")
            cpu.ram[syms["wTownMapAreaTypeFlags"][1]] = 0
            call(cpu, "CheckHasGrassCaveWater")
            flags = cpu.ram[syms["wTownMapAreaTypeFlags"][1]]
            found = []
            for kind, entry in ((0, "FindGrassCaveLocations"), (1, "FindWaterLocations")):
                call(cpu, entry)
                buf = syms["wBuffer"][1]
                found.append(list(cpu.ram[buf:cpu.ram.index(0xFF, buf)]))
            call(cpu, "RandoRemapPokedexNum")
            if (sorted(found[0]) != expect[0] or sorted(found[1]) != expect[1]
                    or bool(flags & 0x10) != bool(expect[0])
                    or bool(flags & 0x20) != bool(expect[1])
                    or cpu.ram[syms["wPokedexNum"][1]] != shown):
                wrong.append(f"${shown:02X}")
        check(f"area: flags and locations match actual rolls "
              f"({'after' if champ else 'before'} Champion)", not wrong, " ".join(wrong))


def prize_king_test(rom, syms, check):
    """Run recognition, name loading and dialogue selection up to the learnset UI."""
    ids = {name: index for index, name in parse_species_constants().items()}
    template = primed(rom, syms, "AAAA")
    pool = parse_pool()[0]
    table = syms["sRandoShuffle"][1]
    bank, addr = syms["MonsterNames"]
    names = bank * 0x4000 + addr - 0x4000
    prizes = ("Jynx", "Electabuzz", "Tangela", "Dratini", "Ditto", "Porygon")
    for prize in prizes:
        original = ids[prize.upper()]
        mapped = template.ram[table + pool.index(original)]
        for seed, flags in GIFT_FLAG_CASES:
            randomized = seed and flags & GIFT_BIT
            actual = mapped if randomized else original
            cpu = Cpu(rom, 1)
            cpu.ram[:] = template.ram
            if not seed:
                cpu.ram[syms["wRandoSeedText"][1]] = 0
            cpu.ram[syms["wRandoFlags"][1]] = flags
            cpu.ram[syms["wCurPartySpecies"][1]] = actual
            cpu.bank, cpu.pc = syms["GameCornerPrizeRoomPrizeKingText.checkPrize"]
            cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
            printed = []
            for _ in range(10000):
                here = (0 if cpu.pc < 0x4000 else cpu.bank, cpu.pc)
                if here == syms["IndexToPokedex"]:
                    break
                if here == syms["PrintText"]:
                    buf = syms["wNameBuffer"][1]
                    printed.append(((cpu.bank, cpu.get_hl()), bytes(cpu.ram[buf:buf + 10])))
                    cpu.pc = cpu.pop()  # Stub only the text UI; name loading runs normally.
                else:
                    cpu.step()
            else:
                raise AssertionError("Prize King did not reach the learnset lookup")
            text = "RandoPrizeKingGenericText" if randomized else f"{prize}PrizeKingText"
            expected_name = rom[names + (actual - 1) * 10:names + actual * 10]
            check(f"Prize King: {prize}, seed={seed}, flags={flags} dialogue and name",
                  printed == [(syms[text], expected_name)])
            check(f"Prize King: {prize}, seed={seed}, flags={flags} unlocks selected species",
                  cpu.ram[syms["wPokedexNum"][1]] == actual and
                  cpu.ram[syms["wCurPartySpecies"][1]] == actual)


def presentation_test(rom, syms, check):
    """Execute every gift text selector with vanilla, disabled, and enabled
    states: the randomizer line, naming what the gift became, only when it
    changed."""
    src = (ROOT / "engine/randomizer/randomizer.asm").read_text()
    wrappers = re.findall(r"^\trando_gift_text (\w+), (\w+),", src, re.M)
    index_of = {v: k for k, v in parse_species_constants().items()}
    species_map = generate(rom, syms, "TEXTTEST")[0]
    template = primed(rom, syms, "TEXTTEST")
    names = rom_offset(syms, "MonsterNames")
    name_buf = syms["wNameBuffer"][1]
    check("text: every gift wrapper found", len(wrappers) == 5, f"{wrappers}")
    # (label, vanilla gift, whether the randomized line names the new species)
    selectors = [(name, species, True) for name, species in wrappers]
    selectors.append(("RandoMagikarpGladText", "MAGIKARP", False))
    for name, species, names_it in selectors:
        vanilla = index_of[species]
        moved = species_map[vanilla]
        for seed, flags in GIFT_FLAG_CASES:
            bank, entry = syms[name]
            cpu = Cpu(rom, bank)
            if seed:
                cpu.ram[:] = template.ram
            cpu.ram[syms["wRandoFlags"][1]] = flags
            cpu.ram[syms["hLoadedROMBank"][1]] = bank
            assert cpu.rd(entry) == 8  # TX_ASM: the text engine enters the following code
            cpu.pc = entry + 1
            for _ in range(200_000):
                if cpu.pc == syms["PrintText"][1]:
                    break
                cpu.step()
            else:
                raise AssertionError(f"{name} did not select a text")
            randomized = seed and flags & GIFT_BIT and moved != vanilla
            selected = "randomized" if randomized else "original"
            named = (not randomized or not names_it or
                     bytes(cpu.ram[name_buf:name_buf + 10]).rstrip(b"\x50")
                     == rom[names + (moved - 1) * 10:names + moved * 10].rstrip(b"\x50"))
            check(f"text: {name}, seed={seed}, flags={flags} uses {selected}",
                  cpu.get_hl() == syms[f"{name}.{selected}"][1] and named)


def player_starter_test(rom, syms, consts, check):
    """Oak's Lab records which ball was opened rather than the species inside.

    wPlayerStarter has to stay positional: StarterToPartyID compares against it
    to pick the rival's team, and the shuffle moves the species out from under
    it. The routine runs in a normal game too, so the ball order and the
    STARTER1..3 order have to agree or it changes vanilla behaviour.
    """
    name_of = parse_species_constants()
    index_of = {v: k for k, v in name_of.items()}
    src = (ROOT / "constants/pokemon_constants.asm").read_text()
    slots = [index_of[re.search(rf"DEF STARTER{n} EQU (\w+)", src).group(1)]
             for n in (1, 2, 3)]

    bank, entry = syms["RandoRecordPlayerStarter"]

    def recorded(ball):
        cpu = Cpu(rom, bank)
        cpu.ram[syms["wSpriteIndex"][1]] = ball
        cpu.run(entry)
        return cpu.ram[syms["wPlayerStarter"][1]]

    balls = [consts[f"OAKSLAB_{mon}_POKE_BALL"]
             for mon in ("CHARMANDER", "SQUIRTLE", "BULBASAUR")]
    got = [recorded(b) for b in balls]
    check("starter slot: each ball records its own slot", got == slots,
          f"got {got}, want {slots}")
    check("starter slot: the slots still are the vanilla starters",
          [name_of[s] for s in slots] == ["CHARMANDER", "SQUIRTLE", "BULBASAUR"],
          f"STARTER1..3 are {[name_of.get(s) for s in slots]}")
    check("starter slot: an unknown sprite falls to the third ball",
          recorded(0xFF) == slots[2])


def brock_moves_test(rom, syms, check):
    """Pewter Gym sets wGymLeaderNo, an alias of wLoneAttackNo, to 1, and
    ReadTrainer then gives Brock's Onix BIDE in its third move slot. That
    happens after the party is built, so TRAINERS must leave it alone. The Champ
    Arena rematches run with it clear."""
    moves = {name: int(n, 16) for name, n in re.findall(
        r"^\s*const (\w+)\s*;\s*([0-9a-fA-F]+)",
        (ROOT / "constants/move_constants.asm").read_text(), re.M)}
    names = {n: i for i, n in parse_species_constants().items()}
    tc = (ROOT / "constants/trainer_constants.asm").read_text()
    brock = (int(re.search(r"DEF OPP_ID_OFFSET\s+EQU\s+(\d+)", tc).group(1)) +
             int(re.search(r"trainer_const BROCK\s*;\s*\$([0-9A-Fa-f]+)", tc).group(1), 16))
    assert syms["wGymLeaderNo"] == syms["wLoneAttackNo"], "the alias moved"
    trainers_bit = 1 << RANDO_FLAG_BITS["RANDO_TRAINERS"]
    states = {"an ordinary game": None, "TRAINERS on": primed(rom, syms, "AAAA"),
              "TRAINERS off": primed(rom, syms, "AAAA")}
    count, party_moves = syms["wEnemyPartyCount"][1], syms["wEnemyMon1Moves"][1]

    def read(state, flags, number, leader):
        cpu = Cpu(rom, syms["ReadTrainer"][0])
        if state is not None:
            cpu.ram[:] = state.ram
            cpu.ram[syms["wRandoFlags"][1]] = flags
        cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
        cpu.ram[syms["wCurOpponent"][1]] = brock
        cpu.ram[syms["wTrainerNo"][1]] = number
        cpu.ram[syms["wLinkState"][1]] = 0
        cpu.ram[syms["wGymLeaderNo"][1]] = leader
        cpu.run(syms["ReadTrainer"][1])
        n = cpu.ram[count]
        return (list(cpu.ram[count + 1:count + 1 + n]),
                [bytes(cpu.ram[party_moves + 44 * i:party_moves + 44 * i + 4]) for i in range(n)])

    first = read(None, 0, 1, 1)
    for label, state in states.items():
        flags = ALL_FLAGS & ~trainers_bit if label == "TRAINERS off" else ALL_FLAGS
        species, learned = read(state, flags, 1, 1)
        control = read(state, flags, 1, 0)
        check(f"Brock: in {label}, the gym's Onix has BIDE in its third slot, HARDEN without "
              "the gym's number, and the rest of the party as in an ordinary game",
              species == [names["GEODUDE"], names["ONIX"]] and
              learned[1][2] == moves["BIDE"] and control[1][1][2] == moves["HARDEN"] and
              learned[1][:2] + learned[1][3:] == control[1][1][:2] + control[1][1][3:] and
              (species, learned) == first, f"{species} {[m.hex() for m in learned]}")
        rematches = [read(state, flags, number, 0) for number in (2, 3)]
        check(f"Brock: in {label}, both Champ Arena rematches are as in an ordinary game",
              rematches == [read(None, 0, number, 0) for number in (2, 3)])


def run(ctx, check):
    rom, syms = ctx.rom, ctx.syms
    starters = generate(rom, syms, 0x12345678)[2]
    print("starter sets")
    starter_sets_test(rom, syms, 0x12345678, starters, check)

    print("\nrival starter continuity")
    rival_chain_test(rom, syms, 0x12345678, starters, check)
    trainer_party_test(rom, syms, "AAAA", generate(rom, syms, "AAAA")[1], check)
    champion_moves_test(rom, syms, "AAAA", check)
    brock_moves_test(rom, syms, check)
    player_starter_test(rom, syms, load_constants(ctx.sym_path), check)

    print("\nspecies hooks")
    species_hooks_test(rom, syms, check)
    print("\nencounter rule")
    encounter_rule_test(rom, syms, check)
    prize_king_test(rom, syms, check)
    presentation_test(rom, syms, check)
