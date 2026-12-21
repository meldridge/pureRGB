"""Shared Pure RGB scenario helpers, constant parsers, and SRAM patchers."""

from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

from .emulator import Button, Emulator
from .symbols import SymbolTable

ROOT = Path(__file__).resolve().parents[2]
NAME_SEED_SCREEN = 5
SRAM_BANK_SIZE = 0x2000


def _parse_int(token: str) -> int:
    tok = token.strip().rstrip(",")
    if tok.startswith("$"):
        return int(tok[1:], 16)
    return int(tok, 0)


@lru_cache(maxsize=8)
def parse_asm_constants(rel_path: str) -> dict[str, int]:
    """Parse const_def / const / map_const / const_next / const_skip from an ASM file."""
    path = ROOT / rel_path
    out: dict[str, int] = {}
    val = 0
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.split(";", 1)[0].strip()
        if not line:
            continue
        if line.startswith("const_def"):
            parts = line.split()
            val = _parse_int(parts[1]) if len(parts) > 1 else 0
        elif line.startswith("const_next"):
            parts = line.split()
            val = _parse_int(parts[1])
        elif line.startswith("const_skip"):
            parts = line.split()
            val += _parse_int(parts[1]) if len(parts) > 1 else 1
        elif line.startswith(("const ", "const_export ", "map_const ")):
            parts = line.split()
            name = parts[1].rstrip(",")
            out[name] = val
            val += 1
        elif line.startswith("DEF ") and " EQU " in line:
            rest = line[4:]
            name, expr = rest.split(" EQU ", 1)
            name = name.strip()
            expr = expr.strip()
            if expr == "const_value":
                out[name] = val
            else:
                try:
                    out[name] = _parse_int(expr)
                except ValueError:
                    pass
    return out


def map_id(name: str) -> int:
    return parse_asm_constants("constants/map_constants.asm")[name]


def item_id(name: str) -> int:
    return parse_asm_constants("constants/item_constants.asm")[name]


def event_id(name: str) -> int:
    return parse_asm_constants("constants/event_constants.asm")[name]


def species_id(name: str) -> int:
    return parse_asm_constants("constants/pokemon_constants.asm")[name]


# --- SRAM helpers (all offsets derived from .sym) -------------------------

def sram_file_offset(syms: SymbolTable, sram_sym: str) -> int:
    bank, addr = syms.loc(sram_sym)
    if not (0xA000 <= addr < 0xC000):
        raise ValueError(f"{sram_sym} is not in SRAM ($A000-$BFFF): {bank:02X}:{addr:04X}")
    return bank * SRAM_BANK_SIZE + (addr - 0xA000)


def sram_main_offset(syms: SymbolTable, wram_sym: str) -> int:
    base_sram = sram_file_offset(syms, "sMainData")
    wram_start = syms.addr("wMainDataStart")
    wram_end = syms.addr("wMainDataEnd")
    target = syms.addr(wram_sym)
    if not (wram_start <= target < wram_end):
        raise ValueError(
            f"{wram_sym} (${target:04X}) is outside wMainDataStart..wMainDataEnd "
            f"(${wram_start:04X}..${wram_end:04X})"
        )
    return base_sram + (target - wram_start)


def compute_main_checksum(syms: SymbolTable, sram: bytes | bytearray) -> int:
    start = sram_file_offset(syms, "sGameData")
    end = sram_file_offset(syms, "sGameDataEnd")
    return (~sum(sram[start:end])) & 0xFF


def patch_sram_main(
    syms: SymbolTable,
    sram: bytes,
    patches: dict[str, bytes | int],
    *,
    recompute_checksum: bool = True,
) -> bytes:
    """Return a copy of sram with WRAM-mapped main-data fields patched."""
    buf = bytearray(sram)
    for wram_sym, value in patches.items():
        off = sram_main_offset(syms, wram_sym)
        raw = bytes([value & 0xFF]) if isinstance(value, int) else bytes(value)
        buf[off : off + len(raw)] = raw
    if recompute_checksum:
        csum_off = sram_file_offset(syms, "sMainDataCheckSum")
        buf[csum_off] = compute_main_checksum(syms, buf)
    return bytes(buf)


