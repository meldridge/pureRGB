"""ctypes wrapper around tools/romtest/libromtest.{so,dylib}."""

from __future__ import annotations

import ctypes
import sys
from dataclasses import dataclass
from enum import IntEnum, IntFlag
from pathlib import Path
from typing import Callable

from .symbols import SymbolTable, rom_read_u8, rom_read_u16
from .text import SCREEN_COLS, SCREEN_ROWS, decode_text, decode_tilemap, tilemap_text

ROOT = Path(__file__).resolve().parents[2]
ROMTEST_DIR = ROOT / "tools" / "romtest"


class StepStatus(IntEnum):
    OK = 0
    INVALID_OPCODE = 1
    LOCKUP = 2


class Button(IntFlag):
    NONE = 0x00
    A = 0x01
    B = 0x02
    SELECT = 0x04
    START = 0x08
    RIGHT = 0x10
    LEFT = 0x20
    UP = 0x40
    DOWN = 0x80


class _CEmuRegs(ctypes.Structure):
    _fields_ = [
        ("a", ctypes.c_uint8),
        ("f", ctypes.c_uint8),
        ("b", ctypes.c_uint8),
        ("c", ctypes.c_uint8),
        ("d", ctypes.c_uint8),
        ("e", ctypes.c_uint8),
        ("h", ctypes.c_uint8),
        ("l", ctypes.c_uint8),
        ("bank", ctypes.c_uint8),
        ("_pad", ctypes.c_uint8),
        ("sp", ctypes.c_uint16),
        ("pc", ctypes.c_uint16),
        ("ticks", ctypes.c_uint64),
    ]


class _CEmuTraceEntry(ctypes.Structure):
    _fields_ = [
        ("pc", ctypes.c_uint16),
        ("sp", ctypes.c_uint16),
        ("bank", ctypes.c_uint8),
        ("_pad", ctypes.c_uint8 * 3),
    ]


class _CEmuWatchHit(ctypes.Structure):
    _fields_ = [
        ("ticks", ctypes.c_uint64),
        ("old_val", ctypes.c_uint32),
        ("new_val", ctypes.c_uint32),
        ("pc", ctypes.c_uint16),
        ("addr", ctypes.c_uint16),
        ("bank", ctypes.c_uint8),
        ("_pad", ctypes.c_uint8 * 3),
    ]


@dataclass(frozen=True)
class Regs:
    a: int
    f: int
    b: int
    c: int
    d: int
    e: int
    h: int
    l: int
    bank: int
    sp: int
    pc: int
    ticks: int

    @property
    def af(self) -> int:
        return (self.a << 8) | self.f

    @property
    def bc(self) -> int:
        return (self.b << 8) | self.c

    @property
    def de(self) -> int:
        return (self.d << 8) | self.e

    @property
    def hl(self) -> int:
        return (self.h << 8) | self.l


@dataclass(frozen=True)
class WatchHit:
    ticks: int
    addr: int
    old_val: int
    new_val: int
    bank: int
    pc: int


class EmuError(RuntimeError):
    """Base error for emulator faults."""

    def __init__(
        self,
        message: str,
        *,
        status: int | None = None,
        ticks: int | None = None,
        regs: Regs | None = None,
    ):
        super().__init__(message)
        self.status = status
        self.ticks = ticks
        self.regs = regs


class InvalidOpcodeError(EmuError):
    """Raised when the CPU executes an invalid LR35902 opcode."""


class LockupError(EmuError):
    """Raised when the CPU is frozen (VBlank lockup or spinlock)."""


class StaleMapHeaderError(EmuError):
    """Raised when WRAM map header pointers disagree with the loaded ROM."""


_LIB_CACHE: ctypes.CDLL | None = None
_FAILURE_ARTIFACT_TARGET: tuple[Path, str] | None = None


def set_failure_artifact_target(out_dir: Path | str | None, stem: str = "") -> None:
    """When set, Emulator.__exit__ dumps PNG + state/trace on any unhandled exception."""
    global _FAILURE_ARTIFACT_TARGET
    _FAILURE_ARTIFACT_TARGET = (Path(out_dir), stem) if out_dir is not None else None


def _default_lib_path() -> Path:
    ext = ".dylib" if sys.platform == "darwin" else ".so"
    return ROMTEST_DIR / f"libromtest{ext}"


