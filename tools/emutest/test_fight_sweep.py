"""Every R4 themed fight, entered through its map's own script and won.

For each fight the harness lists (rosters.targets()), and each sweep seed:
the script sets up the class, party and leader number the harness assumes;
the team in battle is the harness's byte for byte; a level 100 Mewtwo wins
the battle without a lockup; and the win sets a new event flag (and, for a
Gym leader, the badge). Slow, so test_emulator.py runs it only with --sweep.

With EMUTEST_SHOTS set to a directory, each fight also saves a screenshot of
each enemy Pokemon at the battle menu, for reviewing sprites, names, levels
and palettes by eye.
"""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from .emulator import Button, Emulator
from .helpers import (
    ROOT,
    beat_map_trainers,
    boot_continue,
    encode_seed_bytes,
    face,
    map_file,
    map_id,
    parse_asm_constants,
    patch_sram_main,
    review_shot,
    species_id,
    stand_at,
)
from .symbols import SymbolTable
from .test_themed_battles import NPC_PP_BIT, _strong_mon

if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

from randotest.rosters import targets  # noqa: E402

SEEDS = tuple(os.environ.get("EMUTEST_SWEEP_SEEDS", "ABCD").split(","))
STARTERS = ("CHARMANDER", "SQUIRTLE", "BULBASAUR")  # STARTER1-3
FACING = {"UP": (0, -1, Button.DOWN), "DOWN": (0, 1, Button.UP),
          "LEFT": (-1, 0, Button.RIGHT), "RIGHT": (1, 0, Button.LEFT)}
MOVESET = ("EARTHQUAKE", "ICE_BEAM", "THUNDERBOLT", "PSYCHIC_M")


def _stand(map_const: str, cls: str, party: int) -> tuple[int, int, Button]:
    """The tile in front of the trainer's object, and the way to face it."""
    text = (ROOT / f"data/maps/objects/{map_file(map_const)}.asm").read_text()
    m = re.search(rf"object_event\s+(\d+),\s*(\d+),\s*\w+,\s*\w+,\s*(\w+),\s*\w+,\s*OPP_{cls},\s*{party}\b",
                  text)
    assert m, f"no OPP_{cls} {party} object on {map_const}"
    x, y = int(m.group(1)), int(m.group(2))
    dx, dy, back = FACING[m.group(3)]
    return x + dx, y + dy, back


