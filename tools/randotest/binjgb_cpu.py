"""binjgb-backed drop-in replacements for Cpu and BankedCpu in tools/randotest/harness.py."""

from __future__ import annotations

import ctypes
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ROMTEST_DIR = ROOT / "tools" / "romtest"

Z, N, H, C = 0x80, 0x40, 0x20, 0x10

EMU_RT_SENTINEL = 0
EMU_RT_BREAKPOINT = 1
EMU_RT_LIMIT = 2
EMU_RT_INVALID_OP = 3


class _CEmuRtRegs(ctypes.Structure):
    _fields_ = [
        ("a", ctypes.c_uint8),
        ("f", ctypes.c_uint8),
        ("b", ctypes.c_uint8),
        ("c", ctypes.c_uint8),
        ("d", ctypes.c_uint8),
        ("e", ctypes.c_uint8),
        ("h", ctypes.c_uint8),
        ("l", ctypes.c_uint8),
        ("sp", ctypes.c_uint16),
        ("pc", ctypes.c_uint16),
        ("rom_bank", ctypes.c_uint16),
        ("sram_bank", ctypes.c_uint8),
        ("sram_enabled", ctypes.c_uint8),
        ("steps", ctypes.c_uint64),
    ]


class _CEmuRtBreak(ctypes.Structure):
    _fields_ = [
        ("bank", ctypes.c_uint16),
        ("addr", ctypes.c_uint16),
    ]


_LIB: ctypes.CDLL | None = None
_ROM_CACHE: dict[int, tuple[bytes, int]] = {}


def _load_lib() -> ctypes.CDLL:
    global _LIB
    if _LIB is not None:
        return _LIB
    ext = ".dylib" if sys.platform == "darwin" else ".so"
    path = ROMTEST_DIR / f"libromtest{ext}"
    if not path.is_file():
        raise FileNotFoundError(
            f"{path} not found. Build it with: tools/romtest/build.sh"
        )
    lib = ctypes.CDLL(str(path))

    lib.emu_rt_rom_new.argtypes = [ctypes.POINTER(ctypes.c_uint8), ctypes.c_size_t]
    lib.emu_rt_rom_new.restype = ctypes.c_void_p

    lib.emu_rt_rom_free.argtypes = [ctypes.c_void_p]
    lib.emu_rt_rom_free.restype = None

    lib.emu_rt_new.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_int]
    lib.emu_rt_new.restype = ctypes.c_void_p

    lib.emu_rt_free.argtypes = [ctypes.c_void_p]
    lib.emu_rt_free.restype = None

    lib.emu_rt_get_regs.argtypes = [ctypes.c_void_p, ctypes.POINTER(_CEmuRtRegs)]
    lib.emu_rt_get_regs.restype = None

    lib.emu_rt_set_regs.argtypes = [ctypes.c_void_p, ctypes.POINTER(_CEmuRtRegs)]
    lib.emu_rt_set_regs.restype = None

    lib.emu_rt_read_ram_u8.argtypes = [ctypes.c_void_p, ctypes.c_uint16]
    lib.emu_rt_read_ram_u8.restype = ctypes.c_uint8

    lib.emu_rt_write_ram_u8.argtypes = [ctypes.c_void_p, ctypes.c_uint16, ctypes.c_uint8]
    lib.emu_rt_write_ram_u8.restype = None

    lib.emu_rt_read_ram.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint16,
        ctypes.POINTER(ctypes.c_uint8),
        ctypes.c_size_t,
    ]
    lib.emu_rt_read_ram.restype = None

    lib.emu_rt_write_ram.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint16,
        ctypes.POINTER(ctypes.c_uint8),
        ctypes.c_size_t,
    ]
    lib.emu_rt_write_ram.restype = None

    lib.emu_rt_copy_ram.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
    lib.emu_rt_copy_ram.restype = None

    lib.emu_rt_find_ram_byte.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.c_uint32,
        ctypes.c_uint8,
    ]
    lib.emu_rt_find_ram_byte.restype = ctypes.c_int

    lib.emu_rt_read_sram_u8.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    lib.emu_rt_read_sram_u8.restype = ctypes.c_uint8

    lib.emu_rt_write_sram_u8.argtypes = [ctypes.c_void_p, ctypes.c_uint32, ctypes.c_uint8]
    lib.emu_rt_write_sram_u8.restype = None

    lib.emu_rt_read_sram.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint8),
        ctypes.c_size_t,
    ]
    lib.emu_rt_read_sram.restype = None

    lib.emu_rt_write_sram.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint32,
        ctypes.POINTER(ctypes.c_uint8),
        ctypes.c_size_t,
    ]
    lib.emu_rt_write_sram.restype = None

    lib.emu_rt_state_size.argtypes = []
    lib.emu_rt_state_size.restype = ctypes.c_size_t

    lib.emu_rt_save_state.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint8),
        ctypes.c_size_t,
    ]
    lib.emu_rt_save_state.restype = ctypes.c_int

    lib.emu_rt_load_state.argtypes = [
        ctypes.c_void_p,
        ctypes.POINTER(ctypes.c_uint8),
        ctypes.c_size_t,
    ]
    lib.emu_rt_load_state.restype = ctypes.c_int

    lib.emu_rt_step_one.argtypes = [ctypes.c_void_p]
    lib.emu_rt_step_one.restype = ctypes.c_int

    lib.emu_rt_run.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint16,
        ctypes.c_uint64,
        ctypes.POINTER(_CEmuRtBreak),
        ctypes.c_size_t,
        ctypes.POINTER(ctypes.c_int),
    ]
    lib.emu_rt_run.restype = ctypes.c_int

    _LIB = lib
    return lib


