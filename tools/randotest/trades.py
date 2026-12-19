"""Both sides of in-game trades, and their follow-up text."""

from .harness import *  # noqa: F401,F403


def trade_owners(rom, syms):
    """map -> the trade ids its scripts start, found by running each text_asm
    text in any script that calls DoInGameTradeDialogue until it does, and
    reading wWhichTrade there. What the code writes, not what it says."""
    predef_id = (syms["DoInGameTradeDialoguePredef"][1] - syms["PredefPointers"][1]) // 3
    owners = {}
    for path in sorted((ROOT / "scripts").glob("*.asm")):
        source = path.read_text()
        if "predef DoInGameTradeDialogue" not in re.sub(r";.*", "", source):
            continue
        for label in re.findall(r"^(\w+):\s*\n\s*text_asm\b", source, re.M):
            game = MenuCpu(rom, syms)
            started = []

            def predef(game=game, started=started):
                if game.a == predef_id:
                    started.append(game.ram[game.addr("wWhichTrade")])
                    game.pc = 0xF000  # the run's return sentinel: stop here
                else:
                    game.skip()

            game.hooks = {syms["PrintText"]: game.skip, syms["Predef"]: predef}
            game.bank, pointer = syms[label]
            game.ram[game.addr("hLoadedROMBank")] = game.bank
            game.steps = 0
            try:
                game.run(pointer + 1, limit=100_000)  # past the text_asm byte
            except RuntimeError:
                pass  # a text that never trades, such as a poster
            if started:
                owners.setdefault(path.stem, []).extend(started)
    return owners


def trade_test(rom, syms, check):
    """Every in-game trade's reward follows the shuffle, as in R2, and never
    matches what it asks for."""
    trades = trade_table(rom, syms)
    count = len(trades)
    wrong, moved, self_trades, fallbacks = [], 0, [], 0
    for seed in ("TRADES", "AAAA", "B", "SWAPS"):
        species_map = generate(rom, syms, seed)[0]
        template = primed(rom, syms, seed)
        for which, (give, get) in enumerate(trades):
            got_give, got = run_trade(rom, syms, template, which, give, get)
            if got == got_give:
                self_trades.append((seed, give))
            want = get if species_map[get] == give else species_map[get]
            fallbacks += species_map[get] == give
            moved += got == want and got != get
            if got != want:
                wrong.append((seed, give, got))
    check("trades: the table parsed", count >= 5 and all(g and r for g, r in trades),
          f"{count} trades")
    check("trades: offers follow the table", not wrong, f"{wrong[:4]}")
    check("trades: no trade offers the species it asks for", not self_trades,
          f"{self_trades[:4]}")
    check("trades: offers do change", moved > count, f"{moved} moved, {fallbacks} fell back")

    # a request the offer would map onto: the trade keeps its vanilla offer
    give, get = species_map[trades[0][1]], trades[0][1]
    check("trades: an offer that would match the request stays vanilla",
          give != get and run_trade(rom, syms, template, 0, give, get)[1] == get)