def _load_library(lib_path: Path | None = None) -> ctypes.CDLL:
    global _LIB_CACHE
    if lib_path is None and _LIB_CACHE is not None:
        return _LIB_CACHE

    path = Path(lib_path) if lib_path is not None else _default_lib_path()
    if not path.is_file():
        raise FileNotFoundError(
            f"{path} not found. Build it with: tools/romtest/build.sh"
        )

    lib = ctypes.CDLL(str(path))

    lib.emu_new.argtypes = [ctypes.c_char_p]
    lib.emu_new.restype = ctypes.c_void_p

    lib.emu_free.argtypes = [ctypes.c_void_p]
    lib.emu_free.restype = None

    lib.emu_sram_size.argtypes = [ctypes.c_void_p]
    lib.emu_sram_size.restype = ctypes.c_size_t

    lib.emu_load_sram.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.emu_load_sram.restype = ctypes.c_int

    lib.emu_save_sram.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.emu_save_sram.restype = ctypes.c_int

    lib.emu_read_sram.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint8),
        ctypes.c_size_t,
    ]
    lib.emu_read_sram.restype = ctypes.c_int

    lib.emu_write_sram.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint8),
        ctypes.c_size_t,
    ]
    lib.emu_write_sram.restype = ctypes.c_int

    lib.emu_set_buttons.argtypes = [ctypes.c_void_p, ctypes.c_uint8]
    lib.emu_set_buttons.restype = None

    lib.emu_set_lockup_frames.argtypes = [ctypes.c_void_p, ctypes.c_int]
    lib.emu_set_lockup_frames.restype = None

    lib.emu_get_ticks.argtypes = [ctypes.c_void_p]
    lib.emu_get_ticks.restype = ctypes.c_uint64

    lib.emu_get_ppu_frame.argtypes = [ctypes.c_void_p]
    lib.emu_get_ppu_frame.restype = ctypes.c_uint32

    lib.emu_step_frames.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(ctypes.c_uint64),
    ]
    lib.emu_step_frames.restype = ctypes.c_int

    lib.emu_read_u8.argtypes = [ctypes.c_void_p, ctypes.c_uint16]
    lib.emu_read_u8.restype = ctypes.c_uint8

    lib.emu_write_u8.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint8]
    lib.emu_write_u8.restype = None

    lib.emu_read_block.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint16,
        ctypes.POINTER(ctypes.c_uint8),
        ctypes.c_size_t,
    ]
    lib.emu_read_block.restype = None

    lib.emu_write_block.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint16,
        ctypes.POINTER(ctypes.c_uint8),
        ctypes.c_size_t,
    ]
    lib.emu_write_block.restype = None

    lib.emu_get_rom_bank.argtypes = [ctypes.c_void_p, ctypes.c_uint16]
    lib.emu_get_rom_bank.restype = ctypes.c_int

    lib.emu_get_regs.argtypes = [ctypes.c_void_p, ctypes.POINTER(_CEmuRegs)]
    lib.emu_get_regs.restype = None

    lib.emu_save_png.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.emu_save_png.restype = ctypes.c_int

    lib.emu_set_watch.argtypes = [ctypes.c_void_p, ctypes.c_uint16]
    lib.emu_set_watch.restype = ctypes.c_int

    lib.emu_clear_watch.argtypes = [ctypes.c_void_p]
    lib.emu_clear_watch.restype = None

    lib.emu_get_watch_hits.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_CEmuWatchHit),
        ctypes.c_size_t,
    ]
    lib.emu_get_watch_hits.restype = ctypes.c_size_t

    lib.emu_enable_trace.argtypes = [ctypes.c_void_p, ctypes.c_uint64]
    lib.emu_enable_trace.restype = ctypes.c_int

    lib.emu_disable_trace.argtypes = [ctypes.c_void_p]
    lib.emu_disable_trace.restype = None

    lib.emu_get_trace_count.argtypes = [ctypes.c_void_p]
    lib.emu_get_trace_count.restype = ctypes.c_size_t

    lib.emu_read_trace.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(_CEmuTraceEntry),
        ctypes.c_size_t,
    ]
    lib.emu_read_trace.restype = ctypes.c_size_t

    lib.emu_dump_trace.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
    lib.emu_dump_trace.restype = ctypes.c_int

    if lib_path is None:
        _LIB_CACHE = lib
    return lib


