"""Seeds from earlier releases keep what those releases generated."""

from .harness import *  # noqa: F401,F403


# What the 2.7.8-R1 release generated for these seeds: the first 16 hex digits
# of the sha256 of cached_tables. The same for Red, Blue and Green.
R1_TABLE_DIGESTS = {"A": "20a43f22748d31d3", "AAAA": "551a152019d67859",
                    "SAVEDKEY": "a938c362fac46a0c", 0x12345678: "9dc01c4b0966a1ac"}


def r1_replay_test(rom, syms, check):
    """An R1 run continued on a later build keeps its species, trainers and
    starters: new categories draw from their own streams."""
    for seed, digest in R1_TABLE_DIGESTS.items():
        tables = bytes(cached_tables(primed(rom, syms, seed), syms))
        check(f"R1 replay: seed {seed} builds R1's species tables",
              hashlib.sha256(tables).hexdigest()[:16] == digest)


def r2_outputs(rom, syms, seed):
    """What R2 added, per seed: the TM permutation, the species each in-game
    trade hands over, and pickup rolls for one item per tier over a grid of
    spots. The first 16 hex digits of each sha256."""
    template = primed(rom, syms, seed)
    received = bytes(run_trade(rom, syms, template, which, give, get)[1]
                     for which, (give, get) in enumerate(trade_table(rom, syms)))
    import generate_species_pool as gen
    ids = gen.parse_item_ids()
    keys = [(m, s) for m in range(0, 240, 7) for s in range(1, 16, 2)] + list(range(0, 69, 3))
    rolls = bytes(roll_item(rom, syms, template, ids[item], k)
                  for item in ("POTION", "REVIVE", "RARE_CANDY") for k in keys)
    return tuple(hashlib.sha256(bytes(b)).hexdigest()[:16]
                 for b in (tm_table(rom, syms, seed), received, rolls))


# What the 2.7.8-R2 release generated for these seeds, as r2_outputs gives it
# (TMs, trades, pickups). The same for Red, Blue and Green.
R2_OUTPUT_DIGESTS = {
    "A": ("cc1798ef053ff081", "337c9680ec67afd8", "61e99e3b0d663cc3"),
    "AAAA": ("e76fa8ddd4023dea", "42d72791bd3ac74f", "79f346e4e81ac9c1"),
    "SAVEDKEY": ("1275e9ffcd24ecf8", "1c3cffd1051cdcf9", "f8fee6934c6c6fde"),
    0x12345678: ("c2a45b90a890df07", "7b4ecbfe1dd59907", "63449b8cc6830bfb"),
}


def r2_replay_test(rom, syms, check):
    """An R2 run continued on a later build keeps its TMs, trade offers and
    pickups."""
    for seed, digests in R2_OUTPUT_DIGESTS.items():
        got = r2_outputs(rom, syms, seed)
        for name, want, have in zip(("TM order", "trade offers", "pickup rolls"), digests, got):
            check(f"R2 replay: seed {seed} keeps R2's {name}", have == want)


def r3_outputs(rom, syms, seed):
    """What R3 added, per seed, with every setting on: each shop's stock in
    shop ID order, and each trade's request and reward in trade order, with
    WILD on and off. The first 16 hex digits of each sha256."""
    import rando_shops
    template = primed(rom, syms, seed)
    labels = [label for label, _ in sorted(rando_shops.POLICIES.items(),
                                           key=lambda entry: entry[1][0])]
    stock = b"".join(bytes(open_shop(rom, syms, template, label)[0]) for label in labels)
    wild = 1 << RANDO_FLAG_BITS["RANDO_WILD"]
    offers = [bytes(b for which, (give, get) in enumerate(trade_table(rom, syms))
                    for b in run_trade(rom, syms, template, which, give, get, flags))
              for flags in (ALL_FLAGS, ALL_FLAGS & ~wild)]
    return tuple(hashlib.sha256(b).hexdigest()[:16] for b in [stock] + offers)


# What the 2.7.8-R3 release generated for these seeds, as r3_outputs gives it
# (shops, trades with WILD, trades without). The same for Red, Blue and Green.
R3_OUTPUT_DIGESTS = {
    "A": ("559d6e74fb73f293", "16755d29d29d5b77", "3d6c8cf2c2588c10"),
    "AAAA": ("9af0380a37c03af4", "90bb94d245d836ad", "6084b3998cf61d7d"),
    "GREEN": ("887213e2716fd7e0", "f46e89a7819b344d", "a1ef89c95dce8d4d"),
    "SAVEDKEY": ("627684d9879dbc20", "25b27c3834a98cd5", "5b26e09744646b2a"),
}


