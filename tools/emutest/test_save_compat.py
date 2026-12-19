"""Checkpoint 2.1: Save-load and compatibility matrix tests."""

from __future__ import annotations

from pathlib import Path

from .emulator import Button, Emulator
from .symbols import SymbolTable
from .helpers import (
    advance_to_main_menu,
    boot_continue,
    encode_seed_bytes,
    give_party_mon,
    map_id,
    patch_sram_main,
    save_in_game,
    species_id,
    walk_steps,
)


def _run_continue_walk_resave(
    rom_path: Path,
    sram: bytes,
    *,
    expect_format: int,
    expect_flags1: int,
    expect_flags2: int,
    expect_ext_zero: bool = False,
    steps: int = 60,
) -> bytes:
    with Emulator(rom_path) as emu:
        boot_continue(emu, sram)
        assert emu.read_u8("wRandoSaveFormat") == expect_format
        assert emu.read_u8("wRandoFlags") == expect_flags1
        assert emu.read_u8("wRandoFlags2") == expect_flags2
        if expect_ext_zero:
            assert emu.read_block("wRandoExtension", 4) == b"\x00\x00\x00\x00"
        walk_steps(emu, steps=steps)
        emu.check_map_header()
        resaved = save_in_game(emu)
        emu.cold_reload(resaved)
        advance_to_main_menu(emu, expect="CONTINUE")
        emu.press_until(
            Button.A,
            lambda e: e.in_game(),
            max_presses=80,
            hold=6,
            gap=10,
            desc="CONTINUE after re-save",
        )
        emu.tick(30)
        emu.check_map_header()
        return resaved


def test_save_vanilla_pure_rgb(rom_path: Path, base_sram: bytes) -> None:
    """Ordinary (non-randomizer) Pure RGB save loads, walks 60 steps, and re-saves."""
    syms = SymbolTable(rom_path.with_suffix(".sym"))
    sram = patch_sram_main(
        syms,
        base_sram,
        {
            "wRandoSeedText": b"\x00" * 8,
            "wRandoFlags": 0,
            "wRandoSaveFormat": 0,
            "wRandoExtension": b"\xAA\x55\xAA\x55",  # must be cleared on load
        },
    )
    _run_continue_walk_resave(
        rom_path,
        sram,
        expect_format=0,
        expect_flags1=0,
        expect_flags2=0,
        expect_ext_zero=True,
    )


def test_save_r1_format1(rom_path: Path, base_sram: bytes) -> None:
    """R1-era format-1 save (subset of flags + dirty extension bytes) loads cleanly."""
    syms = SymbolTable(rom_path.with_suffix(".sym"))
    sram = patch_sram_main(
        syms,
        base_sram,
        {
            "wRandoSeedText": encode_seed_bytes("R1SEED"),
            "wRandoFlags": 0x1F,
            "wRandoSaveFormat": 1,
            "wRandoExtension": b"\xDE\xAD\xBE\xEF",
        },
    )
    _run_continue_walk_resave(
        rom_path,
        sram,
        expect_format=1,
        expect_flags1=0x1F,
        expect_flags2=0,
        expect_ext_zero=True,
    )


def test_save_r2_format1(rom_path: Path, base_sram: bytes) -> None:
    """R2-era format-1 save loads cleanly and zeroes legacy extension garbage."""
    syms = SymbolTable(rom_path.with_suffix(".sym"))
    sram = patch_sram_main(
        syms,
        base_sram,
        {
            "wRandoSeedText": encode_seed_bytes("R2SEED"),
            "wRandoFlags": 0x7F,
            "wRandoSaveFormat": 1,
            "wRandoExtension": b"\x11\x22\x33\x44",
        },
    )
    _run_continue_walk_resave(
        rom_path,
        sram,
        expect_format=1,
        expect_flags1=0x7F,
        expect_flags2=0,
        expect_ext_zero=True,
    )


