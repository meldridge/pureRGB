"""A save made by unmodified Pure RGB, continued on this build.

Needs an unmodified Pure RGB ROM of the same colour, built from the commit
this branch is based on (git merge-base randomizer master), with its .sym
beside it: test_emulator.py --upstream-rom PATH. Without one, these tests
aren't listed."""

from __future__ import annotations

import os
from pathlib import Path

from .emulator import Button, Emulator
from .helpers import (
    advance_to_main_menu,
    boot_continue,
    drive_oak_intro,
    save_in_game,
    stand_at,
    walk_steps,
)
from .test_fight_sweep import MOVESET, _win
from .test_themed_battles import _expected_party, _strong_mon

# what the player sees carry over, all inside wMainData
FIELDS = (("wPlayerName", 11), ("wPlayerMoney", 3), ("wPartyCount", 1), ("wPartySpecies", 7),
          ("wPartyMons", 44), ("wObtainedBadges", 1), ("wEventFlags", 320), ("wOptions", 1),
          ("wCurMap", 1), ("wYCoord", 1), ("wXCoord", 1))


def _state(emu: Emulator) -> dict:
    return {name: emu.read_block(name, n) for name, n in FIELDS}


def _upstream_game(upstream: Path) -> tuple[bytes, dict]:
    """A new game on unmodified Pure RGB, saved in the player's room, and
    what that ROM loads from the save."""
    with Emulator(upstream) as emu:
        advance_to_main_menu(emu, expect="NEW GAME")
        emu.press(Button.A, hold=6, gap=20)
        drive_oak_intro(emu)
        emu.tick(45)
        sram = save_in_game(emu)
    with Emulator(upstream) as emu:
        boot_continue(emu, sram)
        return sram, _state(emu)


def test_upstream_save_continues(rom_path: Path, base_sram: bytes) -> None:
    """The save continues as an ordinary game with all it held; Brock fields
    his ordinary team and can be beaten; the re-saved game continues again."""
    sram, want = _upstream_game(Path(os.environ["EMUTEST_UPSTREAM_ROM"]))
    with Emulator(rom_path) as emu:
        boot_continue(emu, sram)
        got = _state(emu)
        changed = [name for name in want if got[name] != want[name]]
        assert not changed, f"continuing here changes {changed}"
        assert emu.read_u8("wRandoSaveFormat") == 0 and emu.read_u8("wRandoFlags") == 0, "not an ordinary game"
        walk_steps(emu, steps=12)
        emu.check_map_header()
        played = save_in_game(emu)

    ordinary = _expected_party(rom_path, "AAAA", ("PEWTER_GYM", "BROCK", 1, 1), "ordinary")
    with Emulator(rom_path) as emu:
        stand_at(emu, played, "PEWTER_GYM", 4, 2, setup=lambda e: _strong_mon(e, MOVESET))
        emu.press_until(Button.UP, lambda e: e.read_u8("wSpritePlayerStateData1FacingDirection") == 4,
                        max_presses=5, hold=6, gap=10, desc="face Brock")
        emu.press_until(Button.A, lambda e: e.read_u8("wIsInBattle") == 2 and e.read_u8("wEnemyMonSpecies"),
                        max_presses=120, hold=6, gap=14, desc="Brock sends out his first")
        team = list(emu.read_block("wEnemyPartySpecies", emu.read_u8("wEnemyPartyCount")))
        assert team == ordinary, f"Brock fields {team}, his ordinary team is {ordinary}"
        _win(emu, "upstream_brock")
        # through his speech and the TM, until no text box is left
        emu.press_until(Button.B, lambda e: emu.read_u8("wObtainedBadges") & 1 and not e.screen_text().strip(),
                        max_presses=150, hold=4, gap=10, desc="Brock done talking")
        resaved = save_in_game(emu)

    with Emulator(rom_path) as emu:
        boot_continue(emu, resaved)
        assert emu.read_u8("wObtainedBadges") & 1 and emu.read_u8("wRandoFlags") == 0


TESTS = [test_upstream_save_continues] if os.environ.get("EMUTEST_UPSTREAM_ROM") else []
