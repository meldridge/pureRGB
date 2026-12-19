"""Run the randomizer's routines out of a built ROM.

This interprets the LR35902 subset the randomizer routines use, executing
the assembled bytes straight from pokered.gbc. That means it tests the shipped code rather than a Python
restatement of the algorithm -- register handling bugs in the shuffle show up.
"""

import hashlib
import os
import re
import sys
from pathlib import Path
from generate_species_pool import parse_species_constants

ROOT = Path(__file__).resolve().parents[2]
Z, N, H, C = 0x80, 0x40, 0x20, 0x10


class Cpu:
    """Enough of a Game Boy CPU to run self-contained computational routines."""

    def __init__(self, rom, bank):
        self.rom = rom
        self.bank = bank
        self.ram = bytearray(0x10000)  # only $8000+ is meaningful
        self.a = self.b = self.c = self.d = self.e = self.h = self.l = 0
        self.f = 0
        self.sp = 0xDFFF
        self.pc = 0
        self.steps = 0

    # memory -------------------------------------------------------------
    def rd(self, addr):
        addr &= 0xFFFF
        if addr < 0x4000:
            return self.rom[addr]
        if addr < 0x8000:
            return self.rom[self.bank * 0x4000 + (addr - 0x4000)]
        return self.ram[addr]

    def wr(self, addr, val):
        addr &= 0xFFFF
        if 0x2000 <= addr < 0x4000:
            # rom bank select, so calls that switch banks land in the right code
            self.bank = (val & 0x7F) or 1
            return
        if addr < 0x8000:
            return  # other MBC registers (rRAMG/rBMODE/rRAMB) -- no effect here
        self.ram[addr] = val & 0xFF

    def rd16(self, addr):
        return self.rd(addr) | (self.rd(addr + 1) << 8)

    # register pairs -----------------------------------------------------
    def get_bc(self): return (self.b << 8) | self.c
    def get_de(self): return (self.d << 8) | self.e
    def get_hl(self): return (self.h << 8) | self.l
    def set_bc(self, v): self.b, self.c = (v >> 8) & 0xFF, v & 0xFF
    def set_de(self, v): self.d, self.e = (v >> 8) & 0xFF, v & 0xFF
    def set_hl(self, v): self.h, self.l = (v >> 8) & 0xFF, v & 0xFF

    def flag(self, mask): return bool(self.f & mask)

    def setf(self, z=None, n=None, h=None, c=None):
        for mask, val in ((Z, z), (N, n), (H, h), (C, c)):
            if val is None:
                continue
            self.f = (self.f | mask) if val else (self.f & ~mask & 0xFF)

    # alu ----------------------------------------------------------------
    def alu(self, op, val):
        a = self.a
        if op == 0:    # add
            r = a + val
            self.setf(r & 0xFF == 0, False, (a & 0xF) + (val & 0xF) > 0xF, r > 0xFF)
            self.a = r & 0xFF
        elif op == 1:  # adc
            cy = 1 if self.flag(C) else 0
            r = a + val + cy
            self.setf(r & 0xFF == 0, False, (a & 0xF) + (val & 0xF) + cy > 0xF, r > 0xFF)
            self.a = r & 0xFF
        elif op == 2:  # sub
            r = a - val
            self.setf(r & 0xFF == 0, True, (a & 0xF) < (val & 0xF), r < 0)
            self.a = r & 0xFF
        elif op == 3:  # sbc
            cy = 1 if self.flag(C) else 0
            r = a - val - cy
            self.setf(r & 0xFF == 0, True, (a & 0xF) < (val & 0xF) + cy, r < 0)
            self.a = r & 0xFF
        elif op == 4:  # and
            self.a = a & val
            self.setf(self.a == 0, False, True, False)
        elif op == 5:  # xor
            self.a = a ^ val
            self.setf(self.a == 0, False, False, False)
        elif op == 6:  # or
            self.a = a | val
            self.setf(self.a == 0, False, False, False)
        elif op == 7:  # cp
            r = a - val
            self.setf(r & 0xFF == 0, True, (a & 0xF) < (val & 0xF), r < 0)

    def inc8(self, v):
        r = (v + 1) & 0xFF
        self.setf(r == 0, False, (v & 0xF) == 0xF)
        return r

    def dec8(self, v):
        r = (v - 1) & 0xFF
        self.setf(r == 0, True, (v & 0xF) == 0)
        return r

    # register file access by opcode index -------------------------------
    def get_r(self, i):
        return [self.b, self.c, self.d, self.e, self.h, self.l,
                self.rd(self.get_hl()), self.a][i]

    def set_r(self, i, v):
        v &= 0xFF
        if i == 0: self.b = v
        elif i == 1: self.c = v
        elif i == 2: self.d = v
        elif i == 3: self.e = v
        elif i == 4: self.h = v
        elif i == 5: self.l = v
        elif i == 6: self.wr(self.get_hl(), v)
        else: self.a = v

    def cond(self, i):
        return [not self.flag(Z), self.flag(Z), not self.flag(C), self.flag(C)][i]

    def push(self, v):
        self.sp = (self.sp - 2) & 0xFFFF
        self.wr(self.sp, v & 0xFF)
        self.wr(self.sp + 1, (v >> 8) & 0xFF)

    def pop(self):
        v = self.rd16(self.sp)
        self.sp = (self.sp + 2) & 0xFFFF
        return v

    # execution ----------------------------------------------------------
    # Building both maps takes about 400k steps, so anything an order of
    # magnitude past that is stuck rather than slow -- RandoRandRange spins
    # forever if it is handed a range of zero. Fail in seconds, not hours.
    def run(self, entry, limit=5_000_000):
        SENTINEL = 0xF000
        self.pc = entry
        self.push(SENTINEL)
        while self.pc != SENTINEL:
            self.step()
            self.steps += 1
            if self.steps > limit:
                raise RuntimeError("execution did not terminate")

    def step(self):
        op = self.rd(self.pc)
        self.pc = (self.pc + 1) & 0xFFFF

        def imm8():
            v = self.rd(self.pc)
            self.pc = (self.pc + 1) & 0xFFFF
            return v

        def imm16():
            v = self.rd16(self.pc)
            self.pc = (self.pc + 2) & 0xFFFF
            return v

        if op == 0x00:  # nop
            return
        if op == 0xCB:
            self.step_cb(imm8())
            return

        # ld r, r'  /  halt
        if 0x40 <= op <= 0x7F:
            dst, src = (op >> 3) & 7, op & 7
            if op == 0x76:
                raise RuntimeError("halt")
            self.set_r(dst, self.get_r(src))
            return

        # alu a, r
        if 0x80 <= op <= 0xBF:
            self.alu((op >> 3) & 7, self.get_r(op & 7))
            return

        # alu a, n
        if op in (0xC6, 0xCE, 0xD6, 0xDE, 0xE6, 0xEE, 0xF6, 0xFE):
            self.alu((op >> 3) & 7, imm8())
            return

        # ld r, n
        if op & 0xC7 == 0x06:
            self.set_r((op >> 3) & 7, imm8())
            return

        # inc r / dec r
        if op & 0xC7 == 0x04:
            i = (op >> 3) & 7
            self.set_r(i, self.inc8(self.get_r(i)))
            return
        if op & 0xC7 == 0x05:
            i = (op >> 3) & 7
            self.set_r(i, self.dec8(self.get_r(i)))
            return

        # 16 bit loads / inc / dec / add hl
        pairs = {0: self.set_bc, 1: self.set_de, 2: self.set_hl}
        getters = {0: self.get_bc, 1: self.get_de, 2: self.get_hl}
        if op & 0xCF == 0x01:
            i = (op >> 4) & 3
            v = imm16()
            (pairs[i] if i in pairs else None)(v) if i in pairs else setattr(self, "sp", v)
            return
        if op & 0xCF == 0x03:  # inc rr
            i = (op >> 4) & 3
            if i in pairs: pairs[i]((getters[i]() + 1) & 0xFFFF)
            else: self.sp = (self.sp + 1) & 0xFFFF
            return
        if op & 0xCF == 0x0B:  # dec rr
            i = (op >> 4) & 3
            if i in pairs: pairs[i]((getters[i]() - 1) & 0xFFFF)
            else: self.sp = (self.sp - 1) & 0xFFFF
            return
        if op & 0xCF == 0x09:  # add hl, rr
            i = (op >> 4) & 3
            v = getters[i]() if i in pairs else self.sp
            hl = self.get_hl()
            r = hl + v
            self.setf(None, False, (hl & 0xFFF) + (v & 0xFFF) > 0xFFF, r > 0xFFFF)
            self.set_hl(r & 0xFFFF)
            return

        # indirect loads
        if op == 0x02: self.wr(self.get_bc(), self.a); return
        if op == 0x12: self.wr(self.get_de(), self.a); return
        if op == 0x0A: self.a = self.rd(self.get_bc()); return
        if op == 0x1A: self.a = self.rd(self.get_de()); return
        if op == 0x22:  # ld [hli], a
            self.wr(self.get_hl(), self.a); self.set_hl((self.get_hl() + 1) & 0xFFFF); return
        if op == 0x32:
            self.wr(self.get_hl(), self.a); self.set_hl((self.get_hl() - 1) & 0xFFFF); return
        if op == 0x2A:  # ld a, [hli]
            self.a = self.rd(self.get_hl()); self.set_hl((self.get_hl() + 1) & 0xFFFF); return
        if op == 0x3A:
            self.a = self.rd(self.get_hl()); self.set_hl((self.get_hl() - 1) & 0xFFFF); return
        if op == 0xEA: self.wr(imm16(), self.a); return
        if op == 0xFA: self.a = self.rd(imm16()); return
        if op == 0xE0: self.wr(0xFF00 + imm8(), self.a); return
        if op == 0xF0: self.a = self.rd(0xFF00 + imm8()); return
        if op == 0xE2: self.wr(0xFF00 + self.c, self.a); return
        if op == 0xF2: self.a = self.rd(0xFF00 + self.c); return

        # jumps
        if op == 0x18:
            off = imm8()
            self.pc = (self.pc + (off - 256 if off > 127 else off)) & 0xFFFF
            return
        if op & 0xE7 == 0x20:  # jr cc
            off = imm8()
            if self.cond((op >> 3) & 3):
                self.pc = (self.pc + (off - 256 if off > 127 else off)) & 0xFFFF
            return
        if op == 0xC3: self.pc = imm16(); return
        if op & 0xE7 == 0xC2:
            t = imm16()
            if self.cond((op >> 3) & 3): self.pc = t
            return
        if op == 0xE9: self.pc = self.get_hl(); return

        # calls / returns
        if op == 0xCD:
            t = imm16(); self.push(self.pc); self.pc = t; return
        if op & 0xE7 == 0xC4:
            t = imm16()
            if self.cond((op >> 3) & 3):
                self.push(self.pc); self.pc = t
            return
        if op == 0xC9: self.pc = self.pop(); return
        if op & 0xE7 == 0xC0:
            if self.cond((op >> 3) & 3): self.pc = self.pop()
            return
        if op & 0xC7 == 0xC7:  # rst
            self.push(self.pc); self.pc = op & 0x38; return

        # stack
        if op & 0xCF == 0xC5:
            i = (op >> 4) & 3
            v = [self.get_bc(), self.get_de(), self.get_hl(),
                 (self.a << 8) | self.f][i]
            self.push(v); return
        if op & 0xCF == 0xC1:
            i = (op >> 4) & 3
            v = self.pop()
            if i == 3:
                self.a, self.f = (v >> 8) & 0xFF, v & 0xF0
            else:
                [self.set_bc, self.set_de, self.set_hl][i](v)
            return

        # rotates on a
        if op == 0x07:  # rlca
            c = self.a >> 7
            self.a = ((self.a << 1) | c) & 0xFF
            self.setf(False, False, False, bool(c)); return
        if op == 0x0F:  # rrca
            c = self.a & 1
            self.a = (self.a >> 1) | (c << 7)
            self.setf(False, False, False, bool(c)); return
        if op == 0x17:  # rla
            c = 1 if self.flag(C) else 0
            nc = self.a >> 7
            self.a = ((self.a << 1) | c) & 0xFF
            self.setf(False, False, False, bool(nc)); return
        if op == 0x1F:  # rra
            c = 1 if self.flag(C) else 0
            nc = self.a & 1
            self.a = (self.a >> 1) | (c << 7)
            self.setf(False, False, False, bool(nc)); return

        if op == 0x37: self.setf(None, False, False, True); return   # scf
        if op == 0x3F: self.setf(None, False, False, not self.flag(C)); return  # ccf
        if op == 0x2F:
            self.a ^= 0xFF; self.setf(None, True, True, None); return  # cpl
        if op in (0xF3, 0xFB): return  # di / ei
        if op == 0x27:  # daa, for the BCD money and score routines
            a, carry = self.a, self.flag(C)
            if self.flag(N):
                if carry: a -= 0x60
                if self.flag(H): a -= 0x06
            else:
                if carry or a > 0x99: a += 0x60; carry = True
                if self.flag(H) or (a & 0x0F) > 0x09: a += 0x06
            self.a = a & 0xFF
            self.setf(self.a == 0, None, False, carry); return

        raise RuntimeError(f"unimplemented opcode ${op:02X} at ${self.pc - 1:04X}")

    def step_cb(self, op):
        i = op & 7
        v = self.get_r(i)
        kind = op >> 6
        if kind == 0:
            sub = (op >> 3) & 7
            if sub == 0:    # rlc
                c = v >> 7; r = ((v << 1) | c) & 0xFF
            elif sub == 1:  # rrc
                c = v & 1; r = (v >> 1) | (c << 7)
            elif sub == 2:  # rl
                c = v >> 7; r = ((v << 1) | (1 if self.flag(C) else 0)) & 0xFF
            elif sub == 3:  # rr
                c = v & 1; r = (v >> 1) | ((1 if self.flag(C) else 0) << 7)
            elif sub == 4:  # sla
                c = v >> 7; r = (v << 1) & 0xFF
            elif sub == 5:  # sra
                c = v & 1; r = (v >> 1) | (v & 0x80)
            elif sub == 6:  # swap
                c = 0; r = ((v << 4) | (v >> 4)) & 0xFF
            else:           # srl
                c = v & 1; r = v >> 1
            self.set_r(i, r)
            self.setf(r == 0, False, False, bool(c))
            return
        bit = (op >> 3) & 7
        if kind == 1:
            self.setf(not (v >> bit) & 1, False, True)
        elif kind == 2:
            self.set_r(i, v & ~(1 << bit))
        else:
            self.set_r(i, v | (1 << bit))


