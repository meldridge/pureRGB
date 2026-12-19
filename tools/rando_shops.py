"""Shop stock for the randomizer's SHOPS setting: emits data/randomizer/shops.asm.

Every list in data/items/marts gets a hand-written policy below, one letter per
slot, so a new or changed list stops the generator until someone classifies it:

  F  fixed: always the original item
  C  category: an item of the same category, sold by this stage of the game,
     at no less than half the original's price
  W  wide: any shop item sold by the next stage of the game, so early shops can
     offer a stone, an Ether or a TM ahead of time
  X  (the whole list) never touched

A list's stage is roughly when the player first reaches it; an item's stage is
the earliest stage of any changeable list that originally sells it. Items only
in fixed lists (the Gym Guide's, the post-Champion TMs) are in no pool.

At runtime a shop rolls its C and W slots in the order emitted here, each
taking the first unused item of its pool from a random start, so a list never
sells the same item twice. The order puts the most constrained slots first,
and fill_order() proves no slot can run out.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MARTS = ROOT / "data/items/marts"
ITEM_PRICES = ROOT / "data/items/prices.asm"
TM_PRICES = ROOT / "data/items/tm_prices.asm"
KEY_ITEMS = ROOT / "data/items/key_items.asm"
ITEM_CONSTANTS = ROOT / "constants/item_constants.asm"
OUT = ROOT / "data/randomizer/shops.asm"

# label: (stable shop id, stage, policy). Ids key the random stream: never
# renumber them. Stage 1 is before Lavender, 2 Lavender to Saffron, 3 later.
# Status heals, Escape Ropes and the first Poke Balls and Potions stay fixed
# before Celadon; the Poke Doll (the only shop source for the Mimic tutor),
# every stone, the Gym Guide's Apex Chips and the post-Champion TMs always.
POLICIES = {
    "ViridianMartClerkText": (1, 1, "FFFF"),
    "PewterMartClerkText": (2, 1, "WFFFFFF"),
    "CeruleanMartClerkText": (3, 1, "CCWFFFF"),
    "CeruleanTMKidShop": (4, 1, "C"),
    "VermilionMartClerkText": (5, 1, "CCFFFW"),
    "VermilionTMKidShop": (6, 1, "CC"),
    "LavenderMartClerkText": (7, 2, "CCWFCWFFFF"),
    "LavenderTMKidShop": (8, 2, "CCCC"),
    "CeladonMart2FClerk1Text": (9, 2, "CCCWWCCCCC"),
    "CeladonMart2FClerk2Text": (10, 2, "CCCCCC"),
    "CeladonMart4FClerkText": (11, 2, "FFFFFF"),
    "CeladonMart5FClerk1Text": (12, 2, "CCCCCWW"),
    "CeladonMart5FClerk2Text": (13, 2, "CCCWW"),
    "CeladonDinerMenu": (14, 2, "X"),
    "SaffronMartClerkText": (15, 2, "CCCWCCW"),
    "SaffronTMKidShop": (16, 2, "CCCC"),
    "FuchsiaMartClerkText": (17, 3, "CCCWCW"),
    "FuchsiaTMKidShop": (18, 3, "CCCC"),
    "CinnabarMartClerkText": (19, 3, "CCCCWCCW"),
    "CinnabarTMKidShop": (20, 3, "CCCCCC"),
    "IndigoPlateauLobbyClerkText": (21, 3, "CCCCCWCCCCW"),
    "IndigoGymGuideShop": (22, 3, "FFFF"),
    "IndigoGymGuideSonShop1": (23, 3, "CCCCCCCCCC"),
    "IndigoGymGuideSonShop2": (24, 3, "F" * 50),
}

# Items that must stay where they are, checked against the policies.
ALWAYS_FIXED = {"POKE_DOLL", "FIRE_STONE", "THUNDER_STONE", "WATER_STONE",
                "LEAF_STONE", "MOON_STONE", "APEX_CHIP"}
WHOLLY_FIXED = {"IndigoGymGuideShop", "IndigoGymGuideSonShop2"}
NEVER_SOLD = {"MASTER_BALL"}

CATEGORIES = {
    "BALL": "POKE_BALL GREAT_BALL ULTRA_BALL",
    "MEDICINE": "POTION SUPER_POTION HYPER_POTION MAX_POTION FULL_RESTORE REVIVE "
                "MAX_REVIVE ETHER MAX_ETHER ELIXER MAX_ELIXER",
    "STATUS": "ANTIDOTE BURN_HEAL ICE_HEAL AWAKENING PARLYZ_HEAL FULL_HEAL",
    "FIELD": "REPEL SUPER_REPEL MAX_REPEL ESCAPE_ROPE",
    "BATTLE": "X_ACCURACY GUARD_SPEC DIRE_HIT X_ATTACK X_DEFEND X_SPEED X_SPECIAL",
    "VITAMIN": "HP_UP PROTEIN IRON CARBOS CALCIUM PP_UP",
    "STONE": "FIRE_STONE THUNDER_STONE WATER_STONE LEAF_STONE MOON_STONE",
    "DOLL": "POKE_DOLL",
    "CHIP": "APEX_CHIP",
}
CATEGORY_OF = {item: cat for cat, items in CATEGORIES.items() for item in items.split()}


def parse_marts():
    """label -> item names, in file order, for every script_mart list."""
    lists = {}
    for path in sorted(MARTS.glob("*.asm")):
        text = re.sub(r";[^\n]*", "", path.read_text())
        for label, body in re.findall(r"^(\w+)::?\s*\n\s*script_mart\s*\\?(.*?)(?=^\S|\Z)",
                                      text, re.M | re.S):
            lists[label] = [i for i in re.split(r"[\s,\\]+", body) if i]
    return lists


def tm_names():
    return ["TM_" + m for m in re.findall(r"^\s*add_tm (\w+)", ITEM_CONSTANTS.read_text(), re.M)]


def prices():
    out = {name: int(price) for price, name in re.findall(
        r"^\s*bcd3 (\d+)\s*;\s*(\w+)", ITEM_PRICES.read_text(), re.M)}
    tm_k = [int(n) for n in re.findall(r"^\s*nybble (\d+)", TM_PRICES.read_text(), re.M)]
    for name, k in zip(tm_names(), tm_k):
        out[name] = 1000 * k
    return out


def category(item):
    return "TM" if item.startswith("TM_") else CATEGORY_OF[item]


def build():
    lists = parse_marts()
    price = prices()
    keys = set(re.findall(r"^\s*dbit TRUE\s*;\s*(\w+)", KEY_ITEMS.read_text(), re.M))
    problems = []
    for label in lists.keys() - POLICIES.keys():
        problems.append(f"{label}: a stock list with no policy")
    for label in POLICIES.keys() - lists.keys():
        problems.append(f"{label}: a policy for a list that no longer exists")
    ids = [shop_id for shop_id, _, _ in POLICIES.values()]
    if len(set(ids)) != len(ids):
        problems.append("shop ids repeat")
    for label, items in lists.items():
        if label not in POLICIES:
            continue
        _, _, policy = POLICIES[label]
        if policy == "X":
            continue
        if len(policy) != len(items) or set(policy) - set("FCW"):
            problems.append(f"{label}: policy {policy!r} doesn't fit its {len(items)} items")
            continue
        for item, p in zip(items, policy):
            if item in ALWAYS_FIXED and p != "F":
                problems.append(f"{label}: {item} must stay fixed")
            if item not in CATEGORY_OF and not item.startswith("TM_"):
                problems.append(f"{label}: {item} has no category")
        if label in WHOLLY_FIXED and set(policy) != {"F"}:
            problems.append(f"{label}: must stay wholly fixed")
    if problems:
        raise SystemExit("shop policies:\n  " + "\n  ".join(problems))

    # earliest stage each item is sold at, from lists that can change
    stage_of = {}
    for label, items in lists.items():
        _, stage, policy = POLICIES[label]
        if policy == "X" or label in WHOLLY_FIXED:
            continue
        for item in items:
            stage_of[item] = min(stage, stage_of.get(item, 9))
    for item in stage_of:
        if item in keys or item in NEVER_SOLD or item.startswith("HM_") or not price.get(item):
            raise SystemExit(f"{item} is sold but can't be rolled: key item, HM or no price")
    order = sorted(stage_of, key=lambda i: (category(i), price[i], i))

    def category_pool(item, stage):
        return [i for i in order if category(i) == category(item) and stage_of[i] <= stage
                and (category(i) == "TM" or price[i] * 2 >= price[item])]

    def wide_pool(stage):
        return [i for i in order if stage_of[i] <= stage + 1]

    shops = []
    for label, items in lists.items():
        shop_id, stage, policy = POLICIES[label]
        if "C" not in policy and "W" not in policy:
            continue
        fixed = [i for i, p in zip(items, policy) if p == "F"]
        slots = [(n, wide_pool(stage) if p == "W" else category_pool(items[n], stage))
                 for n, p in enumerate(policy) if p != "F"]
        slots = fill_order(label, slots, fixed)
        shops.append((shop_id, label, stage, items, slots))
    shops.sort()
    return shops, price


def fill_order(label, slots, fixed):
    """Most constrained first, and prove each slot always finds an unused item:
    at worst every fixed item and every earlier slot took from its pool."""
    slots = sorted(slots, key=lambda s: (len(s[1]), s[0]))
    for k, (n, pool) in enumerate(slots):
        taken = sum(1 for i in fixed if i in pool)
        taken += sum(1 for _, earlier in slots[:k] if set(earlier) & set(pool))
        if len(pool) <= taken:
            raise SystemExit(f"{label}: slot {n} can run out ({len(pool)} items, "
                             f"{taken} possibly taken): widen its pool or fix a slot")
    return slots


def emit():
    shops, price = build()
    pools = []
    for _, _, _, _, slots in shops:
        for _, pool in slots:
            if pool not in pools:
                pools.append(pool)
    lines = [
        "; Generated by tools/generate_species_pool.py (tools/rando_shops.py) --",
        "; do not edit by hand. What each changeable shop may sell with SHOPS on.",
        "",
        "; each shop: stable id, the list's bank and its count byte, its slots",
        "RandoShopLists::",
        "\ttable_width 6",
    ]
    for shop_id, label, _, _, _ in shops:
        lines += [f"\tdb {shop_id}, BANK({label})",
                  f"\tdw {label} + 1, RandoShop{shop_id}Slots"]
    lines += [f"\tassert_table_length {len(shops)}", f"DEF RANDO_NUM_SHOPS EQU {len(shops)}", ""]
    lines += ["; each shop's rolled slots in roll order: slot, pool, the original item"]
    for shop_id, label, stage, items, slots in shops:
        lines.append(f"RandoShop{shop_id}Slots: ; {label}, stage {stage}")
        for n, pool in slots:
            lines.append(f"\tdb {n}, {pools.index(pool)}, {items[n]}")
        lines.append("\tdb -1")
    lines += ["", "; each pool's items and size", "RandoShopPools::", "\ttable_width 3"]
    for k in range(len(pools)):
        lines += [f"\tdw RandoShopPool{k}", f"\tdb {len(pools[k])}"]
    lines += [f"\tassert_table_length {len(pools)}", ""]
    for k, pool in enumerate(pools):
        lines.append(f"RandoShopPool{k}:")
        lines += [f"\tdb {', '.join(pool[i:i + 6])}" for i in range(0, len(pool), 6)]
    lines.append("")
    return "\n".join(lines)


def report():
    shops, price = build()
    for shop_id, label, stage, items, slots in shops:
        print(f"{shop_id:2} {label} (stage {stage})")
        for n, pool in sorted(slots):
            print(f"     {n:2} {items[n]:<14} {len(pool):2}: {' '.join(pool)}")


if __name__ == "__main__":
    report()
