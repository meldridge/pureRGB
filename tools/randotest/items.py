"""The random range the item rolls use, TMs and pickups."""

from .harness import *  # noqa: F401,F403


def rand_range_test(rom, syms, check):
    """RandoRandRange is even across its range, not just inside it.

    Plain modulo would leave the low end of an awkward range twice as likely, so
    the counts, not merely the values, have to be checked.
    """
    bank, addr = syms["RandoRandRange"]

    def draws(limit, count):
        cpu = Cpu(rom, bank)
        state = syms["sRandoRngState"][1]
        for i in range(4):
            cpu.ram[state + i] = (0x12345678 >> (8 * i)) & 0xFF
        out = []
        for _ in range(count):
            cpu.c = limit
            cpu.steps = 0  # the guard counts a whole run, not a whole session
            cpu.run(addr)
            out.append(cpu.a)
        return out

    for limit in (2, 16, 24, 50, 151):
        seen = draws(limit, 400)
        check(f"rand range {limit}: stays inside the range",
              all(0 <= v < limit for v in seen), f"saw {min(seen)}..{max(seen)}")

    # Only ranges above 128 skew enough to separate from sampling noise here:
    # unfixed, 105 of the 151 starter sets draw twice as often as the other 46.
    # Smaller ranges are biased too (24 by 10%, 50 by 20%), but showing that
    # needs more draws than the interpreter can do in reasonable time. Comparing
    # the two groups' average counts needs far fewer draws than checking each
    # value: when even they agree to about 2% (one standard deviation), and
    # biased the low values come up twice as often.
    n = 6_000
    seen = draws(151, n)
    counts = [seen.count(v) for v in range(151)]
    low, high = sum(counts[:105]) / 105, sum(counts[105:]) / 46
    check("rand range 151: evenly spread", abs(low / high - 1) < 0.25 and min(counts) > 0,
          f"low values drawn {low / high:.2f}x as often as high ones, bias would be 2x; "
          f"fewest draws of one value {min(counts)}")

    check("rand range 0: terminates, gives 0", draws(0, 4) == [0] * 4)
    check("rand range 1: terminates, gives 0", draws(1, 4) == [0] * 4)


def tm_order_test(rom, syms, check):
    """Each seed swaps TMs by a permutation: every TM is still somewhere."""
    seeds = ["A", "AAAA", "SAVEDKEY", 0x12345678, 0xDEADBEEF]
    tables = {seed: tm_table(rom, syms, seed) for seed in seeds}
    for seed, table in tables.items():
        check(f"TMs: seed {seed} is a permutation of the 50 TMs",
              sorted(table) == list(range(NUM_TMS)), f"{table}")
        moved = sum(1 for i, t in enumerate(table) if t != i)
        check(f"TMs: seed {seed} moves most TMs", moved > NUM_TMS // 2,
              f"only {moved} moved")
    check("TMs: the same seed gives the same order",
          tm_table(rom, syms, "AAAA") == tables["AAAA"])
    check("TMs: different seeds give different orders",
          len({tuple(t) for t in tables.values()}) == len(tables))


def tm_give_test(rom, syms, check):
    """GiveItem swaps a TM, and nothing else, before it names the item."""
    template = primed(rom, syms, "AAAA")
    table = tm_table(rom, syms, "AAAA")
    stop = syms["GiveItem.notATm"][1]
    items = [(TM01 + i, i) for i in (0, 5, 33, NUM_TMS - 1)]
    items += [(TM01 - 1, None), (TM01 + NUM_TMS, None), (0x01, None), (0x14, None)]
    for seeded, flags in TM_FLAG_CASES:
        on = seeded and flags & TMS_BIT
        for item, index in items:
            cpu = tm_state(rom, syms, template, seeded, flags)
            cpu.b, cpu.c = item, 7
            cpu.set_de(0x1234)
            cpu.ram[syms["hLoadedROMBank"][1]] = 1
            cpu.pc = syms["GiveItem"][1]
            for _ in range(200_000):
                if cpu.pc == stop:
                    break
                cpu.step()
            else:
                raise AssertionError("GiveItem did not reach its TM hook's end")
            expected = TM01 + table[index] if on and index is not None else item
            check(f"TMs: GiveItem ${item:02X}, seeded={seeded}, flags={flags:#04x}",
                  (cpu.b, cpu.c, cpu.get_de(), cpu.ram[syms["hLoadedROMBank"][1]])
                  == (expected, 7, 0x1234, 1),
                  f"b=${cpu.b:02X} c={cpu.c} de=${cpu.get_de():04X}")


