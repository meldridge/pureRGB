"""Checkpoint 2.3: Previously emulator-unverified overworld, gift, shop, and battle paths."""

from __future__ import annotations

from pathlib import Path

from .emulator import Button, Emulator
from .helpers import (
    Watch,
    boot_continue,
    event_id,
    face,
    give_party_mon,
    item_id,
    map_id,
    mon_name,
    rando_species,
    read_bag_items,
    set_bag_items,
    set_coins,
    set_money,
    species_id,
    walk_to,
)


def test_super_rod_location_list(rom_path: Path, base_sram: bytes) -> None:
    """Open upgraded Town Map -> wild data -> SuperRod tab (exercises RandoRemapSuperRodData)."""
    vermilion = map_id("VERMILION_CITY")
    with Emulator(rom_path) as emu:
        boot_continue(emu, base_sram)
        emu.set_event(event_id("EVENT_GOT_POKEDEX"), True)
        emu.set_event(event_id("EVENT_GOT_TOWN_MAP"), True)
        emu.set_event(event_id("EVENT_UPGRADED_TOWN_MAP"), True)
        emu.set_event(event_id("EVENT_GOT_FUCHSIA_FISHING_GURU_ITEM"), True)
        emu.set_event(event_id("EVENT_GOT_ROUTE12_FISHING_GURU_ITEM"), True)
        set_bag_items(emu, [(item_id("SUPER_ROD"), 1)])
        emu.warp_to(vermilion, warp_id=0)
        emu.tick(60)  # let outside-door exit step complete

        # START -> POKéDEX (row 0) -> SELECT opens DisplayTownMap
        emu.press(Button.START, hold=6, gap=12)
        emu.wait_until(
            lambda e: "POK" in e.screen_text() or "SAVE" in e.screen_text(),
            max_frames=180,
            poll=4,
            desc="START menu with Pokedex",
        )
        while emu.read_u8("wCurrentMenuItem") != 0:
            emu.press(Button.UP, hold=4, gap=8)
        emu.press(Button.A, hold=6, gap=20)
        emu.wait_until(
            lambda e: "SEEN" in e.screen_text() or "OWN" in e.screen_text(),
            max_frames=180,
            poll=4,
            desc="Pokedex list",
        )
        emu.press(Button.SELECT, hold=6, gap=20)
        emu.wait_until(
            lambda e: "VERMILION" in e.screen_text(),
            max_frames=180,
            poll=4,
            desc="Town Map at Vermilion City",
        )
        # Press A to open ShowMapWildEncounters
        emu.press(Button.A, hold=6, gap=20)
        emu.wait_until(
            lambda e: "SuperRod" in e.screen_text() or "Water" in e.screen_text()
            or "Grass" in e.screen_text() or "Lv" in e.screen_text()
            or e.read_u8("wSuperRodCount") > 0,
            max_frames=180,
            poll=4,
            desc="ShowMapWildEncounters screen",
        )
        # Cycle tabs with RIGHT until SuperRod is shown
        for _ in range(6):
            if "SuperRod" in emu.screen_text():
                break
            emu.press(Button.RIGHT, hold=6, gap=16)
        assert "SuperRod" in emu.screen_text(), (
            f"SuperRod view not shown:\n{emu.screen_text()}"
        )
        assert emu.read_u8("wSuperRodCount") > 0
        # Exit cleanly back to overworld
        emu.press_until(
            Button.B,
            lambda e: "SuperRod" not in e.screen_text() and "VERMILION" not in e.screen_text(),
            max_presses=20,
            hold=6,
            gap=14,
            desc="exit wild data + town map",
        )
        emu.check_map_header()


