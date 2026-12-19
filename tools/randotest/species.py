"""The species permutations over many seeds, and the wild lookups that use them."""

from .harness import *  # noqa: F401,F403


def wild_data_test(rom, syms, seed, species_map, check):
    """Drive RandoRemapWildData over a faked pair of wild data ram copies."""
    bank, _ = syms["RandoRemapWildData"]
    cpu = Cpu(rom, bank)
    set_seed(cpu, syms, seed)

    grass_rate, grass_mons = syms["wGrassRate"][1], syms["wGrassMons"][1]
    water_rate, water_mons = syms["wWaterRate"][1], syms["wWaterMons"][1]

    # grass is populated, water is not -- a rate of 0 means the buffer is stale
    cpu.ram[grass_rate] = 25
    cpu.ram[water_rate] = 0
    grass_in = []
    for slot in range(10):
        level, species = 3 + slot, 1 + slot * 7
        cpu.ram[grass_mons + slot * 2] = level
        cpu.ram[grass_mons + slot * 2 + 1] = species
        grass_in.append((level, species))
    water_sentinel = bytes(range(0x40, 0x54))
    cpu.ram[water_mons:water_mons + 20] = water_sentinel

    cpu.run(syms["RandoRemapWildData"][1])

    levels_ok = all(cpu.ram[grass_mons + s * 2] == grass_in[s][0] for s in range(10))
    species_ok = all(
        cpu.ram[grass_mons + s * 2 + 1] == species_map[grass_in[s][1]]
        for s in range(10)
    )
    check("wild: levels untouched", levels_ok)
    check("wild: species remapped through the table", species_ok)
    check("wild: rate 0 leaves stale buffer alone",
          bytes(cpu.ram[water_mons:water_mons + 20]) == water_sentinel)

    # and with the randomizer off, nothing at all should move
    cpu2 = Cpu(rom, bank)
    cpu2.ram[grass_rate] = 25
    for slot in range(10):
        cpu2.ram[grass_mons + slot * 2] = 3 + slot
        cpu2.ram[grass_mons + slot * 2 + 1] = 1 + slot * 7
    before = bytes(cpu2.ram[grass_mons:grass_mons + 20])
    cpu2.run(syms["RandoRemapWildData"][1])
    check("wild: untouched when randomizer is off",
          bytes(cpu2.ram[grass_mons:grass_mons + 20]) == before)


def apply_species_test(rom, syms, seed, species_map, trainer_map, pool, check):
    """ApplyRandoSpecies is the single-species entry point the rod hook uses."""
    template = primed(rom, syms, seed)
    bank, entry = syms["ApplyRandoSpecies"]

    def call(species, enabled):
        cpu = Cpu(rom, bank)
        if enabled:
            cpu.ram[:] = template.ram
        cpu.e = species
        cpu.b = cpu.c = cpu.d = cpu.h = cpu.l = 0x5A  # canaries
        cpu.run(entry)
        return cpu.e, (cpu.b, cpu.c, cpu.h, cpu.l)

    sample = pool[:5] + pool[-5:]
    check("apply: maps through the table",
          all(call(s, True)[0] == species_map[s] for s in sample))
    check("apply: identity when randomizer off",
          all(call(s, False)[0] == s for s in sample))
    check("apply: NO_MON passes through", call(0, True)[0] == 0)
    check("apply: out of range index passes through", call(0xBF, True)[0] == 0xBF)
    check("apply: preserves bc and hl",
          all(call(s, True)[1] == (0x5A, 0x5A, 0x5A, 0x5A) for s in sample))

    # the trainer party hook goes through wram instead of a register
    pbank, pentry = syms["RandoRemapPartySpecies"]
    cur = syms["wCurPartySpecies"][1]

    def call_party(species, enabled):
        cpu = Cpu(rom, pbank)
        if enabled:
            cpu.ram[:] = template.ram
        cpu.ram[cur] = species
        cpu.run(pentry)
        return cpu.ram[cur]

    # the party hook goes through the opposing team table, not the wild one
    check("party: maps wCurPartySpecies",
          all(call_party(s, True) == trainer_map[s] for s in sample))
    check("party: identity when randomizer off",
          all(call_party(s, False) == s for s in sample))