def tm_prize_test(rom, syms, check):
    """The Game Corner names the TM that GiveItem will hand over."""
    src = (ROOT / "engine/events/prize_menu.asm").read_text()
    names = src.count("call GetItemName")
    hooked = src.count("callfar RandoRemapNamedTm\n\tcall GetItemName")
    check("TMs: every Game Corner TM name is remapped first",
          names == hooked == 4, f"{hooked} of {names}")
    # the confirm prompt restores the slot's own TM, or GiveItem swaps it twice
    check("TMs: the prize prompt hands GiveItem the slot's own TM",
          "callfar RandoRemapNamedTm\n\tcall GetItemName\n\tpop af\n"
          "\tld [wNamedObjectIndex], a" in src)
    template = primed(rom, syms, "AAAA")
    table = tm_table(rom, syms, "AAAA")
    named = syms["wNamedObjectIndex"][1]
    for item in (TM01 + 14, TM01 + 22, TM01 - 1, 0x01):
        for seeded, flags in TM_FLAG_CASES:
            cpu = tm_state(rom, syms, template, seeded, flags)
            cpu.ram[named] = item
            bank, entry = syms["RandoRemapNamedTm"]
            cpu.bank = bank
            cpu.run(entry)
            is_tm = TM01 <= item < TM01 + NUM_TMS
            expected = (TM01 + table[item - TM01]
                        if seeded and flags & TMS_BIT and is_tm else item)
            check(f"TMs: prize name ${item:02X}, seeded={seeded}, flags={flags:#04x}",
                  cpu.ram[named] == expected)


def tm_text_test(rom, syms, check):
    """Each TM explanation keeps its own line unless the TM changed; then the
    shared line names the TM that arrived and the move it teaches."""
    src = (ROOT / "engine/randomizer/randomizer.asm").read_text()
    wrappers = re.findall(r"^\trando_tm_text (\w+),", src, re.M)
    # 17 explanations, Koga's and Blaine's advice, and the robbed house's two
    check("TMs: every TM explanation has a wrapper", len(wrappers) == 21,
          f"{len(wrappers)}: {wrappers}")
    template = primed(rom, syms, "TEXTTEST")
    table = tm_table(rom, syms, "TEXTTEST")
    moves = rom_offset(syms, "TechnicalMachines")
    name_bank, _ = syms["MoveNameJumpTable"]
    name_table = rom_offset(syms, "MoveNameJumpTable")
    string_buf = syms["wStringBuffer"][1]
    name_buf = syms["wNameBuffer"][1]
    stop = syms["PrintText_NoCreatingTextBox"][1]
    changed = 0

    def move_name(move):
        ptr = name_table + 2 * (move - 1)
        addr = rom[ptr] | rom[ptr + 1] << 8
        at = addr if addr < 0x4000 else name_bank * 0x4000 + addr - 0x4000
        return rom[at:rom.index(0x50, at)]

    for name in wrappers:
        bank, entry = syms[name]
        at = bank * 0x4000 + entry - 0x4000
        assert rom[at] == 8 and rom[at + 1] == 0x3E  # text_asm, ld a, the source's TM
        index = rom[at + 2] - TM01
        assert 0 <= index < NUM_TMS
        moved = table[index]
        changed += moved != index
        for seeded, flags in TM_FLAG_CASES:
            cpu = tm_state(rom, syms, template, seeded, flags)
            cpu.bank = bank
            cpu.ram[syms["hLoadedROMBank"][1]] = bank
            cpu.pc = entry + 1
            for _ in range(200_000):
                if cpu.pc == stop:
                    break
                cpu.step()
            else:
                raise AssertionError(f"{name} did not select a text")
            randomized = seeded and flags & TMS_BIT and moved != index
            selected = "randomized" if randomized else "original"
            ok = cpu.get_hl() == syms[f"{name}.{selected}"][1]
            if randomized:
                digits = bytes(0xF6 + int(d) for d in f"{moved + 1:02d}")
                ok &= bytes(cpu.ram[string_buf:string_buf + 5]) == b"\x93\x8C" + digits + b"\x50"
                expected = move_name(rom[moves + moved])
                ok &= bytes(cpu.ram[name_buf:name_buf + len(expected) + 1]) == expected + b"\x50"
            check(f"TMs: {name}, seeded={seeded}, flags={flags:#04x} uses {selected}", ok)
    check("TMs: the text seed changes some explained TM", changed > 0)


