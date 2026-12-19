"""Checkpoint 2.2: Real UI and menu loop tests."""

from __future__ import annotations

from pathlib import Path

from .emulator import Button, Emulator
from .helpers import (
    NAME_SEED_SCREEN,
    advance_to_main_menu,
    boot_continue,
    drive_oak_intro,
    enter_seed,
    event_id,
    face,
    give_party_mon,
    item_id,
    map_id,
    read_bag_items,
    read_money,
    save_in_game,
    set_bag_items,
    set_money,
    species_id,
    walk_to,
)


def test_new_game_settings_toggle_and_show_seed(rom_path: Path, _base_sram: bytes) -> None:
    """Toggle rows on RandoSettingsMenu (row-count agnostic), enter seed, check SELECT replay."""
    with Emulator(rom_path) as emu:
        advance_to_main_menu(emu, expect="NEW GAME")
        emu.press(Button.A, hold=6, gap=12)
        emu.wait_until(
            lambda e: "RANDOMIZER" in e.screen_text() and "START" in e.screen_text(),
            max_frames=300,
            poll=4,
            desc="RandoSettingsMenu",
        )
        all_flags1 = emu.read_u8("wRandoFlags")
        assert all_flags1 & 0x03 == 0x03, "Expected rows 0 and 1 ON by default"

        # Toggle row 0 OFF, move down, toggle row 1 OFF, then accept via START (R3/R4 safe)
        emu.press(Button.RIGHT, hold=4, gap=8)
        emu.press(Button.DOWN, hold=4, gap=8)
        emu.press(Button.LEFT, hold=4, gap=8)
        expected_flags1 = all_flags1 & ~0x03
        assert emu.read_u8("wRandoFlags") == expected_flags1
        emu.press(Button.START, hold=6, gap=12)

        # Enter seed "EFGH"
        emu.wait_until(
            lambda e: e.read_u8("wNamingScreenType") == NAME_SEED_SCREEN
            and "A B C" in e.screen_text(),
            max_frames=300,
            poll=4,
            desc="seed naming screen",
        )
        emu.tick(20)
        enter_seed(emu, "EFGH")
        emu.press_until(
            Button.A,
            lambda e: e.read_u8("wRandoSaveFormat") != 0,
            max_presses=20,
            hold=6,
            gap=12,
            desc="wRandoSaveFormat populated",
        )
        assert emu.read_string("wRandoSeedText", 8) == "EFGH"
        assert emu.read_u8("wRandoFlags") == expected_flags1

        # Reach overworld and verify RandoShowSeed via START -> player row -> SELECT
        drive_oak_intro(emu)
        emu.tick(45)
        emu.press(Button.START, hold=6, gap=12)
        emu.wait_until(
            lambda e: "SAVE" in e.screen_text() and "OPTION" in e.screen_text(),
            max_frames=180,
            poll=4,
            desc="START menu",
        )
        while emu.read_u8("wCurrentMenuItem") != 2:
            emu.press(Button.DOWN, hold=4, gap=8)
        emu.press(Button.SELECT, hold=6, gap=12)
        emu.wait_until(
            lambda e: "RANDOMIZER" in e.screen_text() and "SEED EFGH" in e.screen_text(),
            max_frames=180,
            poll=4,
            desc="RandoShowSeed displays SEED EFGH",
        )
        emu.press(Button.A, hold=6, gap=12)
        emu.wait_until(
            lambda e: "SAVE" in e.screen_text() and "OPTION" in e.screen_text(),
            max_frames=180,
            poll=4,
            desc="return to START menu",
        )