def test_route16_snorlax(rom_path: Path, base_sram: bytes) -> None:
    """Use Poké Flute beside Route 16 Snorlax -> enters randomized static battle."""
    route16 = map_id("ROUTE_16")
    with Emulator(rom_path) as emu:
        boot_continue(emu, base_sram)
        give_party_mon(emu, species_id("PIKACHU"), level=50)
        set_bag_items(emu, [(item_id("POKE_FLUTE"), 1)])
        emu.warp_to(route16, warp_id=2)  # lands at (24, 10); Snorlax is at (26, 10)
        walk_to(emu, 25, 10, y_first=False)
        face(emu, Button.RIGHT)

        # Open START -> ITEM (row 1 without Pokedex) -> use POKE_FLUTE (slot 0)
        emu.press(Button.START, hold=6, gap=12)
        emu.wait_until(
            lambda e: "ITEM" in e.screen_text() and "SAVE" in e.screen_text(),
            max_frames=180,
            poll=4,
            desc="START menu on Route 16",
        )
        while emu.read_u8("wCurrentMenuItem") != 1:
            emu.press(Button.DOWN, hold=4, gap=8)
        emu.press(Button.A, hold=6, gap=14)
        emu.wait_until(
            lambda e: "FLUTE" in e.screen_text(),
            max_frames=180,
            poll=4,
            desc="Bag showing POKE FLUTE",
        )
        # Select POKE FLUTE -> USE -> advance Snorlax wake-up into battle
        emu.press_until(
            Button.A,
            lambda e: e.read_u8("wIsInBattle") != 0,
            max_presses=60,
            hold=6,
            gap=14,
            desc="Route 16 Snorlax battle start",
        )
        assert emu.read_u8("wIsInBattle") == 1, "Expected wild/static battle (wIsInBattle == 1)"
        # story battles keep their species (STATIC in the readme)
        want = rando_species(rom_path, "static", "SNORLAX")
        assert want == species_id("SNORLAX"), f"harness remaps Snorlax to {mon_name(want)}"
        assert emu.read_u8("wEnemyMonSpecies") == want


def test_fighting_dojo_hitmonchan_ball(rom_path: Path, base_sram: bytes) -> None:
    """Interact with Hitmonchan Poké Ball in Fighting Dojo -> randomized gift received."""
    dojo = map_id("FIGHTING_DOJO")
    got_chan = event_id("EVENT_GOT_HITMONCHAN")
    with Emulator(rom_path) as emu:
        boot_continue(emu, base_sram)
        give_party_mon(emu, species_id("PIKACHU"), level=50)
        emu.set_event(event_id("EVENT_GOT_POKEDEX"), True)
        emu.warp_to(dojo, warp_id=3)  # lands at (5, 0), directly above Hitmonchan ball (5, 1)
        face(emu, Button.DOWN)
        assert emu.read_u8("wPartyCount") == 1

        # Press A -> DisplayPokedex preview (wait for cry, press B to close) -> offer -> YES
        emu.press(Button.A, hold=6, gap=20)
        emu.wait_until(
            lambda e: "TYPE" in e.screen_text() or "HT" in e.screen_text(),
            max_frames=180,
            poll=4,
            desc="Hitmonchan ball Pokedex preview",
        )
        emu.press_until(
            Button.B,
            lambda e: "HT" not in e.screen_text(),
            max_presses=20,
            hold=6,
            gap=14,
            desc="exit Hitmonchan Pokedex preview",
        )
        want = rando_species(rom_path, "gift", "HITMONCHAN")
        assert want != species_id("HITMONCHAN"), "seed ABCD should change the Hitmonchan gift"
        watch = Watch(emu, f"{mon_name(want)}?", "dojo_hitmonchan_offer")  # "You want the / NAME?"
        watch.press_until(
            Button.A,
            lambda e: "YES" in e.screen_text() and "NO" in e.screen_text(),
            max_presses=30,
            desc="Hitmonchan ball YES/NO prompt",
        )
        assert watch.seen, f"the offer doesn't name {mon_name(want)}:\n{emu.screen_text()}"
        emu.press(Button.A, hold=6, gap=12)  # YES -> accept gift
        emu.press_until(
            Button.B,
            lambda e: e.get_event(got_chan) and e.read_u8("wPartyCount") == 2,
            max_presses=50,
            hold=6,
            gap=12,
            desc="EVENT_GOT_HITMONCHAN and party count == 2",
        )
        # Let Karate Master walk finish
        for _ in range(15):
            emu.press(Button.B, hold=4, gap=10)
        emu.tick(45)
        assert emu.read_u8("wPartyCount") == 2
        got = emu.read_block("wPartySpecies", 2)[1]
        assert got == want, f"got {mon_name(got)}, harness says {mon_name(want)}"
        emu.check_map_header()


