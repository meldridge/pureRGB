#!/usr/bin/env python3
"""Checkpoint 1 smoke test & benchmark for tools/emutest (binjgb ctypes harness).

Verifies:
  1. End-to-end New Game flow (row-count agnostic for both R3 and R4):
     blank SRAM -> NEW GAME -> settings menu (START) -> seed entry ->
     Oak's intro -> START menu SELECT replay screen (RandoShowSeed) ->
     in-game SAVE -> cold boot -> CONTINUE -> map-header check & walk.
  2. Deterministic fault detection:
     - stale map header (StaleMapHeaderError)
     - invalid opcode execution (InvalidOpcodeError, status == 1)
     - forced VBlank lockup (di; halt -> LockupError, status == 2)
     - forced spinlock (jr -2 -> LockupError, status == 2)
     - no false lockup during >150 idle overworld frames
  3. Diagnostics: PNG screenshot + symbolized trace + memory watchpoints.
  4. Throughput benchmark (frames/sec).
"""

from __future__ import annotations

import argparse
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.emutest import (
    Button,
    Emulator,
    InvalidOpcodeError,
    LockupError,
    StaleMapHeaderError,
    StepStatus,
)

NAME_SEED_SCREEN = 5
SEED_WANTED = "ABCD"


def _advance_to_main_menu(emu: Emulator) -> None:
    emu.tick(60)
    for _ in range(120):
        txt = emu.screen_text()
        if "NEW GAME" in txt:
            return
        emu.press(Button.START, hold=6, gap=12)
        if "NEW GAME" in emu.screen_text():
            return
        emu.press(Button.A, hold=6, gap=12)
    raise AssertionError(f"Never reached main menu:\n{emu.screen_text()}")


def _enter_seed(emu: Emulator, seed: str) -> None:
    """Type an uppercase A-I seed on the naming screen (top row starts at 'A')."""
    # Cursor starts at (col=0, row=0) = 'A'.
    col = 0
    for ch in seed:
        target = ord(ch) - ord("A")
        assert 0 <= target < 9, f"Helper expects A-I, got {ch!r}"
        while col < target:
            emu.press(Button.RIGHT, hold=4, gap=6)
            col += 1
        while col > target:
            emu.press(Button.LEFT, hold=4, gap=6)
            col -= 1
        emu.press(Button.A, hold=4, gap=8)
    emu.press(Button.START, hold=6, gap=12)


def _drive_oak_intro(emu: Emulator) -> None:
    """Get past Oak's speech, picking preset RED and BLUE names."""
    picked_player = False
    picked_rival = False
    for _ in range(400):
        if emu.in_game():
            return
        txt = emu.screen_text()
        if not picked_player and "NEW NAME" in txt and "RED" in txt:
            # Row 0 is NEW NAME; row 1 is RED.
            emu.press(Button.DOWN, hold=4, gap=8)
            emu.press(Button.A, hold=6, gap=16)
            picked_player = True
            continue
        if picked_player and not picked_rival and "NEW NAME" in txt and "BLUE" in txt:
            # Row 0 is NEW NAME; row 1 is BLUE.
            emu.press(Button.DOWN, hold=4, gap=8)
            emu.press(Button.A, hold=6, gap=16)
            picked_rival = True
            continue
        emu.press(Button.A, hold=4, gap=8)
        if emu.in_game():
            return
        emu.press(Button.B, hold=4, gap=8)
    raise AssertionError(f"Never reached overworld:\n{emu.screen_text()}")