def test_save_r3_format1(rom_path: Path, base_sram: bytes) -> None:
    """R3 format-1 save (all byte-1 flags on, SHOPS off) loads, walks, and re-saves."""
    syms = SymbolTable(rom_path.with_suffix(".sym"))
    sram = patch_sram_main(
        syms,
        base_sram,
        {
            "wRandoSeedText": encode_seed_bytes("R3FMT1"),
            "wRandoFlags": 0xFF,
            "wRandoSaveFormat": 1,
            "wRandoExtension": b"\x00\x00\x00\x00",
        },
    )
    _run_continue_walk_resave(
        rom_path,
        sram,
        expect_format=1,
        expect_flags1=0xFF,
        expect_flags2=0,
        expect_ext_zero=True,
    )


def test_save_r3_format2_shops_only(rom_path: Path, base_sram: bytes) -> None:
    """R3 format-2 SHOPS-only save (wRandoFlags=0, wRandoFlags2=1) loads cleanly."""
    syms = SymbolTable(rom_path.with_suffix(".sym"))
    sram = patch_sram_main(
        syms,
        base_sram,
        {
            "wRandoSeedText": encode_seed_bytes("SHOPS"),
            "wRandoFlags": 0x00,
            "wRandoSaveFormat": 2,
            "wRandoExtension": b"\x01\x00\x00\x00",
        },
    )
    _run_continue_walk_resave(
        rom_path,
        sram,
        expect_format=2,
        expect_flags1=0x00,
        expect_flags2=0x01,
    )


def test_save_r3_format2_full(rom_path: Path, base_sram: bytes) -> None:
    """R3 format-2 full save (all categories on) loads, walks 60 steps, and re-saves."""
    _run_continue_walk_resave(
        rom_path,
        base_sram,
        expect_format=2,
        expect_flags1=0xFF,
        expect_flags2=0x01,
    )


def test_save_dungeon(rom_path: Path, base_sram: bytes) -> None:
    """Save inside a dungeon (Mt. Moon 1F), cold reload, CONTINUE, walk, re-save."""
    mt_moon = map_id("MT_MOON_1F")
    with Emulator(rom_path) as emu:
        boot_continue(emu, base_sram)
        give_party_mon(emu, species_id("PIKACHU"), level=50)
        emu.warp_to(mt_moon, warp_id=0)
        assert emu.cur_map() == mt_moon
        dungeon_sram = save_in_game(emu)

        emu.cold_reload(dungeon_sram)
        advance_to_main_menu(emu, expect="CONTINUE")
        emu.press_until(
            Button.A,
            lambda e: e.in_game(),
            max_presses=80,
            hold=6,
            gap=10,
            desc="CONTINUE into Mt. Moon 1F",
        )
        emu.tick(45)
        assert emu.cur_map() == mt_moon
        emu.check_map_header()
        # Activate repel so wild battles don't interrupt overworld walk check
        emu.write_u8("wRepelRemainingSteps", 200)
        for btn in (Button.UP, Button.UP, Button.LEFT, Button.RIGHT):
            emu.press(btn, hold=18, gap=8)
        assert emu.cur_map() == mt_moon
        emu.check_map_header()
        save_in_game(emu)


def test_save_mid_surf(rom_path: Path, base_sram: bytes) -> None:
    """Save while surfing (wWalkBikeSurfState == 2), cold reload, CONTINUE, and re-save."""
    pallet = map_id("PALLET_TOWN")
    with Emulator(rom_path) as emu:
        boot_continue(emu, base_sram)
        give_party_mon(emu, species_id("LAPRAS"), level=50)
        emu.warp_to(pallet, warp_id=0)
        # Step away from Red's House door before entering Surf state
        emu.press(Button.DOWN, hold=20, gap=8)
        emu.press(Button.DOWN, hold=20, gap=8)
        emu.write_u8("wWalkBikeSurfState", 2)
        surf_sram = save_in_game(emu)

        emu.cold_reload(surf_sram)
        advance_to_main_menu(emu, expect="CONTINUE")
        emu.press_until(
            Button.A,
            lambda e: e.in_game(),
            max_presses=80,
            hold=6,
            gap=10,
            desc="CONTINUE mid-Surf",
        )
        emu.tick(45)
        assert emu.cur_map() == pallet
        assert emu.read_u8("wWalkBikeSurfState") == 2, "Mid-Surf state was not preserved"
        emu.check_map_header()
        for btn in (Button.LEFT, Button.RIGHT):
            emu.press(btn, hold=20, gap=8)
        assert emu.cur_map() == pallet
        emu.check_map_header()
        save_in_game(emu)