def unmap_test(rom, syms, seed, species_map, pool, check):
    """The unmaps read a species back as the slot it came out of: a prize for
    the Prize King, a wild species for the Pokedex AREA search."""
    dex = syms["wPokedexNum"][1]
    for name, flag in (("RandoUnmapPrizeNum", "RANDO_GIFTS"),
                       ("RandoUnmapPokedexNum", "RANDO_WILD")):
        template = primed(rom, syms, seed)
        category_off = primed(rom, syms, seed, flag)
        bank, entry = syms[name]

        def call(species, state):
            cpu = Cpu(rom, bank)
            if state is not None:
                cpu.ram[:] = state.ram
            cpu.ram[dex] = species
            cpu.run(entry)
            return cpu.ram[dex]

        check(f"{name}: inverts the map for every species in the pool",
              all(call(species_map[s], template) == s for s in pool))
        check(f"{name}: identity when randomizer off",
              all(call(species_map[s], None) == species_map[s] for s in pool[:5]))
        check(f"{name}: identity when its category is off",
              all(call(species_map[s], category_off) == species_map[s] for s in pool[:5]))
        check(f"{name}: an index outside the pool stands for itself",
              call(0xBF, template) == 0xBF)


def palette_test(rom, syms, seed, check):
    """Alt palette flags are rerolled per map, in two stages.

    A map picks a density, then each of its 24 encounter slots rolls against it.
    The table is fitted to the hand placed data, so the totals should land near
    it: 44% of maps plain, about 17% of slots flagged overall.
    """
    bank, entry = syms["RandoRollWildPalettes"]
    flags = syms["wWildMonPalettes"][1]

    def roll(cur_map, off_flag=None):
        cpu = Cpu(rom, bank)
        set_seed(cpu, syms, seed)
        if off_flag:
            cpu.ram[syms["wRandoFlags"][1]] = ALL_FLAGS & ~(1 << RANDO_FLAG_BITS[off_flag])
        cpu.ram[syms["wCurMap"][1]] = cur_map
        cpu.ram[flags:flags + 3] = b"\xAB\xCD\xEF"  # must be overwritten
        cpu.run(entry)
        return bytes(cpu.ram[flags:flags + 3])

    maps = [roll(m) for m in range(68)]
    bits = [sum(bin(b).count("1") for b in m) for m in maps]
    plain = sum(1 for b in bits if b == 0)
    density = sum(bits) / (24 * len(bits))

    check("palettes: a map always rolls the same flags",
          roll(12) == roll(12))
    check("palettes: different maps differ",
          len({m for m in maps}) > len(maps) // 2,
          f"only {len({m for m in maps})} distinct across {len(maps)} maps")
    # the table has 7 of 16 entries at "never", and a sparse map can roll no
    # slots by chance, so the plain share sits at or a little above 44%
    check("palettes: plain maps land near the 44% the table asks for",
          0.30 <= plain / len(maps) <= 0.62,
          f"{plain} of {len(maps)} plain")
    check("palettes: overall density lands near 17%",
          0.10 <= density <= 0.26, f"{density:.1%}")
    check("palettes: some map comes out heavily coloured",
          max(bits) >= 12, f"densest map has {max(bits)} of 24")
    check("palettes: the wild gate switches it off",
          roll(12, "RANDO_WILD") == b"\xAB\xCD\xEF",
          "flags were rerolled with wild randomization off")


def all_off_test(rom, syms, seed, pool, index_of, check):
    """Every category disabled must retain vanilla species."""
    cpu = primed(rom, syms, seed, tuple(RANDO_FLAG_BITS))
    for category in CATEGORY_FLAGS:
        sample = [index_of["CHARMANDER"]] if category == "starter" else pool[:4] + pool[-4:]
        check(f"all off: {category} unchanged",
              all(category_lookup(cpu, syms, category, species) == species for species in sample))


