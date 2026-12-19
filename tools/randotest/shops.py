"""Shop stock under SHOPS."""

from .harness import *  # noqa: F401,F403


def shop_test(rom, syms, check):
    """SHOPS rerolls each changeable list within its slots' pools, the same way
    every visit, and leaves everything else alone."""
    import rando_shops
    ids = item_ids()
    lists = rando_shops.parse_marts()
    shops, _ = rando_shops.build()
    policies = rando_shops.POLICIES

    # the table in the ROM is the one the generator built
    table = rom_offset(syms, "RandoShopLists")
    banks = set()
    for k, (shop_id, label, _, items, slots) in enumerate(shops):
        entry = rom[table + 6 * k:table + 6 * k + 6]
        bank, addr = syms[label]
        banks.add(bank)
        start = bank * 0x4000 + addr - 0x4000 + 1 if addr >= 0x4000 else addr + 1
        ok = (entry[0] == shop_id and entry[1] == bank and
              int.from_bytes(entry[2:4], "little") == addr + 1 and
              list(rom[start:start + len(items) + 2]) ==
              [len(items)] + [ids[i] for i in items] + [0xFF])
        check(f"shops: {label} is in the table at its list", ok)
    check("shops: the lists sit in more than one ROM bank", len(banks) > 1, f"{banks}")
    check("shops: every list has a policy, the diner and Viridian left out",
          set(lists) == set(policies) and "CeladonDinerMenu" not in [s[1] for s in shops]
          and "ViridianMartClerkText" not in [s[1] for s in shops])

    seeds = ["A", "AAAA", "SAVEDKEY", "SHOPS", 0x12345678] + [f"S{n}" for n in range(15)]
    templates = {seed: primed(rom, syms, seed) for seed in seeds}
    for shop_id, label, stage, items, slots in shops:
        original = [ids[i] for i in items] + [0xFF]
        pools = {n: {ids[i] for i in pool} for n, pool in slots}
        results, bad, banks_ok = [], [], True
        for seed in seeds:
            stock, bank_ok = open_shop(rom, syms, templates[seed], label)
            banks_ok &= bank_ok
            results.append(tuple(stock))
            if (len(stock) != len(original) or stock[-1] != 0xFF
                    or len(set(stock[:-1])) != len(stock) - 1
                    or any(stock[n] != original[n] for n in range(len(items)) if n not in pools)
                    or any(stock[n] not in pools[n] for n in pools)):
                bad.append((seed, stock))
        again = tuple(open_shop(rom, syms, templates[seeds[0]], label)[0])
        check(f"shops: {label} keeps its length, fixed slots and pools, no repeats",
              not bad, f"{bad[:2]}")
        check(f"shops: {label} restores the caller's bank", banks_ok)
        check(f"shops: {label} sells the same on a second visit", again == results[0])
        if any(len(p) > 1 for p in pools.values()):
            check(f"shops: {label} varies with the seed",
                  len(set(results)) > 1 and any(r != tuple(original) for r in results))
        off = [tuple(open_shop(rom, syms, templates[seeds[0]], label, *case)[0])
               for case in ((True, ALL_FLAGS, 0), (False, ALL_FLAGS, SHOPS_BIT))]
        check(f"shops: {label} is untouched with SHOPS off or in an ordinary game",
              off == [tuple(original)] * 2)
        tms = [tuple(open_shop(rom, syms, templates[seeds[0]], label, True, flags)[0])
               for flags in (ALL_FLAGS & ~TMS_BIT, TMS_BIT)]
        check(f"shops: {label} doesn't depend on TMS", tms == [results[0]] * 2)

    # lists the table leaves alone, SHOPS on
    for label in ("ViridianMartClerkText", "CeladonMart4FClerkText", "IndigoGymGuideShop",
                  "IndigoGymGuideSonShop2", "CeladonDinerMenu"):
        original = [ids[i] for i in lists[label]] + [0xFF]
        same = all(open_shop(rom, syms, templates[seed], label)[0] == original
                   for seed in seeds[:5])
        check(f"shops: {label} never changes", same)

    # A pool that can't fill its slot puts the whole original list back. The
    # generator rules it out, so break one in a copy of the ROM: Cerulean's
    # last-rolled slot draws only an item a fixed slot already sells.
    shop_id, label, _, items, slots = next(s for s in shops if s[1] == "CeruleanMartClerkText")
    fixed = next(i for i, p in zip(items, policies[label][2]) if p == "F")
    first = rom_offset(syms, f"RandoShop{shop_id}Slots")
    last_pool = rom[first + 3 * (len(slots) - 1) + 1]
    entry = rom_offset(syms, "RandoShopPools") + 3 * last_pool
    pool_at = syms["RandoShopPools"][0] * 0x4000 + int.from_bytes(rom[entry:entry + 2], "little") - 0x4000
    broken = bytearray(rom)
    broken[entry + 2] = 1
    broken[pool_at] = ids[fixed]
    stock = open_shop(bytes(broken), syms, templates["A"], label)[0]
    check(f"shops: a slot that can't be filled puts {label} back as it was",
          stock == [ids[i] for i in items] + [0xFF], f"{stock}")