def test_save_foreign_refused(rom_path: Path, base_sram: bytes) -> None:
    """Future/foreign randomizer saves are refused on CONTINUE and untouched by OPTIONS."""
    # SRAM bank 0 ($0000-$1FFF) is scratch sprite decompression RAM; persistent save
    # data lives in SRAM banks 1..3 ($2000-$7FFF).
    save_slice = slice(0x2000, None)
    cases = [
        ("unknown_format_tag", {"wRandoSaveFormat": 99}),
        (
            "unknown_flags2_bit",
            {"wRandoSaveFormat": 2, "wRandoExtension": b"\x80\x00\x00\x00"},
        ),
        (
            "nonzero_reserved_hm_layout",
            {"wRandoSaveFormat": 2, "wRandoExtension": b"\x01\x01\x00\x00"},
        ),
    ]
    for label, patches in cases:
        with Emulator(rom_path) as emu:
            foreign_sram = patch_sram_main(emu.syms, base_sram, patches)
            emu.write_sram(foreign_sram)
            advance_to_main_menu(emu, expect="CONTINUE")

            # Choose CONTINUE -> summary screen -> press A -> RandoContinue must refuse
            emu.press(Button.A, hold=6, gap=16)
            emu.wait_until(
                lambda e: "PLAYER" in e.screen_text() or "BADGES" in e.screen_text(),
                max_frames=180,
                poll=4,
                desc=f"CONTINUE summary ({label})",
            )
            emu.press(Button.A, hold=6, gap=16)

            # Refusal text displays, then pressing A returns to Main Menu (never IN_GAME)
            emu.press_until(
                Button.A,
                lambda e: "CONTINUE" in e.screen_text() and "NEW GAME" in e.screen_text(),
                max_presses=30,
                hold=6,
                gap=12,
                desc=f"return to main menu after foreign refusal ({label})",
            )
            assert not emu.in_game(), f"Foreign save {label} entered IN_GAME!"
            assert (
                emu.read_sram()[save_slice] == foreign_sram[save_slice]
            ), f"Foreign save {label} modified save SRAM on CONTINUE refusal"

            # Open OPTION from main menu (row 2 when CONTINUE exists) and exit with B:
            # main_menu.asm checks RandoCheckSaveBytes so foreign SRAM stays untouched.
            emu.press(Button.DOWN, hold=4, gap=8)
            emu.press(Button.DOWN, hold=4, gap=8)
            emu.press(Button.A, hold=6, gap=16)
            emu.tick(30)
            emu.press(Button.B, hold=6, gap=16)
            emu.wait_until(
                lambda e: "CONTINUE" in e.screen_text() and "NEW GAME" in e.screen_text(),
                max_frames=180,
                poll=4,
                desc=f"return from OPTION ({label})",
            )
            assert (
                emu.read_sram()[save_slice] == foreign_sram[save_slice]
            ), f"Foreign save {label} modified save SRAM after opening/closing OPTION"


TESTS = [
    test_save_vanilla_pure_rgb,
    test_save_r1_format1,
    test_save_r2_format1,
    test_save_r3_format1,
    test_save_r3_format2_shops_only,
    test_save_r3_format2_full,
    test_save_dungeon,
    test_save_mid_surf,
    test_save_foreign_refused,
]
