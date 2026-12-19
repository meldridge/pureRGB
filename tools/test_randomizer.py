#!/usr/bin/env python3
"""Run the randomizer's permutation generator out of a built ROM and check it.

This interprets the LR35902 subset the randomizer routines use, executing
the assembled bytes straight from pokered.gbc. That means it tests the shipped code rather than a Python
restatement of the algorithm -- register handling bugs in the shuffle show up.

Usage: tools/test_randomizer.py [rom.gbc]
"""

import hashlib
import re
import sys
from pathlib import Path
from generate_species_pool import parse_species_constants

ROOT = Path(__file__).resolve().parent.parent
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


def save_lifecycle_test(rom, syms, check):
    """Execute the game's real save/load and checksum routines with banked SRAM."""
    cpu = BankedCpu(rom, 1)
    seedaddr = syms["wRandoSeedText"][1]
    flagsaddr = syms["wRandoFlags"][1]

    def tables():
        size = len(parse_pool()[0])
        return b"".join(cpu.sram[syms[name][1] - 0xA000:
                                syms[name][1] - 0xA000 + n]
                        for name, n in (("sRandoShuffle", size),
                                        ("sRandoShuffleTrainer", size),
                                        ("sRandoStarters", 3)))

    def refresh():
        cpu.e = parse_pool()[0][0]
        cpu.call(syms, "ApplyRandoSpecies")
        return tables()

    cpu.call(syms, "SaveGameData")
    vanilla_save = bytes(cpu.sram[0x2000:])
    set_seed(cpu, syms, "STALEKEY")
    refresh()
    cpu.call(syms, "TryLoadSaveFile")
    check("save: vanilla checksum loads with stale randomizer cache",
          cpu.ram[syms["wSaveFileStatus"][1]] == 2 and cpu.ram[seedaddr] == 0)
    cpu.call(syms, "RandoEnabled")
    check("save: vanilla WRAM seed disables randomization", cpu.a == 0)

    set_seed(cpu, syms, "SAVEDKEY")
    cpu.ram[flagsaddr] = 5
    expected = refresh()
    cpu.call(syms, "SaveGameData")
    committed = bytes(cpu.sram[0x2000:])
    check("save: randomizer save differs from vanilla", committed != vanilla_save)
    set_seed(cpu, syms, "NEWGAME")
    ext = syms["wRandoExtension"][1]
    cpu.ram[ext:ext + 4] = b"\x01\x02\x03\x04"  # four distinct bytes, to catch a swap
    refresh()
    cpu.call(syms, "InitNewGameData")
    check("save: new-game initialization leaves committed SRAM unchanged",
          bytes(cpu.sram[0x2000:]) == committed)
    check("save: Oak initialization preserves new seed and settings",
          bytes(cpu.ram[seedaddr:seedaddr + 8]) == encode_seed("NEWGAME") and
          cpu.ram[flagsaddr] == ALL_FLAGS and cpu.ram[syms["wRandoSaveFormat"][1]] == RANDO_SAVE_FORMAT)
    check("save: Oak initialization preserves the format 2 extension",
          bytes(cpu.ram[ext:ext + 4]) == b"\x01\x02\x03\x04")
    pcpu = BankedCpu(rom, 1)
    pcpu.ram[ext:ext + 4] = b"\x01\x02\x03\x04"
    pcpu.call(syms, "PrepareOakSpeech")
    pcpu.call(syms, "InitPlayerData")
    check("save: without the backup, Oak initialization would clear the extension",
          bytes(pcpu.ram[ext:ext + 4]) == bytes(4))
    cpu.call(syms, "TryLoadSaveFile")
    check("save: CONTINUE restores seed and positive flags",
          cpu.ram[syms["wSaveFileStatus"][1]] == 2 and
          bytes(cpu.ram[seedaddr:seedaddr + 8]) == encode_seed("SAVEDKEY") and
          cpu.ram[flagsaddr] == 5)
    check("save: abandoned new game restores the saved mapping", refresh() == expected)
    cpu.sram[:0x2000] = bytes(0x2000)
    cpu.call(syms, "TryLoadSaveFile")
    check("save: cleared cache rebuilds after reload", refresh() == expected)
    check("save: rebuilding cache leaves checksummed save unchanged",
          bytes(cpu.sram[0x2000:]) == committed)
    saved_seed = syms["sMainData"][1] - 0xA000 + 0x2000 + seedaddr - syms["wMainDataStart"][1]
    cpu.sram[saved_seed] ^= 1
    cpu.call(syms, "LoadMainData")
    check("save: checksum detects seed corruption", cpu.flag(C))

    # A game with only an extension setting, from blank SRAM: new game, save,
    # cold boot, continue
    for label, flags1 in (("SHOPS alone", 0), ("SHOPS and every other setting", ALL_FLAGS)):
        cpu = BankedCpu(rom, 1)
        set_seed(cpu, syms, "SHOPKEY")
        cpu.ram[flagsaddr] = flags1
        cpu.ram[syms["wRandoSaveFormat"][1]] = RANDO_SAVE_FORMAT_EXT
        cpu.ram[ext:ext + 4] = bytes((SHOPS_BIT, 0, 0, 0))
        name = syms["wPlayerName"][1]
        cpu.call(syms, "InitNewGameData")
        cpu.ram[name:name + 2] = b"\x80\x50"
        cpu.call(syms, "SaveGameData")
        saved = bytes(cpu.sram)
        boot = BankedCpu(rom, 1)
        boot.sram[:] = saved
        boot.call(syms, "TryLoadSaveFile")
        boot.call(syms, "RandoCheckSaveBytes")
        check(f"save: {label} survives new game, save and reload",
              boot.ram[syms["wSaveFileStatus"][1]] == 2 and not boot.flag(C) and
              bytes(boot.ram[seedaddr:seedaddr + 8]) == encode_seed("SHOPKEY") and
              boot.ram[flagsaddr] == flags1 and
              boot.ram[syms["wRandoSaveFormat"][1]] == RANDO_SAVE_FORMAT_EXT and
              bytes(boot.ram[ext:ext + 4]) == bytes((SHOPS_BIT, 0, 0, 0)))


def option_guard_test(rom, syms, check):
    """The title screen's OPTION re-saves a loaded game only if this build can
    read it, so a later build's save is left for that build."""
    bank, menu = syms["MainMenu"]
    _, done = syms["MainMenu.doneSavingOptions"]
    cbank, caddr = syms["RandoCheckSaveBytes"]
    offset = bank * 0x4000 - 0x4000
    # the guard's callfar: ld hl, RandoCheckSaveBytes / ld b, BANK(RandoCheckSaveBytes)
    guard = rom.index(bytes([0x21, caddr & 0xFF, caddr >> 8, 0x06, cbank]),
                      offset + menu, offset + done) - offset
    opts = syms["wOptions3"][1]
    name = syms["wPlayerName"][1]

    ext = syms["wRandoExtension"][1]
    for label, fmt, extension, resaved in (
            ("an unknown format", RANDO_SAVE_FORMAT_EXT + 1, (SHOPS_BIT, 0, 0, 0), False),
            ("format 1", RANDO_SAVE_FORMAT, (0, 0, 0, 0), True),
            ("format 2", RANDO_SAVE_FORMAT_EXT, (SHOPS_BIT, 0, 0, 0), True),
            ("format 2 with an unknown bit", RANDO_SAVE_FORMAT_EXT, (0x80, 0, 0, 0), False)):
        cpu = BankedCpu(rom, 1)
        set_seed(cpu, syms, "OPTION")
        cpu.ram[syms["wRandoSaveFormat"][1]] = fmt
        cpu.ram[ext:ext + 4] = bytes(extension)
        cpu.ram[name:name + 2] = b"\x80\x50"  # a save is one with a player name
        cpu.call(syms, "SaveGameData")
        before = bytes(cpu.sram)
        cpu.ram[opts] ^= 1  # an option changed on the menu
        cpu.bank = bank
        cpu.ram[syms["hLoadedROMBank"][1]] = bank
        cpu.pc, cpu.steps = guard, 0
        while not (cpu.pc == done and cpu.bank == bank):
            cpu.step()
            cpu.steps += 1
            if cpu.steps > 5_000_000:
                raise RuntimeError("OPTION path did not reach doneSavingOptions")
        saved = bytes(cpu.sram) != before
        check(f"save: OPTION {'re-saves' if resaved else 'leaves'} a save in {label}",
              saved == resaved)


def options_default_test(rom, syms, check):
    """RANDOM starts on, unless options stored in SRAM say otherwise."""
    opts = syms["wOptions3"][1]
    src = (ROOT / "constants/ram_constants.asm").read_text()
    bit = 1 << int(re.search(r"const BIT_RANDOMIZER\s*;\s*(\d+)", src).group(1))

    def boot(cpu):
        cpu.ram[opts] = 0  # init clears WRAM before this
        cpu.call(syms, "CopyOptionsFromSRAM")
        return bool(cpu.ram[opts] & bit)

    cpu = BankedCpu(rom, 1)
    check("options: blank SRAM starts with RANDOM on", boot(cpu))
    cpu.ram[opts] = 0
    cpu.ram[syms["wOptionsInitialized"][1]] = 88  # OPTIONS_INITIALIZED_VALUE, as the menu sets it
    cpu.call(syms, "CopyOptionsToSRAM")  # title-screen OPTION with no save yet
    check("options: RANDOM switched off stays off after a reboot", not boot(cpu))
    cpu = BankedCpu(rom, 1)
    cpu.ram[opts] = 0
    name = syms["wPlayerName"][1]
    cpu.ram[name:name + 2] = b"\x80\x50"  # a save is one with a player name
    cpu.call(syms, "SaveGameData")
    check("options: a save made with RANDOM off keeps it off", not boot(cpu))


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


# What the 2.7.8-R1 release generated for these seeds: the first 16 hex digits
# of the sha256 of cached_tables. The same for Red, Blue and Green.
R1_TABLE_DIGESTS = {"A": "20a43f22748d31d3", "AAAA": "551a152019d67859",
                    "SAVEDKEY": "a938c362fac46a0c", 0x12345678: "9dc01c4b0966a1ac"}


def r1_replay_test(rom, syms, check):
    """An R1 run continued on a later build keeps its species, trainers and
    starters: new categories draw from their own streams."""
    for seed, digest in R1_TABLE_DIGESTS.items():
        tables = bytes(cached_tables(primed(rom, syms, seed), syms))
        check(f"R1 replay: seed {seed} builds R1's species tables",
              hashlib.sha256(tables).hexdigest()[:16] == digest)


def r2_outputs(rom, syms, seed):
    """What R2 added, per seed: the TM permutation, the species each in-game
    trade hands over, and pickup rolls for one item per tier over a grid of
    spots. The first 16 hex digits of each sha256."""
    template = primed(rom, syms, seed)
    received = bytes(run_trade(rom, syms, template, which, give, get)[1]
                     for which, (give, get) in enumerate(trade_table(rom, syms)))
    import generate_species_pool as gen
    ids = gen.parse_item_ids()
    keys = [(m, s) for m in range(0, 240, 7) for s in range(1, 16, 2)] + list(range(0, 69, 3))
    rolls = bytes(roll_item(rom, syms, template, ids[item], k)
                  for item in ("POTION", "REVIVE", "RARE_CANDY") for k in keys)
    return tuple(hashlib.sha256(bytes(b)).hexdigest()[:16]
                 for b in (tm_table(rom, syms, seed), received, rolls))


# What the 2.7.8-R2 release generated for these seeds, as r2_outputs gives it
# (TMs, trades, pickups). The same for Red, Blue and Green.
R2_OUTPUT_DIGESTS = {
    "A": ("cc1798ef053ff081", "337c9680ec67afd8", "61e99e3b0d663cc3"),
    "AAAA": ("e76fa8ddd4023dea", "42d72791bd3ac74f", "79f346e4e81ac9c1"),
    "SAVEDKEY": ("1275e9ffcd24ecf8", "1c3cffd1051cdcf9", "f8fee6934c6c6fde"),
    0x12345678: ("c2a45b90a890df07", "7b4ecbfe1dd59907", "63449b8cc6830bfb"),
}


def r2_replay_test(rom, syms, check):
    """An R2 run continued on a later build keeps its TMs, trade offers and
    pickups."""
    for seed, digests in R2_OUTPUT_DIGESTS.items():
        got = r2_outputs(rom, syms, seed)
        for name, want, have in zip(("TM order", "trade offers", "pickup rolls"), digests, got):
            check(f"R2 replay: seed {seed} keeps R2's {name}", have == want)