def encode_seed_bytes(seed: str, length: int = 8) -> bytes:
    """Encode an ASCII seed (A-Z, 0-9, space) into Pure RGB charmap padded with '@' ($50)."""
    out = bytearray()
    for ch in seed[:length]:
        if "A" <= ch <= "Z":
            out.append(0x80 + (ord(ch) - ord("A")))
        elif "a" <= ch <= "z":
            out.append(0xA0 + (ord(ch) - ord("a")))
        elif "0" <= ch <= "9":
            out.append(0xF6 + (ord(ch) - ord("0")))
        elif ch == " ":
            out.append(0x7F)
        else:
            raise ValueError(f"Unsupported seed char: {ch!r}")
    while len(out) < length:
        out.append(0x50)
    return bytes(out)


# --- Menu & gameplay driving helpers --------------------------------------

def advance_to_main_menu(emu: Emulator, *, expect: str = "NEW GAME") -> None:
    emu.tick(60)
    for _ in range(140):
        txt = emu.screen_text()
        if expect in txt:
            return
        emu.press(Button.START, hold=6, gap=12)
        if expect in emu.screen_text():
            return
        emu.press(Button.A, hold=6, gap=12)
    raise AssertionError(f"Never reached main menu ({expect!r}):\n{emu.screen_text()}")


def enter_seed(emu: Emulator, seed: str) -> None:
    """Type an uppercase A-I seed on the naming screen (top row starts at 'A')."""
    col = 0
    for ch in seed:
        target = ord(ch) - ord("A")
        assert 0 <= target < 9, f"enter_seed expects A-I, got {ch!r}"
        while col < target:
            emu.press(Button.RIGHT, hold=4, gap=6)
            col += 1
        while col > target:
            emu.press(Button.LEFT, hold=4, gap=6)
            col -= 1
        emu.press(Button.A, hold=4, gap=8)
    emu.press(Button.START, hold=6, gap=12)


def drive_oak_intro(emu: Emulator) -> None:
    """Advance Oak's speech, picking the first preset player and rival names (Red/Blue/Green)."""
    for _ in range(450):
        if emu.in_game():
            return
        txt = emu.screen_text()
        if "NEW NAME" in txt:
            # Row 0 is NEW NAME; row 1 is always the version's first preset name.
            emu.press(Button.DOWN, hold=4, gap=8)
            emu.press(Button.A, hold=6, gap=20)
            continue
        emu.press(Button.A, hold=4, gap=8)
        if emu.in_game():
            return
        emu.press(Button.B, hold=4, gap=8)
    raise AssertionError(f"Never reached overworld:\n{emu.screen_text()}")


def save_in_game(emu: Emulator) -> bytes:
    """Open START menu -> SAVE -> YES, finish text, and return SRAM bytes."""
    emu.press(Button.START, hold=6, gap=12)
    emu.wait_until(
        lambda e: "SAVE" in e.screen_text() and "OPTION" in e.screen_text(),
        max_frames=180,
        poll=4,
        desc="START menu for save",
    )
    has_dex = emu.get_event(event_id("EVENT_GOT_POKEDEX"))
    save_row = 4 if has_dex else 3
    for _ in range(10):
        cur = emu.read_u8("wCurrentMenuItem")
        if cur == save_row:
            break
        emu.press(Button.DOWN if cur < save_row else Button.UP, hold=4, gap=8)
    assert emu.read_u8("wCurrentMenuItem") == save_row, "Could not select SAVE row"
    emu.press(Button.A, hold=6, gap=12)
    emu.wait_until(
        lambda e: "YES" in e.screen_text() and "NO" in e.screen_text(),
        max_frames=180,
        poll=4,
        desc="SAVE YES/NO prompt",
    )
    emu.press(Button.A, hold=6, gap=14)
    # If overwriting an existing save, confirm "Older file will be erased"
    for _ in range(4):
        txt = emu.screen_text()
        if "YES" in txt and "NO" in txt:
            emu.press(Button.A, hold=6, gap=14)
        else:
            break
    for _ in range(14):
        emu.press(Button.A, hold=4, gap=10)
    emu.tick(30)
    return emu.read_sram()