class BankedCpu(Cpu):
    """The save lifecycle also needs MBC3's four SRAM banks and write enable."""

    def __init__(self, rom, bank):
        super().__init__(rom, bank)
        self.sram = bytearray(0x8000)
        self.sram_bank = 0
        self.sram_enabled = False

    def rd(self, addr):
        if 0xA000 <= addr < 0xC000:
            if not self.sram_enabled:
                return 0xFF
            return self.sram[self.sram_bank * 0x2000 + addr - 0xA000]
        return super().rd(addr)

    def wr(self, addr, val):
        if addr < 0x2000:
            self.sram_enabled = val & 0xF == 0xA
        elif 0x4000 <= addr < 0x6000:
            assert 0 <= val < 4, "RTC registers are outside this interpreter"
            self.sram_bank = val
        elif 0xA000 <= addr < 0xC000:
            if self.sram_enabled:
                self.sram[self.sram_bank * 0x2000 + addr - 0xA000] = val & 255
        else:
            super().wr(addr, val)

    def call(self, syms, name):
        self.bank, entry = syms[name]
        self.ram[syms["hLoadedROMBank"][1]] = self.bank
        self.steps = 0
        self.run(entry)


PythonCpu = Cpu
PythonBankedCpu = BankedCpu
CPU_BACKEND = "python"


