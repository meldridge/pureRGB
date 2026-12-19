#!/usr/bin/env python3
"""Report the free space the randomizer can grow into, from a build's .map.

Lists the free bytes in ROM0, in the ROM bank holding the randomizer's code
(the bank of RandoEnabled) and in the SRAM bank holding its scratch (the bank
of sRandoCacheKey), with the space the randomizer's SRAM takes. Give two
builds to compare them.

Usage: tools/rom_space.py pokered.gbc [other.gbc]
"""
import re
import sys
from pathlib import Path


def symbol(sym_path, name):
    for line in sym_path.read_text().splitlines():
        parts = line.split()
        if len(parts) == 2 and parts[1] == name:
            bank, addr = parts[0].split(":")
            return int(bank, 16), int(addr, 16)
    raise SystemExit(f"{sym_path}: no symbol {name}")


def free_bytes(map_text, header):
    """TOTAL EMPTY of the bank whose heading is header, such as 'ROM0 bank #0'."""
    m = re.search(rf"^{re.escape(header)}:\n(.*?)^\tTOTAL EMPTY: \$([0-9a-f]+) bytes",
                  map_text, re.M | re.S)
    if not m:
        raise SystemExit(f"no {header} in the map")
    return int(m.group(2), 16)


def report(rom_path):
    map_text = rom_path.with_suffix(".map").read_text()
    sym = rom_path.with_suffix(".sym")
    code_bank, _ = symbol(sym, "RandoEnabled")
    sram_bank, first = symbol(sym, "sRandoCacheKey")
    try:
        _, end = symbol(sym, "sRandoScratchEnd")
    except SystemExit:  # R3 builds: sRandoKeptPP, four bytes, came last
        end = symbol(sym, "sRandoKeptPP")[1] + 4
    return {
        "ROM size": rom_path.stat().st_size,
        "ROM0 free": free_bytes(map_text, "ROM0 bank #0"),
        f"ROM bank ${code_bank:02X} free (randomizer code)":
            free_bytes(map_text, f"ROMX bank #{code_bank}"),
        f"SRAM bank {sram_bank} free": free_bytes(map_text, f"SRAM bank #{sram_bank}"),
        "randomizer SRAM scratch": end - first,
    }


def main():
    paths = [Path(p) for p in sys.argv[1:]] or [Path("pokered.gbc")]
    reports = [report(p) for p in paths]
    for name in reports[0]:
        values = [r.get(name) for r in reports]
        cells = "  ".join(f"{v:>8}" if v is not None else f"{'-':>8}" for v in values)
        delta = f"  ({values[-1] - values[0]:+d})" if len(values) > 1 and None not in values else ""
        print(f"{name:<38}{cells}{delta}")


if __name__ == "__main__":
    main()