def _get_rom_handle(rom: bytes) -> int:
    key = id(rom)
    cached = _ROM_CACHE.get(key)
    if cached is not None and cached[0] is rom:
        return cached[1]
    lib = _load_lib()
    buf = (ctypes.c_uint8 * len(rom)).from_buffer_copy(rom)
    handle = lib.emu_rt_rom_new(buf, len(rom))
    if not handle:
        raise RuntimeError("emu_rt_rom_new failed")
    _ROM_CACHE[key] = (rom, handle)
    return handle


class _RamView:
    """bytearray-like view over binjgb's $0000-$FFFF RAM space ($8000+ live)."""

    __slots__ = ("_lib", "_rt")

    def __init__(self, lib: ctypes.CDLL, rt: int):
        self._lib = lib
        self._rt = rt

    def __len__(self) -> int:
        return 0x10000

    def __getitem__(self, key):
        if isinstance(key, slice):
            start, stop, step = key.indices(0x10000)
            if step == 1:
                n = max(0, stop - start)
                if n == 0:
                    return bytearray()
                buf = (ctypes.c_uint8 * n)()
                self._lib.emu_rt_read_ram(self._rt, start, buf, n)
                return bytearray(buf)
            return bytearray(self[i] for i in range(start, stop, step))
        return int(self._lib.emu_rt_read_ram_u8(self._rt, key & 0xFFFF))

    def __setitem__(self, key, value) -> None:
        if isinstance(key, slice):
            start, stop, step = key.indices(0x10000)
            if step == 1 and start == 0 and stop == 0x10000 and isinstance(value, _RamView):
                self._lib.emu_rt_copy_ram(self._rt, value._rt)
                return
            data = bytes(value)
            if step == 1:
                if len(data) != max(0, stop - start):
                    raise ValueError("cannot resize fixed RAM view")
                if not data:
                    return
                if start == 0 and stop == 0x10000:
                    # Only $8000+ is writable RAM; skip $0000-$7FFF
                    sub = data[0x8000:]
                    arr = (ctypes.c_uint8 * len(sub)).from_buffer_copy(sub)
                    self._lib.emu_rt_write_ram(self._rt, 0x8000, arr, len(sub))
                else:
                    arr = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
                    self._lib.emu_rt_write_ram(self._rt, start, arr, len(data))
                return
            idxs = range(start, stop, step)
            if len(data) != len(idxs):
                raise ValueError("slice length mismatch")
            for idx, b in zip(idxs, data):
                self._lib.emu_rt_write_ram_u8(self._rt, idx & 0xFFFF, b)
            return
        self._lib.emu_rt_write_ram_u8(self._rt, key & 0xFFFF, int(value) & 0xFF)

    def index(self, val: int, start: int = 0, stop: int = 0x10000) -> int:
        pos = int(self._lib.emu_rt_find_ram_byte(self._rt, start, stop, val & 0xFF))
        if pos < 0:
            raise ValueError(f"byte {val!r} not found in RAM[{start}:{stop}]")
        return pos

    def __bytes__(self) -> bytes:
        return bytes(self[0:0x10000])

    def __iter__(self):
        return iter(self[0:0x10000])