def pickup_roll_test(rom, syms, check):
    """A spot rolls within its own item's tier, the same way every time."""
    import generate_species_pool as gen
    ids = gen.parse_item_ids()
    tiers = {ids[item]: tier for item, tier in gen.item_tiers().items()}
    members = {t: {i for i, tier in tiers.items() if tier == t} for t in set(tiers.values())}
    template = primed(rom, syms, "AAAA")
    keys = [(m, s) for m in range(0, 240, 7) for s in range(1, 16, 2)] + list(range(0, 69, 3))
    for item in (ids["POTION"], ids["REVIVE"], ids["RARE_CANDY"]):
        rolls = [roll_item(rom, syms, template, item, k) for k in keys]
        tier = members[tiers[item]]
        check(f"items: ${item:02X} always rolls within its tier",
              all(r in tier for r in rolls), f"{set(rolls) - tier}")
        check(f"items: ${item:02X} rolls vary across spots",
              len(set(rolls)) >= min(len(tier), 6), f"{sorted(set(rolls))}")
        check(f"items: ${item:02X} rolls the same twice",
              [roll_item(rom, syms, template, item, k) for k in keys[:12]] == rolls[:12])
    other = primed(rom, syms, "SAVEDKEY")
    check("items: another seed rolls differently",
          [roll_item(rom, syms, other, ids["RARE_CANDY"], k) for k in keys]
          != [roll_item(rom, syms, template, ids["RARE_CANDY"], k) for k in keys])
    fixed = [(n, ids[n]) for n in ("CARD_KEY", "SECRET_KEY", "GOLD_TEETH", "MASTER_BALL")]
    fixed += [("HM01", TM01 - 5), ("TM01", TM01), ("TM50", TM01 + NUM_TMS - 1)]
    for name, item in fixed:
        check(f"items: {name} is never swapped",
              all(roll_item(rom, syms, template, item, k) == item for k in keys[:20]))
    for seeded, flags in ITEM_FLAG_CASES:
        on = seeded and flags & ITEMS_BIT
        rolls = [roll_item(rom, syms, template, ids["RARE_CANDY"], k, seeded, flags)
                 for k in keys[:20]]
        check(f"items: seeded={seeded}, flags={flags:#04x} {'swaps' if on else 'keeps'}",
              (rolls != [ids["RARE_CANDY"]] * 20) if on else
              rolls == [ids["RARE_CANDY"]] * 20)


def cerulean_robbery_test(rom, syms, check):
    """The robbed man looks for the TM the ROCKET hands back in this game."""
    template = primed(rom, syms, "AAAA")
    # text_asm, then ld e with the stolen TM's index
    stolen = TM01 + rom[rom_offset(syms, "CeruleanTrashedHouseFishingGuruText") + 2]
    assert stolen == TM01 + 27, "the robbed man should be missing TM28"
    returned = TM01 + tm_table(rom, syms, "AAAA")[27]
    check("robbery: seed AAAA changes the stolen TM", returned != stolen)
    name = "CeruleanTrashedHouseFishingGuruText"
    for seeded, flags in TM_FLAG_CASES:
        on = seeded and flags & TMS_BIT
        recovered = returned if on else stolen
        for bag, label in (([], "empty bag"), ([stolen], "TM28 bought elsewhere"),
                           ([returned], "the returned TM"),
                           ([0x14, returned, 0x04], "the returned TM among others")):
            cpu = tm_state(rom, syms, template, seeded, flags)
            at = syms["wNumBagItems"][1]
            cpu.ram[at] = len(bag)
            for i, item in enumerate(bag):
                cpu.ram[at + 1 + 2 * i:at + 3 + 2 * i] = bytes((item, 1))
            cpu.ram[at + 1 + 2 * len(bag)] = 0xFF
            cpu.bank, entry = syms[name]
            cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
            cpu.pc = entry + 1
            for _ in range(200_000):
                if cpu.pc == syms["PrintText"][1]:
                    break
                cpu.step()
            else:
                raise AssertionError("the robbed man did not speak")
            has_it = recovered in bag
            expected = "WhatsLostIsLostText" if has_it else "TheyStoleATMText"
            check(f"robbery: {label}, seeded={seeded}, flags={flags:#04x}",
                  cpu.get_hl() == syms[f"{name}.{expected}"][1])