def test_new_game_cancel_to_ordinary(rom_path: Path, _base_sram: bytes) -> None:
    """Pressing B on RandoSettingsMenu cancels cleanly into an ordinary non-rando game."""
    with Emulator(rom_path) as emu:
        advance_to_main_menu(emu, expect="NEW GAME")
        emu.press(Button.A, hold=6, gap=12)
        emu.wait_until(
            lambda e: "RANDOMIZER" in e.screen_text() and "START" in e.screen_text(),
            max_frames=300,
            poll=4,
            desc="RandoSettingsMenu",
        )
        emu.press(Button.B, hold=6, gap=16)

        # Should skip seed screen and go straight to Oak's intro
        drive_oak_intro(emu)
        emu.tick(45)
        emu.check_map_header()
        assert emu.read_u8("wRandoFlags") == 0
        assert emu.read_u8("wRandoFlags2") == 0
        assert emu.read_u8("wRandoSaveFormat") == 0


def test_pokemart_buy_sell_reload(rom_path: Path, base_sram: bytes) -> None:
    """Buy from randomized Pewter Mart, sell back, save/reload, verify deterministic stock."""
    pewter_mart = map_id("PEWTER_MART")
    with Emulator(rom_path) as emu:
        boot_continue(emu, base_sram)
        set_money(emu, 50000)
        set_bag_items(emu, [])
        emu.warp_to(pewter_mart, warp_id=0)  # lands at (3, 7)

        # Walk to (2, 5) facing left at clerk (0, 5) across the counter
        walk_to(emu, 2, 5, y_first=True)
        face(emu, Button.LEFT)

        # Talk to clerk -> BUY / SELL / QUIT menu
        emu.press_until(
            Button.A,
            lambda e: "BUY" in e.screen_text() and "SELL" in e.screen_text(),
            max_presses=20,
            hold=6,
            gap=10,
            desc="Pewter Mart BUY/SELL menu",
        )
        # Open BUY list
        emu.press(Button.A, hold=6, gap=14)
        emu.wait_until(
            lambda e: "¥" in e.screen_text(),
            max_frames=180,
            poll=4,
            desc="Pewter Mart BUY item list",
        )
        stock_count = emu.read_u8("wItemList")
        stock_before = emu.read_block("wItemList", stock_count + 1)

        # Buy 1 of the first listed item
        money_before = read_money(emu)
        emu.press_until(
            Button.A,
            lambda e: "YES" in e.screen_text() and "NO" in e.screen_text(),
            max_presses=10,
            hold=6,
            gap=12,
            desc="buy YES/NO confirmation",
        )
        emu.press(Button.A, hold=6, gap=12)  # YES
        emu.press_until(
            Button.A,
            lambda e: len(read_bag_items(e)) == 1,
            max_presses=15,
            hold=6,
            gap=10,
            desc="purchased item in bag",
        )
        bought_id, bought_qty = read_bag_items(emu)[0]
        assert bought_qty == 1
        assert read_money(emu) < money_before, "Money did not decrease after buying"

        # Back out of BUY list to BUY / SELL / QUIT (wait for "anything else" text to finish)
        emu.press_until(
            Button.B,
            lambda e: "▶BUY" in e.screen_text() and "SELL" in e.screen_text(),
            max_presses=15,
            hold=6,
            gap=10,
            desc="return to BUY/SELL menu",
        )
        emu.tick(20)
        # Select SELL (row 1)
        emu.press_until(
            Button.DOWN,
            lambda e: "▶SELL" in e.screen_text(),
            max_presses=6,
            hold=4,
            gap=10,
            desc="highlight SELL",
        )
        emu.press(Button.A, hold=6, gap=16)
        emu.wait_until(
            lambda e: "CANCEL" in e.screen_text(),
            max_frames=180,
            poll=4,
            desc="SELL bag list",
        )
        # Sell the item we just bought
        money_mid = read_money(emu)
        emu.press_until(
            Button.A,
            lambda e: "YES" in e.screen_text() and "NO" in e.screen_text(),
            max_presses=10,
            hold=6,
            gap=12,
            desc="sell YES/NO prompt",
        )
        emu.press(Button.A, hold=6, gap=12)  # YES
        emu.press_until(
            Button.A,
            lambda e: len(read_bag_items(e)) == 0,
            max_presses=15,
            hold=6,
            gap=10,
            desc="bag empty after sell",
        )
        assert read_money(emu) > money_mid, "Money did not increase after selling"

        # Exit mart menu completely
        emu.press_until(
            Button.B,
            lambda e: "BUY" not in e.screen_text() and "SELL" not in e.screen_text(),
            max_presses=15,
            hold=6,
            gap=10,
            desc="exit mart menu",
        )
        for _ in range(6):
            emu.press(Button.B, hold=4, gap=8)

        # Save, cold reload, re-open BUY menu, and verify stock is identical
        sram = save_in_game(emu)
        emu.cold_reload(sram)
        advance_to_main_menu(emu, expect="CONTINUE")
        emu.press_until(
            Button.A,
            lambda e: e.in_game(),
            max_presses=80,
            hold=6,
            gap=10,
            desc="CONTINUE inside Pewter Mart",
        )
        emu.tick(45)
        emu.check_map_header()
        assert len(read_bag_items(emu)) == 0
        emu.press(Button.LEFT, hold=6, gap=6)
        emu.press_until(
            Button.A,
            lambda e: "BUY" in e.screen_text() and "SELL" in e.screen_text(),
            max_presses=20,
            hold=6,
            gap=10,
            desc="Pewter Mart BUY/SELL after reload",
        )
        emu.press(Button.A, hold=6, gap=14)
        emu.wait_until(
            lambda e: "¥" in e.screen_text(),
            max_frames=180,
            poll=4,
            desc="Pewter Mart BUY list after reload",
        )
        stock_after = emu.read_block("wItemList", emu.read_u8("wItemList") + 1)
        assert stock_after == stock_before, "Shop stock changed across save/reload"


