"""Gifts and prizes with GIFTS on: what arrives is the harness's species for
the seed, and the lines about it name that species.

With EMUTEST_SHOTS set, each test saves the line naming the species for
reviewing by eye."""

from __future__ import annotations

from pathlib import Path

from .emulator import Button, Emulator
from .helpers import (
    Watch,
    beat_map_trainers,
    event_id,
    face,
    give_party_mon,
    item_id,
    mon_name,
    rando_species,
    read_bag_items,
    read_money,
    review_shot,
    set_coins,
    set_money,
    species_id,
    stand_at,
    walk_to,
)


def _party(emu: Emulator) -> list[int]:
    return list(emu.read_block("wPartySpecies", emu.read_u8("wPartyCount")))


def test_magikarp_salesman(rom_path: Path, base_sram: bytes) -> None:
    """Mt. Moon's salesman offers the seed's species by name, and sells it."""
    want = rando_species(rom_path, "gift", "MAGIKARP")
    assert want != species_id("MAGIKARP"), "seed ABCD should change the salesman's Pokemon"

    def setup(emu: Emulator) -> None:
        give_party_mon(emu, species_id("PIKACHU"), level=50)
        set_money(emu, 1000)
    with Emulator(rom_path) as emu:
        # he paces along row 6; wait below his path for him to come by
        stand_at(emu, base_sram, "MT_MOON_POKECENTER", 10, 7, setup=setup)
        face(emu, Button.UP)
        watch = Watch(emu, f"swell {mon_name(want)}", "magikarp_salesman_offer")
        watch.press_until(Button.A, lambda e: "YES" in e.screen_text() and "NO" in e.screen_text(),
                          max_presses=120, desc="the salesman's offer")
        assert watch.seen, f"the offer doesn't name {mon_name(want)}:\n{emu.screen_text()}"
        emu.press(Button.A, hold=6, gap=12)  # YES
        # he takes the money once the nickname prompt is done
        watch.press_until(Button.B, lambda e: e.get_event(event_id("EVENT_BOUGHT_MAGIKARP")),
                          desc="the sale done")
        assert _party(emu)[1] == want, f"got {mon_name(_party(emu)[1])}, harness says {mon_name(want)}"
        assert read_money(emu) == 500, f"paid {1000 - read_money(emu)}, not 500"


def test_silph_lapras_guy_after_celadon(rom_path: Path, base_sram: bytes) -> None:
    """Having taken his Pokemon in Celadon, the Silph Co. man asks after it
    by its seed's name, and gives his item instead."""
    want = rando_species(rom_path, "gift", "LAPRAS")
    assert want != species_id("LAPRAS"), "seed ABCD should change the Lapras gift"
    flags4 = 0  # BIT_GOT_SILPH_CO_LAPRAS_OR_ITEM

    def setup(emu: Emulator) -> None:
        give_party_mon(emu, species_id("PIKACHU"), level=50)
        emu.set_event(event_id("EVENT_GOT_LAPRAS_EARLY"))
        beat_map_trainers(emu, "SILPH_CO_7F")
    with Emulator(rom_path) as emu:
        stand_at(emu, base_sram, "SILPH_CO_7F", 2, 5, setup=setup)
        face(emu, Button.LEFT)
        bag = read_bag_items(emu)
        assert not emu.read_u8("wStatusFlags4") & 1 << flags4
        watch = Watch(emu, f"How's {mon_name(want)}", "silph_lapras_guy_after_celadon")
        watch.press_until(Button.A, lambda e: e.read_u8("wStatusFlags4") & 1 << flags4,
                          desc="his item handed over")
        assert watch.seen, f"he doesn't ask after {mon_name(want)}"
        got = [i for i in read_bag_items(emu) if i not in bag]
        assert [i for i, _ in got] == [item_id("RARE_CANDY")], f"bag gained {got}"
        assert emu.read_u8("wPartyCount") == 1, "he gave a Pokemon as well"