class Emulator:
    """Headless Game Boy Color emulator driven through libromtest."""

    def __init__(
        self,
        rom_path: Path | str,
        *,
        sym_path: Path | str | None = None,
        sav_path: Path | str | None = None,
        lib_path: Path | str | None = None,
        lockup_frames: int = 150,
    ):
        self.rom_path = Path(rom_path)
        if not self.rom_path.is_file():
            raise FileNotFoundError(f"ROM not found: {self.rom_path}")
        self.sym_path = (
            Path(sym_path) if sym_path is not None else self.rom_path.with_suffix(".sym")
        )
        self.syms = SymbolTable(self.sym_path)
        self.rom_bytes = self.rom_path.read_bytes()
        self._lib = _load_library(Path(lib_path) if lib_path is not None else None)
        self._lockup_frames = lockup_frames
        self._ctx: int | None = None
        self.frames_run = 0
        self._open()
        if sav_path is not None:
            self.load_sram(sav_path)

    def _open(self) -> None:
        ctx = self._lib.emu_new(str(self.rom_path).encode("utf-8"))
        if not ctx:
            raise RuntimeError(f"emu_new failed for {self.rom_path}")
        self._ctx = ctx
        self._lib.emu_set_lockup_frames(self._ctx, self._lockup_frames)

    def _require_ctx(self) -> int:
        if self._ctx is None:
            raise RuntimeError("Emulator context is closed")
        return self._ctx

    def close(self) -> None:
        if self._ctx is not None:
            self._lib.emu_free(self._ctx)
            self._ctx = None

    def __enter__(self) -> Emulator:
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        if exc_type is not None and _FAILURE_ARTIFACT_TARGET is not None and self._ctx is not None:
            out_dir, stem = _FAILURE_ARTIFACT_TARGET
            try:
                self.dump_diagnostics(out_dir, stem)
            except Exception:
                pass
        self.close()

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def cold_reload(self, sram: bytes | None = None) -> None:
        """Power-cycle the emulator, preserving current SRAM (or loading given SRAM)."""
        saved = self.read_sram() if sram is None else sram
        self.close()
        self._open()
        if saved:
            self.write_sram(saved)

    # --- Symbol resolution & memory ---------------------------------------

    def resolve(self, addr_or_sym: int | str) -> int:
        if isinstance(addr_or_sym, str):
            return self.syms.addr(addr_or_sym)
        return addr_or_sym & 0xFFFF

    def read_u8(self, addr_or_sym: int | str) -> int:
        ctx = self._require_ctx()
        return int(self._lib.emu_read_u8(ctx, self.resolve(addr_or_sym)))

    def write_u8(self, addr_or_sym: int | str, val: int) -> None:
        ctx = self._require_ctx()
        self._lib.emu_write_u8(ctx, self.resolve(addr_or_sym), val & 0xFF)

    def read_u16(self, addr_or_sym: int | str) -> int:
        addr = self.resolve(addr_or_sym)
        return self.read_u8(addr) | (self.read_u8((addr + 1) & 0xFFFF) << 8)

    def write_u16(self, addr_or_sym: int | str, val: int) -> None:
        addr = self.resolve(addr_or_sym)
        self.write_u8(addr, val & 0xFF)
        self.write_u8((addr + 1) & 0xFFFF, (val >> 8) & 0xFF)

    def read_block(self, addr_or_sym: int | str, length: int) -> bytes:
        ctx = self._require_ctx()
        buf = (ctypes.c_uint8 * length)()
        self._lib.emu_read_block(ctx, self.resolve(addr_or_sym), buf, length)
        return bytes(buf)

    def write_block(self, addr_or_sym: int | str, data: bytes | bytearray) -> None:
        ctx = self._require_ctx()
        arr = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
        self._lib.emu_write_block(ctx, self.resolve(addr_or_sym), arr, len(data))

    def regs(self) -> Regs:
        ctx = self._require_ctx()
        raw = _CEmuRegs()
        self._lib.emu_get_regs(ctx, ctypes.byref(raw))
        return Regs(
            a=raw.a,
            f=raw.f,
            b=raw.b,
            c=raw.c,
            d=raw.d,
            e=raw.e,
            h=raw.h,
            l=raw.l,
            bank=raw.bank,
            sp=raw.sp,
            pc=raw.pc,
            ticks=raw.ticks,
        )

    @property
    def ticks(self) -> int:
        return int(self._lib.emu_get_ticks(self._require_ctx()))

    @property
    def ppu_frame(self) -> int:
        return int(self._lib.emu_get_ppu_frame(self._require_ctx()))

    # --- Cartridge SRAM ---------------------------------------------------

    def sram_size(self) -> int:
        return int(self._lib.emu_sram_size(self._require_ctx()))

    def load_sram(self, path: Path | str) -> None:
        rc = self._lib.emu_load_sram(self._require_ctx(), str(path).encode("utf-8"))
        if rc != 0:
            raise OSError(f"Failed to load SRAM from {path}")

    def save_sram(self, path: Path | str) -> None:
        rc = self._lib.emu_save_sram(self._require_ctx(), str(path).encode("utf-8"))
        if rc != 0:
            raise OSError(f"Failed to save SRAM to {path}")

    def read_sram(self) -> bytes:
        ctx = self._require_ctx()
        size = self.sram_size()
        if size == 0:
            return b""
        buf = (ctypes.c_uint8 * size)()
        copied = self._lib.emu_read_sram(ctx, buf, size)
        if copied < 0:
            raise RuntimeError("emu_read_sram failed")
        return bytes(buf[:copied])

    def write_sram(self, data: bytes | bytearray) -> None:
        ctx = self._require_ctx()
        arr = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
        rc = self._lib.emu_write_sram(ctx, arr, len(data))
        if rc != 0:
            raise ValueError(
                f"emu_write_sram failed (len={len(data)}, expected={self.sram_size()})"
            )

    # --- Execution & input ------------------------------------------------

    def set_buttons(self, mask: int | Button) -> None:
        self._lib.emu_set_buttons(self._require_ctx(), int(mask) & 0xFF)

    def set_lockup_frames(self, frames: int) -> None:
        self._lockup_frames = frames
        self._lib.emu_set_lockup_frames(self._require_ctx(), frames)

    def step_frames(self, n: int = 1, *, check: bool = True) -> tuple[StepStatus, int]:
        ctx = self._require_ctx()
        out_ticks = ctypes.c_uint64(0)
        rc = StepStatus(self._lib.emu_step_frames(ctx, n, ctypes.byref(out_ticks)))
        self.frames_run += n
        ticks = int(out_ticks.value)
        if check and rc != StepStatus.OK:
            r = self.regs()
            loc = self.syms.format_loc(r.bank, r.pc)
            if rc == StepStatus.INVALID_OPCODE:
                raise InvalidOpcodeError(
                    f"Invalid opcode at {loc} (tick {ticks})",
                    status=int(rc),
                    ticks=ticks,
                    regs=r,
                )
            raise LockupError(
                f"CPU lockup at {loc} (tick {ticks})",
                status=int(rc),
                ticks=ticks,
                regs=r,
            )
        return rc, ticks

    def tick(self, n: int = 1) -> int:
        _, ticks = self.step_frames(n, check=True)
        return ticks

    def press(self, btn: Button | int, hold: int = 6, gap: int = 10) -> None:
        self.set_buttons(btn)
        try:
            self.tick(hold)
        finally:
            self.set_buttons(Button.NONE)
        if gap > 0:
            self.tick(gap)

    def wait_until(
        self,
        predicate: Callable[[Emulator], object],
        max_frames: int = 600,
        poll: int = 1,
        desc: str = "condition",
    ) -> int:
        for elapsed in range(0, max_frames, poll):
            if predicate(self):
                return elapsed
            step = min(poll, max_frames - elapsed)
            self.tick(step)
        if predicate(self):
            return max_frames
        raise TimeoutError(
            f"Timed out after {max_frames} frames waiting for {desc} "
            f"(tick={self.ticks}, pc={self.syms.format_loc(self.regs().bank, self.regs().pc)})"
        )

    def press_until(
        self,
        btn: Button | int,
        predicate: Callable[[Emulator], object],
        *,
        max_presses: int = 200,
        hold: int = 6,
        gap: int = 10,
        desc: str = "condition",
    ) -> int:
        for count in range(max_presses):
            if predicate(self):
                return count
            self.press(btn, hold=hold, gap=gap)
        if predicate(self):
            return max_presses
        raise TimeoutError(
            f"Timed out after {max_presses} presses of {btn!r} waiting for {desc} "
            f"(tick={self.ticks}, pc={self.syms.format_loc(self.regs().bank, self.regs().pc)})"
        )

    # --- Pure RGB screen & state helpers (all .sym-resolved) --------------

    def read_tilemap(self) -> bytes:
        return self.read_block("wTileMap", SCREEN_COLS * SCREEN_ROWS)

    def screen_lines(self) -> list[str]:
        return decode_tilemap(self.read_tilemap())

    def screen_text(self) -> str:
        return tilemap_text(self.read_tilemap())

    def read_string(self, addr_or_sym: int | str, max_len: int) -> str:
        return decode_text(self.read_block(addr_or_sym, max_len))

    def in_game(self) -> bool:
        return bool(self.read_u8("wNewInGameFlags") & 1)

    def cur_map(self) -> int:
        return self.read_u8("wCurMap")

    def player_pos(self) -> tuple[int, int]:
        return (self.read_u8("wYCoord"), self.read_u8("wXCoord"))

    def _expected_map_header(self, map_id: int) -> tuple[int, int, int]:
        ptr_bank, ptr_addr = self.syms.loc("MapHeaderPointers")
        banks_bank, banks_addr = self.syms.loc("MapHeaderBanks")
        header_bank = rom_read_u8(self.rom_bytes, banks_bank, banks_addr + map_id)
        header_addr = rom_read_u16(self.rom_bytes, ptr_bank, ptr_addr + map_id * 2)
        return (
            rom_read_u16(self.rom_bytes, header_bank, header_addr + 3),
            rom_read_u16(self.rom_bytes, header_bank, header_addr + 5),
            rom_read_u16(self.rom_bytes, header_bank, header_addr + 7),
        )

    def warp_to(self, map_id: int, warp_id: int = 0, *, max_frames: int = 400) -> None:
        """Trigger an engine-native warp (WarpFound2 -> LoadMapData -> EnterMap)."""
        target = map_id & 0xFF
        want_data, want_text, want_script = self._expected_map_header(target)
        self.write_u8("hWarpDestinationMap", target)
        self.write_u8("wDestinationWarpID", warp_id & 0xFF)
        flags = self.read_u8("wStatusFlags3")
        self.write_u8("wStatusFlags3", flags | (1 << 3))  # BIT_WARP_FROM_CUR_SCRIPT
        self.wait_until(
            lambda e: e.cur_map() == target
            and not (e.read_u8("wStatusFlags3") & (1 << 3))
            and e.read_u16("wCurMapDataPtr") == want_data
            and e.read_u16("wCurMapTextPtr") == want_text
            and e.read_u16("wCurMapScriptPtr") == want_script,
            max_frames=max_frames,
            poll=4,
            desc=f"warp to map 0x{target:02X} warp {warp_id}",
        )
        self.tick(45)
        self.check_map_header()

    def get_event(self, event_id: int) -> bool:
        base = self.syms.addr("wEventFlags")
        byte = self.read_u8(base + (event_id >> 3))
        return bool(byte & (1 << (event_id & 7)))

    def set_event(self, event_id: int, value: bool = True) -> None:
        base = self.syms.addr("wEventFlags")
        addr = base + (event_id >> 3)
        byte = self.read_u8(addr)
        mask = 1 << (event_id & 7)
        self.write_u8(addr, (byte | mask) if value else (byte & ~mask))

    def check_map_header(self) -> None:
        """Verify WRAM map header pointers match the loaded ROM's header for wCurMap."""
        ptr_bank, ptr_addr = self.syms.loc("MapHeaderPointers")
        banks_bank, banks_addr = self.syms.loc("MapHeaderBanks")

        map_id = self.cur_map()
        header_bank = rom_read_u8(self.rom_bytes, banks_bank, banks_addr + map_id)
        header_addr = rom_read_u16(self.rom_bytes, ptr_bank, ptr_addr + map_id * 2)

        fields = (
            ("data", "wCurMapDataPtr", 3),
            ("text", "wCurMapTextPtr", 5),
            ("script", "wCurMapScriptPtr", 7),
        )
        mismatches: list[str] = []
        for label, wram_sym, offset in fields:
            live = self.read_u16(wram_sym)
            want = rom_read_u16(self.rom_bytes, header_bank, header_addr + offset)
            if live != want:
                mismatches.append(f"{label} ({wram_sym}): wram={live:04X} != rom={want:04X}")

        if mismatches:
            raise StaleMapHeaderError(
                f"Map {map_id:02X} has stale header pointer(s): " + "; ".join(mismatches),
                ticks=self.ticks,
                regs=self.regs(),
            )

    # --- Diagnostics ------------------------------------------------------

    def screenshot(self, path: Path | str) -> Path:
        out = Path(path)
        out.parent.mkdir(parents=True, exist_ok=True)
        rc = self._lib.emu_save_png(self._require_ctx(), str(out).encode("utf-8"))
        if rc != 0:
            raise OSError(f"emu_save_png failed for {out}")
        return out

    def set_watch(self, addr_or_sym: int | str) -> None:
        rc = self._lib.emu_set_watch(self._require_ctx(), self.resolve(addr_or_sym))
        if rc != 0:
            raise RuntimeError("emu_set_watch failed")

    def clear_watch(self) -> None:
        self._lib.emu_clear_watch(self._require_ctx())

    def watch_hits(self, max_hits: int = 4096) -> list[WatchHit]:
        ctx = self._require_ctx()
        total = int(self._lib.emu_get_watch_hits(ctx, None, 0))
        if total == 0:
            return []
        count = min(total, max_hits)
        arr = (_CEmuWatchHit * count)()
        got = int(self._lib.emu_get_watch_hits(ctx, arr, count))
        return [
            WatchHit(
                ticks=int(arr[i].ticks),
                addr=int(arr[i].addr),
                old_val=int(arr[i].old_val),
                new_val=int(arr[i].new_val),
                bank=int(arr[i].bank),
                pc=int(arr[i].pc),
            )
            for i in range(got)
        ]

    def enable_trace(self, from_tick: int = 0) -> None:
        rc = self._lib.emu_enable_trace(self._require_ctx(), from_tick)
        if rc != 0:
            raise RuntimeError("emu_enable_trace failed")

    def disable_trace(self) -> None:
        self._lib.emu_disable_trace(self._require_ctx())

    def read_trace(self, max_entries: int = 1 << 20) -> list[tuple[int, int, int]]:
        ctx = self._require_ctx()
        avail = int(self._lib.emu_get_trace_count(ctx))
        if avail == 0:
            return []
        count = min(avail, max_entries)
        arr = (_CEmuTraceEntry * count)()
        got = int(self._lib.emu_read_trace(ctx, arr, count))
        return [(int(arr[i].bank), int(arr[i].pc), int(arr[i].sp)) for i in range(got)]

    def format_trace(self, max_functions: int = 200) -> str:
        """Symbolized instruction trace, collapsed to one line per function entered."""
        entries = self.read_trace()
        if not entries:
            return "(no instruction trace captured)"
        lines: list[str] = []
        prev_sym: str | None = object()  # type: ignore[assignment]
        for bank, pc, _sp in entries:
            sym, _off = self.syms.symbolize(bank, pc)
            if sym == prev_sym:
                continue
            prev_sym = sym
            lines.append("  " + self.syms.format_loc(bank, pc))
        if len(lines) > max_functions:
            lines = lines[-max_functions:]
        return "\n".join(lines)

    def dump_state(self) -> str:
        r = self.regs()
        hbank = self.read_u8("hLoadedROMBank")
        lines = [
            f"tick={r.ticks} pc={self.syms.format_loc(r.bank, r.pc)}",
            f"af={r.af:04X} bc={r.bc:04X} de={r.de:04X} hl={r.hl:04X} sp={r.sp:04X} "
            f"rom_bank={r.bank:02X} hLoadedROMBank={hbank:02X}",
            f"ie={self.read_u8(0xFFFF):02X} if={self.read_u8(0xFF0F):02X} "
            f"lcdc={self.read_u8(0xFF40):02X} ly={self.read_u8(0xFF44):02X}",
            f"map={self.cur_map():02X} pos={self.player_pos()} "
            f"script_ptr={self.read_u16('wCurMapScriptPtr'):04X} "
            f"in_game={int(self.in_game())}",
            "stack (ROM return candidates):",
        ]
        for i in range(12):
            v = self.read_u16((r.sp + i * 2) & 0xFFFF)
            if v < 0x8000:
                lines.append("  " + self.syms.format_loc(hbank, v))
        return "\n".join(lines)

    def dump_diagnostics(self, out_dir: Path | str, stem: str) -> tuple[Path, Path]:
        """Write a PNG screenshot and a register + trace diagnostic report."""
        dest = Path(out_dir)
        dest.mkdir(parents=True, exist_ok=True)
        png_path = self.screenshot(dest / f"{stem}.png")
        report_path = dest / f"{stem}.txt"
        body = [
            self.dump_state(),
            "",
            "--- tilemap ---",
            self.screen_text(),
            "",
            "--- trace (one line per function entered) ---",
            self.format_trace(),
        ]
        report_path.write_text("\n".join(body) + "\n", encoding="utf-8")
        return png_path, report_path