def test_ingame_trade_complete_and_revisit(rom_path: Path, base_sram: bytes) -> None:
    """Talk to Route 2 trade NPC, complete randomized trade, and verify revisit dialogue."""
    trade_house = map_id("ROUTE_2_TRADE_HOUSE")
    with Emulator(rom_path) as emu:
        boot_continue(emu, base_sram)
        give_party_mon(emu, species_id("PIKACHU"), level=20)
        emu.warp_to(trade_house, warp_id=0)  # lands at (2, 7)

        # Trade NPC (Gameboy Kid) is at (4, 1); walk around the table via x=5 to (4, 2)
        walk_to(emu, 5, 6, y_first=True)
        walk_to(emu, 5, 2, y_first=True)
        walk_to(emu, 4, 2, y_first=False)
        face(emu, Button.UP)

        # First talk populates wInGameTradeGiveMonSpecies / wInGameTradeReceiveMonSpecies
        emu.press(Button.A, hold=6, gap=12)
        emu.press_until(
            Button.A,
            lambda e: "YES" in e.screen_text() and "NO" in e.screen_text(),
            max_presses=20,
            hold=6,
            gap=10,
            desc="trade YES/NO offer",
        )
        want_give = emu.read_u8("wInGameTradeGiveMonSpecies")
        want_recv = emu.read_u8("wInGameTradeReceiveMonSpecies")
        assert want_give != 0 and want_recv != 0
        # Cancel first offer so we can place the requested species into party slot 0
        emu.press(Button.B, hold=6, gap=12)
        for _ in range(10):
            emu.press(Button.B, hold=4, gap=8)
        emu.tick(20)

        # Put the requested species in party and complete the trade
        give_party_mon(emu, want_give, level=25)
        flags_before = emu.read_u16("wCompletedInGameTradeFlags")
        emu.press(Button.A, hold=6, gap=12)
        emu.press_until(
            Button.A,
            lambda e: "YES" in e.screen_text() and "NO" in e.screen_text(),
            max_presses=20,
            hold=6,
            gap=10,
            desc="trade YES/NO offer (with mon)",
        )
        emu.press(Button.A, hold=6, gap=12)  # YES -> opens party menu
        # Press A on party slot 0 -> trade starts -> wait through InternalClockTradeAnim (~2000 frames)
        emu.press_until(
            Button.A,
            lambda e: e.read_u16("wCompletedInGameTradeFlags") != flags_before,
            max_presses=20,
            hold=6,
            gap=12,
            desc="trade flag set",
        )
        emu.press_until(
            Button.A,
            lambda e: e.read_u8("wPartySpecies") == want_recv,
            max_presses=60,
            hold=6,
            gap=50,
            desc="trade animation -> AddPartyMon",
        )
        for _ in range(25):
            emu.press(Button.A, hold=4, gap=10)
        emu.tick(30)

        assert emu.read_u8("wPartySpecies") == want_recv, (
            f"Party slot 0 should be received species {want_recv}, "
            f"got {emu.read_u8('wPartySpecies')}"
        )

        # Revisit NPC: should show post-trade text without re-offering YES/NO
        emu.press(Button.A, hold=6, gap=14)
        emu.tick(20)
        assert "YES" not in emu.screen_text(), "Trade NPC re-offered completed trade"
        for _ in range(10):
            emu.press(Button.A, hold=4, gap=10)