def _hide_secret_lab_soldiers(emu: Emulator) -> None:
    """As after beating both soldiers: the Chief's walk-up is next."""
    events = parse_asm_constants("constants/event_constants.asm")
    toggles = parse_asm_constants("constants/toggle_constants.asm")
    emu.set_event(events["EVENT_BEAT_SECRET_LAB_SOLDIER_0"])
    emu.set_event(events["EVENT_BEAT_SECRET_LAB_SOLDIER_1"])
    base = emu.syms.addr("wExtraToggleableObjectFlags")
    for name in ("TOGGLE_SECRET_LAB_SOLDIER_1", "TOGGLE_SECRET_LAB_SOLDIER_2"):
        n = toggles[name]
        emu.write_u8(base + n // 8, emu.read_u8(base + n // 8) | 1 << (n % 8))


def _plan(f: dict) -> dict:
    """How the game's own script reaches fight f: where to stand and face,
    and what to set before saving there."""
    if 1 <= f["leader"] <= 8:
        # as a player reaches a leader: the Gym's trainers beaten, so none
        # whose sight crosses the leader's tile steps in first (Misty's does)
        return {"stand": _stand(f["map"], f["class"], f["party"]),
                "prep": lambda emu: beat_map_trainers(emu, f["map"])}
    if f["class"] == "PROF_OAK":
        return {"stand": (10, 7, Button.RIGHT),
                "patch": {"wPlayerStarter": species_id(STARTERS[f["player"] - 1]),
                          "wRivalStarter": species_id(STARTERS[f["rival"] - 1])}}
    if f["map"] == "SILPH_CO_11F":
        return {"stand": (6, 13, None)}  # Giovanni walks up from there
    if f["map"] == "SECRET_LAB":
        return {"stand": (4, 28, None), "prep": _hide_secret_lab_soldiers}  # the Chief's walk-up
    return {"stand": _stand(f["map"], f["class"], f["party"])}


def _harness_party(rom_path: Path, f: dict, seed: str) -> bytes:
    from randotest.harness import load_symbols
    from randotest.rosters import Rosters
    r = Rosters(Path(rom_path).read_bytes(), load_symbols(Path(rom_path).with_suffix(".sym")))
    data = r.run(f, "on", seed)[0]
    return data[:8 + 44 * data[0]]


def _battle_party(emu: Emulator) -> bytes:
    """As _harness_party, but with each Pokemon's OT ID (bytes 12-13) as
    the harness leaves it: the game sets it outside ReadTrainer."""
    count = emu.read_u8("wEnemyPartyCount")
    mons = bytearray(emu.read_block("wEnemyMon1", 44 * count))
    for i in range(count):
        mons[44 * i + 12:44 * i + 14] = b"\0\0"
    return emu.read_block("wEnemyPartyCount", 8) + bytes(mons)


def _start_champion(emu: Emulator, base_sram: bytes, f: dict) -> None:
    """As test_champion_then_arena: Agatha's room leaves the Champion's
    script at the rival walking up to talk."""
    boot_continue(emu, base_sram)
    _strong_mon(emu, MOVESET)
    emu.write_u8("wPlayerStarter", species_id(STARTERS[f["player"] - 1]))
    emu.write_u8("wRivalStarter", species_id(STARTERS[f["rival"] - 1]))
    emu.write_u8("wRepelRemainingSteps", 200)
    emu.write_u8("wChampionsRoomCurScript", 1)  # SCRIPT_CHAMPIONSROOM_PLAYER_ENTERS
    emu.warp_to(map_id("CHAMPIONS_ROOM"), warp_id=0)


def _start(emu: Emulator, base_sram: bytes, f: dict) -> None:
    """Load a save beside the trainer and face them."""
    plan = _plan(f)
    x, y, facing = plan["stand"]

    def setup(emu: Emulator) -> None:
        _strong_mon(emu, MOVESET)
        if "prep" in plan:
            plan["prep"](emu)
    stand_at(emu, base_sram, f["map"], x, y, setup=setup, patch=plan.get("patch"))
    if facing is not None:
        face(emu, facing, strict=False)  # a trainer facing this tile steps up by themselves


def _fight_test(f: dict, seed: str):
    name = f"{f['map'].lower()}_{f['class'].lower()}_{f['party']}_{seed.lower()}"

    def test(rom_path: Path, base_sram: bytes) -> None:
        syms = SymbolTable(Path(rom_path).with_suffix(".sym"))
        base = patch_sram_main(syms, base_sram, {"wRandoSeedText": encode_seed_bytes(seed)})
        with Emulator(rom_path) as emu:
            if f["class"] == "RIVAL3":
                _start_champion(emu, base, f)
            else:
                _start(emu, base, f)
            emu.write_u8("wOptions3", emu.read_u8("wOptions3") | 1 << NPC_PP_BIT)
            emu.press_until(
                Button.A,
                lambda e: e.read_u8("wIsInBattle") == 2 and e.read_u8("wEnemyMonSpecies") != 0,
                max_presses=120, hold=6, gap=14, desc=f"{name}: first send-out",
            )
            got = (emu.read_u8("wCurOpponent"), emu.read_u8("wTrainerNo"), emu.read_u8("wGymLeaderNo"))
            want = (_opp_id(f["class"]), f["party"], f["leader"])
            assert got == want, f"{name}: script set (opponent, party, leader) {got}, harness has {want}"
            from randotest.rosters import struct_fields
            want_party, got_party = _harness_party(rom_path, f, seed), _battle_party(emu)
            n = want_party[0]
            assert got_party[:n + 2] == want_party[:n + 2], (
                f"{name}: battle fields {list(got_party[1:n + 1])}, harness says {list(want_party[1:n + 1])}")
            diffs = [f"slot {i + 1}: {struct_fields(got_party[8 + 44 * i:52 + 44 * i], want_party[8 + 44 * i:52 + 44 * i])}"
                     for i in range(n) if got_party[8 + 44 * i:52 + 44 * i] != want_party[8 + 44 * i:52 + 44 * i]]
            assert not diffs, f"{name}: battle party differs from the harness: {'; '.join(diffs)}"

            events = emu.read_block("wEventFlags", 320)
            badges = emu.read_u8("wObtainedBadges")
            here = emu.cur_map()
            _win(emu, name)
            assert any(emu.read_block("wPartyMon1HP", 2)), f"{name}: lost"
            for _ in range(40):
                emu.press(Button.A, hold=4, gap=10)
            emu.tick(120)
            if f["class"] != "RIVAL3":  # the Champion's win moves on to the Hall of Fame
                assert emu.cur_map() == here, f"{name}: ended up on map 0x{emu.cur_map():02X}"
            after = emu.read_block("wEventFlags", 320)
            assert any(a & ~b for a, b in zip(after, events)), f"{name}: the win set no event"
            if 1 <= f["leader"] <= 8:
                assert emu.read_u8("wObtainedBadges") & ~badges & 1 << (f["leader"] - 1), (
                    f"{name}: no badge {f['leader']}")

    test.__name__ = f"test_{name}"
    test.__doc__ = f"{f['map']} {f['class']} {f['party']}, seed {seed}."
    return test


def _win(emu: Emulator, name: str, turns: int = 80) -> None:
    """Win with MOVESET: the first move until a turn leaves the foe's HP as
    it was (an immunity, a miss), then the next. PP and status are restored
    before each turn, so neither can stall the fight."""
    choice, before = 0, None
    for _ in range(turns):
        if emu.read_u8("wIsInBattle") == 0:
            return
        try:  # FIGHT alone also matches FIREFIGHTER
            emu.press_until(Button.B, lambda e: e.read_u8("wIsInBattle") == 2 and "FIGHT" in e.screen_text()
                            and "RUN" in e.screen_text(), max_presses=60, hold=4, gap=12, desc="battle menu")
        except TimeoutError:
            emu.press(Button.A, hold=4, gap=12)
            continue
        foe = (emu.read_u8("wEnemyMonSpecies"), emu.read_block("wEnemyMonHP", 2))
        if before is None or foe[0] != before[0]:
            review_shot(emu, f"{name}_mon{emu.read_u8('wEnemyMonPartyPos') + 1}")
        if foe == before:
            choice = (choice + 1) % len(MOVESET)
        before = foe
        emu.write_block("wBattleMonPP", bytes([30] * 4))
        emu.write_u8("wBattleMonStatus", 0)
        emu.write_u8("wCurrentMenuItem", 0)
        emu.write_u8("wPlayerMoveListIndex", choice)  # where the move menu opens
        emu.press(Button.A, hold=4, gap=16)
        emu.press(Button.A, hold=4, gap=12)
    assert emu.read_u8("wIsInBattle") == 0, f"{name}: the battle never ended"


def _opp_id(cls: str) -> int:
    tc = (ROOT / "constants/trainer_constants.asm").read_text()
    offset = int(re.search(r"DEF OPP_ID_OFFSET\s+EQU\s+(\d+)", tc).group(1))
    ids = {n: offset + int(v, 16) for n, v in re.findall(r"trainer_const (\w+)\s*;\s*\$([0-9A-Fa-f]+)", tc)}
    return ids[cls]


TESTS = [_fight_test(f, seed) for seed in SEEDS for f in targets()]