def gate_test(rom, syms, seed, species_map, trainer_map, pool, index_of, check):
    """Disabling a category must leave every other one enabled."""
    cpus = {flag: primed(rom, syms, seed, flag) for flag in (None, *RANDO_FLAG_BITS)}
    sample = pool[:4] + pool[-4:]
    starter1 = index_of["CHARMANDER"]  # STARTER1 is the constant for it

    def mapped(category, off):
        cpu = cpus[off]
        if category == "starter":
            return category_lookup(cpu, syms, category, starter1) != starter1
        table = trainer_map if category == "trainer" else species_map
        return all(category_lookup(cpu, syms, category, s) == table[s] for s in sample)

    def unchanged(category, off):
        cpu = cpus[off]
        species = [starter1] if category == "starter" else sample
        return all(category_lookup(cpu, syms, category, s) == s for s in species)

    for category, flag in CATEGORY_FLAGS.items():
        check(f"gate: {category} on maps", mapped(category, None))
        check(f"gate: {category} off leaves the species alone", unchanged(category, flag))
        # the bits must be independent, or one row of the settings screen
        # silently switches off another category
        others = [c for c in CATEGORY_FLAGS if c != category]
        check(f"gate: {category} off reaches no other category",
              all(mapped(c, flag) for c in others))