def trade_request_test(rom, syms, check):
    """With TRADES on, each trade asks for a species from its pool as the grass
    has it this game: never its reward or a starter, an original request only
    when nothing else qualifies."""
    import generate_species_pool as gen
    names = {n: i for i, n in parse_species_constants().items()}
    trades = trade_table(rom, syms)
    originals = {give for give, _ in trades}
    tables = gen.parse_wild_tables()
    pools = [sorted(names[s] for s in gen.gate_sources(tables, maps, []))
             for _, maps in gen.TRADE_REQUEST_SOURCES]
    table = rom_offset(syms, "RandoTradeRequestPools")
    bank = syms["RandoTradeRequestPools"][0]

    def pools_in(image):
        """Each trade's pool as a ROM image holds it, by trade index."""
        found = []
        for k in range(len(trades)):
            entry = table + 3 * k
            at = bank * 0x4000 + int.from_bytes(image[entry:entry + 2], "little") - 0x4000
            found.append(list(image[at:at + image[entry + 2]]))
        return found

    def misplaced(image):
        return [k for k, pool in enumerate(pools_in(image)) if sorted(pool) != pools[k]]

    rom_pools = pools_in(rom)
    owners = trade_owners(rom, syms)
    expected = {}
    for k, (trader, _) in enumerate(gen.TRADE_REQUEST_SOURCES):
        expected.setdefault(trader, []).append(k)
    check("trade requests: each pool is listed for the trader whose script starts that trade",
          len(pools) == len(trades) and
          {m: sorted(ids) for m, ids in owners.items()} == expected,
          f"scripts start {owners}, pools listed for {expected}")
    check("trade requests: each trade's pool in the ROM is the one generated for it",
          not misplaced(rom), f"trades {misplaced(rom)}")
    # and that check notices two distinct pools swapped
    k, j = next((k, j) for k in range(len(pools)) for j in range(k + 1, len(pools))
                if pools[k] != pools[j])
    swapped = bytearray(rom)
    swapped[table + 3 * k:table + 3 * k + 3], swapped[table + 3 * j:table + 3 * j + 3] = (
        rom[table + 3 * j:table + 3 * j + 3], rom[table + 3 * k:table + 3 * k + 3])
    check("trade requests: a ROM with two pools swapped fails that check",
          misplaced(swapped) == [k, j], f"{misplaced(swapped)}")
    wild_bit = 1 << RANDO_FLAG_BITS["RANDO_WILD"]
    trades_bit = 1 << RANDO_FLAG_BITS["RANDO_TRADES"]
    starters_bit = 1 << RANDO_FLAG_BITS["RANDO_STARTERS"]

    bad, unchanged, fell_back, total, varied = [], [], 0, 0, set()
    for seed in ["A", "AAAA", "GREEN", "SAVEDKEY", 0x12345678, "T0", "T1", "T2"]:
        species_map, _, starters, _ = generate(rom, syms, seed)
        template = primed(rom, syms, seed)
        for flags in (ALL_FLAGS, ALL_FLAGS & ~wild_bit, ALL_FLAGS & ~trades_bit,
                      ALL_FLAGS & ~(wild_bit | trades_bit), ALL_FLAGS & ~starters_bit):
            trio = set(starters) if flags & starters_bit else {names[n] for n in (
                "CHARMANDER", "SQUIRTLE", "BULBASAUR")}
            for which, (give, get) in enumerate(trades):
                got_give, got = run_trade(rom, syms, template, which, give, get, flags)
                reward = get if species_map[get] == give else species_map[get]
                if not flags & trades_bit:
                    if (got_give, got) != (give, get):
                        unchanged.append((seed, flags, which))
                    continue
                total += 1
                grass = {species_map[s] if flags & wild_bit else s for s in pools[which]}
                varied.add((which, got_give))
                if (got_give not in grass or got_give == got or got_give in trio
                        or got != reward):
                    bad.append((seed, flags, which, got_give))
                fell_back += got_give in originals
                if flags == ALL_FLAGS and run_trade(rom, syms, template, which, give, get,
                                                    flags) != (got_give, got):
                    bad.append((seed, flags, which, "differs on a second visit"))
    check("trade requests: TRADES off leaves both sides as they were", not unchanged,
          f"{unchanged[:3]}")
    check("trade requests: from the grass, never the reward or a starter, the reward "
          "unchanged, the same every time", not bad, f"{bad[:3]}")
    check("trade requests: each trade asks for several species across seeds",
          all(sum(1 for w, _ in varied if w == which) >= 3 for which in range(len(trades))))
    check(f"trade requests: an original request only for want of others ({fell_back} of {total})",
          fell_back * 20 < total)

    # Seed GREEN maps Route 6's Kangaskhan to Alakazam, an original request:
    # started on that candidate, the trade passes over it, reward unchanged.
    species_map = generate(rom, syms, "GREEN")[0]
    template = primed(rom, syms, "GREEN")
    kangaskhan, alakazam = names["KANGASKHAN"], names["ALAKAZAM"]
    which = next(w for w, p in enumerate(rom_pools) if kangaskhan in p)
    give, get = trades[which]
    got_give, got = run_trade(rom, syms, template, which, give, get,
                              start=rom_pools[which].index(kangaskhan))
    check("trade requests: seed GREEN turns Kangaskhan into Alakazam",
          species_map[kangaskhan] == alakazam)
    check("trade requests: seed GREEN, started on Kangaskhan, doesn't ask for Alakazam",
          got_give != alakazam and got == run_trade(rom, syms, template, which, give, get)[1])

    # The fallbacks, in a copy of the ROM with trade 0's pool cut down: only
    # original requests leaves the first of them; only the reward leaves the
    # original request.
    entry = table
    at = bank * 0x4000 + int.from_bytes(rom[entry:entry + 2], "little") - 0x4000
    give, get = trades[0]
    flags = ALL_FLAGS & ~wild_bit
    template = primed(rom, syms, "A")
    reward = run_trade(rom, syms, template, 0, give, get, flags)[1]
    picks = sorted(o for o in originals if o != reward)[:2]
    broken = bytearray(rom)
    broken[entry + 2] = 2
    broken[at:at + 2] = bytes(picks)
    got_give = run_trade(bytes(broken), syms, template, 0, give, get, flags, start=1)[0]
    check("trade requests: with only original requests left, takes the first tried",
          got_give == picks[1], f"{got_give} from {picks}")
    broken[entry + 2] = 1
    broken[at] = reward
    got_give = run_trade(bytes(broken), syms, template, 0, give, get, flags)[0]
    check("trade requests: with nothing that qualifies, keeps the original request",
          got_give == give, f"{got_give}")