def set_cpu_backend(name):
    """Switch Cpu / BankedCpu / MenuCpu between 'python' and 'binjgb'."""
    global Cpu, BankedCpu, CPU_BACKEND
    if name == "binjgb":
        from randotest.binjgb_cpu import BinjgbBankedCpu, BinjgbCpu
        Cpu = BinjgbCpu
        BankedCpu = BinjgbBankedCpu
    elif name == "python":
        Cpu = PythonCpu
        BankedCpu = PythonBankedCpu
    else:
        raise ValueError(f"unknown CPU backend: {name!r}")
    CPU_BACKEND = name
    if "MenuCpu" in globals():
        MenuCpu.__bases__ = (BankedCpu,)


if os.environ.get("RANDOTEST_CPU") == "binjgb":
    set_cpu_backend("binjgb")


def load_symbols(path):
    syms = {}
    for line in Path(path).read_text().splitlines():
        m = re.match(r"^([0-9a-fA-F]{2}):([0-9a-fA-F]{4})\s+(\S+)$", line.strip())
        if m:
            syms.setdefault(m.group(3), (int(m.group(1), 16), int(m.group(2), 16)))
    return syms


def load_constants(path):
    """Exported EQU values, which the sym file lists without an address."""
    consts = {}
    for line in Path(path).read_text().splitlines():
        m = re.match(r"^([0-9a-fA-F]+)\s+([A-Za-z_]\S*)$", line.strip())
        if m:
            consts.setdefault(m.group(2), int(m.group(1), 16))
    return consts