def shop_menu_test(rom, syms, check):
    """Buying and selling through the game's own menus, at stock SHOPS chose,
    and the purchases the game refuses."""
    lists = mart_lists(rom, syms)
    tms = 1 << RANDO_FLAG_BITS["RANDO_TMS"]
    apex = item_ids()["APEX_CHIP"]
    for label in ("CeladonMart2FClerk1Text", "CeladonMart2FClerk2Text",
                  "CeruleanTMKidShop", "IndigoGymGuideShop"):
        length = len(lists[label])
        game = menu_game(rom, syms, "GREEN", tms, shops=True)
        stock, ok = visit_shop(game, label, length)
        # a changed slot where there is one, which also scrolls the list
        if label == "IndigoGymGuideShop":
            slot = stock.index(apex)
        else:
            slot = next((i for i in reversed(range(length)) if stock[i] != lists[label][i]),
                        length - 1)
        item, price = stock[slot], item_price(rom, syms, stock[slot])
        game.write("wNumBagItems", b"\x00\xff")
        game.write("wPlayerMoney", bytes.fromhex(f"{3 * price:06d}"))
        bought, ok_buy = visit_shop(game, label, length, action="buy", slot=slot, quantity=3)
        after_buy = game.read("wNumBagItems", 4), game.read("wPlayerMoney", 3)
        _, ok_sell = visit_shop(game, label, length, action="sell", quantity=2)
        after_sell = game.read("wNumBagItems", 4), int(game.read("wPlayerMoney", 3).hex())
        check(f"shop menus: {label} sells 3 of slot {slot} at its price and buys 2 back "
              "at half, keeping its stock",
              ok and ok_buy and ok_sell and bought == stock and
              after_buy == (bytes([1, item, 3, 255]), bytes(3)) and
              after_sell == (bytes([1, item, 1, 255]), price),
              f"bought {after_buy}, sold {after_sell}, price {price}")

    label = "CeladonMart2FClerk2Text"
    full = bytes([30]) + b"".join(bytes([i, 1]) for i in range(1, 31)) + b"\xff"
    for bag, money, message in ((b"\x00\xff", 0, "PokemartNotEnoughMoneyText"),
                                (full, 999999, "PokemartItemBagFullText")):
        game = menu_game(rom, syms, "AAAA", tms, shops=True)
        cash = bytes.fromhex(f"{money:06d}")
        game.write("wNumBagItems", bag)
        game.write("wPlayerMoney", cash)
        _, ok = visit_shop(game, label, len(lists[label]), action="buy")
        check(f"shop menus: {message[8:-4]} refuses the sale and changes nothing",
              ok and game.addr(message) in game.messages and
              game.read("wNumBagItems", len(bag)) == bag and game.read("wPlayerMoney", 3) == cash)


def import_test(check):
    """The generators import as tools.<name> from the repository root, as well
    as from tools/, where the command line runs them."""
    import subprocess
    result = subprocess.run(
        [sys.executable, "-B", "-c", "from tools import generate_species_pool, rando_shops"],
        cwd=ROOT, capture_output=True, text=True)
    check("generators import from the repository root", result.returncode == 0,
          (result.stderr.strip().splitlines() or [""])[-1])


def run(ctx, check):
    print("shops")
    import_test(check)
    shop_test(ctx.rom, ctx.syms, check)
    shop_menu_test(ctx.rom, ctx.syms, check)