def run_new_game_flow(emu: Emulator) -> bytes:
    """Run blank SRAM -> New Game -> RandoShowSeed -> Save -> Cold Boot -> CONTINUE."""
    # 1. Boot to Main Menu and select NEW GAME
    _advance_to_main_menu(emu)
    emu.press(Button.A, hold=6, gap=12)

    # 2. RandoSettingsMenu: accept with START (works for R3's 9 rows and R4's 11+ rows)
    emu.wait_until(
        lambda e: "RANDOMIZER" in e.screen_text() and "START" in e.screen_text(),
        max_frames=300,
        poll=4,
        desc="RandoSettingsMenu",
    )
    flags1_before = emu.read_u8("wRandoFlags")
    flags2_before = emu.read_u8("wRandoFlags2")
    assert flags1_before != 0, "Expected wRandoFlags non-zero in RandoSettingsMenu"
    emu.press(Button.START, hold=6, gap=12)

    # 3. Seed naming screen
    emu.wait_until(
        lambda e: e.read_u8("wNamingScreenType") == NAME_SEED_SCREEN
        and "A B C" in e.screen_text(),
        max_frames=300,
        poll=4,
        desc="seed naming screen",
    )
    emu.tick(20)
    _enter_seed(emu, SEED_WANTED)

    # Dismiss the "Randomizer seed / ABCD" confirmation box so RandoNewGame writes wRandoSaveFormat
    emu.press_until(
        Button.A,
        lambda e: e.read_u8("wRandoSaveFormat") != 0,
        max_presses=20,
        hold=6,
        gap=12,
        desc="wRandoSaveFormat populated",
    )
    seed_wram = emu.read_string("wRandoSeedText", 8)
    assert seed_wram == SEED_WANTED, f"Expected seed {SEED_WANTED!r}, got {seed_wram!r}"
    save_format = emu.read_u8("wRandoSaveFormat")

    # 4. Oak's intro -> overworld (Red's House 2F)
    _drive_oak_intro(emu)
    emu.tick(60)
    emu.check_map_header()
    saved_map = emu.cur_map()

    # 5. Open START menu -> SELECT on player row (index 2 without Pokedex) -> RandoShowSeed
    emu.press(Button.START, hold=6, gap=12)
    emu.wait_until(
        lambda e: "SAVE" in e.screen_text() and "OPTION" in e.screen_text(),
        max_frames=120,
        poll=4,
        desc="START menu",
    )
    # Move cursor to player row (row 2 when no Pokedex)
    while emu.read_u8("wCurrentMenuItem") != 2:
        emu.press(Button.DOWN, hold=4, gap=8)
    emu.press(Button.SELECT, hold=6, gap=12)

    emu.wait_until(
        lambda e: "RANDOMIZER" in e.screen_text() and f"SEED {SEED_WANTED}" in e.screen_text(),
        max_frames=180,
        poll=4,
        desc="RandoShowSeed replay screen",
    )
    # Dismiss RandoShowSeed and return to START menu
    emu.press(Button.A, hold=6, gap=12)
    emu.wait_until(
        lambda e: "SAVE" in e.screen_text() and "OPTION" in e.screen_text(),
        max_frames=180,
        poll=4,
        desc="return to START menu after RandoShowSeed",
    )

    # 6. Navigate to SAVE (row 3 without Pokedex) and save the game
    while emu.read_u8("wCurrentMenuItem") != 3:
        emu.press(Button.DOWN, hold=4, gap=8)
    emu.press(Button.A, hold=6, gap=12)
    emu.wait_until(
        lambda e: "YES" in e.screen_text() and "NO" in e.screen_text(),
        max_frames=180,
        poll=4,
        desc="SAVE YES/NO prompt",
    )
    # Press A on YES and advance save confirmation text until back in overworld
    emu.press(Button.A, hold=6, gap=12)
    emu.press_until(
        Button.A,
        lambda e: "saved" in e.screen_text().lower() or "SAVE" not in e.screen_text(),
        max_presses=40,
        hold=4,
        gap=12,
        desc="save completion text",
    )
    # Finish closing the save message
    for _ in range(12):
        emu.press(Button.A, hold=4, gap=10)
    emu.tick(30)

    sram = emu.read_sram()
    assert any(b != 0 for b in sram), "SRAM is still all zeros after in-game SAVE"

    # 7. Cold boot with the saved SRAM -> CONTINUE -> verify persisted state & map header
    emu.cold_reload(sram)
    emu.tick(60)
    for _ in range(120):
        txt = emu.screen_text()
        if "CONTINUE" in txt:
            break
        emu.press(Button.START, hold=6, gap=12)
        if "CONTINUE" in emu.screen_text():
            break
        emu.press(Button.A, hold=6, gap=12)
    else:
        raise AssertionError(f"CONTINUE did not appear after cold boot:\n{emu.screen_text()}")

    # Press A through CONTINUE and save summary screen until IN_GAME
    emu.press_until(
        Button.A,
        lambda e: e.in_game(),
        max_presses=60,
        hold=6,
        gap=10,
        desc="CONTINUE into overworld",
    )
    emu.tick(60)
    emu.check_map_header()

    assert emu.cur_map() == saved_map, f"Map mismatch: {emu.cur_map():02X} != {saved_map:02X}"
    assert emu.read_string("wRandoSeedText", 8) == SEED_WANTED
    assert emu.read_u8("wRandoFlags") == flags1_before
    assert emu.read_u8("wRandoFlags2") == flags2_before
    assert emu.read_u8("wRandoSaveFormat") == save_format

    # Walk briefly in the room and verify map header remains valid
    for btn in (Button.DOWN, Button.LEFT, Button.UP, Button.RIGHT):
        emu.press(btn, hold=20, gap=8)
    emu.check_map_header()

    return sram