def test_game_corner_prize_counters_2_and_3(rom_path: Path, base_sram: bytes) -> None:
    """Interact with Game Corner prize counters 2 & 3 (randomized prizes & TMs)."""
    prize_room = map_id("GAME_CORNER_PRIZE_ROOM")
    with Emulator(rom_path) as emu:
        boot_continue(emu, base_sram)
        give_party_mon(emu, species_id("PIKACHU"), level=50)
        emu.set_event(event_id("EVENT_GOT_COIN_CASE"), True)
        set_coins(emu, 9999)
        set_bag_items(emu, [])
        emu.warp_to(prize_room, warp_id=0)  # lands at (4, 7)

        # Counter 2 is bg_event (4, 2) -> stand at (4, 3) facing UP (Pokemon prizes)
        walk_to(emu, 4, 3, y_first=True)
        face(emu, Button.UP)
        party_before = emu.read_u8("wPartyCount")
        emu.press_until(
            Button.A,
            lambda e: "NO THANKS" in e.screen_text(),
            max_presses=20,
            hold=6,
            gap=12,
            desc="Prize counter 2 menu",
        )
        # Select first prize -> confirm YES -> wait for party to grow
        emu.press_until(
            Button.A,
            lambda e: "YES" in e.screen_text() and "NO" in e.screen_text(),
            max_presses=10,
            hold=6,
            gap=12,
            desc="Prize counter 2 YES/NO",
        )
        emu.press(Button.A, hold=6, gap=12)  # YES
        emu.press_until(
            Button.B,
            lambda e: e.read_u8("wPartyCount") == party_before + 1,
            max_presses=40,
            hold=6,
            gap=12,
            desc="Prize counter 2 mon received",
        )
        for _ in range(15):
            emu.press(Button.B, hold=4, gap=10)
        emu.tick(20)

        # Counter 3 is bg_event (6, 2) -> walk to (6, 3) facing UP (TM prizes)
        walk_to(emu, 6, 3, y_first=False)
        face(emu, Button.UP)
        bag_before = len(read_bag_items(emu))
        emu.press_until(
            Button.A,
            lambda e: "NO THANKS" in e.screen_text() or "TM" in e.screen_text(),
            max_presses=20,
            hold=6,
            gap=12,
            desc="Prize counter 3 menu",
        )
        emu.press_until(
            Button.A,
            lambda e: "YES" in e.screen_text() and "NO" in e.screen_text(),
            max_presses=10,
            hold=6,
            gap=12,
            desc="Prize counter 3 YES/NO",
        )
        emu.press(Button.A, hold=6, gap=12)  # YES
        emu.press_until(
            Button.A,
            lambda e: len(read_bag_items(e)) == bag_before + 1,
            max_presses=25,
            hold=6,
            gap=12,
            desc="Prize counter 3 TM received",
        )
        for _ in range(10):
            emu.press(Button.B, hold=4, gap=10)
        emu.check_map_header()


def test_celadon_hotel_lapras(rom_path: Path, base_sram: bytes) -> None:
    """Receive randomized early Lapras gift from Celadon Hotel Silph worker."""
    hotel = map_id("CELADON_HOTEL")
    got_lapras = event_id("EVENT_GOT_LAPRAS_EARLY")
    with Emulator(rom_path) as emu:
        boot_continue(emu, base_sram)
        give_party_mon(emu, species_id("PIKACHU"), level=50)
        emu.set_event(event_id("EVENT_BEAT_ROCKET_HIDEOUT_GIOVANNI"), True)
        emu.warp_to(hotel, warp_id=0)  # lands at (3, 7); Lapras guy is at (5, 3)

        walk_to(emu, 5, 5, y_first=True)
        walk_to(emu, 5, 4, y_first=True)
        face(emu, Button.UP)

        want = rando_species(rom_path, "gift", "LAPRAS")
        assert want != species_id("LAPRAS"), "seed ABCD should change the Lapras gift"
        emu.press(Button.A, hold=6, gap=12)
        # Advance intro text -> GivePokemonCommon -> decline nickname (B) -> RandoLaprasDescriptionText
        watch = Watch(emu, f"It's {mon_name(want)}!", "celadon_hotel_lapras_description")
        watch.press_until(
            Button.B,
            lambda e: e.read_u8("wPartyCount") == 2,
            max_presses=40,
            desc="Celadon Hotel Lapras added to party",
        )
        watch.press_until(
            Button.B,
            lambda e: e.get_event(got_lapras),
            max_presses=40,
            desc="EVENT_GOT_LAPRAS_EARLY set",
        )
        assert watch.seen, f"the description doesn't name {mon_name(want)}"
        got = emu.read_block("wPartySpecies", 2)[1]
        assert got == want, f"got {mon_name(got)}, harness says {mon_name(want)}"
        # Let the Silph worker's exit animation finish cleanly
        for _ in range(25):
            emu.press(Button.B, hold=4, gap=12)
        emu.tick(90)
        assert emu.read_u8("wPartyCount") == 2
        emu.check_map_header()