def make_base_save(rom_path: Path | str, *, seed: str = "ABCD") -> bytes:
    """Boot blank SRAM, finish randomized New Game with all defaults, and save in-game."""
    with Emulator(rom_path) as emu:
        advance_to_main_menu(emu, expect="NEW GAME")
        emu.press(Button.A, hold=6, gap=12)
        emu.wait_until(
            lambda e: "RANDOMIZER" in e.screen_text() and "START" in e.screen_text(),
            max_frames=300,
            poll=4,
            desc="RandoSettingsMenu",
        )
        emu.press(Button.START, hold=6, gap=12)
        emu.wait_until(
            lambda e: e.read_u8("wNamingScreenType") == NAME_SEED_SCREEN
            and "A B C" in e.screen_text(),
            max_frames=300,
            poll=4,
            desc="seed naming screen",
        )
        emu.tick(20)
        enter_seed(emu, seed)
        emu.press_until(
            Button.A,
            lambda e: e.read_u8("wRandoSaveFormat") != 0,
            max_presses=20,
            hold=6,
            gap=12,
            desc="wRandoSaveFormat set",
        )
        drive_oak_intro(emu)
        emu.tick(45)
        emu.check_map_header()
        return save_in_game(emu)


def boot_continue(emu: Emulator, sram: bytes) -> None:
    """Load SRAM into emu, press through CONTINUE into overworld, verify map header."""
    emu.write_sram(sram)
    advance_to_main_menu(emu, expect="CONTINUE")
    emu.press_until(
        Button.A,
        lambda e: e.in_game(),
        max_presses=80,
        hold=6,
        gap=10,
        desc="CONTINUE into overworld",
    )
    emu.tick(45)
    emu.check_map_header()


def map_file(map_const: str) -> str:
    """The map's file name, as data/maps/objects and scripts use it."""
    for path in (ROOT / "data/maps/headers").glob("*.asm"):
        m = re.search(r"map_header\s+(\w+),\s*(\w+),", path.read_text())
        if m and m.group(2) == map_const:
            return m.group(1)
    raise KeyError(map_const)


def settle(emu: Emulator) -> None:
    """Wait out any walk-in: the player stays put and nothing drives the pad."""
    last, still = None, 0
    for _ in range(60):
        emu.tick(30)
        here = emu.player_pos()
        idle = emu.read_u8("wSimulatedJoypadStatesIndex") == 0
        still = still + 1 if here == last and idle else 0
        last = here
        if still >= 3:
            return
    raise TimeoutError(f"player never settled on map 0x{emu.cur_map():02X}")


def place_sprites(emu: Emulator) -> None:
    """The save keeps each sprite's screen position for where the player
    was saved; collisions and trainers' sight use them. Recompute them for
    where the save was moved to, as the game would have them there."""
    y, x = emu.player_pos()
    data1, data2 = emu.syms.addr("wSpriteStateData1"), emu.syms.addr("wSpriteStateData2")
    for i in range(1, 16):
        if not emu.read_u8(data1 + 16 * i):  # no picture: no sprite
            continue
        map_y = emu.read_u8(data2 + 16 * i + 4) - 4
        map_x = emu.read_u8(data2 + 16 * i + 5) - 4
        emu.write_u8(data1 + 16 * i + 4, 60 + 16 * (map_y - y))  # the player's at (60, 64)
        emu.write_u8(data1 + 16 * i + 6, 64 + 16 * (map_x - x))


def stand_at(emu: Emulator, sram: bytes, map_name: str, x: int, y: int, *,
             setup=None, patch: dict | None = None) -> None:
    """Continue sram on map_name at (x, y): warp there, let any walk-in
    finish, run setup(emu), save, move the save to (x, y) with patch's
    fields too, and continue it. Reaches a tile without a route to it."""
    boot_continue(emu, sram)
    emu.write_u8("wRepelRemainingSteps", 200)
    emu.warp_to(map_id(map_name), warp_id=0)
    settle(emu)
    if setup is not None:
        setup(emu)
    # where the map view and block stand for (x, y), as a warp there sets them
    # (event_displacement in macros/coords.asm); tile collisions and signs use them
    width = emu.read_u8("wCurMapWidth")
    view = emu.syms.addr("wOverworldMap") + 7 + width + (width + 6) * (y >> 1) + (x >> 1)
    placed = patch_sram_main(emu.syms, save_in_game(emu), {
        "wYCoord": y, "wXCoord": x, "wYBlockCoord": y & 1, "wXBlockCoord": x & 1,
        "wCurrentTileBlockMapViewPointer": view.to_bytes(2, "little"), **(patch or {})})
    emu.cold_reload(placed)
    # boot_continue, with the sprites placed before any trainer looks
    advance_to_main_menu(emu, expect="CONTINUE")
    emu.press_until(Button.A, lambda e: e.in_game(), max_presses=80, hold=6, gap=10,
                    desc="CONTINUE into overworld")
    place_sprites(emu)
    emu.tick(45)
    emu.check_map_header()