def test_prize_names_and_prize_pro(rom_path: Path, base_sram: bytes) -> None:
    """Counter 2 lists the seed's prizes by name and hands over the first;
    the PRIZE PRO names it and shows its learnset."""
    entries = ("DRATINI", "DITTO", "PORYGON")  # counter 2's entries, data/events/prizes.asm
    prizes = [rando_species(rom_path, "gift", name) for name in entries]
    assert prizes[0] != species_id(entries[0]), "seed ABCD should change the first prize"

    def setup(emu: Emulator) -> None:
        give_party_mon(emu, species_id("PIKACHU"), level=50)
        emu.set_event(event_id("EVENT_GOT_COIN_CASE"))
        emu.set_event(event_id("EVENT_GOT_MOVEDEX"))  # the PRIZE PRO's learnset needs it
        set_coins(emu, 9999)
    with Emulator(rom_path) as emu:
        stand_at(emu, base_sram, "GAME_CORNER_PRIZE_ROOM", 4, 3, setup=setup)
        face(emu, Button.UP)
        emu.press_until(Button.A, lambda e: "NO THANKS" in e.screen_text(), max_presses=20,
                        hold=6, gap=12, desc="prize counter 2's list")
        review_shot(emu, "prize_counter_2_list")
        for prize in prizes:
            assert mon_name(prize) in emu.screen_text(), (
                f"the list lacks {mon_name(prize)}:\n{emu.screen_text()}")
        emu.press_until(Button.A, lambda e: "YES" in e.screen_text() and "NO" in e.screen_text(),
                        max_presses=10, hold=6, gap=12, desc="buy the first prize")
        emu.press(Button.A, hold=6, gap=12)  # YES
        emu.press_until(Button.B, lambda e: e.read_u8("wPartyCount") == 2, max_presses=40,
                        hold=6, gap=12, desc="the prize arrives")
        assert _party(emu)[1] == prizes[0], (
            f"got {mon_name(_party(emu)[1])}, harness says {mon_name(prizes[0])}")
        for _ in range(10):
            emu.press(Button.B, hold=4, gap=10)

        walk_to(emu, 8, 5, y_first=True)  # below the PRIZE PRO, at (8, 4)
        face(emu, Button.UP)
        emu.press_until(Button.A, lambda e: "YES" in e.screen_text() and "NO" in e.screen_text(),
                        max_presses=80, hold=6, gap=12, desc="the PRIZE PRO's question")
        emu.press(Button.A, hold=6, gap=12)  # YES: show him a prize
        emu.press_until(Button.A, lambda e: mon_name(prizes[0]) in e.screen_text(), max_presses=20,
                        hold=6, gap=14, desc="the party menu")  # the prize, unnamed, in slot 2
        emu.press(Button.DOWN, hold=4, gap=10)
        watch = Watch(emu, f"{mon_name(prizes[0])} is a", "prize_pro_names_prize")
        watch.press_until(Button.A, lambda e: "fine prize" in e.screen_text(), max_presses=10,
                          desc="the PRIZE PRO's line")
        assert watch.seen, f"the PRIZE PRO doesn't name {mon_name(prizes[0])}:\n{emu.screen_text()}"
        # he unlocks the learnset of the Pokemon in hand, not of the slot's own
        assert not _learnset_unlocked(emu, prizes[0]) and not _learnset_unlocked(emu, species_id(entries[0]))
        emu.press_until(Button.A, lambda e: "YES" in e.screen_text() and "NO" in e.screen_text(),
                        max_presses=30, hold=6, gap=12, desc="'got another?'")
        assert _learnset_unlocked(emu, prizes[0]), f"{mon_name(prizes[0])}'s learnset is still locked"
        if _family(emu, prizes[0]) != _family(emu, species_id(entries[0])):
            assert not _learnset_unlocked(emu, species_id(entries[0])), f"{entries[0]}'s learnset unlocked"
        emu.press(Button.B, hold=6, gap=20)
        emu.check_map_header()


def _family(emu: Emulator, species: int) -> int:
    """The learnset family PokemonFamilyMapping gives a species."""
    from .helpers import parse_asm_constants
    names = {v: k for k, v in parse_asm_constants("constants/pokemon_constants.asm").items()}
    dex = parse_asm_constants("constants/pokedex_constants.asm")[f"DEX_{names[species]}"]
    bank, addr = emu.syms.loc("PokemonFamilyMapping")
    return emu.rom_bytes[bank * 0x4000 + addr - 0x4000 + dex - 1]


def _learnset_unlocked(emu: Emulator, species: int) -> bool:
    family = _family(emu, species)
    return bool(emu.read_u8(emu.syms.addr("wLearnsetFlags") + family // 8) & 1 << (family % 8))


TESTS = [
    test_magikarp_salesman,
    test_silph_lapras_guy_after_celadon,
    test_prize_names_and_prize_pro,
]