def new_game_test(rom, syms, check):
    """New-game choices only change WRAM; loading the old save restores its world."""
    bank, derive = syms["RandoDeriveSeed"]
    buf = syms["wStringBuffer"][1]
    seedaddr = syms["wRandoSeedText"][1]
    flagsaddr = syms["wRandoFlags"][1]

    def enter(cpu, text):
        cpu.ram[buf:buf + 9] = encode_seed(text) + b"\x50"
        cpu.ram[syms["hRandomAdd"][1]] = 0x3C
        cpu.ram[syms["hRandomSub"][1]] = 0x91
        cpu.ram[syms["hLoadedROMBank"][1]] = bank
        cpu.run(derive)
        return bytes(cpu.ram[seedaddr:seedaddr + 8])

    cpu = primed(rom, syms, "OLDWORLD")
    sram_before = bytes(cpu.ram[0xA000:0xC000])
    check("seed: eight-character text fits without overwriting flags",
          enter(cpu, "NEWWORLD") == encode_seed("NEWWORLD") and cpu.ram[flagsaddr] == ALL_FLAGS)
    check("new game: typed seed leaves SRAM unchanged",
          bytes(cpu.ram[0xA000:0xC000]) == sram_before)
    cpu.ram[syms["wOptions3"][1]] = 0
    ext = syms["wRandoExtension"][1]
    cpu.ram[ext:ext + 4] = b"\xFF" * 4
    sram_before = bytes(cpu.ram[0xA000:0xC000])
    cpu.run(syms["RandoNewGame"][1])
    cpu.run(syms["RandoEnabled"][1])
    check("new game: RANDOM off clears seed, flags and format", cpu.a == 0 and not any(cpu.ram[seedaddr:seedaddr + 10]))
    check("new game: RANDOM off clears the extension", not any(cpu.ram[ext:ext + 4]))
    check("new game: RANDOM off leaves SRAM unchanged",
          bytes(cpu.ram[0xA000:0xC000]) == sram_before)
    check("seed: shorter entry is canonically padded", enter(cpu, "A") == encode_seed("A"))
    cpu.run(syms["RandoCopySeedText"][1])
    check("seed: display adds its own terminator",
          bytes(cpu.ram[buf:buf + 9]) == encode_seed("A") + b"\x50")
    sram_before = bytes(cpu.ram[0xA000:0xC000])
    rolled = enter(cpu, "")
    check("seed: blank invents eight typable letters", all(0x80 <= c <= 0x99 for c in rolled))
    check("seed: blank entry leaves SRAM unchanged",
          bytes(cpu.ram[0xA000:0xC000]) == sram_before)
    text = "".join(chr(c - 0x80 + ord("A")) for c in rolled)
    cpu.run(syms["EnsureSpeciesMap"][1])
    rolled_tables = cached_tables(cpu, syms)
    check("seed: invented seed re-enters unchanged", enter(cpu, text) == rolled)
    cpu.ram[syms["sRandoCacheKey"][1] + 8] = 0
    cpu.run(syms["EnsureSpeciesMap"][1])
    check("seed: invented seed reproduces its world", cached_tables(cpu, syms) == rolled_tables)


def cache_key_test(rom, syms, check):
    cpu = primed(rom, syms, "CACHEKEY")
    expected = cached_tables(cpu, syms)
    key = syms["sRandoCacheKey"][1]
    table = syms["sRandoShuffle"][1]
    version = cpu.ram[key + 8]
    entry = syms["EnsureSpeciesMap"][1]
    before = cpu.steps
    cpu.run(entry)
    check("cache: matching key reuses tables", cpu.steps - before < 100)
    cpu.ram[table] = 0
    cpu.ram[key + 8] = (version + 1) & 255
    cpu.run(entry)
    check("cache: generation version mismatch rebuilds all tables",
          cached_tables(cpu, syms) == expected and cpu.ram[key + 8] == version)
    fingerprint = bytes(cpu.ram[key + 9:key + 11])
    cpu.ram[table] = 0
    cpu.ram[key + 10] ^= 0xFF
    cpu.run(entry)
    check("cache: data fingerprint mismatch rebuilds all tables",
          cached_tables(cpu, syms) == expected and bytes(cpu.ram[key + 9:key + 11]) == fingerprint)
    set_seed(cpu, syms, "CACHEKEZ")
    cpu.run(entry)
    check("cache: changing the last seed character rebuilds",
          cached_tables(cpu, syms) != expected and bytes(cpu.ram[key:key + 8]) == encode_seed("CACHEKEZ"))
    set_seed(cpu, syms, "CACHEKEY")
    cpu.ram[0xA000:0xC000] = bytes(0x2000)
    cpu.run(entry)
    check("cache: erasing SRAM cache reproduces all tables", cached_tables(cpu, syms) == expected)
    # Start another rebuild, interrupt before publication, then load the old seed.
    set_seed(cpu, syms, "INTERRUP")
    cpu.pc = entry
    for _ in range(500):
        cpu.step()
    check("cache: incomplete regeneration invalidates the old key", cpu.ram[key + 8] == 0)
    set_seed(cpu, syms, "CACHEKEY")
    cpu.sp = 0xDFFF
    cpu.run(entry)
    check("cache: interruption followed by old save rebuilds correctly",
          cached_tables(cpu, syms) == expected)


def save_format_test(rom, syms, check):
    """Which loaded saves CONTINUE accepts, and what it refreshes for them."""
    seedaddr = syms["wRandoSeedText"][1]
    flags = syms["wRandoFlags"][1]
    fmt = syms["wRandoSaveFormat"][1]

    def checked(setup):
        cpu = primed(rom, syms, "SAVEFMT")
        setup(cpu)
        cpu.bank, entry = syms["RandoCheckSaveBytes"]
        cpu.run(entry)
        return cpu.flag(C)

    def zero(cpu):
        cpu.ram[seedaddr:seedaddr + 10] = bytes(10)

    def untagged(cpu):
        cpu.ram[fmt] = 0

    def unknown_tag(cpu):
        cpu.ram[fmt] = RANDO_SAVE_FORMAT + 1

    def r1_save(cpu):
        cpu.ram[flags] = R1_FLAGS

    def no_flags(cpu):
        cpu.ram[flags] = 0

    def gap(cpu):
        cpu.ram[seedaddr + 2] = 0x50  # '@' then a letter again

    def control_char(cpu):
        cpu.ram[seedaddr + 1] = 0x4E

    def blank(cpu):
        cpu.ram[seedaddr:seedaddr + 8] = b"\x50" * 8

    check("save: ordinary save is accepted", not checked(zero))
    check("save: tagged randomizer save is accepted", not checked(lambda cpu: None))
    check("save: an R1 save, without the later settings, is accepted", not checked(r1_save))
    for name, setup in (("untagged seed", untagged), ("unknown format", unknown_tag),
                        ("no settings", no_flags),
                        ("seed with a gap", gap), ("seed with a control byte", control_char),
                        ("blank seed", blank)):
        check(f"save: {name} is refused", checked(setup))

    # Format 2's extension: the review's case table
    ext = syms["wRandoExtension"][1]

    def with_ext(base, tag, extension):
        def setup(cpu):
            base(cpu)
            if tag is not None:
                cpu.ram[fmt] = tag
            cpu.ram[ext:ext + 4] = bytes(extension)
        return setup

    def check_ext(setup):
        cpu = primed(rom, syms, "SAVEFMT")
        setup(cpu)
        before = bytes(cpu.ram[seedaddr:seedaddr + 10])
        cpu.bank, entry = syms["RandoCheckSaveBytes"]
        cpu.run(entry)
        return (cpu.flag(C), bytes(cpu.ram[ext:ext + 4]),
                bytes(cpu.ram[seedaddr:seedaddr + 10]) == before)

    dirty = (0xFF, 0x12, 0x34, 0x56)
    for name, setup, refused, kept_ext in (
            ("ordinary save with dirty spare bytes", with_ext(zero, None, dirty), False, bytes(4)),
            ("R1 save with dirty spare bytes", with_ext(r1_save, None, dirty), False, bytes(4)),
            ("format 1 save with dirty spare bytes", with_ext(lambda c: None, None, dirty),
             False, bytes(4)),
            ("format 1 save, extension zero", with_ext(lambda c: None, None, bytes(4)),
             False, bytes(4)),
            ("format 2 with SHOPS", with_ext(lambda c: None, RANDO_SAVE_FORMAT_EXT,
                                             (SHOPS_BIT, 0, 0, 0)), False, bytes((SHOPS_BIT, 0, 0, 0))),
            ("format 2 with SHOPS alone", with_ext(no_flags, RANDO_SAVE_FORMAT_EXT,
                                                   (SHOPS_BIT, 0, 0, 0)), False,
             bytes((SHOPS_BIT, 0, 0, 0))),
            ("format 2 without an extension setting",
             with_ext(lambda c: None, RANDO_SAVE_FORMAT_EXT, bytes(4)), True, None),
            ("format 2 with an unknown extension bit",
             with_ext(lambda c: None, RANDO_SAVE_FORMAT_EXT, (SHOPS_BIT | 0x80, 0, 0, 0)), True, None),
            ("format 2 with an HM layout", with_ext(lambda c: None, RANDO_SAVE_FORMAT_EXT,
                                                    (SHOPS_BIT, 1, 0, 0)), True, None),
            ("format 2 with reserved bytes set", with_ext(lambda c: None, RANDO_SAVE_FORMAT_EXT,
                                                          (SHOPS_BIT, 0, 0, 1)), True, None),
            ("format 2 with a blank seed", with_ext(blank, RANDO_SAVE_FORMAT_EXT,
                                                    (SHOPS_BIT, 0, 0, 0)), True, None),
            ("format 3", with_ext(lambda c: None, RANDO_SAVE_FORMAT_EXT + 1,
                                  (SHOPS_BIT, 0, 0, 0)), True, None)):
        carry, after, seed_kept = check_ext(setup)
        if refused:
            check(f"save: {name} is refused", carry)
        else:
            check(f"save: {name} is accepted, extension read as {kept_ext.hex()}",
                  not carry and after == kept_ext and seed_kept, f"got {after.hex()}")

    # CONTINUE reloads the map's wild data from the current tables
    cpu = primed(rom, syms, "SAVEFMT")
    species_map = generate(rom, syms, "SAVEFMT")[0]
    grassy = [m for m, pair in enumerate(rom_wild_tables(rom, syms)) if pair[0]][1]
    cpu.ram[syms["wCurMap"][1]] = grassy
    grass = syms["wGrassMons"][1]
    cpu.ram[grass:grass + 20] = bytes(20)
    cpu.bank, entry = syms["RandoContinue"]
    cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
    cpu.run(entry)
    wanted = [species_map[s] for s in rom_wild_tables(rom, syms)[grassy][0]]
    check("save: CONTINUE refreshes the map's wild data",
          not cpu.flag(C) and list(cpu.ram[grass + 1:grass + 20:2]) == wanted)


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


def wild_data_test(rom, syms, seed, species_map, check):
    """Drive RandoRemapWildData over a faked pair of wild data ram copies."""
    bank, _ = syms["RandoRemapWildData"]
    cpu = Cpu(rom, bank)
    set_seed(cpu, syms, seed)

    grass_rate, grass_mons = syms["wGrassRate"][1], syms["wGrassMons"][1]
    water_rate, water_mons = syms["wWaterRate"][1], syms["wWaterMons"][1]

    # grass is populated, water is not -- a rate of 0 means the buffer is stale
    cpu.ram[grass_rate] = 25
    cpu.ram[water_rate] = 0
    grass_in = []
    for slot in range(10):
        level, species = 3 + slot, 1 + slot * 7
        cpu.ram[grass_mons + slot * 2] = level
        cpu.ram[grass_mons + slot * 2 + 1] = species
        grass_in.append((level, species))
    water_sentinel = bytes(range(0x40, 0x54))
    cpu.ram[water_mons:water_mons + 20] = water_sentinel

    cpu.run(syms["RandoRemapWildData"][1])

    levels_ok = all(cpu.ram[grass_mons + s * 2] == grass_in[s][0] for s in range(10))
    species_ok = all(
        cpu.ram[grass_mons + s * 2 + 1] == species_map[grass_in[s][1]]
        for s in range(10)
    )
    check("wild: levels untouched", levels_ok)
    check("wild: species remapped through the table", species_ok)
    check("wild: rate 0 leaves stale buffer alone",
          bytes(cpu.ram[water_mons:water_mons + 20]) == water_sentinel)

    # and with the randomizer off, nothing at all should move
    cpu2 = Cpu(rom, bank)
    cpu2.ram[grass_rate] = 25
    for slot in range(10):
        cpu2.ram[grass_mons + slot * 2] = 3 + slot
        cpu2.ram[grass_mons + slot * 2 + 1] = 1 + slot * 7
    before = bytes(cpu2.ram[grass_mons:grass_mons + 20])
    cpu2.run(syms["RandoRemapWildData"][1])
    check("wild: untouched when randomizer is off",
          bytes(cpu2.ram[grass_mons:grass_mons + 20]) == before)


def apply_species_test(rom, syms, seed, species_map, trainer_map, pool, check):
    """ApplyRandoSpecies is the single-species entry point the rod hook uses."""
    template = primed(rom, syms, seed)
    bank, entry = syms["ApplyRandoSpecies"]

    def call(species, enabled):
        cpu = Cpu(rom, bank)
        if enabled:
            cpu.ram[:] = template.ram
        cpu.e = species
        cpu.b = cpu.c = cpu.d = cpu.h = cpu.l = 0x5A  # canaries
        cpu.run(entry)
        return cpu.e, (cpu.b, cpu.c, cpu.h, cpu.l)

    sample = pool[:5] + pool[-5:]
    check("apply: maps through the table",
          all(call(s, True)[0] == species_map[s] for s in sample))
    check("apply: identity when randomizer off",
          all(call(s, False)[0] == s for s in sample))
    check("apply: NO_MON passes through", call(0, True)[0] == 0)
    check("apply: out of range index passes through", call(0xBF, True)[0] == 0xBF)
    check("apply: preserves bc and hl",
          all(call(s, True)[1] == (0x5A, 0x5A, 0x5A, 0x5A) for s in sample))

    # the trainer party hook goes through wram instead of a register
    pbank, pentry = syms["RandoRemapPartySpecies"]
    cur = syms["wCurPartySpecies"][1]

    def call_party(species, enabled):
        cpu = Cpu(rom, pbank)
        if enabled:
            cpu.ram[:] = template.ram
        cpu.ram[cur] = species
        cpu.run(pentry)
        return cpu.ram[cur]

    # the party hook goes through the opposing team table, not the wild one
    check("party: maps wCurPartySpecies",
          all(call_party(s, True) == trainer_map[s] for s in sample))
    check("party: identity when randomizer off",
          all(call_party(s, False) == s for s in sample))


def unmap_test(rom, syms, seed, species_map, pool, check):
    """The unmaps read a species back as the slot it came out of: a prize for
    the Prize King, a wild species for the Pokedex AREA search."""
    dex = syms["wPokedexNum"][1]
    for name, flag in (("RandoUnmapPrizeNum", "RANDO_GIFTS"),
                       ("RandoUnmapPokedexNum", "RANDO_WILD")):
        template = primed(rom, syms, seed)
        category_off = primed(rom, syms, seed, flag)
        bank, entry = syms[name]

        def call(species, state):
            cpu = Cpu(rom, bank)
            if state is not None:
                cpu.ram[:] = state.ram
            cpu.ram[dex] = species
            cpu.run(entry)
            return cpu.ram[dex]

        check(f"{name}: inverts the map for every species in the pool",
              all(call(species_map[s], template) == s for s in pool))
        check(f"{name}: identity when randomizer off",
              all(call(species_map[s], None) == species_map[s] for s in pool[:5]))
        check(f"{name}: identity when its category is off",
              all(call(species_map[s], category_off) == species_map[s] for s in pool[:5]))
        check(f"{name}: an index outside the pool stands for itself",
              call(0xBF, template) == 0xBF)