def hm_learners_test(rom, syms, pool, hm_learners, check):
    """The generator's HM learners agree with the assembled base stats, read via
    PokedexOrder. The generator's proof rests on them."""
    def rom_offset(name):
        bank, addr = syms[name]
        return bank * 0x4000 + (addr - 0x4000)
    base = rom_offset("BaseStats")
    num_dex = 151
    size, rest = divmod(rom_offset("NonDexMonsBaseStats") - base, num_dex)
    check("base stats entries are evenly sized", rest == 0)
    check("base stats entries are in dex order",
          all(rom[base + d * size] == d + 1 for d in range(num_dex)))
    dex_order = rom_offset("PokedexOrder")
    flags = parse_hm_flag_numbers()
    wrong = []
    for species in pool:
        dex = rom[dex_order + species - 1]
        tmhm = base + (dex - 1) * size + BASE_TMHM
        expected = 0
        for bit, move in enumerate(("CUT", "SURF", "STRENGTH")):
            n = flags[move] - 1
            if rom[tmhm + n // 8] & (1 << (n % 8)):
                expected |= 1 << bit
        if hm_learners.get(species, 0) != expected:
            wrong.append(f"${species:02X}: generator {hm_learners.get(species, 0)}, rom {expected}")
    check("HM learners match the rom", not wrong, "; ".join(wrong))


def run(ctx, check):
    rom, syms = ctx.rom, ctx.syms
    pool, win_lo, win_hi, wild_lo, wild_hi = parse_pool()
    poolset = set(pool)
    pos_of = {s: i for i, s in enumerate(pool)}

    def in_window(original, replacement, lo=win_lo, hi=win_hi):
        """The replacement must sit inside the original position's window."""
        return lo[pos_of[original]] <= pos_of[replacement] <= hi[pos_of[original]]

    import generate_species_pool as gen
    names_index = {n: i for i, n in gen.parse_species_constants().items()}
    hm_learners = gen.parse_hm_learners(gen.parse_base_stat_files(), names_index)
    wild_tables = gen.parse_wild_tables()
    wild_pool = {pool[p] for p in range(len(pool)) if wild_lo[p] != wild_hi[p]}
    # Recompute each gate's bound from the emitted wild windows, rather than
    # trusting the generator's own working.
    gates = []
    for bit, (move, maps, extra) in enumerate(gen.HM_GATES):
        sources = sorted(names_index[n] for n in gen.gate_sources(wild_tables, maps, extra)
                         if names_index.get(n) in wild_pool)
        def non_learners(s, bit=bit):
            p = pos_of[s]
            return [pool[j] for j in range(wild_lo[p], wild_hi[p] + 1)
                    if pool[j] in wild_pool and not hm_learners.get(pool[j], 0) & (1 << bit)]
        gates.append((move, bit, sources,
                      len(sources) - gen.max_matching(sources, non_learners)))

    from generate_species_pool import parse_species_constants, LEGENDARY_DEX
    name_of = parse_species_constants()
    index_of = {v: k for k, v in name_of.items()}
    legendary_names = {n: index_of[n] for n in
                       ("MEWTWO", "MEW", "ARTICUNO", "ZAPDOS", "MOLTRES")}
    legendaries = set(legendary_names.values())
    assert len(LEGENDARY_DEX) == len(legendaries), "legendary lists disagree"

    print("HM learners")
    hm_learners_test(rom, syms, pool, hm_learners, check)
    ordinary = {names_index[n] for n in gen.ordinary_wild_species(wild_tables)}
    check("wild windows move exactly the ordinary wild species",
          wild_pool == ordinary & poolset)
    for move, _, sources, guaranteed in gates:
        check(f"{move}: a learner is guaranteed among {len(sources)} sources",
              guaranteed > 0)
    print()

    seeds = [1, 0x12345678, 0xDEADBEEF, 0xFFFF, 0xA5A5A5A5]
    seeds += [(i * 0x9E3779B1) & 0xFFFFFFFF for i in range(1, 26)]
    maps, trainer_maps, starter_sets = {}, {}, {}
    for seed in seeds:
        m, mt, starters, steps = generate(rom, syms, seed)
        maps[seed] = m
        trainer_maps[seed] = mt
        starter_sets[seed] = starters
        print(f"seed ${seed:08X}  ({steps:,} instructions)")
        images = [m[s] for s in pool]
        check("bijection over pool", sorted(images) == sorted(pool),
              f"{len(set(images))} distinct of {len(pool)}")
        check("replacement within its wild window",
              all(in_window(s, m[s], wild_lo, wild_hi) for s in pool))
        check("species outside the wild pool keep their wild identity",
              all(m[s] == s for s in pool if s not in wild_pool))
        non_pool = [i for i in range(1, 191) if i not in poolset]
        check("non-pool species map to themselves", all(m[i] == i for i in non_pool))
        check("not the identity permutation", any(m[s] != s for s in pool),
              "every species mapped to itself")
        check("legendaries neither given out nor replaced",
              all(i not in poolset and m[i] == i for i in legendaries),
              ", ".join(n for n, i in legendary_names.items()
                        if i in poolset or m[i] != i))
        # the trainer table must be just as valid, and must not echo the wild one
        check("trainer table is its own bijection",
              sorted(mt[s] for s in pool) == sorted(pool))
        check("trainer table respects the window",
              all(in_window(s, mt[s]) for s in pool))
        check("trainer table differs from the wild one",
              sum(1 for s in pool if mt[s] != m[s]) > len(pool) // 2,
              f"only {sum(1 for s in pool if mt[s] != m[s])} of {len(pool)} differ")
        for move, bit, sources, guaranteed in gates:
            found = sum(1 for s in sources if hm_learners.get(m[s], 0) & (1 << bit))
            check(f"{move}: at least {guaranteed} catchable learners", found >= guaranteed,
                  f"only {found}")
        print()

    m1, _, _, _ = generate(rom, syms, 0x12345678)
    check("deterministic (same seed twice)", m1 == maps[0x12345678])
    distinct = len({maps[s] for s in seeds})
    check("different seeds give different maps", distinct == len(seeds),
          f"only {distinct} distinct maps from {len(seeds)} seeds")

    print("\nwild encounter remap")
    wild_data_test(rom, syms, 0x12345678, maps[0x12345678], check)

    print("\nsingle species lookup (rod hook)")
    apply_species_test(rom, syms, 0x12345678, maps[0x12345678],
                       trainer_maps[0x12345678], pool, check)

    print("\ninverse lookup (prize king)")
    unmap_test(rom, syms, 0x12345678, maps[0x12345678], pool, check)

    print("\nwild alt palettes")
    palette_test(rom, syms, 0x12345678, check)

    print("\neverything off")
    all_off_test(rom, syms, 0x12345678, pool, index_of, check)

    print("\ncategory gates")
    gate_test(rom, syms, 0x12345678, maps[0x12345678],
              trainer_maps[0x12345678], pool, index_of, check)

    fixed = sum(1 for s in pool if maps[0x12345678][s] == s)
    print(f"\n  (seed $12345678 leaves {fixed}/{len(pool)} species unchanged)")