def parse_rando_flag_bits():
    """Bit position of each setting within wRandoFlags, from its DEF."""
    text = (ROOT / "constants/ram_constants.asm").read_text()
    return {name: int(bit)
            for name, bit in re.findall(r"^DEF (RANDO_(?:WILD|STATICS|GIFTS|TRADES|TRAINERS|STARTERS|TMS|ITEMS)) EQU (\d+)", text, re.M)}


RANDO_FLAG_BITS = parse_rando_flag_bits()
RANDO_SAVE_FORMAT, RANDO_SAVE_FORMAT_EXT = (
    int(re.search(rf"^DEF {name} EQU (\d+)$",
                  (ROOT / "constants/ram_constants.asm").read_text(), re.M).group(1))
    for name in ("RANDO_SAVE_FORMAT", "RANDO_SAVE_FORMAT_EXT"))
SHOPS_BIT = 1 << int(re.search(r"^DEF RANDO_SHOPS EQU (\d+)",  # in wRandoFlags2
                               (ROOT / "constants/ram_constants.asm").read_text(),
                               re.M).group(1))
ALL_FLAGS = (1 << len(RANDO_FLAG_BITS)) - 1
# The settings screen's rows: wRandoFlags's bits, then wRandoFlags2's
NUM_ROWS = len(RANDO_FLAG_BITS) + int(re.search(
    r"^DEF RANDO_NUM_SETTINGS2 EQU (\d+)",
    (ROOT / "constants/ram_constants.asm").read_text(), re.M).group(1))
ALL_ROWS = (1 << NUM_ROWS) - 1
R1_FLAGS = 0b00111111  # 2.7.8-R1 had six settings; its saves have the rest clear
GIFT_BIT = 1 << RANDO_FLAG_BITS["RANDO_GIFTS"]
# (seeded, flags) for a gift's dialogue: plain game, all off, all but gifts,
# gifts alone, all on
GIFT_FLAG_CASES = ((False, ALL_FLAGS), (True, 0), (True, ALL_FLAGS & ~GIFT_BIT),
                   (True, GIFT_BIT), (True, ALL_FLAGS))


def parse_pool():
    """Pool order, windows and guardrail tables from the generated file."""
    text = (ROOT / "data/randomizer/species_pool.asm").read_text()
    names = {name: index for index, name in parse_species_constants().items()}
    sections, current = {}, None
    for line in text.splitlines():
        s = line.split(";")[0].strip()
        m = re.match(r"^(Rando\w+)::", s)
        if m:
            current = m.group(1)
            if current.startswith("RandoItemTier"):
                break  # pickup tiers follow; pickup_roll_test reads them from the generator
            sections[current] = []
            continue
        m = re.match(r"^db\s+(\S+)$", s)
        if m and current:
            v = m.group(1)
            if v in names:
                sections[current].append(names[v])
            elif v.isdigit():
                sections[current].append(int(v))
            else:
                raise ValueError(f"unknown generated table value: {v}")
    return (sections["RandoPool"], sections["RandoWindowLo"],
            sections["RandoWindowHi"], sections["RandoWildWindowLo"],
            sections["RandoWildWindowHi"])


def encode_seed(text):
    return bytes(0x80 + ord(c) - ord("A") if c.isalpha()
                 else 0xF6 + int(c) for c in text).ljust(8, b"\x50")