def rand_range_test(rom, syms, check):
    """RandoRandRange is even across its range, not just inside it.

    Plain modulo would leave the low end of an awkward range twice as likely, so
    the counts, not merely the values, have to be checked.
    """
    bank, addr = syms["RandoRandRange"]

    def draws(limit, count):
        cpu = Cpu(rom, bank)
        state = syms["sRandoRngState"][1]
        for i in range(4):
            cpu.ram[state + i] = (0x12345678 >> (8 * i)) & 0xFF
        out = []
        for _ in range(count):
            cpu.c = limit
            cpu.steps = 0  # the guard counts a whole run, not a whole session
            cpu.run(addr)
            out.append(cpu.a)
        return out

    for limit in (2, 16, 24, 50, 151):
        seen = draws(limit, 400)
        check(f"rand range {limit}: stays inside the range",
              all(0 <= v < limit for v in seen), f"saw {min(seen)}..{max(seen)}")

    # Only ranges above 128 skew enough to separate from sampling noise here:
    # unfixed, 105 of the 151 starter sets draw twice as often as the other 46.
    # Smaller ranges are biased too (24 by 10%, 50 by 20%), but showing that
    # needs more draws than the interpreter can do in reasonable time.
    n = 30_000
    seen = draws(151, n)
    counts = [seen.count(v) for v in range(151)]
    expected = n / 151
    worst = max(abs(c - expected) / expected for c in counts)
    check("rand range 151: evenly spread", worst < 0.30,
          f"worst bucket {worst:.0%} off expected, bias would be 41%")

    check("rand range 0: terminates, gives 0", draws(0, 4) == [0] * 4)
    check("rand range 1: terminates, gives 0", draws(1, 4) == [0] * 4)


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


def palette_test(rom, syms, seed, check):
    """Alt palette flags are rerolled per map, in two stages.

    A map picks a density, then each of its 24 encounter slots rolls against it.
    The table is fitted to the hand placed data, so the totals should land near
    it: 44% of maps plain, about 17% of slots flagged overall.
    """
    bank, entry = syms["RandoRollWildPalettes"]
    flags = syms["wWildMonPalettes"][1]

    def roll(cur_map, off_flag=None):
        cpu = Cpu(rom, bank)
        set_seed(cpu, syms, seed)
        if off_flag:
            cpu.ram[syms["wRandoFlags"][1]] = ALL_FLAGS & ~(1 << RANDO_FLAG_BITS[off_flag])
        cpu.ram[syms["wCurMap"][1]] = cur_map
        cpu.ram[flags:flags + 3] = b"\xAB\xCD\xEF"  # must be overwritten
        cpu.run(entry)
        return bytes(cpu.ram[flags:flags + 3])

    maps = [roll(m) for m in range(68)]
    bits = [sum(bin(b).count("1") for b in m) for m in maps]
    plain = sum(1 for b in bits if b == 0)
    density = sum(bits) / (24 * len(bits))

    check("palettes: a map always rolls the same flags",
          roll(12) == roll(12))
    check("palettes: different maps differ",
          len({m for m in maps}) > len(maps) // 2,
          f"only {len({m for m in maps})} distinct across {len(maps)} maps")
    # the table has 7 of 16 entries at "never", and a sparse map can roll no
    # slots by chance, so the plain share sits at or a little above 44%
    check("palettes: plain maps land near the 44% the table asks for",
          0.30 <= plain / len(maps) <= 0.62,
          f"{plain} of {len(maps)} plain")
    check("palettes: overall density lands near 17%",
          0.10 <= density <= 0.26, f"{density:.1%}")
    check("palettes: some map comes out heavily coloured",
          max(bits) >= 12, f"densest map has {max(bits)} of 24")
    check("palettes: the wild gate switches it off",
          roll(12, "RANDO_WILD") == b"\xAB\xCD\xEF",
          "flags were rerolled with wild randomization off")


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


def all_off_test(rom, syms, seed, pool, index_of, check):
    """Every category disabled must retain vanilla species."""
    cpu = primed(rom, syms, seed, tuple(RANDO_FLAG_BITS))
    for category in CATEGORY_FLAGS:
        sample = [index_of["CHARMANDER"]] if category == "starter" else pool[:4] + pool[-4:]
        check(f"all off: {category} unchanged",
              all(category_lookup(cpu, syms, category, species) == species for species in sample))


def gate_test(rom, syms, seed, species_map, trainer_map, pool, index_of, check):
    """Disabling a category must leave every other one enabled."""
    cpus = {flag: primed(rom, syms, seed, flag) for flag in (None, *RANDO_FLAG_BITS)}
    sample = pool[:4] + pool[-4:]
    starter1 = index_of["CHARMANDER"]  # STARTER1 is the constant for it

    def mapped(category, off):
        cpu = cpus[off]
        if category == "starter":
            return category_lookup(cpu, syms, category, starter1) != starter1
        table = trainer_map if category == "trainer" else species_map
        return all(category_lookup(cpu, syms, category, s) == table[s] for s in sample)

    def unchanged(category, off):
        cpu = cpus[off]
        species = [starter1] if category == "starter" else sample
        return all(category_lookup(cpu, syms, category, s) == s for s in species)

    for category, flag in CATEGORY_FLAGS.items():
        check(f"gate: {category} on maps", mapped(category, None))
        check(f"gate: {category} off leaves the species alone", unchanged(category, flag))
        # the bits must be independent, or one row of the settings screen
        # silently switches off another category
        others = [c for c in CATEGORY_FLAGS if c != category]
        check(f"gate: {category} off reaches no other category",
              all(mapped(c, flag) for c in others))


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


def starter_sets_test(rom, syms, seed, starters, check):
    """Re-derive the rules from the source data, not from the generator."""
    from generate_species_pool import (parse_base_stat_files, parse_species_types,
                                       parse_type_chart, make_beats, parse_evolutions,
                                       parse_species_constants, flatten,
                                       STARTER_SET_PIECES, EEVEELUTIONS)
    sets = parse_starter_sets()
    types = parse_species_types(parse_base_stat_files())
    beats = make_beats(types, parse_type_chart())
    evolved = {flatten(v) for v in parse_evolutions().values() if v}
    pieces = {tuple(m) for _, m in STARTER_SET_PIECES}
    generated = [s for s in sets if s not in pieces]
    legendary = {"MOLTRES", "ARTICUNO", "ZAPDOS", "MEWTWO", "MEW"}

    check("starters: 151 sets emitted", len(sets) == 151, f"got {len(sets)}")
    # Each slot must be beaten by the *next* one, because Oak's Lab hands the
    # rival the next slot along and he is meant to have the advantage.
    bad = [s for s in generated
           if not (beats(s[1], s[0]) and beats(s[2], s[1]) and beats(s[0], s[2]))]
    check("starters: every generated set is a cycle the rival wins", not bad,
          "; ".join(" < ".join(s) for s in bad[:3]))
    pairs = [frozenset((s[i], s[j])) for s in sets
             for i in range(3) for j in range(i + 1, 3)]
    check("starters: no pair of species repeats across sets",
          len(pairs) == len(set(pairs)))
    check("starters: no evolved species outside the Eeveelutions",
          all(flatten(x) not in evolved or x in EEVEELUTIONS
              for s in generated for x in s))
    check("starters: Ditto never appears", all("DITTO" not in s for s in sets))
    # the one set whose right answer is known independently of the type chart
    check("starters: the vanilla set keeps its original order",
          ("CHARMANDER", "SQUIRTLE", "BULBASAUR") in set(sets))
    check("starters: no legendaries", all(not (legendary & set(s)) for s in sets))

    # level 5 moves, from the data: both sides of every rotation can do damage
    from generate_species_pool import (parse_moves, parse_learnsets, parse_level1_moves,
                                       STARTER_LEVEL)
    moves, learnsets = parse_moves(), parse_learnsets()
    level1 = parse_level1_moves(parse_base_stat_files())
    chart = parse_type_chart()

    def hurts(a, b):
        known = level1[a] + [m for lv, m in learnsets[flatten(a)] if lv <= STARTER_LEVEL]
        return any(moves[m][0] and all(chart.get((moves[m][1], t), 1.0) for t in types[b])
                   for m in known)

    stuck = [(s[i], s[(i + 1) % 3]) for s in sets for i in range(3)
             if not hurts(s[i], s[(i + 1) % 3]) or not hurts(s[(i + 1) % 3], s[i])]
    check("starters: in every rotation, each side can hurt the other at level 5",
          not stuck, f"{stuck[:4]}")

    # and the set the rom actually chose is one of them
    name_of = parse_species_constants()
    index = {v: k for k, v in name_of.items()}
    chosen = tuple(name_of.get(b, f"?{b}") for b in starters)
    check("starters: the chosen set is one of the emitted sets", chosen in set(sets),
          " > ".join(chosen))
    check("starters: same seed picks the same set",
          generate(rom, syms, seed)[2] == starters)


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


def trade_test(rom, syms, check):
    """Every in-game trade's reward follows the shuffle, as in R2, and never
    matches what it asks for."""
    trades = trade_table(rom, syms)
    count = len(trades)
    wrong, moved, self_trades, fallbacks = [], 0, [], 0
    for seed in ("TRADES", "AAAA", "B", "SWAPS"):
        species_map = generate(rom, syms, seed)[0]
        template = primed(rom, syms, seed)
        for which, (give, get) in enumerate(trades):
            got_give, got = run_trade(rom, syms, template, which, give, get)
            if got == got_give:
                self_trades.append((seed, give))
            want = get if species_map[get] == give else species_map[get]
            fallbacks += species_map[get] == give
            moved += got == want and got != get
            if got != want:
                wrong.append((seed, give, got))
    check("trades: the table parsed", count >= 5 and all(g and r for g, r in trades),
          f"{count} trades")
    check("trades: offers follow the table", not wrong, f"{wrong[:4]}")
    check("trades: no trade offers the species it asks for", not self_trades,
          f"{self_trades[:4]}")
    check("trades: offers do change", moved > count, f"{moved} moved, {fallbacks} fell back")

    # a request the offer would map onto: the trade keeps its vanilla offer
    give, get = species_map[trades[0][1]], trades[0][1]
    check("trades: an offer that would match the request stays vanilla",
          give != get and run_trade(rom, syms, template, 0, give, get)[1] == get)


def trade_request_test(rom, syms, check):
    """With TRADES on, each trade asks for a species from its pool as the grass
    has it this game: never its reward or a starter, an original request only
    when nothing else qualifies."""
    import generate_species_pool as gen
    names = {n: i for i, n in parse_species_constants().items()}
    trades = trade_table(rom, syms)
    originals = {give for give, _ in trades}
    tables = gen.parse_wild_tables()
    pools = [sorted(names[s] for s in gen.gate_sources(tables, maps, []))
             for _, maps in gen.TRADE_REQUEST_SOURCES]
    # the pools as the ROM holds them, in the generator's order
    table = rom_offset(syms, "RandoTradeRequestPools")
    bank = syms["RandoTradeRequestPools"][0]
    rom_pools = []
    for k in range(len(trades)):
        at = bank * 0x4000 + int.from_bytes(rom[table + 3 * k:table + 3 * k + 2], "little") - 0x4000
        rom_pools.append(list(rom[at:at + rom[table + 3 * k + 2]]))
    check("trade requests: a pool per trade, as generated",
          len(pools) == len(trades) and sorted(map(sorted, rom_pools)) == sorted(pools))
    wild_bit = 1 << RANDO_FLAG_BITS["RANDO_WILD"]
    trades_bit = 1 << RANDO_FLAG_BITS["RANDO_TRADES"]
    starters_bit = 1 << RANDO_FLAG_BITS["RANDO_STARTERS"]

    bad, unchanged, fell_back, total, varied = [], [], 0, 0, set()
    for seed in ["A", "AAAA", "GREEN", "SAVEDKEY", 0x12345678, "T0", "T1", "T2"]:
        species_map, _, starters, _ = generate(rom, syms, seed)
        template = primed(rom, syms, seed)
        for flags in (ALL_FLAGS, ALL_FLAGS & ~wild_bit, ALL_FLAGS & ~trades_bit,
                      ALL_FLAGS & ~(wild_bit | trades_bit), ALL_FLAGS & ~starters_bit):
            trio = set(starters) if flags & starters_bit else {names[n] for n in (
                "CHARMANDER", "SQUIRTLE", "BULBASAUR")}
            for which, (give, get) in enumerate(trades):
                got_give, got = run_trade(rom, syms, template, which, give, get, flags)
                reward = get if species_map[get] == give else species_map[get]
                if not flags & trades_bit:
                    if (got_give, got) != (give, get):
                        unchanged.append((seed, flags, which))
                    continue
                total += 1
                grass = {species_map[s] if flags & wild_bit else s for s in pools[which]}
                varied.add((which, got_give))
                if (got_give not in grass or got_give == got or got_give in trio
                        or got != reward):
                    bad.append((seed, flags, which, got_give))
                fell_back += got_give in originals
                if flags == ALL_FLAGS and run_trade(rom, syms, template, which, give, get,
                                                    flags) != (got_give, got):
                    bad.append((seed, flags, which, "differs on a second visit"))
    check("trade requests: TRADES off leaves both sides as they were", not unchanged,
          f"{unchanged[:3]}")
    check("trade requests: from the grass, never the reward or a starter, the reward "
          "unchanged, the same every time", not bad, f"{bad[:3]}")
    check("trade requests: each trade asks for several species across seeds",
          all(sum(1 for w, _ in varied if w == which) >= 3 for which in range(len(trades))))
    check(f"trade requests: an original request only for want of others ({fell_back} of {total})",
          fell_back * 20 < total)

    # Seed GREEN maps Route 6's Kangaskhan to Alakazam, an original request:
    # started on that candidate, the trade passes over it, reward unchanged.
    species_map = generate(rom, syms, "GREEN")[0]
    template = primed(rom, syms, "GREEN")
    kangaskhan, alakazam = names["KANGASKHAN"], names["ALAKAZAM"]
    which = next(w for w, p in enumerate(rom_pools) if kangaskhan in p)
    give, get = trades[which]
    got_give, got = run_trade(rom, syms, template, which, give, get,
                              start=rom_pools[which].index(kangaskhan))
    check("trade requests: seed GREEN turns Kangaskhan into Alakazam",
          species_map[kangaskhan] == alakazam)
    check("trade requests: seed GREEN, started on Kangaskhan, doesn't ask for Alakazam",
          got_give != alakazam and got == run_trade(rom, syms, template, which, give, get)[1])

    # The fallbacks, in a copy of the ROM with trade 0's pool cut down: only
    # original requests leaves the first of them; only the reward leaves the
    # original request.
    entry = table
    at = bank * 0x4000 + int.from_bytes(rom[entry:entry + 2], "little") - 0x4000
    give, get = trades[0]
    flags = ALL_FLAGS & ~wild_bit
    template = primed(rom, syms, "A")
    reward = run_trade(rom, syms, template, 0, give, get, flags)[1]
    picks = sorted(o for o in originals if o != reward)[:2]
    broken = bytearray(rom)
    broken[entry + 2] = 2
    broken[at:at + 2] = bytes(picks)
    got_give = run_trade(bytes(broken), syms, template, 0, give, get, flags, start=1)[0]
    check("trade requests: with only original requests left, takes the first tried",
          got_give == picks[1], f"{got_give} from {picks}")
    broken[entry + 2] = 1
    broken[at] = reward
    got_give = run_trade(bytes(broken), syms, template, 0, give, get, flags)[0]
    check("trade requests: with nothing that qualifies, keeps the original request",
          got_give == give, f"{got_give}")