def test_full_bag_tm_retry(rom_path: Path, base_sram: bytes) -> None:
    """Full bag refuses Celadon Mart 3F randomized TM without losing it; retry succeeds."""
    from .helpers import parse_asm_constants

    mart_3f = map_id("CELADON_MART_3F")
    tm18_event = event_id("EVENT_GOT_TM18")
    bag_cap = parse_asm_constants("constants/menu_constants.asm")["BAG_ITEM_CAPACITY"]
    # Build bag_cap distinct valid non-TM items (IDs 1..bag_cap, skipping 0)
    filler_items = [(i, 1) for i in range(1, bag_cap + 1)]

    with Emulator(rom_path) as emu:
        boot_continue(emu, base_sram)
        emu.warp_to(mart_3f, warp_id=1)  # lands at (16, 1); counter at (16, 4), clerk at (16, 5)
        walk_to(emu, 16, 3, y_first=True)
        face(emu, Button.DOWN)

        # Fill bag to capacity and talk to clerk
        set_bag_items(emu, filler_items)
        assert not emu.get_event(tm18_event)
        emu.press(Button.A, hold=6, gap=12)
        for _ in range(25):
            emu.press(Button.A, hold=4, gap=10)
        emu.tick(20)
        assert not emu.get_event(tm18_event), "TM event was set even though bag was full"
        assert len(read_bag_items(emu)) == bag_cap

        # Free 1 bag slot and retry: clerk must grant the randomized TM
        set_bag_items(emu, filler_items[: bag_cap - 1])
        emu.press(Button.A, hold=6, gap=12)
        emu.press_until(
            Button.A,
            lambda e: e.get_event(tm18_event),
            max_presses=30,
            hold=6,
            gap=10,
            desc="EVENT_GOT_TM18 set on retry",
        )
        for _ in range(15):
            emu.press(Button.A, hold=4, gap=10)
        bag_after = read_bag_items(emu)
        assert len(bag_after) == bag_cap, (
            f"Expected {bag_cap} bag items after receiving TM, got {len(bag_after)}"
        )

        # Talk a third time to exercise RandoCeladonMart3FTmText explanation dialogue
        emu.press(Button.A, hold=6, gap=12)
        for _ in range(15):
            emu.press(Button.A, hold=4, gap=10)
        emu.check_map_header()


TESTS = [
    test_new_game_settings_toggle_and_show_seed,
    test_new_game_cancel_to_ordinary,
    test_pokemart_buy_sell_reload,
    test_ingame_trade_complete_and_revisit,
    test_full_bag_tm_retry,
]