def set_seed(cpu, syms, seed):
    text = f"{seed:08X}" if isinstance(seed, int) else seed
    addr = syms["wRandoSeedText"][1]
    cpu.ram[addr:addr + 8] = encode_seed(text)
    cpu.ram[syms["wRandoFlags"][1]] = ALL_FLAGS
    cpu.ram[syms["wRandoSaveFormat"][1]] = RANDO_SAVE_FORMAT
    cpu.ram[syms["sRandoPartyOrdinary"][1]] = 1  # as ReadTrainer marks an ordinary party


def cached_tables(cpu, syms):
    size = len(parse_pool()[0])
    return b"".join(cpu.ram[syms[name][1]:syms[name][1] + n]
                    for name, n in (("sRandoShuffle", size),
                                    ("sRandoShuffleTrainer", size),
                                    ("sRandoStarters", 3)))


def generate(rom, syms, seed):
    bank, _ = syms["GenerateSpeciesMap"]
    cpu = Cpu(rom, bank)
    set_seed(cpu, syms, seed)
    cpu.run(syms["EnsureSpeciesMap"][1])

    # There is no table keyed by species; resolve one the way the game does, by
    # turning the species into a pool position and reading the shuffle.
    pbank, paddr = syms["RandoPoolPos"]
    ppos = pbank * 0x4000 + (paddr - 0x4000)

    def resolve(table):
        out = bytearray(191)
        for species in range(191):
            pos = rom[ppos + species]
            out[species] = species if pos == 0xFF else cpu.ram[table + pos]
        return bytes(out)

    starters = bytes(cpu.ram[syms["sRandoStarters"][1]:
                             syms["sRandoStarters"][1] + 3])
    return (resolve(syms["sRandoShuffle"][1]),
            resolve(syms["sRandoShuffleTrainer"][1]),
            starters, cpu.steps)


def primed(rom, syms, seed, off_flag=None):
    """Build the tables once for repeated lookups."""
    bank, entry = syms["EnsureSpeciesMap"]
    cpu = Cpu(rom, bank)
    set_seed(cpu, syms, seed)
    if off_flag:
        flags = [off_flag] if isinstance(off_flag, str) else off_flag
        cpu.ram[syms["wRandoFlags"][1]] = ALL_FLAGS & ~sum(1 << RANDO_FLAG_BITS[f] for f in flags)
    cpu.run(entry)
    return cpu


CATEGORY_FLAGS = {"wild": "RANDO_WILD", "static": "RANDO_STATICS", "gift": "RANDO_GIFTS",
                  "trade": "RANDO_TRADES", "trainer": "RANDO_TRAINERS",
                  "starter": "RANDO_STARTERS"}


def category_lookup(cpu, syms, category, species):
    if category in ("wild", "gift"):
        cpu.e = species
        cpu.run(syms["ApplyRandoSpecies" if category == "wild" else "ApplyRandoGiftSpecies"][1])
        return cpu.e
    if category == "static":
        cpu.ram[syms["wCurOpponent"][1]] = species
        cpu.run(syms["RandoRemapStaticOpponent"][1])
        return cpu.ram[syms["wCurOpponent"][1]]
    if category == "trade":
        # a request no species maps to, so only the offer is being looked up;
        # the new request trade_request_test checks
        cpu.ram[syms["wInGameTradeGiveMonSpecies"][1]] = 0
        cpu.ram[syms["wInGameTradeReceiveMonSpecies"][1]] = species
        cpu.run(syms["RandoRemapTrade"][1])
        return cpu.ram[syms["wInGameTradeReceiveMonSpecies"][1]]
    if category == "trainer":
        cpu.ram[syms["wCurOpponent"][1]] = 0
        cpu.ram[syms["wCurPartySpecies"][1]] = species
        cpu.run(syms["RandoRemapPartySpecies"][1])
        return cpu.ram[syms["wCurPartySpecies"][1]]
    cpu.a = species
    cpu.run(syms["RandoStarterSpecies"][1])
    return cpu.a


def parse_starter_sets():
    """The emitted starter sets, as triples of species constant names."""
    text = (ROOT / "data/randomizer/species_pool.asm").read_text()
    sets = []
    for line in text.split("RandoStarterTriples::")[1].splitlines():
        s = line.split(";")[0].strip()
        if s.startswith("assert_table_length"):
            break
        m = re.match(r"^db\s+(\w+)\s*,\s*(\w+)\s*,\s*(\w+)$", s)
        if m:
            sets.append((m.group(1), m.group(2), m.group(3)))
    return sets


def trade_table(rom, syms):
    """(request, reward) of every in-game trade, as the ROM holds them."""
    count = len(re.findall(r"^\tnpctrade ", (ROOT / "data/events/trades.asm").read_text(), re.M))
    table = rom_offset(syms, "TradeMons")
    return [(rom[table + 14 * i], rom[table + 14 * i + 1]) for i in range(count)]