def after_trade_text_test(rom, syms, check):
    """The follow-ups that name the requested species, or say it evolved,
    give way to neutral ones with TRADES on."""
    template = primed(rom, syms, "AAAA")
    trades_bit = 1 << RANDO_FLAG_BITS["RANDO_TRADES"]
    for name in ("AfterTrade2Text", "AfterTrade3Text"):
        n = name[len("AfterTrade")]
        for seeded, flags, want in ((False, ALL_FLAGS, f"AfterTrade{n}OriginalText"),
                                    (True, ALL_FLAGS & ~trades_bit, f"AfterTrade{n}OriginalText"),
                                    (True, ALL_FLAGS, f"AfterTradeNeutral{n}Text")):
            cpu = tm_state(rom, syms, template, seeded, flags)
            cpu.bank, entry = syms[name]
            cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
            cpu.pc = entry + 1  # past text_asm
            for _ in range(200_000):
                if cpu.pc == syms["PrintText"][1]:
                    break
                cpu.step()
            else:
                raise AssertionError(f"{name} printed nothing")
            check(f"after trade: {name}, seeded={seeded}, flags={flags:#04x} prints {want}",
                  cpu.get_hl() == syms[want][1])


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


def trainer_party_test(rom, syms, seed, trainer_map, check):
    """ReadTrainer changes only ordinary parties' species, and the teams it
    leaves alone keep their moves, bespoke ones included."""
    tc = (ROOT / "constants/trainer_constants.asm").read_text()
    off = int(re.search(r"DEF OPP_ID_OFFSET\s+EQU\s+(\d+)", tc).group(1))
    class_of = {name: int(n, 16) for name, n in
                re.findall(r"trainer_const (\w+)\s*;\s*\$([0-9A-Fa-f]+)", tc)}
    table = rom_offset(syms, "RandoOrdinaryTrainerClasses")
    ordinary = set(rom[table:rom.index(0xFF, table)])
    rivals = {class_of["RIVAL1"], class_of["RIVAL2"], class_of["RIVAL3"]}

    template = primed(rom, syms, seed)
    count = syms["wEnemyPartyCount"][1]
    moves = syms["wEnemyMon1Moves"][1]

    def read(state, class_id, number):
        cpu = Cpu(rom, syms["ReadTrainer"][0])
        if state is not None:
            cpu.ram[:] = state.ram
        cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
        cpu.ram[syms["wCurOpponent"][1]] = off + class_id
        cpu.ram[syms["wTrainerNo"][1]] = number
        cpu.ram[syms["wLinkState"][1]] = 0
        cpu.ram[syms["wLoneAttackNo"][1]] = 0
        cpu.run(syms["ReadTrainer"][1])
        n = cpu.ram[count]
        species = list(cpu.ram[count + 1:count + 1 + n])
        learned = [bytes(cpu.ram[moves + 44 * i:moves + 44 * i + 4]) for i in range(n)]
        return species, learned

    wrong_kept, wrong_changed, checked, movable = [], [], 0, 0
    for class_id, number, first in parse_trainer_parties():
        if class_id in rivals:
            continue  # rival_chain_test covers his starter slot
        exempt = class_id not in ordinary or first == "$FD"
        if not exempt and number > 2:
            continue  # a sample of each ordinary class keeps the run short
        vanilla = read(None, class_id, number)
        shuffled = read(template, class_id, number)
        checked += 1
        if exempt and shuffled != vanilla:
            wrong_changed.append((class_id, number))
        if exempt and any(trainer_map[s] != s for s in vanilla[0]):
            movable += 1
        if not exempt and shuffled[0] != [trainer_map[s] for s in vanilla[0]]:
            wrong_kept.append((class_id, number))
    check("trainers: bosses, custom movesets and other exempt parties stay vanilla",
          not wrong_changed and movable > 10,
          f"changed: {wrong_changed[:6]}; {movable} had species the table moves")
    check("trainers: ordinary parties map through the trainer table",
          not wrong_kept, f"not mapped: {wrong_kept[:6]} of {checked}")
    erika = [(c, n) for c, n, f in parse_trainer_parties() if c == class_of["ERIKA"]]
    check("trainers: Erika's parties, Arena ones included, are among those checked",
          erika and class_of["ERIKA"] not in ordinary)


def rival_chain_test(rom, syms, seed, starters, check):
    """The rival's starter must follow its own evolution line across his battles."""
    name_of = parse_species_constants()
    index = {v: k for k, v in name_of.items()}
    bank, entry = syms["RandoRemapPartySpecies"][0], syms["RandoRemapPartySpecies"][1]

    def call(species, opponent, rival_starter):
        cpu = Cpu(rom, bank)
        set_seed(cpu, syms, seed)
        cpu.ram[syms["hLoadedROMBank"][1]] = bank
        cpu.ram[syms["wCurOpponent"][1]] = opponent
        cpu.ram[syms["wRivalStarter"][1]] = rival_starter
        cpu.ram[syms["wCurPartySpecies"][1]] = species
        cpu.run(entry)
        return cpu.ram[syms["wCurPartySpecies"][1]]

    # trainer class ids from the constants, offset into opponent ids
    tc = (ROOT / "constants/trainer_constants.asm").read_text()
    off = int(re.search(r"DEF OPP_ID_OFFSET\s+EQU\s+(\d+)", tc).group(1))
    rival2 = off + int(re.search(r"trainer_const RIVAL2\s*;\s*\$([0-9A-Fa-f]+)", tc).group(1), 16)

    his = starters[0]  # the calls below say he took STARTER1
    stage1 = call(index["CHARMELEON"], rival2, index["CHARMANDER"])
    stage2 = call(index["CHARIZARD"], rival2, index["CHARMANDER"])
    base = call(index["CHARMANDER"], rival2, index["CHARMANDER"])

    evo = parse_starter_evolutions(rom, syms)
    check("rival: base stage is his starter", base == his,
          f"{name_of.get(base)} vs {name_of.get(his)}")
    check("rival: second stage is its evolution", stage1 == evo(his),
          f"{name_of.get(stage1)} vs {name_of.get(evo(his))}")
    check("rival: third stage is the one after", stage2 == evo(evo(his)),
          f"{name_of.get(stage2)} vs {name_of.get(evo(evo(his)))}")
    # a non-rival opponent must not get the substitution
    ordinary = call(index["CHARMELEON"], 0, index["CHARMANDER"])
    check("rival: ordinary trainers are unaffected", ordinary != stage1 or evo(his) == 0)

    # Oak fields the ball neither of them took: player STARTER1, rival STARTER2
    oak = off + int(re.search(r"trainer_const PROF_OAK\s*;\s*\$([0-9A-Fa-f]+)", tc).group(1), 16)
    cpu = Cpu(rom, bank)
    set_seed(cpu, syms, seed)
    cpu.ram[syms["hLoadedROMBank"][1]] = bank
    cpu.ram[syms["wCurOpponent"][1]] = oak
    cpu.ram[syms["wPlayerStarter"][1]] = index["CHARMANDER"]
    cpu.ram[syms["wRivalStarter"][1]] = index["SQUIRTLE"]
    cpu.ram[syms["wCurPartySpecies"][1]] = index["VENUSAUR"]
    cpu.run(entry)
    third = starters[2]
    check("Oak: his starter slot is the third ball's final stage",
          cpu.ram[syms["wCurPartySpecies"][1]] == evo(evo(third)),
          f"{name_of.get(cpu.ram[syms['wCurPartySpecies'][1]])} vs {name_of.get(evo(evo(third)))}")


def champion_moves_test(rom, syms, seed, check):
    """The champion's starter slot keeps the moves and PP of its new species
    through his custom moveset; his other slots still get theirs."""
    name_of = parse_species_constants()
    index = {v: k for k, v in name_of.items()}
    tc = (ROOT / "constants/trainer_constants.asm").read_text()
    off = int(re.search(r"DEF OPP_ID_OFFSET\s+EQU\s+(\d+)", tc).group(1))
    rival3 = off + int(re.search(r"trainer_const RIVAL3\s*;\s*\$([0-9A-Fa-f]+)", tc).group(1), 16)
    moves = syms["wEnemyMon1Moves"][1]
    pp = syms["wEnemyMon1PP"][1]
    count = syms["wEnemyPartyCount"][1]
    template = primed(rom, syms, seed)

    def read(state):
        cpu = Cpu(rom, syms["ReadTrainer"][0])
        if state is not None:
            cpu.ram[:] = state.ram
        cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
        cpu.ram[syms["wCurOpponent"][1]] = rival3
        cpu.ram[syms["wTrainerNo"][1]] = 1  # CHARIZARD last: he took STARTER1
        cpu.ram[syms["wRivalStarter"][1]] = index["CHARMANDER"]
        cpu.ram[syms["wLinkState"][1]] = 0
        before = None
        cpu.pc = syms["ReadTrainer"][1]
        cpu.push(0xF000)
        while cpu.pc != 0xF000:
            if (cpu.bank, cpu.pc) == syms["LoadTrainerMoveSet"]:
                before = bytes(cpu.ram[moves + 5 * 44:moves + 5 * 44 + 4] +
                               cpu.ram[pp + 5 * 44:pp + 5 * 44 + 4])
            cpu.step()
        n = cpu.ram[count]
        slots = [bytes(cpu.ram[moves + 44 * i:moves + 44 * i + 4] +
                       cpu.ram[pp + 44 * i:pp + 44 * i + 4]) for i in range(n)]
        return list(cpu.ram[count + 1:count + 1 + n]), slots, before

    vanilla_species, vanilla_slots, _ = read(None)
    species, slots, before = read(template)
    check("champion: his starter slot changed species",
          vanilla_species[5] == index["CHARIZARD"] and species[5] != vanilla_species[5],
          f"{name_of.get(species[5])}")
    check("champion: that slot keeps its own moves and PP",
          slots[5] == before and slots[5] != vanilla_slots[5],
          f"{slots[5].hex()} vs {before.hex() if before else None}")
    check("champion: the other slots keep the custom moveset",
          slots[:5] == vanilla_slots[:5] and species[:5] == vanilla_species[:5])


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