def pickup_data_test(rom, syms, check):
    """The assembled tier table agrees with the assembled prices and key item
    flags, and every placed item is either swappable or left alone."""
    import generate_species_pool as gen
    ids = gen.parse_item_ids()
    tier_of = rom_offset(syms, "RandoItemTierOf")
    prices = rom_offset(syms, "ItemPrices")
    keys = rom_offset(syms, "KeyItemFlags")
    bounds = gen.ITEM_TIER_BOUNDS
    overrides = {ids[n]: t for n, t in gen.ITEM_TIER_OVERRIDES.items()}
    placed = {ids[i] for i in gen.pickup_items()}
    table_size = len(re.findall(r"^\tdb \d+", (ROOT / "data/randomizer/species_pool.asm")
                                .read_text().split("RandoItemTierOf::")[1]
                                .split("assert_table_length")[0], re.M))
    wrong = []
    for item in range(1, max(placed) + 1):
        tier = rom[tier_of + item] if item < table_size else 0
        is_key = rom[keys + (item - 1) // 8] >> ((item - 1) % 8) & 1
        p = rom[prices + 3 * (item - 1):prices + 3 * item].hex()
        price = int(p) if p.isdigit() else 0
        if item in placed and not is_key:
            want = overrides.get(item, 1 + sum(price >= b for b in bounds))
        else:
            want = 0
        if tier != want:
            wrong.append(f"${item:02X} tier {tier}, want {want}")
    check("items: tiers agree with the assembled prices and key item flags", not wrong,
          ", ".join(wrong))
    template = primed(rom, syms, "AAAA")
    keys_placed = sorted({i for i in placed
                          if rom[keys + (i - 1) // 8] >> ((i - 1) % 8) & 1})
    check("items: the placed key items include the Lift Key and Silph Scope",
          {ids["LIFT_KEY"], ids["SILPH_SCOPE"]} <= set(keys_placed))
    spots = [(m, s) for m in range(0, 240, 11) for s in range(1, 16, 3)]
    for item in keys_placed:
        check(f"items: placed key item ${item:02X} is never swapped",
              all(roll_item(rom, syms, template, item, k) == item for k in spots))


def pickup_hook_test(rom, syms, check):
    """Both pickup routines hand over, and name, what the spot rolls."""
    import generate_species_pool as gen
    ids = gen.parse_item_ids()
    template = primed(rom, syms, "AAAA")
    candy = ids["RARE_CANDY"]
    for seeded, flags in ITEM_FLAG_CASES:
        # a ball: sprite 3 on map 51, holding four
        expected = roll_item(rom, syms, template, candy, (51, 3), seeded, flags)
        cpu = tm_state(rom, syms, template, seeded, flags)
        cpu.ram[syms["wCurMap"][1]] = 51
        cpu.ram[syms["hSpriteIndex"][1]] = 3
        cpu.ram[syms["wSpriteToggleableObjectIndices"][1] + 3] = 0x10
        cpu.ram[syms["wMapSpriteExtraData"][1] + 4] = candy
        cpu.c = 4
        cpu.bank, cpu.pc = syms["PickUpItemCommon"]
        cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
        for _ in range(200_000):
            if cpu.pc == syms["GiveItem"][1]:
                break
            cpu.step()
        else:
            raise AssertionError("PickUpItemCommon did not reach GiveItem")
        check(f"items: ball hands over its roll, seeded={seeded}, flags={flags:#04x}",
              (cpu.b, cpu.c) == (expected, 4), f"b=${cpu.b:02X} c={cpu.c}")

        # a hidden spot: the fifth in HiddenItemCoords
        index = 4
        at = rom_offset(syms, "HiddenItemCoords") + 3 * index
        cur_map, y, x = rom[at:at + 3]
        expected = roll_item(rom, syms, template, candy, index, seeded, flags)
        cpu = tm_state(rom, syms, template, seeded, flags)
        cpu.ram[syms["wCurMap"][1]] = cur_map
        cpu.ram[syms["wHiddenEventY"][1]] = y
        cpu.ram[syms["wHiddenEventX"][1]] = x
        cpu.ram[syms["wHiddenEventFunctionArgument"][1]] = candy
        flag_bytes = syms["wObtainedHiddenItemsFlags"][1]
        cpu.ram[flag_bytes:flag_bytes + 16] = bytes(16)
        cpu.bank, entry = syms["HiddenItemsInit"]
        cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
        cpu.run(entry)
        check(f"items: hidden spot names and keeps its roll, seeded={seeded}, flags={flags:#04x}",
              cpu.ram[syms["wHiddenItemOrCoinsIndex"][1]] == index and
              cpu.ram[syms["wHiddenEventFunctionArgument"][1]] == expected and
              cpu.ram[syms["wNamedObjectIndex"][1]] == expected)


def run(ctx, check):
    rom, syms = ctx.rom, ctx.syms
    print("random range distribution")
    rand_range_test(rom, syms, check)

    print("\nTMs")
    tm_order_test(rom, syms, check)
    tm_give_test(rom, syms, check)
    tm_prize_test(rom, syms, check)
    tm_text_test(rom, syms, check)

    print("\npickups")
    pickup_roll_test(rom, syms, check)
    pickup_data_test(rom, syms, check)
    pickup_hook_test(rom, syms, check)
    cerulean_robbery_test(rom, syms, check)
