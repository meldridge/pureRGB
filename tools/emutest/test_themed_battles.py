"""R4 themed trainer teams, entered through the game's own scripts."""

from __future__ import annotations

import sys
from pathlib import Path

from .emulator import Button, Emulator
from .helpers import (
    ROOT,
    boot_continue,
    event_id,
    face,
    map_id,
    parse_asm_constants,
    patch_sram_main,
    save_in_game,
    species_id,
)

if str(ROOT / "tools") not in sys.path:
    sys.path.insert(0, str(ROOT / "tools"))

MOVES = parse_asm_constants("constants/move_constants.asm")
# enemy PP only goes down with the NPC PP option on
NPC_PP_BIT = parse_asm_constants("constants/ram_constants.asm")["BIT_NPC_PP"]


def _move_pp(rom_path: Path) -> dict[int, int]:
    """Move id -> its PP, read from the ROM's move table."""
    from randotest.harness import load_symbols
    syms = load_symbols(Path(rom_path).with_suffix(".sym"))
    bank, addr = syms["Moves"]
    rom = Path(rom_path).read_bytes()
    at = bank * 0x4000 + addr - 0x4000
    count = sum(line.lstrip().startswith("move ")
                for line in (ROOT / "data/moves/moves.asm").read_text().splitlines())
    return {move: rom[at + 6 * (move - 1) + 5] for move in range(1, count + 1)}


def _expected_party(rom_path: Path, seed: str, fight_args: tuple, state: str = "on") -> list[int]:
    """The species the randomizer harness says this fight fields, in one of
    rosters.STATES."""
    from randotest.harness import load_symbols
    from randotest.rosters import Rosters, fight
    rom = Path(rom_path).read_bytes()
    r = Rosters(rom, load_symbols(Path(rom_path).with_suffix(".sym")))
    return [sp for sp, _, _, _ in r.mons(r.run(fight(*fight_args), state, seed)[0])]