class _SramView:
    """bytearray-like view over binjgb's 32 KiB cartridge SRAM (4 x 8 KiB banks)."""

    __slots__ = ("_lib", "_rt")

    def __init__(self, lib: ctypes.CDLL, rt: int):
        self._lib = lib
        self._rt = rt

    def __len__(self) -> int:
        return 0x8000

    def __getitem__(self, key):
        if isinstance(key, slice):
            start, stop, step = key.indices(0x8000)
            if step == 1:
                n = max(0, stop - start)
                if n == 0:
                    return bytearray()
                buf = (ctypes.c_uint8 * n)()
                self._lib.emu_rt_read_sram(self._rt, start, buf, n)
                return bytearray(buf)
            return bytearray(self[i] for i in range(start, stop, step))
        return int(self._lib.emu_rt_read_sram_u8(self._rt, key))

    def __setitem__(self, key, value) -> None:
        if isinstance(key, slice):
            start, stop, step = key.indices(0x8000)
            data = bytes(value)
            if step == 1:
                if len(data) != max(0, stop - start):
                    raise ValueError("cannot resize fixed SRAM view")
                if data:
                    arr = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
                    self._lib.emu_rt_write_sram(self._rt, start, arr, len(data))
                return
            idxs = range(start, stop, step)
            if len(data) != len(idxs):
                raise ValueError("slice length mismatch")
            for idx, b in zip(idxs, data):
                self._lib.emu_rt_write_sram_u8(self._rt, idx, b)
            return
        self._lib.emu_rt_write_sram_u8(self._rt, key, int(value) & 0xFF)

    def __bytes__(self) -> bytes:
        return bytes(self[0:0x8000])

    def __iter__(self):
        return iter(self[0:0x8000])


class BinjgbCpu:
    """Drop-in binjgb-backed replacement for harness.Cpu."""

    _flat_sram = True

    def __init__(self, rom: bytes, bank: int):
        self.rom = rom
        self._lib = _load_lib()
        rom_handle = _get_rom_handle(rom)
        self._rt = self._lib.emu_rt_new(rom_handle, bank & 0xFFFF, int(self._flat_sram))
        if not self._rt:
            raise RuntimeError("emu_rt_new failed")
        self._regs_buf = _CEmuRtRegs()
        self.ram = _RamView(self._lib, self._rt)
        self.bank = bank
        self.a = self.b = self.c = self.d = self.e = self.h = self.l = 0
        self.f = 0
        self.sp = 0xDFFF
        self.pc = 0
        self.steps = 0
        self.sram_bank = 0
        self.sram_enabled = bool(self._flat_sram)

    def __del__(self) -> None:
        rt = getattr(self, "_rt", None)
        lib = getattr(self, "_lib", None)
        if rt and lib:
            self._rt = None
            try:
                lib.emu_rt_free(rt)
            except Exception:
                pass

    def _push_regs(self) -> None:
        r = self._regs_buf
        r.a = self.a & 0xFF
        r.f = self.f & 0xF0
        r.b = self.b & 0xFF
        r.c = self.c & 0xFF
        r.d = self.d & 0xFF
        r.e = self.e & 0xFF
        r.h = self.h & 0xFF
        r.l = self.l & 0xFF
        r.sp = self.sp & 0xFFFF
        r.pc = self.pc & 0xFFFF
        r.rom_bank = (self.bank & 0x7F) or 1
        r.sram_bank = self.sram_bank & 0x03
        r.sram_enabled = 1 if self.sram_enabled else 0
        r.steps = self.steps
        self._lib.emu_rt_set_regs(self._rt, ctypes.byref(r))

    def _pull_regs(self) -> None:
        r = self._regs_buf
        self._lib.emu_rt_get_regs(self._rt, ctypes.byref(r))
        self.a = int(r.a)
        self.f = int(r.f)
        self.b = int(r.b)
        self.c = int(r.c)
        self.d = int(r.d)
        self.e = int(r.e)
        self.h = int(r.h)
        self.l = int(r.l)
        self.sp = int(r.sp)
        self.pc = int(r.pc)
        self.bank = int(r.rom_bank)
        self.sram_bank = int(r.sram_bank)
        self.sram_enabled = bool(r.sram_enabled)
        self.steps = int(r.steps)

    # memory -------------------------------------------------------------
    def rd(self, addr: int) -> int:
        addr &= 0xFFFF
        if addr < 0x4000:
            return self.rom[addr]
        if addr < 0x8000:
            bank = (self.bank & 0x7F) or 1
            return self.rom[bank * 0x4000 + (addr - 0x4000)]
        return int(self._lib.emu_rt_read_ram_u8(self._rt, addr))

    def wr(self, addr: int, val: int) -> None:
        addr &= 0xFFFF
        if 0x2000 <= addr < 0x4000:
            self.bank = (val & 0x7F) or 1
            return
        if addr < 0x8000:
            return
        self._lib.emu_rt_write_ram_u8(self._rt, addr, val & 0xFF)

    def rd16(self, addr: int) -> int:
        return self.rd(addr) | (self.rd(addr + 1) << 8)

    # register pairs & flags ---------------------------------------------
    def get_bc(self) -> int: return (self.b << 8) | self.c
    def get_de(self) -> int: return (self.d << 8) | self.e
    def get_hl(self) -> int: return (self.h << 8) | self.l
    def set_bc(self, v: int) -> None: self.b, self.c = (v >> 8) & 0xFF, v & 0xFF
    def set_de(self, v: int) -> None: self.d, self.e = (v >> 8) & 0xFF, v & 0xFF
    def set_hl(self, v: int) -> None: self.h, self.l = (v >> 8) & 0xFF, v & 0xFF

    def flag(self, mask: int) -> bool:
        return bool(self.f & mask)

    def setf(self, z=None, n=None, h=None, c=None) -> None:
        for mask, val in ((Z, z), (N, n), (H, h), (C, c)):
            if val is None:
                continue
            self.f = (self.f | mask) if val else (self.f & ~mask & 0xFF)

    def push(self, v: int) -> None:
        self.sp = (self.sp - 2) & 0xFFFF
        self.wr(self.sp, v & 0xFF)
        self.wr(self.sp + 1, (v >> 8) & 0xFF)

    def pop(self) -> int:
        v = self.rd16(self.sp)
        self.sp = (self.sp + 2) & 0xFFFF
        return v

    # execution ----------------------------------------------------------
    def step(self) -> None:
        self._push_regs()
        rc = self._lib.emu_rt_step_one(self._rt)
        self._pull_regs()
        if rc == EMU_RT_INVALID_OP:
            raise RuntimeError(f"invalid opcode at {self.bank:02X}:{self.pc:04X}")

    def run_until(
        self,
        sentinel: int = 0xF000,
        limit: int = 5_000_000,
        breakpoints: list[tuple[int, int]] | None = None,
    ) -> tuple[int, int]:
        """Run in native C until sentinel, breakpoint, or limit. Returns (reason, bp_idx)."""
        self._push_regs()
        bp_idx = ctypes.c_int(-1)
        if breakpoints:
            arr = (_CEmuRtBreak * len(breakpoints))(
                *(_CEmuRtBreak(bank=b & 0xFFFF, addr=a & 0xFFFF) for b, a in breakpoints)
            )
            rc = self._lib.emu_rt_run(
                self._rt, sentinel & 0xFFFF, limit, arr, len(breakpoints), ctypes.byref(bp_idx)
            )
        else:
            rc = self._lib.emu_rt_run(
                self._rt, sentinel & 0xFFFF, limit, None, 0, ctypes.byref(bp_idx)
            )
        self._pull_regs()
        if rc == EMU_RT_INVALID_OP:
            raise RuntimeError(f"invalid opcode at {self.bank:02X}:{self.pc:04X}")
        if rc == EMU_RT_LIMIT:
            raise RuntimeError("execution did not terminate")
        return int(rc), int(bp_idx.value)

    def run(self, entry: int, limit: int = 5_000_000) -> None:
        SENTINEL = 0xF000
        self.pc = entry & 0xFFFF
        self.push(SENTINEL)
        self.run_until(sentinel=SENTINEL, limit=limit)

    def save_state(self) -> bytes:
        self._push_regs()
        sz = int(self._lib.emu_rt_state_size())
        buf = (ctypes.c_uint8 * sz)()
        if self._lib.emu_rt_save_state(self._rt, buf, sz) != 0:
            raise RuntimeError("emu_rt_save_state failed")
        return bytes(buf)

    def load_state(self, data: bytes) -> None:
        arr = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
        if self._lib.emu_rt_load_state(self._rt, arr, len(data)) != 0:
            raise RuntimeError("emu_rt_load_state failed")
        self._pull_regs()


