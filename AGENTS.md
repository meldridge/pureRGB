# AGENTS.md

Project-specific instructions for this fork of **Pure RGB** (Pokémon Red/Blue/Green,
specifically the `randomizer` branch). Read `docs/randomizer-integration.md` for
architecture and ROM integration details.

## Session startup

- Maintainers keep private notes in `.handovers/`, a separate git repository excluded
  through `.git/info/exclude`. If it's present, read `.handovers/TODO.md` (and
  `.handovers/environment.md` for build and release commands) before starting work,
  keep `TODO.md` current when state changes, and commit it with
  `git -C .handovers`. In a worktree, link it: `ln -s <main checkout>/.handovers .handovers`.
- Never commit `.handovers/` or local notes (`*.local.md`) to this repository.
  Never run `git clean -ffdx` if `.handovers/` is present (double `-f` deletes nested
  git repos).

## Build and test

```sh
make -j8 red blue green                              # build all three ROMs + .sym/.map
python3 tools/generate_species_pool.py --check       # verify generated species/item tables
python3 tools/check_reachability.py                  # verify HM-gate reachability proofs
tools/romtest/build.sh                               # build libromtest.{so,dylib} (pinned binjgb)
python3 tools/test_randomizer.py pokered.gbc         # routine suite (auto-uses binjgb if built; --cpu python|binjgb)
python3 tools/test_emulator.py pokered.gbc           # full-ROM headless emulator scenarios
```

Run `test_randomizer.py` and `test_emulator.py` against all three colours
(`pokered.gbc`, `pokeblue.gbc`, `pokegreen.gbc`) before finishing ROM changes.

Before a release, and after changing trainer teams, also run the slow checks:

```sh
# enter and win every themed fight; these seeds field every option of every fight
python3 tools/test_emulator.py pokered.gbc --sweep \
    --sweep-seeds AAAA,GREEN,B,ZZZZZZZZ,SEED1,PEWTER,LANCE,Q7,OPT2,OPT3,OPT4,OPT8,OPT11
# continue a save from unmodified Pure RGB
python3 tools/test_emulator.py pokered.gbc --upstream-rom <unmodified pokered.gbc>
```

`--sweep` takes about 35 s per seed per colour. The seeds are
`VARIETY_SEEDS` and `OPTION_SEEDS` in `tools/randotest/rosters.py`. `--upstream-rom` needs a ROM built from
`git merge-base randomizer master`. `--shots DIR` saves screenshots of each
enemy Pokemon and of each line naming a gift, for checking by eye.

## Repo layout

- `engine/randomizer/`, `data/randomizer/` — randomizer Z80/SM83 assembly and generated tables.
- `tools/randogen/` — generators (`generate_species_pool.py`, `rosters.py`, `matchups.py`, `items.py`).
- `tools/randotest/` — routine-level checks (`harness.py`, `binjgb_cpu.py`, and the 9 test groups).
- `tools/romtest/` — `build.sh` and `libromtest.c` wrapping pinned `binjgb` (never vendored).
- `tools/emutest/` — Python `ctypes` headless emulator driver and full-ROM scenarios.

## Guardrails

- **Minimal upstream footprint:** keep changes outside `engine/randomizer/`,
  `data/randomizer/`, and `tools/` surgical so rebasing/merging upstream stays clean.
- **No third-party or copyrighted blobs in git:** never commit `tools/romtest/binjgb/`,
  built `libromtest.*`, `.gbc`/`.gb` ROMs, or `.sav` files.
- **Keep `test_randomizer.py` standalone:** local contributors must still be able to run
  it with `--cpu python` without fetching or building `binjgb`.
- **No hardcoded RAM addresses in emulator tests:** resolve addresses from `.sym` and
  constants from `constants/*.asm`.