def after_trade_text_test(rom, syms, check):
    """The follow-ups that name the requested species, or say it evolved,
    give way to neutral ones with TRADES on."""
    template = primed(rom, syms, "AAAA")
    trades_bit = 1 << RANDO_FLAG_BITS["RANDO_TRADES"]
    for name in ("AfterTrade2Text", "AfterTrade3Text"):
        n = name[len("AfterTrade")]
        for seeded, flags, want in ((False, ALL_FLAGS, f"AfterTrade{n}OriginalText"),
                                    (True, ALL_FLAGS & ~trades_bit, f"AfterTrade{n}OriginalText"),
                                    (True, ALL_FLAGS, f"AfterTradeNeutral{n}Text")):
            cpu = tm_state(rom, syms, template, seeded, flags)
            cpu.bank, entry = syms[name]
            cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
            cpu.pc = entry + 1  # past text_asm
            for _ in range(200_000):
                if cpu.pc == syms["PrintText"][1]:
                    break
                cpu.step()
            else:
                raise AssertionError(f"{name} printed nothing")
            check(f"after trade: {name}, seeded={seeded}, flags={flags:#04x} prints {want}",
                  cpu.get_hl() == syms[want][1])


def trade_dialogue_test(rom, syms, check):
    """The game's own trade dialogue: what each trader asks for and offers,
    refusing, offering the wrong Pokemon, and coming back after the trade."""
    trades = trade_table(rom, syms)
    wild_bit = 1 << RANDO_FLAG_BITS["RANDO_WILD"]
    trades_bit = 1 << RANDO_FLAG_BITS["RANDO_TRADES"]
    wrong = []
    for flags in (0, wild_bit, ALL_FLAGS & ~trades_bit):
        game = menu_game(rom, syms, "GREEN", flags, shops=bool(flags))
        for which, record in enumerate(trades):
            request, reward, ok = trade_offer(rom, syms, game, which)
            if not ok or (request, reward) != record:
                wrong.append((flags, which, request, reward))
    check("trade dialogue: TRADES off, each trader names and asks for the original "
          "Pokemon", not wrong, f"{wrong[:3]}")

    game = menu_game(rom, syms, "GREEN", ALL_FLAGS, shops=True)
    template = primed(rom, syms, "GREEN")
    wrong = []
    for which, (give, get) in enumerate(trades):
        request, reward, ok = trade_offer(rom, syms, game, which)
        if not ok or (request, reward) != run_trade(rom, syms, template, which, give, get):
            wrong.append((which, "offer", request, reward))
        if game.trade(which, offered=reward) != (request, reward) or game.dialogue != [0, 2]:
            wrong.append((which, "wrong Pokemon", game.dialogue))  # prompt, not that one
        if game.read("wCompletedInGameTradeFlags", 2) != bytes(2):
            wrong.append((which, "a refused trade counted as done"))
        # a finished trade, the second flag byte included
        game.write("wCompletedInGameTradeFlags", (1 << which).to_bytes(2, "little"))
        if game.trade(which)[1] != reward or game.dialogue != [4]:  # the follow-up
            wrong.append((which, "return visit", game.dialogue))
        game.write("wCompletedInGameTradeFlags", bytes(2))
    check("trade dialogue: TRADES on, each trader names what RandoRemapTrade chose, "
          "turns down the wrong Pokemon and follows up after the trade", not wrong,
          f"{wrong[:3]}")


def run(ctx, check):
    rom, syms = ctx.rom, ctx.syms
    print("trades")
    trade_test(rom, syms, check)
    trade_request_test(rom, syms, check)
    after_trade_text_test(rom, syms, check)
    trade_dialogue_test(rom, syms, check)