def run_fault_injection_checks(rom_path: Path, sram: bytes) -> None:
    """Verify stale map header, invalid opcode, lockup, idle, watch, and trace."""
    # Helper to boot to overworld from our saved SRAM
    def boot_overworld(emu: Emulator) -> None:
        emu.write_sram(sram)
        emu.tick(60)
        emu.press_until(
            Button.START,
            lambda e: "CONTINUE" in e.screen_text(),
            max_presses=80,
            hold=6,
            gap=10,
            desc="CONTINUE menu",
        )
        emu.press_until(
            Button.A,
            lambda e: e.in_game(),
            max_presses=60,
            hold=6,
            gap=10,
            desc="overworld",
        )
        emu.tick(30)

    # Use a safe scratch area in WRAM (end of wOverworldMap or unused stack buffer).
    # We only jump here right before an expected fault, so overwriting 4 bytes is harmless.
    scratch_addr = 0xDF00

    # 1. Idle check (>150 frames with default lockup_frames=150 must NOT false-trigger)
    with Emulator(rom_path) as emu:
        boot_overworld(emu)
        rc, _ = emu.step_frames(200, check=True)
        assert rc == StepStatus.OK

        # 2. Stale map header detection
        orig_script = emu.read_u16("wCurMapScriptPtr")
        emu.write_u16("wCurMapScriptPtr", (orig_script + 1) & 0xFFFF)
        try:
            emu.check_map_header()
            raise AssertionError("Expected StaleMapHeaderError")
        except StaleMapHeaderError:
            pass
        emu.write_u16("wCurMapScriptPtr", orig_script)

        # 3. Watchpoint check
        emu.set_watch("wYCoord")
        emu.press(Button.DOWN, hold=20, gap=8)
        hits = emu.watch_hits()
        emu.clear_watch()
        assert len(hits) > 0, "Expected at least one watchpoint hit when walking"

        # 4. Invalid opcode fault + trace + PNG diagnostics
        emu.enable_trace(from_tick=emu.ticks)
        emu.write_u8(scratch_addr, 0xD3)  # invalid opcode on LR35902
        emu.write_u16("wCurMapScriptPtr", scratch_addr)
        try:
            emu.step_frames(30, check=True)
            raise AssertionError("Expected InvalidOpcodeError")
        except InvalidOpcodeError as exc:
            assert exc.status == int(StepStatus.INVALID_OPCODE)
            with tempfile.TemporaryDirectory() as tmp:
                png, report = emu.dump_diagnostics(tmp, "invalid_opcode")
                assert png.is_file() and png.stat().st_size > 100
                text = report.read_text(encoding="utf-8")
                assert "tick=" in text and "trace" in text

    # 5. Forced VBlank lockup (xor a; ldh [rIE], a; halt -> VBlank can never wake HALT)
    with Emulator(rom_path, lockup_frames=30) as emu:
        boot_overworld(emu)
        emu.write_block(scratch_addr, bytes([0xAF, 0xE0, 0xFF, 0x76]))
        emu.write_u16("wCurMapScriptPtr", scratch_addr)
        try:
            emu.step_frames(60, check=True)
            raise AssertionError("Expected LockupError for IE=0 halt")
        except LockupError as exc:
            assert exc.status == int(StepStatus.LOCKUP)

    # 6. Forced spinlock (jr -2, even with interrupts enabled)
    with Emulator(rom_path, lockup_frames=30) as emu:
        boot_overworld(emu)
        emu.write_block(scratch_addr, bytes([0x18, 0xFE]))  # jr -2
        emu.write_u16("wCurMapScriptPtr", scratch_addr)
        try:
            emu.step_frames(60, check=True)
            raise AssertionError("Expected LockupError for jr -2 spinlock")
        except LockupError as exc:
            assert exc.status == int(StepStatus.LOCKUP)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "rom",
        nargs="?",
        default=str(ROOT / "pokered.gbc"),
        help="Path to built ROM (default: pokered.gbc)",
    )
    args = parser.parse_args()
    rom_path = Path(args.rom)

    t0 = time.perf_counter()
    with Emulator(rom_path) as emu:
        sram = run_new_game_flow(emu)
        flow_frames = emu.frames_run
    flow_elapsed = time.perf_counter() - t0
    flow_fps = flow_frames / flow_elapsed

    print(
        f"PASS new_game_flow: {flow_frames} frames in {flow_elapsed:.2f}s "
        f"({flow_fps:.0f} fps)"
    )

    t1 = time.perf_counter()
    run_fault_injection_checks(rom_path, sram)
    fault_elapsed = time.perf_counter() - t1
    print(
        f"PASS fault_injection_checks "
        f"(stale header, invalid opcode, IE=0 halt, jr-2, idle, watch, trace, png) "
        f"in {fault_elapsed:.2f}s"
    )

    # Raw throughput benchmark: 3000 frames (~50s of game time)
    with Emulator(rom_path) as emu:
        t2 = time.perf_counter()
        emu.step_frames(3000, check=True)
        bench_elapsed = time.perf_counter() - t2
    print(f"BENCH raw_step: 3000 frames in {bench_elapsed:.3f}s ({3000 / bench_elapsed:.0f} fps)")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