def hm_learners_test(rom, syms, pool, hm_learners, check):
    """The generator's HM learners agree with the assembled base stats, read via
    PokedexOrder. The generator's proof rests on them."""
    def rom_offset(name):
        bank, addr = syms[name]
        return bank * 0x4000 + (addr - 0x4000)
    base = rom_offset("BaseStats")
    num_dex = 151
    size, rest = divmod(rom_offset("NonDexMonsBaseStats") - base, num_dex)
    check("base stats entries are evenly sized", rest == 0)
    check("base stats entries are in dex order",
          all(rom[base + d * size] == d + 1 for d in range(num_dex)))
    dex_order = rom_offset("PokedexOrder")
    flags = parse_hm_flag_numbers()
    wrong = []
    for species in pool:
        dex = rom[dex_order + species - 1]
        tmhm = base + (dex - 1) * size + BASE_TMHM
        expected = 0
        for bit, move in enumerate(("CUT", "SURF", "STRENGTH")):
            n = flags[move] - 1
            if rom[tmhm + n // 8] & (1 << (n % 8)):
                expected |= 1 << bit
        if hm_learners.get(species, 0) != expected:
            wrong.append(f"${species:02X}: generator {hm_learners.get(species, 0)}, rom {expected}")
    check("HM learners match the rom", not wrong, "; ".join(wrong))


def parse_starter_evolutions(rom, syms):
    """RandoEvolvesTo straight out of the rom."""
    bank, addr = syms["RandoEvolvesTo"]
    base = bank * 0x4000 + (addr - 0x4000)
    def evo(species):
        nxt = rom[base + species]
        return nxt if nxt else species
    return evo


def species_hooks_test(rom, syms, check):
    """Run script paths up to their UI or party-allocation boundaries."""
    ids = {name: index for index, name in parse_species_constants().items()}
    template = primed(rom, syms, "HOOKTEST")
    species_map = generate(rom, syms, "HOOKTEST")[0]

    def fresh():
        cpu = Cpu(rom, 1)
        cpu.ram[:] = template.ram
        return cpu

    def until(cpu, entry, stop, ui=False):
        cpu.bank, cpu.pc = syms[entry]
        cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
        cpu.sp = 0xDFFF
        cpu.push(0xF000)
        for _ in range(100000):
            here = (0 if cpu.pc < 0x4000 else cpu.bank, cpu.pc)
            if here == syms[stop]:
                return
            if ui and here in (syms["DisplayPokedex"], syms["PrintText"], syms["YesNoChoice"]):
                if here == syms["DisplayPokedex"]:
                    cpu.ram[syms["wCurPartySpecies"][1]] = cpu.a
                if here == syms["YesNoChoice"]:
                    cpu.setf(z=True)
                cpu.pc = cpu.pop()
            else:
                cpu.step()
        raise AssertionError(f"{entry} never reached {stop}")

    for name in ("HITMONLEE", "HITMONCHAN"):
        cpu = fresh()
        until(cpu, f"FightingDojo{name.title()}PokeBallText.GetMon", "SetPokedexOwnedFlag", ui=True)
        check(f"gift: {name} preview and delivery agree",
              cpu.ram[syms["wCurPartySpecies"][1]] == species_map[ids[name]])

    for name in ("LAPRAS", "OMANYTE", "KABUTO", "AERODACTYL", "EEVEE", "MAGIKARP"):
        cpu = fresh()
        cpu.ram[syms["wPartyCount"][1]] = 6
        cpu.ram[syms["wBoxCount"][1]] = 20
        cpu.b, cpu.c = ids[name], 30
        until(cpu, "GivePokemon", "_GivePokemon.boxFull")
        check(f"gift: full box leaves {name} unmapped",
              cpu.ram[syms["wCurPartySpecies"][1]] == ids[name])
        cpu.ram[syms["wPartyCount"][1]] = 0
        cpu.b, cpu.c = ids[name], 30
        until(cpu, "GivePokemon", "SetPokedexOwnedFlag")
        check(f"gift: {name} retry maps once",
              cpu.ram[syms["wCurPartySpecies"][1]] == species_map[ids[name]])

    cpu = fresh()
    count = syms["wSuperRodCount"][1]
    entries = bytes((3, 10, ids["MAGIKARP"], 15, ids["POLIWAG"], 20, ids["GOLDEEN"]))
    cpu.ram[count:count + len(entries)] = entries
    cpu.bank = syms["RandoRemapSuperRodData"][0]
    cpu.run(syms["RandoRemapSuperRodData"][1])
    check("fishing: browser species map once and retain their levels",
          bytes(cpu.ram[count:count + 7]) == bytes((3, 10, species_map[ids["MAGIKARP"]],
                15, species_map[ids["POLIWAG"]], 20, species_map[ids["GOLDEEN"]])))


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


def encounter_rule_test(rom, syms, check):
    """Grass, water, rods and Power Plant statics map once; story battles and
    Bill's Garden pond don't; the AREA screen finds what the seed actually rolls."""
    ids = {name: index for index, name in parse_species_constants().items()}
    seed = "AAAA"
    template = primed(rom, syms, seed)
    species_map = generate(rom, syms, seed)[0]
    changed = [s for s in range(1, 191) if species_map[s] != s]
    moved = changed[0]

    def fresh():
        cpu = Cpu(rom, 1)
        cpu.ram[:] = template.ram
        return cpu

    def call(cpu, name):
        cpu.bank, entry = syms[name]
        cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
        cpu.steps = 0
        cpu.run(entry)

    # the map ids come from the code that tests them, so they can't drift
    bills_garden = rom[rom_offset(syms, "RandoRemapWildData") + 2]
    pond = rom_offset(syms, "BillsGardenPondHasMon")
    assert rom[pond] == 0xFA and rom[pond + 3] == 0xCB, "CheckEvent shape changed"
    champ_addr = rom[pond + 1] | rom[pond + 2] << 8
    champ_bit = (rom[pond + 4] >> 3) & 7

    grass = syms["wGrassMons"][1]
    cpu = fresh()
    cpu.ram[syms["wGrassRate"][1]] = 25
    cpu.ram[syms["wWaterRate"][1]] = 25
    pikachu = bytes(v for _ in range(20) for v in (30, ids["PIKACHU"]))
    cpu.ram[grass:grass + 20] = bytes((5, moved) * 10)
    cpu.ram[syms["wWaterMons"][1]:syms["wWaterMons"][1] + 20] = pikachu[:20]
    cpu.e = bills_garden
    call(cpu, "RandoRemapWildData")
    check("wild: Bill's Garden pond keeps its Pikachu and its other buffer",
          bytes(cpu.ram[syms["wWaterMons"][1]:syms["wWaterMons"][1] + 20]) == pikachu[:20]
          and bytes(cpu.ram[grass:grass + 20]) == bytes((5, moved) * 10))

    cpu = fresh()
    cpu.a, cpu.b, cpu.c = 1, 20, moved
    cpu.bank, cpu.pc = syms["RodResponse"]
    cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
    cpu.push(0xF000)
    while (cpu.bank if cpu.pc >= 0x4000 else 0, cpu.pc) != syms["RodResponse.next"]:
        cpu.step()
    check("fishing: a bite maps its species once and keeps its level",
          cpu.ram[syms["wCurOpponent"][1]] == species_map[moved]
          and cpu.ram[syms["wCurEnemyLevel"][1]] == 20)

    for name in ("VOLTORB", "ELECTRODE", "ZAPDOS"):
        cpu = fresh()
        cpu.ram[syms["wCurOpponent"][1]] = ids[name]
        call(cpu, "RandoRemapStaticOpponent")
        expected = species_map[ids[name]]
        check(f"static: Power Plant {name} maps through the wild table",
              cpu.ram[syms["wCurOpponent"][1]] == expected
              and cpu.ram[syms["wEnemyMonOrTrainerClass"][1]] == expected)
    check("static: legendaries stand", species_map[ids["ZAPDOS"]] == ids["ZAPDOS"])

    cpu = fresh()
    cpu.ram[syms["wCurOpponent"][1]] = moved
    cpu.bank, cpu.pc = syms["InitOpponent"]
    cpu.push(0xF000)
    while (cpu.bank, cpu.pc) != syms["InitBattleCommon"]:
        cpu.step()
    check("static: script battles keep the species they name",
          cpu.ram[syms["wCurPartySpecies"][1]] == moved)

    # AREA: what the seed rolls on each map, Bill's Garden pond left alone
    tables = rom_wild_tables(rom, syms)
    rolled = [tuple(set(t) if m == bills_garden else {species_map[s] for s in t}
                    for t in pair) for m, pair in enumerate(tables)]
    route23_grass = rolled[[m for m, pair in enumerate(tables)
                            if pair[0].count(ids["CHANSEY"]) == 7][0]][0]
    sample = sorted(route23_grass | {ids["PIKACHU"], species_map[ids["PIKACHU"]], moved})
    for champ in (False, True):
        wrong = []
        for shown in sample:
            expect = []
            for kind in (0, 1):
                maps = [m for m, pair in enumerate(rolled)
                        if shown in pair[kind] and (m != bills_garden or champ)]
                expect.append(maps)
            cpu = fresh()
            if champ:
                cpu.ram[champ_addr] |= 1 << champ_bit
            cpu.ram[syms["wPokedexNum"][1]] = shown
            call(cpu, "RandoUnmapPokedexNum")
            cpu.ram[syms["wTownMapAreaTypeFlags"][1]] = 0
            call(cpu, "CheckHasGrassCaveWater")
            flags = cpu.ram[syms["wTownMapAreaTypeFlags"][1]]
            found = []
            for kind, entry in ((0, "FindGrassCaveLocations"), (1, "FindWaterLocations")):
                call(cpu, entry)
                buf = syms["wBuffer"][1]
                found.append(list(cpu.ram[buf:cpu.ram.index(0xFF, buf)]))
            call(cpu, "RandoRemapPokedexNum")
            if (sorted(found[0]) != expect[0] or sorted(found[1]) != expect[1]
                    or bool(flags & 0x10) != bool(expect[0])
                    or bool(flags & 0x20) != bool(expect[1])
                    or cpu.ram[syms["wPokedexNum"][1]] != shown):
                wrong.append(f"${shown:02X}")
        check(f"area: flags and locations match actual rolls "
              f"({'after' if champ else 'before'} Champion)", not wrong, " ".join(wrong))


def prize_king_test(rom, syms, check):
    """Run recognition, name loading and dialogue selection up to the learnset UI."""
    ids = {name: index for index, name in parse_species_constants().items()}
    template = primed(rom, syms, "AAAA")
    pool = parse_pool()[0]
    table = syms["sRandoShuffle"][1]
    bank, addr = syms["MonsterNames"]
    names = bank * 0x4000 + addr - 0x4000
    prizes = ("Jynx", "Electabuzz", "Tangela", "Dratini", "Ditto", "Porygon")
    for prize in prizes:
        original = ids[prize.upper()]
        mapped = template.ram[table + pool.index(original)]
        for seed, flags in GIFT_FLAG_CASES:
            randomized = seed and flags & GIFT_BIT
            actual = mapped if randomized else original
            cpu = Cpu(rom, 1)
            cpu.ram[:] = template.ram
            if not seed:
                cpu.ram[syms["wRandoSeedText"][1]] = 0
            cpu.ram[syms["wRandoFlags"][1]] = flags
            cpu.ram[syms["wCurPartySpecies"][1]] = actual
            cpu.bank, cpu.pc = syms["GameCornerPrizeRoomPrizeKingText.checkPrize"]
            cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
            printed = []
            for _ in range(10000):
                here = (0 if cpu.pc < 0x4000 else cpu.bank, cpu.pc)
                if here == syms["IndexToPokedex"]:
                    break
                if here == syms["PrintText"]:
                    buf = syms["wNameBuffer"][1]
                    printed.append(((cpu.bank, cpu.get_hl()), bytes(cpu.ram[buf:buf + 10])))
                    cpu.pc = cpu.pop()  # Stub only the text UI; name loading runs normally.
                else:
                    cpu.step()
            else:
                raise AssertionError("Prize King did not reach the learnset lookup")
            text = "RandoPrizeKingGenericText" if randomized else f"{prize}PrizeKingText"
            expected_name = rom[names + (actual - 1) * 10:names + actual * 10]
            check(f"Prize King: {prize}, seed={seed}, flags={flags} dialogue and name",
                  printed == [(syms[text], expected_name)])
            check(f"Prize King: {prize}, seed={seed}, flags={flags} unlocks selected species",
                  cpu.ram[syms["wPokedexNum"][1]] == actual and
                  cpu.ram[syms["wCurPartySpecies"][1]] == actual)


def presentation_test(rom, syms, check):
    """Execute every gift text selector with vanilla, disabled, and enabled
    states: the randomizer line, naming what the gift became, only when it
    changed."""
    src = (ROOT / "engine/randomizer/randomizer.asm").read_text()
    wrappers = re.findall(r"^\trando_gift_text (\w+), (\w+),", src, re.M)
    index_of = {v: k for k, v in parse_species_constants().items()}
    species_map = generate(rom, syms, "TEXTTEST")[0]
    template = primed(rom, syms, "TEXTTEST")
    names = rom_offset(syms, "MonsterNames")
    name_buf = syms["wNameBuffer"][1]
    check("text: every gift wrapper found", len(wrappers) == 5, f"{wrappers}")
    # (label, vanilla gift, whether the randomized line names the new species)
    selectors = [(name, species, True) for name, species in wrappers]
    selectors.append(("RandoMagikarpGladText", "MAGIKARP", False))
    for name, species, names_it in selectors:
        vanilla = index_of[species]
        moved = species_map[vanilla]
        for seed, flags in GIFT_FLAG_CASES:
            bank, entry = syms[name]
            cpu = Cpu(rom, bank)
            if seed:
                cpu.ram[:] = template.ram
            cpu.ram[syms["wRandoFlags"][1]] = flags
            cpu.ram[syms["hLoadedROMBank"][1]] = bank
            assert cpu.rd(entry) == 8  # TX_ASM: the text engine enters the following code
            cpu.pc = entry + 1
            for _ in range(200_000):
                if cpu.pc == syms["PrintText"][1]:
                    break
                cpu.step()
            else:
                raise AssertionError(f"{name} did not select a text")
            randomized = seed and flags & GIFT_BIT and moved != vanilla
            selected = "randomized" if randomized else "original"
            named = (not randomized or not names_it or
                     bytes(cpu.ram[name_buf:name_buf + 10]).rstrip(b"\x50")
                     == rom[names + (moved - 1) * 10:names + moved * 10].rstrip(b"\x50"))
            check(f"text: {name}, seed={seed}, flags={flags} uses {selected}",
                  cpu.get_hl() == syms[f"{name}.{selected}"][1] and named)


TM01 = 0xC9
NUM_TMS = 50
TMS_BIT = 1 << RANDO_FLAG_BITS["RANDO_TMS"]
# (seeded, flags), as for gifts
TM_FLAG_CASES = ((False, ALL_FLAGS), (True, 0), (True, ALL_FLAGS & ~TMS_BIT),
                 (True, TMS_BIT), (True, ALL_FLAGS))


def tm_table(rom, syms, seed):
    addr = syms["sRandoTms"][1]
    return list(primed(rom, syms, seed).ram[addr:addr + NUM_TMS])


def tm_order_test(rom, syms, check):
    """Each seed swaps TMs by a permutation: every TM is still somewhere."""
    seeds = ["A", "AAAA", "SAVEDKEY", 0x12345678, 0xDEADBEEF]
    tables = {seed: tm_table(rom, syms, seed) for seed in seeds}
    for seed, table in tables.items():
        check(f"TMs: seed {seed} is a permutation of the 50 TMs",
              sorted(table) == list(range(NUM_TMS)), f"{table}")
        moved = sum(1 for i, t in enumerate(table) if t != i)
        check(f"TMs: seed {seed} moves most TMs", moved > NUM_TMS // 2,
              f"only {moved} moved")
    check("TMs: the same seed gives the same order",
          tm_table(rom, syms, "AAAA") == tables["AAAA"])
    check("TMs: different seeds give different orders",
          len({tuple(t) for t in tables.values()}) == len(tables))


def tm_state(rom, syms, template, seeded, flags):
    cpu = Cpu(rom, 1)
    cpu.ram[:] = template.ram
    if not seeded:
        cpu.ram[syms["wRandoSeedText"][1]] = 0
    cpu.ram[syms["wRandoFlags"][1]] = flags
    return cpu


def tm_give_test(rom, syms, check):
    """GiveItem swaps a TM, and nothing else, before it names the item."""
    template = primed(rom, syms, "AAAA")
    table = tm_table(rom, syms, "AAAA")
    stop = syms["GiveItem.notATm"][1]
    items = [(TM01 + i, i) for i in (0, 5, 33, NUM_TMS - 1)]
    items += [(TM01 - 1, None), (TM01 + NUM_TMS, None), (0x01, None), (0x14, None)]
    for seeded, flags in TM_FLAG_CASES:
        on = seeded and flags & TMS_BIT
        for item, index in items:
            cpu = tm_state(rom, syms, template, seeded, flags)
            cpu.b, cpu.c = item, 7
            cpu.set_de(0x1234)
            cpu.ram[syms["hLoadedROMBank"][1]] = 1
            cpu.pc = syms["GiveItem"][1]
            for _ in range(200_000):
                if cpu.pc == stop:
                    break
                cpu.step()
            else:
                raise AssertionError("GiveItem did not reach its TM hook's end")
            expected = TM01 + table[index] if on and index is not None else item
            check(f"TMs: GiveItem ${item:02X}, seeded={seeded}, flags={flags:#04x}",
                  (cpu.b, cpu.c, cpu.get_de(), cpu.ram[syms["hLoadedROMBank"][1]])
                  == (expected, 7, 0x1234, 1),
                  f"b=${cpu.b:02X} c={cpu.c} de=${cpu.get_de():04X}")


def tm_prize_test(rom, syms, check):
    """The Game Corner names the TM that GiveItem will hand over."""
    src = (ROOT / "engine/events/prize_menu.asm").read_text()
    names = src.count("call GetItemName")
    hooked = src.count("callfar RandoRemapNamedTm\n\tcall GetItemName")
    check("TMs: every Game Corner TM name is remapped first",
          names == hooked == 4, f"{hooked} of {names}")
    # the confirm prompt restores the slot's own TM, or GiveItem swaps it twice
    check("TMs: the prize prompt hands GiveItem the slot's own TM",
          "callfar RandoRemapNamedTm\n\tcall GetItemName\n\tpop af\n"
          "\tld [wNamedObjectIndex], a" in src)
    template = primed(rom, syms, "AAAA")
    table = tm_table(rom, syms, "AAAA")
    named = syms["wNamedObjectIndex"][1]
    for item in (TM01 + 14, TM01 + 22, TM01 - 1, 0x01):
        for seeded, flags in TM_FLAG_CASES:
            cpu = tm_state(rom, syms, template, seeded, flags)
            cpu.ram[named] = item
            bank, entry = syms["RandoRemapNamedTm"]
            cpu.bank = bank
            cpu.run(entry)
            is_tm = TM01 <= item < TM01 + NUM_TMS
            expected = (TM01 + table[item - TM01]
                        if seeded and flags & TMS_BIT and is_tm else item)
            check(f"TMs: prize name ${item:02X}, seeded={seeded}, flags={flags:#04x}",
                  cpu.ram[named] == expected)


def tm_text_test(rom, syms, check):
    """Each TM explanation keeps its own line unless the TM changed; then the
    shared line names the TM that arrived and the move it teaches."""
    src = (ROOT / "engine/randomizer/randomizer.asm").read_text()
    wrappers = re.findall(r"^\trando_tm_text (\w+),", src, re.M)
    # 17 explanations, Koga's and Blaine's advice, and the robbed house's two
    check("TMs: every TM explanation has a wrapper", len(wrappers) == 21,
          f"{len(wrappers)}: {wrappers}")
    template = primed(rom, syms, "TEXTTEST")
    table = tm_table(rom, syms, "TEXTTEST")
    moves = rom_offset(syms, "TechnicalMachines")
    name_bank, _ = syms["MoveNameJumpTable"]
    name_table = rom_offset(syms, "MoveNameJumpTable")
    string_buf = syms["wStringBuffer"][1]
    name_buf = syms["wNameBuffer"][1]
    stop = syms["PrintText_NoCreatingTextBox"][1]
    changed = 0

    def move_name(move):
        ptr = name_table + 2 * (move - 1)
        addr = rom[ptr] | rom[ptr + 1] << 8
        at = addr if addr < 0x4000 else name_bank * 0x4000 + addr - 0x4000
        return rom[at:rom.index(0x50, at)]

    for name in wrappers:
        bank, entry = syms[name]
        at = bank * 0x4000 + entry - 0x4000
        assert rom[at] == 8 and rom[at + 1] == 0x3E  # text_asm, ld a, the source's TM
        index = rom[at + 2] - TM01
        assert 0 <= index < NUM_TMS
        moved = table[index]
        changed += moved != index
        for seeded, flags in TM_FLAG_CASES:
            cpu = tm_state(rom, syms, template, seeded, flags)
            cpu.bank = bank
            cpu.ram[syms["hLoadedROMBank"][1]] = bank
            cpu.pc = entry + 1
            for _ in range(200_000):
                if cpu.pc == stop:
                    break
                cpu.step()
            else:
                raise AssertionError(f"{name} did not select a text")
            randomized = seeded and flags & TMS_BIT and moved != index
            selected = "randomized" if randomized else "original"
            ok = cpu.get_hl() == syms[f"{name}.{selected}"][1]
            if randomized:
                digits = bytes(0xF6 + int(d) for d in f"{moved + 1:02d}")
                ok &= bytes(cpu.ram[string_buf:string_buf + 5]) == b"\x93\x8C" + digits + b"\x50"
                expected = move_name(rom[moves + moved])
                ok &= bytes(cpu.ram[name_buf:name_buf + len(expected) + 1]) == expected + b"\x50"
            check(f"TMs: {name}, seeded={seeded}, flags={flags:#04x} uses {selected}", ok)
    check("TMs: the text seed changes some explained TM", changed > 0)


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


def pickup_roll_test(rom, syms, check):
    """A spot rolls within its own item's tier, the same way every time."""
    import generate_species_pool as gen
    ids = gen.parse_item_ids()
    tiers = {ids[item]: tier for item, tier in gen.item_tiers().items()}
    members = {t: {i for i, tier in tiers.items() if tier == t} for t in set(tiers.values())}
    template = primed(rom, syms, "AAAA")
    keys = [(m, s) for m in range(0, 240, 7) for s in range(1, 16, 2)] + list(range(0, 69, 3))
    for item in (ids["POTION"], ids["REVIVE"], ids["RARE_CANDY"]):
        rolls = [roll_item(rom, syms, template, item, k) for k in keys]
        tier = members[tiers[item]]
        check(f"items: ${item:02X} always rolls within its tier",
              all(r in tier for r in rolls), f"{set(rolls) - tier}")
        check(f"items: ${item:02X} rolls vary across spots",
              len(set(rolls)) >= min(len(tier), 6), f"{sorted(set(rolls))}")
        check(f"items: ${item:02X} rolls the same twice",
              [roll_item(rom, syms, template, item, k) for k in keys[:12]] == rolls[:12])
    other = primed(rom, syms, "SAVEDKEY")
    check("items: another seed rolls differently",
          [roll_item(rom, syms, other, ids["RARE_CANDY"], k) for k in keys]
          != [roll_item(rom, syms, template, ids["RARE_CANDY"], k) for k in keys])
    fixed = [(n, ids[n]) for n in ("CARD_KEY", "SECRET_KEY", "GOLD_TEETH", "MASTER_BALL")]
    fixed += [("HM01", TM01 - 5), ("TM01", TM01), ("TM50", TM01 + NUM_TMS - 1)]
    for name, item in fixed:
        check(f"items: {name} is never swapped",
              all(roll_item(rom, syms, template, item, k) == item for k in keys[:20]))
    for seeded, flags in ITEM_FLAG_CASES:
        on = seeded and flags & ITEMS_BIT
        rolls = [roll_item(rom, syms, template, ids["RARE_CANDY"], k, seeded, flags)
                 for k in keys[:20]]
        check(f"items: seeded={seeded}, flags={flags:#04x} {'swaps' if on else 'keeps'}",
              (rolls != [ids["RARE_CANDY"]] * 20) if on else
              rolls == [ids["RARE_CANDY"]] * 20)


def cerulean_robbery_test(rom, syms, check):
    """The robbed man looks for the TM the ROCKET hands back in this game."""
    template = primed(rom, syms, "AAAA")
    # text_asm, then ld e with the stolen TM's index
    stolen = TM01 + rom[rom_offset(syms, "CeruleanTrashedHouseFishingGuruText") + 2]
    assert stolen == TM01 + 27, "the robbed man should be missing TM28"
    returned = TM01 + tm_table(rom, syms, "AAAA")[27]
    check("robbery: seed AAAA changes the stolen TM", returned != stolen)
    name = "CeruleanTrashedHouseFishingGuruText"
    for seeded, flags in TM_FLAG_CASES:
        on = seeded and flags & TMS_BIT
        recovered = returned if on else stolen
        for bag, label in (([], "empty bag"), ([stolen], "TM28 bought elsewhere"),
                           ([returned], "the returned TM"),
                           ([0x14, returned, 0x04], "the returned TM among others")):
            cpu = tm_state(rom, syms, template, seeded, flags)
            at = syms["wNumBagItems"][1]
            cpu.ram[at] = len(bag)
            for i, item in enumerate(bag):
                cpu.ram[at + 1 + 2 * i:at + 3 + 2 * i] = bytes((item, 1))
            cpu.ram[at + 1 + 2 * len(bag)] = 0xFF
            cpu.bank, entry = syms[name]
            cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
            cpu.pc = entry + 1
            for _ in range(200_000):
                if cpu.pc == syms["PrintText"][1]:
                    break
                cpu.step()
            else:
                raise AssertionError("the robbed man did not speak")
            has_it = recovered in bag
            expected = "WhatsLostIsLostText" if has_it else "TheyStoleATMText"
            check(f"robbery: {label}, seeded={seeded}, flags={flags:#04x}",
                  cpu.get_hl() == syms[f"{name}.{expected}"][1])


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


def shop_test(rom, syms, check):
    """SHOPS rerolls each changeable list within its slots' pools, the same way
    every visit, and leaves everything else alone."""
    import rando_shops
    ids = item_ids()
    lists = rando_shops.parse_marts()
    shops, _ = rando_shops.build()
    policies = rando_shops.POLICIES

    # the table in the ROM is the one the generator built
    table = rom_offset(syms, "RandoShopLists")
    banks = set()
    for k, (shop_id, label, _, items, slots) in enumerate(shops):
        entry = rom[table + 6 * k:table + 6 * k + 6]
        bank, addr = syms[label]
        banks.add(bank)
        start = bank * 0x4000 + addr - 0x4000 + 1 if addr >= 0x4000 else addr + 1
        ok = (entry[0] == shop_id and entry[1] == bank and
              int.from_bytes(entry[2:4], "little") == addr + 1 and
              list(rom[start:start + len(items) + 2]) ==
              [len(items)] + [ids[i] for i in items] + [0xFF])
        check(f"shops: {label} is in the table at its list", ok)
    check("shops: the lists sit in more than one ROM bank", len(banks) > 1, f"{banks}")
    check("shops: every list has a policy, the diner and Viridian left out",
          set(lists) == set(policies) and "CeladonDinerMenu" not in [s[1] for s in shops]
          and "ViridianMartClerkText" not in [s[1] for s in shops])

    seeds = ["A", "AAAA", "SAVEDKEY", "SHOPS", 0x12345678] + [f"S{n}" for n in range(15)]
    templates = {seed: primed(rom, syms, seed) for seed in seeds}
    for shop_id, label, stage, items, slots in shops:
        original = [ids[i] for i in items] + [0xFF]
        pools = {n: {ids[i] for i in pool} for n, pool in slots}
        results, bad, banks_ok = [], [], True
        for seed in seeds:
            stock, bank_ok = open_shop(rom, syms, templates[seed], label)
            banks_ok &= bank_ok
            results.append(tuple(stock))
            if (len(stock) != len(original) or stock[-1] != 0xFF
                    or len(set(stock[:-1])) != len(stock) - 1
                    or any(stock[n] != original[n] for n in range(len(items)) if n not in pools)
                    or any(stock[n] not in pools[n] for n in pools)):
                bad.append((seed, stock))
        again = tuple(open_shop(rom, syms, templates[seeds[0]], label)[0])
        check(f"shops: {label} keeps its length, fixed slots and pools, no repeats",
              not bad, f"{bad[:2]}")
        check(f"shops: {label} restores the caller's bank", banks_ok)
        check(f"shops: {label} sells the same on a second visit", again == results[0])
        if any(len(p) > 1 for p in pools.values()):
            check(f"shops: {label} varies with the seed",
                  len(set(results)) > 1 and any(r != tuple(original) for r in results))
        off = [tuple(open_shop(rom, syms, templates[seeds[0]], label, *case)[0])
               for case in ((True, ALL_FLAGS, 0), (False, ALL_FLAGS, SHOPS_BIT))]
        check(f"shops: {label} is untouched with SHOPS off or in an ordinary game",
              off == [tuple(original)] * 2)
        tms = [tuple(open_shop(rom, syms, templates[seeds[0]], label, True, flags)[0])
               for flags in (ALL_FLAGS & ~TMS_BIT, TMS_BIT)]
        check(f"shops: {label} doesn't depend on TMS", tms == [results[0]] * 2)

    # lists the table leaves alone, SHOPS on
    for label in ("ViridianMartClerkText", "CeladonMart4FClerkText", "IndigoGymGuideShop",
                  "IndigoGymGuideSonShop2", "CeladonDinerMenu"):
        original = [ids[i] for i in lists[label]] + [0xFF]
        same = all(open_shop(rom, syms, templates[seed], label)[0] == original
                   for seed in seeds[:5])
        check(f"shops: {label} never changes", same)

    # A pool that can't fill its slot puts the whole original list back. The
    # generator rules it out, so break one in a copy of the ROM: Cerulean's
    # last-rolled slot draws only an item a fixed slot already sells.
    shop_id, label, _, items, slots = next(s for s in shops if s[1] == "CeruleanMartClerkText")
    fixed = next(i for i, p in zip(items, policies[label][2]) if p == "F")
    first = rom_offset(syms, f"RandoShop{shop_id}Slots")
    last_pool = rom[first + 3 * (len(slots) - 1) + 1]
    entry = rom_offset(syms, "RandoShopPools") + 3 * last_pool
    pool_at = syms["RandoShopPools"][0] * 0x4000 + int.from_bytes(rom[entry:entry + 2], "little") - 0x4000
    broken = bytearray(rom)
    broken[entry + 2] = 1
    broken[pool_at] = ids[fixed]
    stock = open_shop(bytes(broken), syms, templates["A"], label)[0]
    check(f"shops: a slot that can't be filled puts {label} back as it was",
          stock == [ids[i] for i in items] + [0xFF], f"{stock}")


def pickup_data_test(rom, syms, check):
    """The assembled tier table agrees with the assembled prices and key item
    flags, and every placed item is either swappable or left alone."""
    import generate_species_pool as gen
    ids = gen.parse_item_ids()
    tier_of = rom_offset(syms, "RandoItemTierOf")
    prices = rom_offset(syms, "ItemPrices")
    keys = rom_offset(syms, "KeyItemFlags")
    bounds = gen.ITEM_TIER_BOUNDS
    overrides = {ids[n]: t for n, t in gen.ITEM_TIER_OVERRIDES.items()}
    placed = {ids[i] for i in gen.pickup_items()}
    table_size = len(re.findall(r"^\tdb \d+", (ROOT / "data/randomizer/species_pool.asm")
                                .read_text().split("RandoItemTierOf::")[1]
                                .split("assert_table_length")[0], re.M))
    wrong = []
    for item in range(1, max(placed) + 1):
        tier = rom[tier_of + item] if item < table_size else 0
        is_key = rom[keys + (item - 1) // 8] >> ((item - 1) % 8) & 1
        p = rom[prices + 3 * (item - 1):prices + 3 * item].hex()
        price = int(p) if p.isdigit() else 0
        if item in placed and not is_key:
            want = overrides.get(item, 1 + sum(price >= b for b in bounds))
        else:
            want = 0
        if tier != want:
            wrong.append(f"${item:02X} tier {tier}, want {want}")
    check("items: tiers agree with the assembled prices and key item flags", not wrong,
          ", ".join(wrong))
    template = primed(rom, syms, "AAAA")
    keys_placed = sorted({i for i in placed
                          if rom[keys + (i - 1) // 8] >> ((i - 1) % 8) & 1})
    check("items: the placed key items include the Lift Key and Silph Scope",
          {ids["LIFT_KEY"], ids["SILPH_SCOPE"]} <= set(keys_placed))
    spots = [(m, s) for m in range(0, 240, 11) for s in range(1, 16, 3)]
    for item in keys_placed:
        check(f"items: placed key item ${item:02X} is never swapped",
              all(roll_item(rom, syms, template, item, k) == item for k in spots))


def pickup_hook_test(rom, syms, check):
    """Both pickup routines hand over, and name, what the spot rolls."""
    import generate_species_pool as gen
    ids = gen.parse_item_ids()
    template = primed(rom, syms, "AAAA")
    candy = ids["RARE_CANDY"]
    for seeded, flags in ITEM_FLAG_CASES:
        # a ball: sprite 3 on map 51, holding four
        expected = roll_item(rom, syms, template, candy, (51, 3), seeded, flags)
        cpu = tm_state(rom, syms, template, seeded, flags)
        cpu.ram[syms["wCurMap"][1]] = 51
        cpu.ram[syms["hSpriteIndex"][1]] = 3
        cpu.ram[syms["wSpriteToggleableObjectIndices"][1] + 3] = 0x10
        cpu.ram[syms["wMapSpriteExtraData"][1] + 4] = candy
        cpu.c = 4
        cpu.bank, cpu.pc = syms["PickUpItemCommon"]
        cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
        for _ in range(200_000):
            if cpu.pc == syms["GiveItem"][1]:
                break
            cpu.step()
        else:
            raise AssertionError("PickUpItemCommon did not reach GiveItem")
        check(f"items: ball hands over its roll, seeded={seeded}, flags={flags:#04x}",
              (cpu.b, cpu.c) == (expected, 4), f"b=${cpu.b:02X} c={cpu.c}")

        # a hidden spot: the fifth in HiddenItemCoords
        index = 4
        at = rom_offset(syms, "HiddenItemCoords") + 3 * index
        cur_map, y, x = rom[at:at + 3]
        expected = roll_item(rom, syms, template, candy, index, seeded, flags)
        cpu = tm_state(rom, syms, template, seeded, flags)
        cpu.ram[syms["wCurMap"][1]] = cur_map
        cpu.ram[syms["wHiddenEventY"][1]] = y
        cpu.ram[syms["wHiddenEventX"][1]] = x
        cpu.ram[syms["wHiddenEventFunctionArgument"][1]] = candy
        flag_bytes = syms["wObtainedHiddenItemsFlags"][1]
        cpu.ram[flag_bytes:flag_bytes + 16] = bytes(16)
        cpu.bank, entry = syms["HiddenItemsInit"]
        cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank
        cpu.run(entry)
        check(f"items: hidden spot names and keeps its roll, seeded={seeded}, flags={flags:#04x}",
              cpu.ram[syms["wHiddenItemOrCoinsIndex"][1]] == index and
              cpu.ram[syms["wHiddenEventFunctionArgument"][1]] == expected and
              cpu.ram[syms["wNamedObjectIndex"][1]] == expected)


def settings_runtime_test(rom, syms, check):
    cpu = Cpu(rom, syms["RandoSettingArrowCoord"][0])
    tilemap = syms["wTileMap"][1]
    table = rom_offset(syms, "RandoSettingCursors")
    for mask in (0, ALL_ROWS, 0b101010101, 0b010101010, 0b000001111, 0b111110000):
        for row in range(NUM_ROWS):
            cpu.ram[syms["wRandoFlags"][1]] = mask & 0xFF
            cpu.ram[syms["wRandoFlags2"][1]] = mask >> 8
            cpu.e = row
            cpu.run(syms["RandoSettingArrowCoord"][1])
            pair = table + 4 * row + (0 if mask & (1 << row) else 2)
            check(f"settings: flags {mask:09b}, row {row} arrow matches positive bit",
                  cpu.get_hl() == int.from_bytes(rom[pair:pair + 2], "little"))
    cpu.bank = syms["DisplayNamingScreenWrap.checkSeedLength"][0]
    cpu.ram[syms["wNamingScreenNameLength"][1]] = 8
    buf = syms["wStringBuffer"][1]
    cpu.ram[buf:buf + 9] = encode_seed("EIGHTCHR") + b"\x50"
    cpu.set_hl(buf + 8)
    cpu.run(syms["DisplayNamingScreenWrap.checkSeedLength"][1])
    check("seed UI: ninth character is rejected", cpu.ram[buf + 8] == 0x50)


def settings_input_test(rom, syms, check):
    """Drive the settings screen with key presses and read what it chose."""
    A, B, START, RIGHT, LEFT, DOWN = 0x01, 0x02, 0x08, 0x10, 0x20, 0x80
    bit = {name: 1 << b for name, b in RANDO_FLAG_BITS.items()}
    frame = {syms["_DelayFrame"][1], syms["DelayFrame"][1]}
    joypad = syms["JoypadLowSensitivity"][1]
    joy5 = syms["hJoy5"][1]

    def choose(keys):
        cpu = Cpu(rom, syms["RandoSettingsMenu"][0])
        keys = list(keys)
        cpu.pc = syms["RandoSettingsMenu"][1]
        cpu.push(0xF000)
        for _ in range(500_000):
            if cpu.pc == 0xF000:
                return cpu.ram[syms["wRandoFlags"][1]] | cpu.ram[syms["wRandoFlags2"][1]] << 8
            if cpu.pc in frame:
                cpu.pc = cpu.pop()
            elif cpu.pc == joypad:
                cpu.ram[joy5] = keys.pop(0) if keys else 0
                cpu.pc = cpu.pop()
            else:
                cpu.step()
        raise AssertionError(f"settings screen did not return for {keys}")

    shops = SHOPS_BIT << 8
    check("settings input: START takes every category", choose([START]) == ALL_ROWS)
    check("settings input: B backs out to an ordinary game", choose([RIGHT, B]) == 0)
    check("settings input: RIGHT on the first row turns WILD off",
          choose([RIGHT, START]) == ALL_ROWS & ~bit["RANDO_WILD"])
    check("settings input: a lower row turns TRAINERS off",
          choose([DOWN] * 4 + [LEFT, START]) == ALL_ROWS & ~bit["RANDO_TRAINERS"])
    check("settings input: toggling twice turns a row back on",
          choose([DOWN, RIGHT, LEFT, START]) == ALL_ROWS)
    check("settings input: A on START confirms, and the cursor stops there",
          choose([DOWN] * (NUM_ROWS + 2) + [A]) == ALL_ROWS)
    check("settings input: the eighth row turns ITEMS off",
          choose([DOWN] * 7 + [RIGHT, START]) == ALL_ROWS & ~bit["RANDO_ITEMS"])
    check("settings input: the ninth row turns SHOPS off",
          choose([DOWN] * 8 + [RIGHT, START]) == ALL_ROWS & ~shops)
    only_shops = [RIGHT, DOWN] * 8 + [START]  # every row but the last off
    check("settings input: SHOPS can be the only setting", choose(only_shops) == shops)
    check("settings input: A on a category row does nothing",
          choose([A, START]) == ALL_ROWS)

    # The whole new-game choice: settings, then the seed (the naming screen
    # answers at once, and the seed's text isn't shown), then the format tag
    src = (ROOT / "constants/ram_constants.asm").read_text()
    random_bit = 1 << int(re.search(r"const BIT_RANDOMIZER\s*;\s*(\d+)", src).group(1))
    naming = syms["DisplayNamingScreen"]
    print_text = syms["PrintText"][1]
    seedaddr = syms["wRandoSeedText"][1]
    ext = syms["wRandoExtension"][1]

    def new_game(keys):
        cpu = Cpu(rom, syms["RandoNewGame"][0])
        cpu.ram[syms["hLoadedROMBank"][1]] = cpu.bank  # for the far call to come back
        cpu.ram[syms["wOptions3"][1]] = random_bit
        cpu.ram[ext:ext + 4] = b"\xFF" * 4
        keys = list(keys)
        cpu.pc = syms["RandoNewGame"][1]
        cpu.push(0xF000)
        for _ in range(2_000_000):
            if cpu.pc == 0xF000:
                return (bytes(cpu.ram[seedaddr:seedaddr + 10]), bytes(cpu.ram[ext:ext + 4]))
            if cpu.pc in frame or cpu.pc == print_text:
                cpu.pc = cpu.pop()
            elif cpu.pc == naming[1] and cpu.bank == naming[0]:
                buf = syms["wStringBuffer"][1]
                cpu.ram[buf:buf + 9] = encode_seed("NEWSHOPS") + b"\x50"
                cpu.pc = cpu.pop()
            elif cpu.pc == joypad:
                cpu.ram[joy5] = keys.pop(0) if keys else 0
                cpu.pc = cpu.pop()
            else:
                cpu.step()
        raise AssertionError(f"new game did not return for {keys}")

    seeded = encode_seed("NEWSHOPS")
    for label, keys, flags, fmt, extension in (
            ("every setting", [START], ALL_FLAGS, RANDO_SAVE_FORMAT_EXT, (SHOPS_BIT, 0, 0, 0)),
            ("SHOPS alone", only_shops, 0, RANDO_SAVE_FORMAT_EXT, (SHOPS_BIT, 0, 0, 0)),
            ("everything but SHOPS", [DOWN] * 8 + [RIGHT, START], ALL_FLAGS,
             RANDO_SAVE_FORMAT, (0, 0, 0, 0))):
        got = new_game(keys)
        check(f"new game: {label} takes a seed and writes format {fmt}",
              got == (seeded + bytes((flags, fmt)), bytes(extension)), f"{got}")
    got = new_game([B])
    check("new game: B leaves every byte, the extension too, zero",
          got == (bytes(10), bytes(4)), f"{got}")


def settings_screen_test(rom, syms, check):
    """The settings screen's cursors must line up with its own labels.

    The screen draws ON and OFF from a text block and places arrows using
    a coordinate table, read here from the ROM. Text is placed at
    hlcoord 1, 1, so a character at string index i sits at screen x = 1 + i, and
    the cursor goes one column to its left -- at x = i. Each line's row is read
    back from the screen the game itself draws, so the line spacing is tested
    rather than assumed.
    """
    src = (ROOT / "engine/randomizer/settings.asm").read_text()

    block = re.search(r"RandoSettingsText:\n(.*?)(?:\n\n|\Z)", src, re.S)
    lines = re.findall(r'(?:db|next)\s+"(.*?)@?"', block.group(1)) if block else []
    # Word boundaries, so a label that happens to contain the letters -- POKEMON
    # ends in ON -- is not mistaken for the toggle sitting next to it.
    def toggle(text, word):
        m = re.search(rf"\b{word}\b", text)
        return m.start() if m else None

    rows = [(i, t) for i, t in enumerate(lines)
            if toggle(t, "ON") is not None and toggle(t, "OFF") is not None]

    n = NUM_ROWS
    tilemap = syms["wTileMap"][1]
    table = rom_offset(syms, "RandoSettingCursors")
    words = [int.from_bytes(rom[table + 2 * i:table + 2 * i + 2], "little") - tilemap
             for i in range(2 * n)]
    cursors = [(w % 20, w // 20) for w in words]

    # the labels as the game draws them; frame waits return at once
    cpu = Cpu(rom, syms["RandoDrawSettings"][0])
    frame = {syms["_DelayFrame"][1], syms["DelayFrame"][1]}
    cpu.pc = syms["RandoDrawSettings"][1]
    cpu.push(0xF000)
    for _ in range(500_000):
        if cpu.pc == 0xF000:
            break
        if cpu.pc in frame:
            cpu.pc = cpu.pop()
        else:
            cpu.step()
    drawn = bytes(cpu.ram[tilemap:tilemap + 360])

    def drawn_y(text):
        encoded = bytes(0x7F if c == " " else 0x80 + ord(c) - ord("A") for c in text)
        ys = [y for y in range(18)
              if drawn[y * 20 + 1:y * 20 + 1 + len(encoded)] == encoded]
        return ys[0] if len(ys) == 1 else None

    # where the drawing code puts the confirm arrow
    cpu = Cpu(rom, syms["RandoDrawArrows"][0])
    cpu.ram[syms["wCurrentMenuItem"][1]] = n
    cpu.run(syms["RandoDrawArrows"][1])
    screen = cpu.ram[tilemap:tilemap + 360]
    filled = [i for i in range(360) if screen[i] == 0xED]  # ▶
    confirm_y = filled[0] // 20 if len(filled) == 1 and filled[0] % 20 == 1 else None

    check("settings screen: a row of text per setting",
          len(rows) == n, f"{len(rows)} rows of text, RANDO_NUM_ROWS is {n}")
    check("settings screen: an on/off cursor pair per setting",
          len(cursors) == 2 * n, f"{len(cursors)} cursors for {n} settings")
    if len(rows) != n or len(cursors) != 2 * n:
        return

    for row, (line, text) in enumerate(rows):
        y = drawn_y(text)
        want = [(toggle(text, "ON"), y), (toggle(text, "OFF"), y)]
        got = cursors[row * 2:row * 2 + 2]
        label = text.strip().split(" ")[0]
        check(f"settings screen: {label} cursors sit by its own labels",
              got == want, f"table says {got}, text wants {want}")
        label_end = 1 + text.index(label) + len(label)
        check(f"settings screen: {label} has a gap before the arrow and fits the border",
              got[0][0] > label_end and 1 + len(text) <= 19)

    start_y = drawn_y(" START ")  # the space keeps STARTERS from matching
    check("settings screen: the confirm arrow is on the START row",
          start_y is not None and confirm_y == start_y,
          f"arrow y is {confirm_y}, START is at y {start_y}")
    corners = [y for y in range(18) if drawn[y * 20] == 0x7D]  # └
    check("settings screen: the border closes below START, on screen",
          start_y is not None and len(corners) == 1 and corners[0] > start_y,
          f"bottom corner rows {corners}, START at y {start_y}")


def player_starter_test(rom, syms, consts, check):
    """Oak's Lab records which ball was opened rather than the species inside.

    wPlayerStarter has to stay positional: StarterToPartyID compares against it
    to pick the rival's team, and the shuffle moves the species out from under
    it. The routine runs in a normal game too, so the ball order and the
    STARTER1..3 order have to agree or it changes vanilla behaviour.
    """
    name_of = parse_species_constants()
    index_of = {v: k for k, v in name_of.items()}
    src = (ROOT / "constants/pokemon_constants.asm").read_text()
    slots = [index_of[re.search(rf"DEF STARTER{n} EQU (\w+)", src).group(1)]
             for n in (1, 2, 3)]

    bank, entry = syms["RandoRecordPlayerStarter"]

    def recorded(ball):
        cpu = Cpu(rom, bank)
        cpu.ram[syms["wSpriteIndex"][1]] = ball
        cpu.run(entry)
        return cpu.ram[syms["wPlayerStarter"][1]]

    balls = [consts[f"OAKSLAB_{mon}_POKE_BALL"]
             for mon in ("CHARMANDER", "SQUIRTLE", "BULBASAUR")]
    got = [recorded(b) for b in balls]
    check("starter slot: each ball records its own slot", got == slots,
          f"got {got}, want {slots}")
    check("starter slot: the slots still are the vanilla starters",
          [name_of[s] for s in slots] == ["CHARMANDER", "SQUIRTLE", "BULBASAUR"],
          f"STARTER1..3 are {[name_of.get(s) for s in slots]}")
    check("starter slot: an unknown sprite falls to the third ball",
          recorded(0xFF) == slots[2])


def options_page5_test(check):
    """Page 5 owns the RANDOM row again, and its tables have to stay aligned."""
    src = (ROOT / "engine/menus/options_menu3.asm").read_text()
    m = re.search(r"DEF OPTIONS_PAGE_5_COUNT EQU (\d+)", src)
    rows = re.findall(r'next\s+"( [A-Z]+.*?)@?"', src)
    entries = re.findall(r"db\s+(\d+)\s*,\s*(\d+)\s*,\s*(\w+)(?:\s*%\s*8)?\s*\n", src)
    check("options: page 5's count matches its rows and data",
          m and int(m.group(1)) == len(rows) == len(entries),
          f"count {m.group(1) if m else '?'}, {len(rows)} rows, {len(entries)} entries")

    # RANDOM is set when on, so its cursor columns run the opposite way to the
    # _OFF flags around it.
    for text, (set_x, clear_x, name) in zip(rows, entries):
        if name != "BIT_RANDOMIZER":
            continue
        check("options: RANDOM row columns match its labels",
              (int(set_x), int(clear_x)) == (text.index("ON"), text.index("OFF")),
              f"data says {set_x}/{clear_x}, text puts ON at {text.index('ON')} "
              f"and OFF at {text.index('OFF')}")


def main():
    rom_path = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "pokered.gbc"
    sym_path = rom_path.with_suffix(".sym")
    rom = rom_path.read_bytes()
    syms = load_symbols(sym_path)
    pool, win_lo, win_hi, wild_lo, wild_hi = parse_pool()
    poolset = set(pool)
    pos_of = {s: i for i, s in enumerate(pool)}

    def in_window(original, replacement, lo=win_lo, hi=win_hi):
        """The replacement must sit inside the original position's window."""
        return lo[pos_of[original]] <= pos_of[replacement] <= hi[pos_of[original]]

    import generate_species_pool as gen
    names_index = {n: i for i, n in gen.parse_species_constants().items()}
    hm_learners = gen.parse_hm_learners(gen.parse_base_stat_files(), names_index)
    wild_tables = gen.parse_wild_tables()
    wild_pool = {pool[p] for p in range(len(pool)) if wild_lo[p] != wild_hi[p]}
    # Recompute each gate's bound from the emitted wild windows, rather than
    # trusting the generator's own working.
    gates = []
    for bit, (move, maps, extra) in enumerate(gen.HM_GATES):
        sources = sorted(names_index[n] for n in gen.gate_sources(wild_tables, maps, extra)
                         if names_index.get(n) in wild_pool)
        def non_learners(s, bit=bit):
            p = pos_of[s]
            return [pool[j] for j in range(wild_lo[p], wild_hi[p] + 1)
                    if pool[j] in wild_pool and not hm_learners.get(pool[j], 0) & (1 << bit)]
        gates.append((move, bit, sources,
                      len(sources) - gen.max_matching(sources, non_learners)))

    from generate_species_pool import parse_species_constants, LEGENDARY_DEX
    name_of = parse_species_constants()
    index_of = {v: k for k, v in name_of.items()}
    legendary_names = {n: index_of[n] for n in
                       ("MEWTWO", "MEW", "ARTICUNO", "ZAPDOS", "MOLTRES")}
    legendaries = set(legendary_names.values())
    assert len(LEGENDARY_DEX) == len(legendaries), "legendary lists disagree"

    failures = []

    def check(name, ok, detail=""):
        print(f"  [{'PASS' if ok else 'FAIL'}] {name}{(' -- ' + detail) if detail and not ok else ''}")
        if not ok:
            failures.append(name)

    print(f"rom: {rom_path.name}   pool: {len(pool)} species\n")

    print("HM learners")
    hm_learners_test(rom, syms, pool, hm_learners, check)
    ordinary = {names_index[n] for n in gen.ordinary_wild_species(wild_tables)}
    check("wild windows move exactly the ordinary wild species",
          wild_pool == ordinary & poolset)
    for move, _, sources, guaranteed in gates:
        check(f"{move}: a learner is guaranteed among {len(sources)} sources",
              guaranteed > 0)
    print()

    seeds = [1, 0x12345678, 0xDEADBEEF, 0xFFFF, 0xA5A5A5A5]
    seeds += [(i * 0x9E3779B1) & 0xFFFFFFFF for i in range(1, 26)]
    maps, trainer_maps, starter_sets = {}, {}, {}
    for seed in seeds:
        m, mt, starters, steps = generate(rom, syms, seed)
        maps[seed] = m
        trainer_maps[seed] = mt
        starter_sets[seed] = starters
        print(f"seed ${seed:08X}  ({steps:,} instructions)")
        images = [m[s] for s in pool]
        check("bijection over pool", sorted(images) == sorted(pool),
              f"{len(set(images))} distinct of {len(pool)}")
        check("replacement within its wild window",
              all(in_window(s, m[s], wild_lo, wild_hi) for s in pool))
        check("species outside the wild pool keep their wild identity",
              all(m[s] == s for s in pool if s not in wild_pool))
        non_pool = [i for i in range(1, 191) if i not in poolset]
        check("non-pool species map to themselves", all(m[i] == i for i in non_pool))
        check("not the identity permutation", any(m[s] != s for s in pool),
              "every species mapped to itself")
        check("legendaries neither given out nor replaced",
              all(i not in poolset and m[i] == i for i in legendaries),
              ", ".join(n for n, i in legendary_names.items()
                        if i in poolset or m[i] != i))
        # the trainer table must be just as valid, and must not echo the wild one
        check("trainer table is its own bijection",
              sorted(mt[s] for s in pool) == sorted(pool))
        check("trainer table respects the window",
              all(in_window(s, mt[s]) for s in pool))
        check("trainer table differs from the wild one",
              sum(1 for s in pool if mt[s] != m[s]) > len(pool) // 2,
              f"only {sum(1 for s in pool if mt[s] != m[s])} of {len(pool)} differ")
        for move, bit, sources, guaranteed in gates:
            found = sum(1 for s in sources if hm_learners.get(m[s], 0) & (1 << bit))
            check(f"{move}: at least {guaranteed} catchable learners", found >= guaranteed,
                  f"only {found}")
        print()

    m1, _, _, _ = generate(rom, syms, 0x12345678)
    check("deterministic (same seed twice)", m1 == maps[0x12345678])
    distinct = len({maps[s] for s in seeds})
    check("different seeds give different maps", distinct == len(seeds),
          f"only {distinct} distinct maps from {len(seeds)} seeds")

    print("\nwild encounter remap")
    wild_data_test(rom, syms, 0x12345678, maps[0x12345678], check)

    print("\nsingle species lookup (rod hook)")
    apply_species_test(rom, syms, 0x12345678, maps[0x12345678],
                       trainer_maps[0x12345678], pool, check)

    print("\ninverse lookup (prize king)")
    unmap_test(rom, syms, 0x12345678, maps[0x12345678], pool, check)

    print("\nrandom range distribution")
    rand_range_test(rom, syms, check)

    print("\nwild alt palettes")
    palette_test(rom, syms, 0x12345678, check)

    print("\neverything off")
    all_off_test(rom, syms, 0x12345678, pool, index_of, check)

    print("\ncategory gates")
    gate_test(rom, syms, 0x12345678, maps[0x12345678],
              trainer_maps[0x12345678], pool, index_of, check)

    print("\nnew game gate")
    new_game_test(rom, syms, check)
    cache_key_test(rom, syms, check)
    save_format_test(rom, syms, check)
    r1_replay_test(rom, syms, check)
    r2_replay_test(rom, syms, check)
    save_lifecycle_test(rom, syms, check)
    option_guard_test(rom, syms, check)
    options_default_test(rom, syms, check)

    print("\nstarter sets")
    starter_sets_test(rom, syms, 0x12345678, starter_sets[0x12345678], check)

    print("\nrival starter continuity")
    rival_chain_test(rom, syms, 0x12345678, starter_sets[0x12345678], check)
    trainer_party_test(rom, syms, "AAAA", generate(rom, syms, "AAAA")[1], check)
    trade_test(rom, syms, check)
    trade_request_test(rom, syms, check)
    after_trade_text_test(rom, syms, check)
    champion_moves_test(rom, syms, "AAAA", check)
    player_starter_test(rom, syms, load_constants(sym_path), check)

    print("\nsettings screen wiring")
    settings_screen_test(rom, syms, check)
    settings_input_test(rom, syms, check)
    options_page5_test(check)
    settings_runtime_test(rom, syms, check)
    species_hooks_test(rom, syms, check)
    print("\nencounter rule")
    encounter_rule_test(rom, syms, check)
    prize_king_test(rom, syms, check)
    presentation_test(rom, syms, check)

    print("\nTMs")
    tm_order_test(rom, syms, check)
    tm_give_test(rom, syms, check)
    tm_prize_test(rom, syms, check)
    tm_text_test(rom, syms, check)

    print("\npickups")
    pickup_roll_test(rom, syms, check)
    pickup_data_test(rom, syms, check)
    pickup_hook_test(rom, syms, check)
    cerulean_robbery_test(rom, syms, check)

    print("\nshops")
    shop_test(rom, syms, check)

    fixed = sum(1 for s in pool if maps[0x12345678][s] == s)
    print(f"\n  (seed $12345678 leaves {fixed}/{len(pool)} species unchanged)")

    print(f"\n{'ALL CHECKS PASSED' if not failures else 'FAILURES: ' + ', '.join(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
