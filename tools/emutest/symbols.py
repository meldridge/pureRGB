"""RGBDS .sym loader and reverse symbolizer for tools/emutest."""

from __future__ import annotations

import bisect
from pathlib import Path


class SymbolTable:
    """Loads an RGBDS .sym file for forward lookup and reverse symbolization."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        if not self.path.is_file():
            raise FileNotFoundError(f"Symbol file not found: {self.path}")
        self._by_name: dict[str, tuple[int, int]] = {}
        self._by_bank: dict[int, list[tuple[int, str]]] = {}
        self._bank_addrs: dict[int, list[int]] = {}
        self._load()

    def _load(self) -> None:
        with self.path.open("r", encoding="utf-8") as fh:
            for raw in fh:
                line = raw.split(";", 1)[0].strip()
                if not line:
                    continue
                parts = line.split(None, 1)
                if len(parts) != 2 or ":" not in parts[0]:
                    continue
                bank_s, addr_s = parts[0].split(":", 1)
                try:
                    bank = int(bank_s, 16)
                    addr = int(addr_s, 16)
                except ValueError:
                    continue
                name = parts[1].strip()
                self._by_name[name] = (bank, addr)
                self._by_bank.setdefault(bank, []).append((addr, name))

        for bank, entries in self._by_bank.items():
            entries.sort(key=lambda item: item[0])
            self._bank_addrs[bank] = [addr for addr, _ in entries]

    def __contains__(self, name: str) -> bool:
        return name in self._by_name

    def loc(self, name: str) -> tuple[int, int]:
        try:
            return self._by_name[name]
        except KeyError:
            raise KeyError(
                f"Required symbol {name!r} not found in {self.path}"
            ) from None

    def addr(self, name: str) -> int:
        return self.loc(name)[1]

    def bank(self, name: str) -> int:
        return self.loc(name)[0]

    @staticmethod
    def _region(addr: int) -> int:
        if addr < 0x4000:
            return 0  # ROM0
        if addr < 0x8000:
            return 1  # ROMX
        if addr < 0xA000:
            return 2  # VRAM
        if addr < 0xC000:
            return 3  # SRAM
        if addr < 0xD000:
            return 4  # WRAM0
        if addr < 0xE000:
            return 5  # WRAMX
        if addr >= 0xFF80:
            return 6  # HRAM
        return 7  # Echo / OAM / IO

    def symbolize(self, bank: int, addr: int) -> tuple[str | None, int]:
        """Return (nearest_preceding_symbol, offset) within the same memory region."""
        region = self._region(addr)
        if region == 0:
            candidate_banks = (0,)
        elif region == 1:
            candidate_banks = (bank,)
        elif region == 5:
            candidate_banks = (1, 0)
        else:
            candidate_banks = (0,)

        for lookup_bank in candidate_banks:
            addrs = self._bank_addrs.get(lookup_bank)
            if not addrs:
                continue
            idx = bisect.bisect_right(addrs, addr)
            if idx == 0:
                continue
            sym_addr, sym_name = self._by_bank[lookup_bank][idx - 1]
            if self._region(sym_addr) == region:
                return (sym_name, addr - sym_addr)
        return (None, 0)

    def format_loc(self, bank: int, addr: int) -> str:
        name, offset = self.symbolize(bank, addr)
        if name and offset:
            return f"{bank:02X}:{addr:04X}  {name}+{offset}"
        if name:
            return f"{bank:02X}:{addr:04X}  {name}"
        return f"{bank:02X}:{addr:04X}"


def rom_read_u8(rom: bytes, bank: int, addr: int) -> int:
    offset = bank * 0x4000 + (addr - 0x4000 if addr >= 0x4000 else addr)
    if 0 <= offset < len(rom):
        return rom[offset]
    return 0xFF


def rom_read_u16(rom: bytes, bank: int, addr: int) -> int:
    return rom_read_u8(rom, bank, addr) | (rom_read_u8(rom, bank, addr + 1) << 8)