def run_trade(rom, syms, template, which, give, get, flags=None, start=None):
    """(request, reward) once RandoRemapTrade has dealt with trade which. With
    start, the request's random start is forced to that pool index."""
    cpu = Cpu(rom, syms["RandoRemapTrade"][0])
    cpu.ram[:] = template.ram
    if flags is not None:
        cpu.ram[syms["wRandoFlags"][1]] = flags
    give_addr = syms["wInGameTradeGiveMonSpecies"][1]
    get_addr = syms["wInGameTradeReceiveMonSpecies"][1]
    cpu.ram[give_addr], cpu.ram[get_addr] = give, get
    cpu.ram[syms["wWhichTrade"][1]] = which
    if start is None:
        cpu.run(syms["RandoRemapTrade"][1])
    elif hasattr(cpu, "run_until"):
        rbank, rrange = syms["RandoRandRange"]
        cpu.pc = syms["RandoRemapTrade"][1]
        cpu.push(0xF000)
        while True:
            reason, _ = cpu.run_until(0xF000, 5_000_000, [(rbank, rrange)])
            if reason == 0:
                break
            cpu.a = start
            cpu.pc = cpu.pop()
    else:
        rbank, rrange = syms["RandoRandRange"]
        cpu.pc = syms["RandoRemapTrade"][1]
        cpu.push(0xF000)
        while cpu.pc != 0xF000:
            if cpu.pc == rrange and cpu.bank == rbank:
                cpu.a = start
                cpu.pc = cpu.pop()
            else:
                cpu.step()
    return cpu.ram[give_addr], cpu.ram[get_addr]


def parse_trainer_parties():
    """(class id, trainer number, first byte) for every party, in data order."""
    text = (ROOT / "data/trainers/parties.asm").read_text()
    labels = re.findall(r"^\tdw (\w+)$", text.split("TrainerDataPointers:")[1].split("\n\n")[0], re.M)
    blocks = dict(re.findall(r"^(\w+Data):\n(.*?)(?=^\w+Data:|\Z)", text, re.M | re.S))
    parties = []
    for class_id, label in enumerate(labels, 1):
        lines = re.findall(r"^\tdb ([^;\n]*)", blocks[label], re.M)
        for number, line in enumerate(lines, 1):
            parties.append((class_id, number, line.split(",")[0].strip()))
    return parties


def parse_hm_flag_numbers():
    """TM/HM flag number of each field move: HMs follow the TMs, in add_hm order."""
    text = (ROOT / "constants/item_constants.asm").read_text()
    num_tms = int(re.search(r"^DEF NUM_TMS EQU (\d+)$", text, re.M).group(1))
    hms = re.findall(r"^\s*add_hm\s+(\w+)", text, re.M)
    return {move: num_tms + 1 + hms.index(move) for move in ("CUT", "SURF", "STRENGTH")}


# offset of the tm/hm bitfield in a base data entry, after the dex number,
# stats, types, catch rate, exp, pic size and pointers, moves and growth rate
# (constants/pokemon_data_constants.asm)
BASE_TMHM = 20


def parse_starter_evolutions(rom, syms):
    """RandoEvolvesTo straight out of the rom."""
    bank, addr = syms["RandoEvolvesTo"]
    base = bank * 0x4000 + (addr - 0x4000)
    def evo(species):
        nxt = rom[base + species]
        return nxt if nxt else species
    return evo


def rom_offset(syms, name):
    bank, addr = syms[name]
    return addr if addr < 0x4000 else bank * 0x4000 + (addr - 0x4000)


def rom_wild_tables(rom, syms):
    """Map index -> (grass species, water species), read from WildDataPointers."""
    base = rom_offset(syms, "WildDataPointers")
    bank = syms["WildDataPointers"][0]
    tables = []
    while (ptr := rom[base] | rom[base + 1] << 8) != 0xFFFF:
        p = bank * 0x4000 + (ptr - 0x4000)
        found = []
        for _ in range(2):
            rate = rom[p]
            p += 1
            found.append([rom[p + 2 * i + 1] for i in range(10)] if rate else [])
            p += 20 if rate else 0
        tables.append(tuple(found))
        base += 2
    return tables


TM01 = 0xC9
NUM_TMS = 50
TMS_BIT = 1 << RANDO_FLAG_BITS["RANDO_TMS"]
# (seeded, flags), as for gifts
TM_FLAG_CASES = ((False, ALL_FLAGS), (True, 0), (True, ALL_FLAGS & ~TMS_BIT),
                 (True, TMS_BIT), (True, ALL_FLAGS))


def tm_table(rom, syms, seed):
    addr = syms["sRandoTms"][1]
    return list(primed(rom, syms, seed).ram[addr:addr + NUM_TMS])


def tm_state(rom, syms, template, seeded, flags):
    cpu = Cpu(rom, 1)
    cpu.ram[:] = template.ram
    if not seeded:
        cpu.ram[syms["wRandoSeedText"][1]] = 0
    cpu.ram[syms["wRandoFlags"][1]] = flags
    return cpu


ITEMS_BIT = 1 << RANDO_FLAG_BITS["RANDO_ITEMS"]
ITEM_FLAG_CASES = ((False, ALL_FLAGS), (True, 0), (True, ALL_FLAGS & ~ITEMS_BIT),
                   (True, ITEMS_BIT), (True, ALL_FLAGS))