def beat_map_trainers(emu: Emulator, map_const: str) -> None:
    """Mark every trainer in the map's trainer headers beaten."""
    script = (ROOT / f"scripts/{map_file(map_const)}.asm").read_text()
    for event in re.findall(r"^\s*trainer (EVENT_\w+)", script, re.M):
        emu.set_event(event_id(event))


def review_shot(emu: Emulator, name: str) -> None:
    """With EMUTEST_SHOTS set, save the screen as <dir>/<rom>/<name>.png for
    reviewing by eye."""
    out = os.environ.get("EMUTEST_SHOTS")
    if out:
        emu.screenshot(Path(out) / Path(emu.rom_path).stem / f"{name}.png")


def rando_species(rom_path: Path | str, category: str, name: str, seed: str = "ABCD") -> int:
    """The species seed gives category's (gift, static, ...) original name,
    as the randomizer harness works it out from the ROM."""
    import sys
    if str(ROOT / "tools") not in sys.path:
        sys.path.insert(0, str(ROOT / "tools"))
    from randotest.harness import category_lookup, load_symbols, primed
    syms = load_symbols(Path(rom_path).with_suffix(".sym"))
    cpu = primed(Path(rom_path).read_bytes(), syms, seed)
    return category_lookup(cpu, syms, category, species_id(name))


@lru_cache(maxsize=1)
def _mon_names() -> list[str]:
    text = (ROOT / "data/pokemon/names.asm").read_text()
    return re.findall(r'dname "([^"]*)"', text)


def mon_name(species: int) -> str:
    """A species' name as screen_text shows it."""
    return _mon_names()[species - 1]


class Watch:
    """Press buttons until something holds, noting whether the screen
    showed text on the way, and saving (review_shot) the first that did."""

    def __init__(self, emu: Emulator, text: str, shot: str):
        self.emu, self.text, self.shot, self.seen = emu, text, shot, False

    def look(self) -> None:
        if not self.seen and self.text in self.emu.screen_text():
            self.seen = True
            if os.environ.get("EMUTEST_SHOTS"):
                self.emu.tick(60)  # let the line finish printing; text waits for a button
            review_shot(self.emu, self.shot)

    def press_until(self, btn: Button, predicate, *, max_presses: int = 60, desc: str) -> None:
        for _ in range(max_presses):
            self.look()
            if predicate(self.emu):
                return
            self.emu.press(btn, hold=6, gap=12)
            self.look()
        assert predicate(self.emu), f"timed out waiting for {desc}"


