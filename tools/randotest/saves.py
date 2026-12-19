"""New games, save formats, saving and loading, and the settings screen."""

from .harness import *  # noqa: F401,F403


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


# Where R1-R3 saves keep the randomizer's bytes, as offsets into the .sav file
# (bank 1 starts at 0x2000). Fixed by the released builds, not read from this
# one's symbols: a build that moves them can't read the saves players have.
SAVE_EXTENSION = 0x2900  # wRandoExtension: wRandoFlags2, then three reserved
SAVE_SEED = 0x29AD       # wRandoSeedText, eight bytes
SAVE_FLAGS = 0x29B5      # wRandoFlags
SAVE_FORMAT = 0x29B6     # wRandoSaveFormat
SAVE_SUMMED = (0x2598, 0x3523)  # sGameData, up to the checksum byte
SAVE_CHECKSUM = 0x3523


def released_layout_test(rom, syms, check):
    """The randomizer's save bytes stay where R1-R3 put them: this build writes
    them there, and reads a save built at those offsets."""
    flagsaddr = syms["wRandoFlags"][1]
    seedaddr = syms["wRandoSeedText"][1]
    ext = syms["wRandoExtension"][1]
    cpu = BankedCpu(rom, 1)
    set_seed(cpu, syms, "LAYOUT")
    cpu.ram[flagsaddr] = 5
    cpu.ram[syms["wRandoSaveFormat"][1]] = RANDO_SAVE_FORMAT_EXT
    cpu.ram[ext:ext + 4] = bytes((SHOPS_BIT, 0, 0, 0))
    name = syms["wPlayerName"][1]
    cpu.ram[name:name + 2] = b"\x80\x50"
    cpu.call(syms, "SaveGameData")
    saved = bytes(cpu.sram)
    check("save layout: this build writes the randomizer bytes at the R3 offsets",
          saved[SAVE_EXTENSION:SAVE_EXTENSION + 4] == bytes((SHOPS_BIT, 0, 0, 0)) and
          saved[SAVE_SEED:SAVE_SEED + 8] == encode_seed("LAYOUT") and
          saved[SAVE_FLAGS] == 5 and saved[SAVE_FORMAT] == RANDO_SAVE_FORMAT_EXT and
          saved[SAVE_CHECKSUM] == ~sum(saved[slice(*SAVE_SUMMED)]) & 0xFF)

    # the same game written at the released offsets by hand, on a vanilla save
    blank = BankedCpu(rom, 1)
    blank.ram[name:name + 2] = b"\x80\x50"
    blank.call(syms, "SaveGameData")
    image = bytearray(blank.sram)
    image[SAVE_EXTENSION:SAVE_EXTENSION + 4] = bytes((SHOPS_BIT, 0, 0, 0))
    image[SAVE_SEED:SAVE_SEED + 8] = encode_seed("LAYOUT")
    image[SAVE_FLAGS] = 5
    image[SAVE_FORMAT] = RANDO_SAVE_FORMAT_EXT
    image[SAVE_CHECKSUM] = ~sum(image[slice(*SAVE_SUMMED)]) & 0xFF
    boot = BankedCpu(rom, 1)
    boot.sram[:] = image
    boot.call(syms, "TryLoadSaveFile")
    boot.call(syms, "RandoCheckSaveBytes")
    check("save layout: a save with the randomizer bytes at the R3 offsets loads as SHOPS",
          boot.ram[syms["wSaveFileStatus"][1]] == 2 and not boot.flag(C) and
          bytes(boot.ram[seedaddr:seedaddr + 8]) == encode_seed("LAYOUT") and
          boot.ram[flagsaddr] == 5 and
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


def cold_reload_test(rom, syms, check):
    """A SHOPS game saved and loaded cold, with the SRAM cache wiped, keeps its
    settings, every shop's stock and every trade's offer."""
    lists = mart_lists(rom, syms)
    trades = len(trade_table(rom, syms))
    for flags in (0, ALL_FLAGS):
        game = menu_game(rom, syms, "SAVEDKEY", flags, shops=True)
        game.call(syms, "InitNewGameData")
        game.write("wPlayerName", b"\x80\x50")
        offers = [trade_offer(rom, syms, game, i) for i in range(trades)]
        stock = {label: visit_shop(game, label, len(items))
                 for label, items in lists.items()}
        game.call(syms, "SaveGameData")
        boot = MenuCpu(rom, syms)
        boot.sram[0x2000:] = game.sram[0x2000:]  # bank 0, the cache, starts blank
        boot.call(syms, "TryLoadSaveFile")
        loaded = boot.read("wSaveFileStatus", 1) == b"\x02"
        boot.call(syms, "RandoContinue")
        settings = (not boot.flag(C) and boot.read("wRandoFlags2", 1) == bytes([SHOPS_BIT]) and
                    boot.read("wRandoFlags", 1) == bytes([flags]) and
                    boot.read("wRandoSeedText", 8) == encode_seed("SAVEDKEY"))
        changed = [label for label in reversed(lists)
                   if visit_shop(boot, label, len(lists[label])) != stock[label]]
        changed += [i for i in reversed(range(trades))
                    if trade_offer(rom, syms, boot, i) != offers[i]]
        check(f"cold reload, SHOPS with flags {flags:#04x}: settings, shop stock and "
              "trade offers come back, and the save is untouched",
              loaded and settings and not changed and boot.sram[0x2000:] == game.sram[0x2000:],
              f"loaded {loaded}, settings {settings}, changed {changed[:4]}")


def run(ctx, check):
    rom, syms = ctx.rom, ctx.syms
    print("new game gate")
    new_game_test(rom, syms, check)
    save_format_test(rom, syms, check)
    save_lifecycle_test(rom, syms, check)
    released_layout_test(rom, syms, check)
    option_guard_test(rom, syms, check)
    options_default_test(rom, syms, check)
    cold_reload_test(rom, syms, check)

    print("\nsettings screen wiring")
    settings_screen_test(rom, syms, check)
    settings_input_test(rom, syms, check)
    options_page5_test(check)
    settings_runtime_test(rom, syms, check)