def roll_item(rom, syms, template, item, key, seeded=True, flags=ALL_FLAGS):
    """The item a spot gives: key is (map, sprite) for a ball, or a hidden
    item's index."""
    cpu = tm_state(rom, syms, template, seeded, flags)
    if isinstance(key, tuple):
        cpu.ram[syms["wCurMap"][1]], cpu.ram[syms["hSpriteIndex"][1]] = key
        name = "RandoRollGroundItem"
    else:
        cpu.ram[syms["wHiddenItemOrCoinsIndex"][1]] = key
        name = "RandoRollHiddenItem"
    cpu.bank, entry = syms[name]
    cpu.e = item
    cpu.run(entry)
    return cpu.e


def item_ids():
    """Item name -> id, TMs included."""
    import generate_species_pool as gen
    import rando_shops
    ids = gen.parse_item_ids()
    ids.update({name: TM01 + k for k, name in enumerate(rando_shops.tm_names())})
    return ids


def open_shop(rom, syms, template, label, seeded=True, flags=ALL_FLAGS, flags2=SHOPS_BIT):
    """Run the real mart hook on a stock list, from the bank the list is in, up
    to where RandoShuffleShop hands back: the stock it leaves in wItemList and
    whether the caller's bank came back."""
    bank, addr = syms[label]
    hook_bank, hook = syms["DisplayPokemartNoGreeting"]
    sbank, saddr = syms["RandoShuffleShop"]
    # the hook's callfar: ld hl, RandoShuffleShop / ld b, BANK(...) / rst _Bankswitch
    back = rom.index(bytes([0x21, saddr & 0xFF, saddr >> 8, 0x06, sbank, 0xC7]),
                     hook, hook + 32) + 6
    cpu = tm_state(rom, syms, template, seeded, flags)
    cpu.ram[syms["wRandoFlags2"][1]] = flags2 if seeded else 0
    cpu.bank = bank
    cpu.ram[syms["hLoadedROMBank"][1]] = bank
    cpu.set_hl(addr)
    cpu.pc = hook
    cpu.push(0xF000)
    if hasattr(cpu, "run_until"):
        try:
            reason, _ = cpu.run_until(0xF000, 3_000_000, [(0xFFFF, back)])
        except RuntimeError:
            raise AssertionError(f"{label}: the mart hook did not return")
        if reason != 1:
            raise AssertionError(f"{label}: the mart hook did not return")
    else:
        for _ in range(3_000_000):
            if cpu.pc == back:
                break
            cpu.step()
        else:
            raise AssertionError(f"{label}: the mart hook did not return")
    items = syms["wItemList"][1]
    count = cpu.ram[items]
    return (list(cpu.ram[items + 1:items + 2 + count]),
            cpu.bank == bank and cpu.ram[syms["hLoadedROMBank"][1]] == bank)


class MenuCpu(BankedCpu):
    """Runs the game's own shop and trade dialogue. Hooks stand in for the
    player where the game waits for input, and skip drawing and sound."""

    def __init__(self, rom, syms):
        super().__init__(rom, 1)
        self.syms = syms
        self.hooks = {}

    def addr(self, name):
        return self.syms[name][1]

    def read(self, name, size):
        p = self.addr(name)
        return bytes(self.ram[p:p + size])

    def write(self, name, data):
        p = self.addr(name)
        self.ram[p:p + len(data)] = data

    def step(self):
        here = (self.bank if self.pc >= 0x4000 else 0, self.pc)
        if hook := self.hooks.get(here):
            hook()
        else:
            super().step()

    def run(self, entry, limit=5_000_000):
        if not hasattr(self, "run_until"):
            super().run(entry, limit=limit)
            return
        SENTINEL = 0xF000
        self.pc = entry & 0xFFFF
        self.push(SENTINEL)
        while True:
            if not self.hooks:
                self.run_until(SENTINEL, limit)
                return
            items = list(self.hooks.items())
            bps = [(bank if addr >= 0x4000 else 0, addr) for (bank, addr), _ in items]
            reason, idx = self.run_until(SENTINEL, limit, bps)
            if reason == 0:
                return
            # Hook replaces the instruction at (bank, pc), matching Python's MenuCpu.step()
            items[idx][1]()
            self.steps += 1
            if self.steps > limit:
                raise RuntimeError("execution did not terminate")

    def skip(self):
        self.pc = self.pop()

    def run_shop(self, label, action=None, slot=0, quantity=1):
        """Opens the shop at label and, if action is "buy" or "sell", makes
        one choice of quantity: slot in the stock, or the first bag item.
        Then backs out and quits."""
        selected = False
        self.messages = []

        def text_box():
            if self.ram[self.addr("wTextBoxID")] == 0x15:  # BUY_SELL_QUIT_MENU
                choice = 2 if selected or action is None else int(action == "sell")
                self.ram[self.addr("wChosenMenuItem")] = choice
            self.ram[self.addr("wMenuExitMethod")] = 1  # confirm
            self.skip()

        def choose():
            nonlocal selected
            if selected:
                self.pc = self.addr("ExitListMenu")
                return
            selected = True
            self.ram[self.addr("wListScrollOffset")] = max(0, slot - 2)
            self.ram[self.addr("wCurrentMenuItem")] = min(2, slot)
            self.pc = self.addr("DisplayListMenuIDLoop.buttonAPressed")

        def amount():
            self.ram[self.addr("wItemQuantity")] = quantity
            self.pc = self.addr("DisplayChooseQuantityMenuMinQuantity.printPrice")

        def confirm():
            self.a = 0
            self.skip()

        def message():
            self.messages.append(self.get_hl())
            self.skip()

        self.hooks = {self.syms[name]: self.skip for name in (
            "UpdateSprites", "CheckSaveHoverTextScreenTiles", "PlaceUnfilledArrowMenuCursor",
            "SaveScreenTilesToBuffer1", "LoadScreenTilesFromBuffer1",
            "PlaySoundWaitForCurrent", "WaitForSoundToFinish")}
        self.hooks.update({
            self.syms["PrintText"]: message,
            self.syms["DisplayTextBoxID"]: text_box,
            self.syms["DisplayListMenuIDLoop"]: choose,
            self.syms["DisplayChooseQuantityMenu"]: amount,
            self.syms["DisplayChooseQuantityMenuMinQuantity.skipHalvingPrice"]: confirm,
        })
        self.bank, pointer = self.syms[label]
        self.ram[self.addr("hLoadedROMBank")] = self.bank
        self.set_hl(pointer)
        entry = "DisplayPokemartDialogue" if "Clerk" in label else "DisplayPokemartNoGreeting"
        self.steps = 0
        self.run(self.addr(entry))
        self.hooks.clear()

    def trade(self, index, offered=None):
        """(request, reward) after talking to trader index: declines, or with
        offered, picks that species from the party. self.dialogue lists the
        trade texts shown, by index."""
        self.dialogue = []

        def message():
            self.dialogue.append(self.ram[self.addr("wInGameTradeTextPointerTableIndex")])
            self.skip()

        def answer():
            self.setf(z=offered is not None)
            self.skip()

        def select():
            self.ram[self.addr("wCurPartySpecies")] = offered
            self.setf(c=False)
            self.skip()

        self.ram[self.addr("wWhichTrade")] = index
        self.hooks = {self.syms["PrintText"]: message, self.syms["YesNoChoice"]: answer,
                      self.syms["DisplayPartyMenu"]: select,
                      self.syms["InGameTrade_RestoreScreen"]: self.skip}
        self.call(self.syms, "DoInGameTradeDialogue")
        self.hooks.clear()
        return tuple(self.ram[self.addr("wInGameTrade" + side + "MonSpecies")]
                     for side in ("Give", "Receive"))