def walk_steps(emu: Emulator, steps: int = 60) -> None:
    """Walk a square pattern matching romtest.c (3 steps per direction)."""
    dirs = (Button.UP, Button.RIGHT, Button.DOWN, Button.LEFT)
    for i in range(steps):
        emu.press(dirs[(i // 3) & 3], hold=20, gap=6)


def walk_to(
    emu: Emulator,
    target_x: int,
    target_y: int,
    *,
    y_first: bool = True,
    max_attempts: int = 60,
) -> None:
    """Walk tile-by-tile to (target_x, target_y) using live wXCoord/wYCoord."""
    axes = ("y", "x") if y_first else ("x", "y")
    for _ in range(max_attempts):
        # Wait for any in-progress step to finish before reading coords
        emu.tick(6)
        y, x = emu.player_pos()
        if x == target_x and y == target_y:
            return
        for axis in axes:
            if axis == "y" and y != target_y:
                btn = Button.DOWN if target_y > y else Button.UP
            elif axis == "x" and x != target_x:
                btn = Button.RIGHT if target_x > x else Button.LEFT
            else:
                continue
            # 10-frame hold (< 16-frame step duration) takes at most 1 tile per call
            emu.press(btn, hold=10, gap=14)
            break
    emu.tick(8)
    y, x = emu.player_pos()
    assert (x, y) == (target_x, target_y), (
        f"Failed to walk to ({target_x}, {target_y}); ended at ({x}, {y}) "
        f"on map 0x{emu.cur_map():02X}"
    )


def face(emu: Emulator, direction: Button, *, strict: bool = True) -> None:
    """Turn the player to face direction, toward something that blocks the
    way (or the press walks there); a press just after loading can go
    unseen, so press until the player faces it. With strict off, give up
    quietly: a trainer who has seen the player holds the pad."""
    text = (ROOT / "constants/sprite_data_constants.asm").read_text()
    facing = {name: int(v, 16) for name, v in re.findall(r"const SPRITE_FACING_(\w+)\s*;\s*\$([0-9A-F]+)", text)}
    want = facing[direction.name]
    for _ in range(5):
        emu.press(direction, hold=6, gap=10)
        if emu.read_u8("wSpritePlayerStateData1FacingDirection") == want:
            return
    if strict:
        raise AssertionError(f"player won't face {direction.name}")


# --- Direct WRAM state setup helpers (for reaching mid/late-game UI) ------

def set_bag_items(emu: Emulator, items: list[tuple[int, int]]) -> None:
    """Write (item_id, quantity) pairs directly into wNumBagItems / wBagItems."""
    cap = parse_asm_constants("constants/menu_constants.asm")["BAG_ITEM_CAPACITY"]
    assert len(items) <= cap, f"Bag holds at most {cap} item stacks"
    emu.write_u8("wNumBagItems", len(items))
    buf = bytearray()
    for iid, qty in items:
        buf.append(iid & 0xFF)
        buf.append(qty & 0xFF)
    buf.append(0xFF)
    emu.write_block("wBagItems", buf)


def read_bag_items(emu: Emulator) -> list[tuple[int, int]]:
    count = emu.read_u8("wNumBagItems")
    raw = emu.read_block("wBagItems", count * 2)
    return [(raw[i * 2], raw[i * 2 + 1]) for i in range(count)]


def set_money(emu: Emulator, amount: int) -> None:
    """Write 3-byte BCD money into wPlayerMoney (0..999999)."""
    digits = f"{amount:06d}"
    bcd = bytes(int(digits[i : i + 2], 16) for i in (0, 2, 4))
    emu.write_block("wPlayerMoney", bcd)


def read_money(emu: Emulator) -> int:
    raw = emu.read_block("wPlayerMoney", 3)
    return int("".join(f"{b:02X}" for b in raw))


def set_coins(emu: Emulator, amount: int) -> None:
    """Write 2-byte BCD coin count into wPlayerCoins (0..9999)."""
    digits = f"{amount:04d}"
    bcd = bytes(int(digits[i : i + 2], 16) for i in (0, 2))
    emu.write_block("wPlayerCoins", bcd)


def give_party_mon(emu: Emulator, species: int, level: int = 50) -> None:
    """Populate a clean 1-mon party in WRAM so battles/trades/SURF can run."""
    emu.write_u8("wPartyCount", 1)
    emu.write_block("wPartySpecies", bytes([species & 0xFF, 0xFF]))
    # wPartyMon1 is 44 bytes (PARTYMON_STRUCT_LENGTH = $2C).
    mon = bytearray(44)
    mon[0] = species & 0xFF
    mon[1] = 0x00
    mon[2] = 0xC8  # HP = 200
    mon[3] = level & 0xFF
    mon[8] = 0x21  # TACKLE
    mon[12] = 0x01  # OT ID
    mon[14] = 0x01  # Exp
    mon[29] = 35  # PP for move 1
    mon[33] = level & 0xFF
    mon[34] = 0x00
    mon[35] = 0xC8  # MaxHP = 200
    mon[36] = 0x00
    mon[37] = 0x64  # Atk = 100
    mon[38] = 0x00
    mon[39] = 0x64  # Def = 100
    mon[40] = 0x00
    mon[41] = 0x64  # Spd = 100
    mon[42] = 0x00
    mon[43] = 0x64  # Spc = 100
    emu.write_block("wPartyMons", mon)
    # Minimal OT name and nickname terminated with '@' ($50)
    name = bytes([0x91, 0x84, 0x83, 0x50] + [0x50] * 7)
    emu.write_block("wPartyMonOT", name)
    emu.write_block("wPartyMonNicks", name)
