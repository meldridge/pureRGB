"""Item ids, prices, key items and TM names, read from the game's data."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ITEM_CONSTANTS = ROOT / "constants/item_constants.asm"
ITEM_PRICES = ROOT / "data/items/prices.asm"
TM_PRICES = ROOT / "data/items/tm_prices.asm"
KEY_ITEMS = ROOT / "data/items/key_items.asm"


def parse_item_ids():
    return {name: int(num, 16) for name, num in re.findall(
        r"^\s*const (\w+)\s*;\s*\$([0-9A-F]{2})", ITEM_CONSTANTS.read_text(), re.M)}


def tm_names():
    return ["TM_" + m for m in re.findall(r"^\s*add_tm (\w+)", ITEM_CONSTANTS.read_text(), re.M)]


def item_prices():
    """Shop price of each item but the TMs; 0 for one with no price."""
    return {name: int(price) for price, name in re.findall(
        r"^\s*bcd3 (\d+)\s*;\s*(\w+)", ITEM_PRICES.read_text(), re.M)}


def prices():
    """item_prices, and the TMs at 1000 times their tm_prices nybble."""
    out = item_prices()
    tm_k = [int(n) for n in re.findall(r"^\s*nybble (\d+)", TM_PRICES.read_text(), re.M)]
    for name, k in zip(tm_names(), tm_k):
        out[name] = 1000 * k
    return out


def key_items():
    return set(re.findall(r"^\s*dbit TRUE\s*;\s*(\w+)", KEY_ITEMS.read_text(), re.M))