def _strong_mon(emu: Emulator, moves: tuple[str, ...]) -> None:
    """One level 100 Mewtwo that outlasts and outpaces anything, with moves."""
    emu.write_u8("wPartyCount", 1)
    species = species_id("MEWTWO")
    emu.write_block("wPartySpecies", bytes([species, 0xFF]))
    mon = bytearray(44)
    mon[0] = species
    mon[1:3] = (999).to_bytes(2, "big")
    mon[3] = 100
    for i, name in enumerate(moves):
        mon[8 + i] = MOVES[name]
        mon[29 + i] = 30
    mon[12:14] = emu.read_block("wPlayerID", 2)  # its own trainer's, so it obeys
    # level 100's experience on Mewtwo's Slow curve (5/4 n^3), so winning
    # experience doesn't recompute its level from nothing
    mon[14:17] = (5 * 100 ** 3 // 4).to_bytes(3, "big")
    mon[27:29] = b"\xff\xff"
    mon[33] = 100
    for i in range(5):
        mon[34 + 2 * i:36 + 2 * i] = (999).to_bytes(2, "big")
    emu.write_block("wPartyMons", mon)
    name = bytes([0x91, 0x84, 0x83, 0x50] + [0x50] * 7)
    emu.write_block("wPartyMonOT", name)
    emu.write_block("wPartyMonNicks", name)


def _enter_battle(emu: Emulator, base_sram: bytes, map_name: str, moves: tuple[str, ...],
                  stand: tuple[int, int, Button], settle_y: int | None = None,
                  patch: dict | None = None) -> None:
    """Warp to map_name with NPC PP on, wait for any walk-in to stop at
    settle_y, then from a save placed at (x, y) facing the trainer, with
    patch's fields written into it too, talk and wait for the first enemy
    Pokemon."""
    boot_continue(emu, base_sram)
    _strong_mon(emu, moves)
    emu.write_u8("wOptions3", emu.read_u8("wOptions3") | 1 << NPC_PP_BIT)
    emu.write_u8("wRepelRemainingSteps", 200)
    emu.warp_to(map_id(map_name), warp_id=0)
    if settle_y is not None:
        emu.wait_until(lambda e: e.player_pos()[0] == settle_y, max_frames=1200, poll=10,
                       desc=f"{map_name} walk-in")
        emu.tick(60)
    x, y, facing = stand
    here = save_in_game(emu)
    placed = patch_sram_main(emu.syms, here, {"wYCoord": y, "wXCoord": x, **(patch or {})})
    emu.cold_reload(placed)
    boot_continue(emu, placed)
    face(emu, facing)
    emu.press_until(
        Button.A,
        lambda e: e.read_u8("wIsInBattle") == 2 and e.read_u8("wEnemyMonSpecies") != 0,
        max_presses=120,
        hold=6,
        gap=14,
        desc=f"{map_name} trainer sends out first mon",
    )
    assert emu.read_u8("wOptions3") & 1 << NPC_PP_BIT, "NPC PP option was lost"


def _to_battle_menu(emu: Emulator) -> None:
    emu.press_until(
        Button.B,
        lambda e: "FIGHT" in e.screen_text() and e.read_u8("wIsInBattle") == 2,
        max_presses=60,
        hold=4,
        gap=12,
        desc="battle menu",
    )


def _use_move(emu: Emulator, index: int) -> None:
    """From the battle menu, FIGHT and the move at index; the player's
    Pokemon is cured first, so sleep or paralysis can't stop it."""
    _to_battle_menu(emu)
    emu.write_u8("wBattleMonStatus", 0)
    emu.write_u8("wCurrentMenuItem", 0)
    emu.press(Button.A, hold=4, gap=16)
    for _ in range(index):
        emu.press(Button.DOWN, hold=4, gap=8)
    emu.press(Button.A, hold=4, gap=12)


def _enemy_moves_and_pp(emu: Emulator) -> tuple[list[int], list[int]]:
    moves = list(emu.read_block("wEnemyMonMoves", 4))
    pp = [b & 0x3F for b in emu.read_block("wEnemyMonPP", 4)]
    return moves, pp


def test_brock_themed_team_and_pp(rom_path: Path, base_sram: bytes) -> None:
    """Brock fields the team the harness predicts. Each Pokemon comes out with
    full PP for its moves; PP spent by the first leaves the second's alone;
    Onix's Bide has Bide's PP, not that of the move it replaced."""
    pp_of = _move_pp(rom_path)
    want = _expected_party(rom_path, "ABCD", ("PEWTER_GYM", "BROCK", 1, 1))
    with Emulator(rom_path) as emu:
        _enter_battle(emu, base_sram, "PEWTER_GYM", ("GROWL", "EARTHQUAKE"), (4, 2, Button.UP))
        count = emu.read_u8("wEnemyPartyCount")
        got = list(emu.read_block("wEnemyPartySpecies", count))
        assert got == want, f"Brock fields {got}, harness says {want}"
        assert emu.read_u8("wEnemyMonSpecies") == want[0]

        moves, pp = _enemy_moves_and_pp(emu)
        full = [pp_of.get(m, 0) for m in moves]
        assert pp == full, f"lead's PP at send-out {pp}, its moves' PP {full}"

        # Growl until the lead has used a move, so it has spent PP
        for _ in range(6):
            _use_move(emu, 0)
            _to_battle_menu(emu)
            if _enemy_moves_and_pp(emu)[1] != full:
                break
        spent = _enemy_moves_and_pp(emu)[1]
        assert spent != full and sum(full) - sum(spent) >= 1, "Brock's lead never used a move"

        for _ in range(4):
            _use_move(emu, 1)
            try:
                emu.press_until(
                    Button.B,
                    lambda e: e.read_u8("wEnemyMonSpecies") == want[1]
                    or "FIGHT" in e.screen_text(),
                    max_presses=60,
                    hold=4,
                    gap=12,
                    desc="Brock's second Pokemon",
                )
            except TimeoutError:
                pass
            if emu.read_u8("wEnemyMonSpecies") == want[1]:
                break
        assert emu.read_u8("wEnemyMonSpecies") == want[1], "Brock never sent out his second Pokemon"
        moves, pp = _enemy_moves_and_pp(emu)
        assert MOVES["BIDE"] in moves, f"Onix's moves {moves} lack Bide"
        full = [pp_of.get(m, 0) for m in moves]
        assert pp == full, f"second Pokemon's PP at send-out {pp}, its moves' PP {full}"


def test_lance_themed_team_and_pp(rom_path: Path, base_sram: bytes) -> None:
    """Lance fields the team the harness predicts, and his lead comes out with
    full PP for its custom or own moves."""
    pp_of = _move_pp(rom_path)
    want = _expected_party(rom_path, "ABCD", ("LANCES_ROOM", "LANCE", 1, 12))
    with Emulator(rom_path) as emu:
        # the room walks the player in to the door (y 11), and starts the
        # fight by itself from the tile below Lance
        _enter_battle(emu, base_sram, "LANCES_ROOM", ("GROWL",), (6, 2, Button.UP), settle_y=11)
        count = emu.read_u8("wEnemyPartyCount")
        got = list(emu.read_block("wEnemyPartySpecies", count))
        assert got == want, f"Lance fields {got}, harness says {want}"
        moves, pp = _enemy_moves_and_pp(emu)
        full = [pp_of.get(m, 0) for m in moves]
        assert pp == full, f"lead's PP at send-out {pp}, its moves' PP {full}"


def _beat_brock(rom_path: Path, base_sram: bytes, flags: int) -> dict:
    """Beat Brock from a save with these settings and talk on until he's done;
    what the win changed."""
    from .helpers import read_bag_items, read_money, set_money
    patch = {"wRandoFlags": flags}
    with Emulator(rom_path) as emu:
        _enter_battle(emu, base_sram, "PEWTER_GYM", ("EARTHQUAKE",), (4, 2, Button.UP), patch=patch)
        team = list(emu.read_block("wEnemyPartySpecies", emu.read_u8("wEnemyPartyCount")))
        set_money(emu, 1000)
        for _ in range(12):
            if emu.read_u8("wIsInBattle") == 0:
                break
            try:
                _use_move(emu, 0)
            except TimeoutError:
                emu.press(Button.A, hold=4, gap=12)
        assert emu.read_u8("wIsInBattle") == 0, "Brock's battle never ended"
        for _ in range(60):
            emu.press(Button.A, hold=4, gap=10)
        emu.tick(60)
        return {
            "team": team,
            "won": read_money(emu) - 1000,
            "badges": emu.read_u8("wObtainedBadges"),
            "events": emu.read_block("wEventFlags", 320),
            "bag": read_bag_items(emu),
            "map": emu.cur_map(),
        }


def test_brock_win_as_with_trainers_off(rom_path: Path, base_sram: bytes) -> None:
    """Beating a themed Brock pays, badges and rewards exactly as beating
    his original team does."""
    themed = _beat_brock(rom_path, base_sram, 0xFF)
    original = _beat_brock(rom_path, base_sram, 0xFF & ~(1 << 4))  # RANDO_TRAINERS
    assert themed["team"] != original["team"], "seed ABCD's Brock should be themed"
    assert themed["badges"] & 1, "no Boulder Badge"
    assert themed["won"] > 0, "no payout"
    for field in ("won", "badges", "events", "bag", "map"):
        assert themed[field] == original[field], (
            f"{field} after a themed win {themed[field]!r}, after the original {original[field]!r}")


def _win_battle(emu: Emulator, turns: int = 40) -> None:
    """Win the battle with Earthquake, or Thunderbolt against Flying types
    (moves 0 and 1)."""
    flying = parse_asm_constants("constants/type_constants.asm")["FLYING"]
    for _ in range(turns):
        if emu.read_u8("wIsInBattle") == 0:
            return
        types = emu.read_block("wEnemyMonType", 2)
        try:
            _use_move(emu, 1 if flying in types else 0)
        except TimeoutError:
            emu.press(Button.A, hold=4, gap=12)
    assert emu.read_u8("wIsInBattle") == 0, "the battle never ended"


def _battle_party(emu: Emulator) -> list[int]:
    return list(emu.read_block("wEnemyPartySpecies", emu.read_u8("wEnemyPartyCount")))


def test_champion_then_arena(rom_path: Path, base_sram: bytes) -> None:
    """The Champion fields his themed team; after beating him, the Hall of
    Fame and a reload of the save it writes, the Arena's first challenger
    fields exactly what R3 does (TRAINERS on or off)."""
    from randotest.harness import load_symbols
    from randotest.rosters import Rosters, fight
    rom = Path(rom_path).read_bytes()
    r = Rosters(rom, load_symbols(Path(rom_path).with_suffix(".sym")))
    cls_of = {v: k for k, v in r.opp.items()}

    def party(f, state):
        return [sp for sp, _, _, _ in r.mons(r.run(f, state, "ABCD")[0])]

    # player took Bulbasaur (STARTER3) and the rival Charmander: his party 1,
    # themed for seed ABCD (party 2 draws the option that keeps his team)
    champion = fight("CHAMPIONS_ROOM", "RIVAL3", 1, 0, 3, 1)
    with Emulator(rom_path) as emu:
        boot_continue(emu, base_sram)
        hof_teams = emu.read_u8("wNumHoFTeams")
        seed, flags = emu.read_block("wRandoSeedText", 8), emu.read_u8("wRandoFlags")
        assert not emu.get_event(event_id("EVENT_BECAME_CHAMP"))
        _strong_mon(emu, ("EARTHQUAKE", "THUNDERBOLT"))
        emu.write_u8("wPlayerStarter", species_id("BULBASAUR"))
        emu.write_u8("wRivalStarter", species_id("CHARMANDER"))
        emu.write_u8("wRepelRemainingSteps", 200)
        # what Agatha's room sets on the way out: the rival walks up and talks
        emu.write_u8("wChampionsRoomCurScript", 1)  # SCRIPT_CHAMPIONSROOM_PLAYER_ENTERS
        emu.warp_to(map_id("CHAMPIONS_ROOM"), warp_id=0)
        emu.press_until(
            Button.A,
            lambda e: e.read_u8("wIsInBattle") == 2 and e.read_u8("wEnemyMonSpecies") != 0,
            max_presses=120, hold=6, gap=14, desc="the Champion sends out his first mon",
        )
        assert emu.read_u8("wTrainerNo") == 1
        want = party(champion, "on")
        assert _battle_party(emu) == want, f"Champion fields {_battle_party(emu)}, harness says {want}"
        assert want != party(champion, "no TRAINERS"), "seed ABCD's Champion should be themed"
        _win_battle(emu)

        # Oak, the Hall of Fame (which saves) and the credits, to the title
        for _ in range(1500):
            if "CONTINUE" in emu.screen_text():
                break
            emu.press(Button.A, hold=4, gap=12)
        assert "CONTINUE" in emu.screen_text(), "never got back to the title after the credits"
        after_hof = emu.read_sram()

    # continuing loads the Hall of Fame's save, not the one before the fight
    with Emulator(rom_path) as emu:
        boot_continue(emu, after_hof)
        assert emu.read_u8("wNumHoFTeams") == hof_teams + 1, "the save has no new Hall of Fame team"
        assert emu.get_event(event_id("EVENT_BECAME_CHAMP")), "the save isn't the Champion's"
        assert emu.read_block("wRandoSeedText", 8) == seed and emu.read_u8("wRandoFlags") == flags

    with Emulator(rom_path) as emu:
        _enter_battle(emu, after_hof, "CHAMP_ARENA", ("EARTHQUAKE", "THUNDERBOLT"), (8, 6, Button.UP))
        arena = fight("CHAMP_ARENA", cls_of[emu.read_u8("wCurOpponent")], emu.read_u8("wTrainerNo"),
                      emu.read_u8("wGymLeaderNo"), 3, 1)
        want = party(arena, "on")
        assert want == party(arena, "no TRAINERS"), f"harness: Arena {arena} isn't as R3 builds it"
        assert _battle_party(emu) == want, f"Arena {arena} fields {_battle_party(emu)}, harness says {want}"


# Saves from each release, as test_save_compat builds them, continued into
# Brock's fight: (name, seed, flags, format, extension, rosters state). The
# harness state is the one whose teams these settings give: teams follow
# TRAINERS and STARTERS only.
SAVE_COPIES = [
    ("ordinary", "", 0x00, 0, b"\0\0\0\0", "ordinary"),
    ("r1_format1", "R1SEED", 0x1F, 1, b"\0\0\0\0", "no STARTERS"),
    ("r2_format1", "R2SEED", 0x7F, 1, b"\0\0\0\0", "on"),
    ("r3_format1", "R3FMT1", 0xFF, 1, b"\0\0\0\0", "on"),
    ("r3_format2_shops_only", "SHOPS", 0x00, 2, b"\x01\0\0\0", "neither"),
    ("r3_format2_trainers_off", "OFFTR", 0xEF, 2, b"\x01\0\0\0", "no TRAINERS"),
]


def _save_copy_test(name, seed, flags, fmt, extension, state):
    def test(rom_path: Path, base_sram: bytes) -> None:
        from .helpers import encode_seed_bytes
        want = _expected_party(rom_path, seed or "AAAA", ("PEWTER_GYM", "BROCK", 1, 1), state)
        patch = {"wRandoSeedText": encode_seed_bytes(seed) if seed else bytes(8),
                 "wRandoFlags": flags, "wRandoSaveFormat": fmt, "wRandoExtension": extension}
        with Emulator(rom_path) as emu:
            _enter_battle(emu, base_sram, "PEWTER_GYM", ("GROWL",), (4, 2, Button.UP), patch=patch)
            assert emu.read_u8("wRandoFlags") == flags
            count = emu.read_u8("wEnemyPartyCount")
            got = list(emu.read_block("wEnemyPartySpecies", count))
            assert got == want, f"Brock fields {got}, harness ({state}) says {want}"
    test.__name__ = f"test_save_{name}_to_brock"
    test.__doc__ = f"A {name} save continued beside Brock fields his {state} team."
    return test


TESTS = [
    test_brock_themed_team_and_pp,
    test_lance_themed_team_and_pp,
    test_brock_win_as_with_trainers_off,
    test_champion_then_arena,
] + [_save_copy_test(*copy) for copy in SAVE_COPIES]