def menu_game(rom, syms, seed, flags=0, shops=False):
    """A MenuCpu for a game with these settings; with neither, an ordinary one."""
    game = MenuCpu(rom, syms)
    if flags or shops:
        game.write("wRandoSeedText", encode_seed(seed))
        game.write("wRandoFlags", bytes([flags]))
        game.write("wRandoFlags2", bytes([SHOPS_BIT if shops else 0]))
        game.write("wRandoSaveFormat", bytes([RANDO_SAVE_FORMAT_EXT if shops
                                              else RANDO_SAVE_FORMAT]))
    return game


def mart_lists(rom, syms):
    """label -> the stock the ROM holds, for every script_mart list."""
    lists = {}
    for path in sorted((ROOT / "data/items/marts").glob("*.asm")):
        source = re.sub(r";.*", "", path.read_text())
        for label in re.findall(r"^\s*(\w+)::?\s+script_mart\b", source, re.M):
            p = rom_offset(syms, label)
            n = rom[p + 1]
            assert rom[p] == 0xFE and rom[p + 2 + n] == 0xFF, f"no script_mart at {label}"
            lists[label] = bytes(rom[p + 2:p + 2 + n])
    return lists


def visit_shop(game, label, length, **menu):
    """(stock, ok) after a visit through the shop's menus: ok if the list kept
    its length and terminator, and the caller's bank and closed SRAM came back."""
    bank = game.syms[label][0]
    game.run_shop(label, **menu)
    data = game.read("wItemList", length + 2)
    ok = (game.bank == bank and game.ram[game.addr("hLoadedROMBank")] == bank and
          not game.sram_enabled and data[0] == length and data[-1] == 0xFF)
    return bytes(data[1:-1]), ok


def item_price(rom, syms, item):
    """What a shop charges for item."""
    if TM01 <= item < TM01 + NUM_TMS:
        index = item - TM01
        pair = rom[rom_offset(syms, "TechnicalMachinePrices") + index // 2]
        return (pair & 15 if index % 2 else pair >> 4) * 1000
    p = rom_offset(syms, "ItemPrices") + 3 * (item - 1)
    return int(rom[p:p + 3].hex())


def trade_offer(rom, syms, game, index):
    """(request, reward, ok) for trader index, declined: ok if the trader asked
    and took no for an answer, named both Pokemon and its nickname as the ROM
    has them, and closed SRAM again."""
    request, reward = game.trade(index)
    names = rom_offset(syms, "MonsterNames")
    record = rom_offset(syms, "TradeMons") + 14 * index
    ok = game.dialogue == [0, 1] and not game.sram_enabled  # prompt, refusal
    for side, species in (("Give", request), ("Receive", reward)):
        start = names + (species - 1) * 10
        ok &= (game.read("wInGameTrade" + side + "MonName", 10).split(b"\x50")[0] ==
               rom[start:start + 10].split(b"\x50")[0])
    ok &= game.read("wInGameTradeMonNick", 11) == rom[record + 3:record + 14]
    return request, reward, ok