class BinjgbBankedCpu(BinjgbCpu):
    """Drop-in binjgb-backed replacement for harness.BankedCpu (MBC3 4-bank SRAM)."""

    _flat_sram = False

    def __init__(self, rom: bytes, bank: int):
        super().__init__(rom, bank)
        self.sram = _SramView(self._lib, self._rt)
        self.sram_bank = 0
        self.sram_enabled = False

    def rd(self, addr: int) -> int:
        addr &= 0xFFFF
        if 0xA000 <= addr < 0xC000:
            if not self.sram_enabled:
                return 0xFF
            return int(
                self._lib.emu_rt_read_sram_u8(
                    self._rt, self.sram_bank * 0x2000 + (addr - 0xA000)
                )
            )
        return super().rd(addr)

    def wr(self, addr: int, val: int) -> None:
        addr &= 0xFFFF
        if addr < 0x2000:
            self.sram_enabled = (val & 0xF) == 0xA
        elif 0x4000 <= addr < 0x6000:
            assert 0 <= val < 4, "RTC registers are outside this interpreter"
            self.sram_bank = val
        elif 0xA000 <= addr < 0xC000:
            if self.sram_enabled:
                self._lib.emu_rt_write_sram_u8(
                    self._rt, self.sram_bank * 0x2000 + (addr - 0xA000), val & 0xFF
                )
        else:
            super().wr(addr, val)

    def call(self, syms, name: str) -> None:
        self.bank, entry = syms[name]
        self.ram[syms["hLoadedROMBank"][1]] = self.bank
        self.steps = 0
        self.run(entry)