def r3_replay_test(rom, syms, check):
    """An R3 run continued on a later build keeps its shop stock and trades."""
    for seed, digests in R3_OUTPUT_DIGESTS.items():
        got = r3_outputs(rom, syms, seed)
        for name, want, have in zip(("shop stock", "trades with WILD", "trades without WILD"),
                                    digests, got):
            check(f"R3 replay: seed {seed} keeps R3's {name}", have == want)


def r4_outputs(rom, syms, seed):
    """What R4 added, per seed: every themed fight's party, in rosters'
    target order, with every setting on and with STARTERS off. The first
    16 hex digits of each sha256."""
    from .rosters import Rosters, targets
    r = Rosters(rom, syms)
    return tuple(hashlib.sha256(b"".join(r.run(f, state, seed)[0] for f in targets())).hexdigest()[:16]
                 for state in ("on", "no STARTERS"))


# What R4 generates for these seeds, as r4_outputs gives it (themed teams
# with STARTERS, without). The same for Red, Blue and Green.
R4_OUTPUT_DIGESTS = {
    "A": ("555286ed1eac646b", "63cea724d54752b1"),
    "AAAA": ("36153902db4ab185", "f9793d1dce5002f3"),
    "GREEN": ("f29587f1a98151fc", "161dbe0ec2fc7d97"),
    "SAVEDKEY": ("1bccca5d9057ba77", "df6fe9ba26d701fc"),
}


def r4_replay_test(rom, syms, check):
    """An R4 run continued on a later build keeps its themed teams."""
    for seed, digests in R4_OUTPUT_DIGESTS.items():
        got = r4_outputs(rom, syms, seed)
        for name, want, have in zip(("themed teams", "themed teams without STARTERS"), digests, got):
            check(f"R4 replay: seed {seed} keeps R4's {name}", have == want)


def cache_key_test(rom, syms, check):
    cpu = primed(rom, syms, "CACHEKEY")
    expected = cached_tables(cpu, syms)
    key = syms["sRandoCacheKey"][1]
    table = syms["sRandoShuffle"][1]
    version = cpu.ram[key + 8]
    entry = syms["EnsureSpeciesMap"][1]
    before = cpu.steps
    cpu.run(entry)
    check("cache: matching key reuses tables", cpu.steps - before < 100)
    cpu.ram[table] = 0
    cpu.ram[key + 8] = (version + 1) & 255
    cpu.run(entry)
    check("cache: generation version mismatch rebuilds all tables",
          cached_tables(cpu, syms) == expected and cpu.ram[key + 8] == version)
    fingerprint = bytes(cpu.ram[key + 9:key + 11])
    cpu.ram[table] = 0
    cpu.ram[key + 10] ^= 0xFF
    cpu.run(entry)
    check("cache: data fingerprint mismatch rebuilds all tables",
          cached_tables(cpu, syms) == expected and bytes(cpu.ram[key + 9:key + 11]) == fingerprint)
    set_seed(cpu, syms, "CACHEKEZ")
    cpu.run(entry)
    check("cache: changing the last seed character rebuilds",
          cached_tables(cpu, syms) != expected and bytes(cpu.ram[key:key + 8]) == encode_seed("CACHEKEZ"))
    set_seed(cpu, syms, "CACHEKEY")
    cpu.ram[0xA000:0xC000] = bytes(0x2000)
    cpu.run(entry)
    check("cache: erasing SRAM cache reproduces all tables", cached_tables(cpu, syms) == expected)
    # Start another rebuild, interrupt before publication, then load the old seed.
    set_seed(cpu, syms, "INTERRUP")
    cpu.pc = entry
    for _ in range(500):
        cpu.step()
    check("cache: incomplete regeneration invalidates the old key", cpu.ram[key + 8] == 0)
    set_seed(cpu, syms, "CACHEKEY")
    cpu.sp = 0xDFFF
    cpu.run(entry)
    check("cache: interruption followed by old save rebuilds correctly",
          cached_tables(cpu, syms) == expected)


def run(ctx, check):
    rom, syms = ctx.rom, ctx.syms
    print("cache and earlier releases")
    cache_key_test(rom, syms, check)
    r1_replay_test(rom, syms, check)
    r2_replay_test(rom, syms, check)
    r3_replay_test(rom, syms, check)
    r4_replay_test(rom, syms, check)