def test_celadon_mart_phone_call(rom_path: Path, base_sram: bytes) -> None:
    """Dial a phone call from Celadon Mart 1F payphone without crashing or locking up."""
    mart_1f = map_id("CELADON_MART_1F")
    with Emulator(rom_path) as emu:
        boot_continue(emu, base_sram)
        set_money(emu, 50000)
        emu.warp_to(mart_1f, warp_id=2)  # lands at (16, 7); phone is bg_event (16, 1)

        walk_to(emu, 16, 2, y_first=True)
        face(emu, Button.UP)

        emu.press(Button.A, hold=6, gap=12)
        emu.press_until(
            Button.A,
            lambda e: "YES" in e.screen_text() and "NO" in e.screen_text(),
            max_presses=20,
            hold=6,
            gap=12,
            desc="Celadon phone YES/NO prompt",
        )
        emu.press(Button.A, hold=6, gap=14)  # YES -> opens contact list
        # Select first contact (e.g., MOM / OAK) and advance full call dialogue
        emu.tick(20)
        emu.press(Button.A, hold=6, gap=14)
        for _ in range(60):
            emu.press(Button.A, hold=6, gap=12)
        emu.tick(30)
        # Confirm we are back cleanly on Celadon Mart 1F overworld
        assert emu.cur_map() == mart_1f
        emu.check_map_header()


def test_optional_oak_battle(rom_path: Path, base_sram: bytes) -> None:
    """Talk to optional Prof. Oak in Cerulean Cave 2F -> enters randomized trainer battle."""
    from .helpers import patch_sram_main, save_in_game

    cave_2f = map_id("CERULEAN_CAVE_2F")
    with Emulator(rom_path) as emu:
        boot_continue(emu, base_sram)
        give_party_mon(emu, species_id("PIKACHU"), level=50)
        emu.write_u8("wRepelRemainingSteps", 200)
        emu.warp_to(cave_2f, warp_id=5)
        cave_sram = save_in_game(emu)
        # Position player at (10, 7) directly facing Oak (11, 7) and reload via CONTINUE
        oak_sram = patch_sram_main(
            emu.syms,
            cave_sram,
            {"wYCoord": 7, "wXCoord": 10},
        )
        emu.cold_reload(oak_sram)
        boot_continue(emu, oak_sram)
        face(emu, Button.RIGHT)

        emu.press(Button.A, hold=6, gap=12)
        emu.press_until(
            Button.A,
            lambda e: e.read_u8("wIsInBattle") == 2 and e.read_u8("wEnemyMonSpecies") != 0,
            max_presses=80,
            hold=6,
            gap=14,
            desc="Cerulean Cave 2F Prof. Oak sends out first mon",
        )
        assert emu.read_u8("wIsInBattle") == 2
        assert emu.read_u8("wEnemyMonSpecies") != 0


TESTS = [
    test_super_rod_location_list,
    test_route16_snorlax,
    test_fighting_dojo_hitmonchan_ball,
    test_game_corner_prize_counters_2_and_3,
    test_celadon_hotel_lapras,
    test_celadon_mart_phone_call,
    test_optional_oak_battle,
]
