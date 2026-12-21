#!/usr/bin/env python3
"""Parallel headless binjgb emulator test runner for Pure RGB.

Usage:
    tools/romtest/build.sh
    python3 tools/test_emulator.py [pokered.gbc] [--filter NAME] [--jobs N] [--artifacts-dir DIR]
        [--sweep [--sweep-seeds A,B]] [--upstream-rom ROM] [--shots DIR]
"""

from __future__ import annotations

import argparse
import concurrent.futures
import ctypes
import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.emutest.emulator import _default_lib_path, set_failure_artifact_target
from tools.emutest.helpers import make_base_save
from tools.emutest.smoke_new_game import run_fault_injection_checks
from tools.emutest.test_gifts import TESTS as GIFT_TESTS
from tools.emutest.test_overworld_paths import TESTS as OVERWORLD_TESTS
from tools.emutest.test_themed_battles import TESTS as THEMED_TESTS
from tools.emutest.test_save_compat import TESTS as SAVE_COMPAT_TESTS
from tools.emutest.test_ui_menus import TESTS as UI_MENU_TESTS


def _test_fault_injection(rom_path: Path, base_sram: bytes) -> None:
    run_fault_injection_checks(rom_path, base_sram)


def _all_tests():
    groups = [
        ("save", SAVE_COMPAT_TESTS),
        ("ui", UI_MENU_TESTS),
        ("overworld", OVERWORLD_TESTS),
        ("themed", THEMED_TESTS),
        ("gifts", GIFT_TESTS),
        ("harness", [_test_fault_injection]),
    ]
    from tools.emutest.test_upstream_save import TESTS as UPSTREAM_TESTS
    groups.append(("upstream", UPSTREAM_TESTS))
    if os.environ.get("EMUTEST_SWEEP"):
        from tools.emutest.test_fight_sweep import TESTS as SWEEP_TESTS
        groups.append(("sweep", SWEEP_TESTS))
    out = []
    for group, fns in groups:
        for fn in fns:
            name = fn.__name__.lstrip("_")
            out.append((f"{group}.{name}", fn))
    return out


_LIBC = ctypes.CDLL(None)


def _quiet_c_stdout(fn, *args, **kwargs):
    """Silence binjgb's C-level printf ROM header banner inside worker processes."""
    _LIBC.fflush(None)
    saved_fd = os.dup(1)
    devnull = os.open(os.devnull, os.O_WRONLY)
    try:
        os.dup2(devnull, 1)
        try:
            return fn(*args, **kwargs)
        finally:
            _LIBC.fflush(None)
    finally:
        os.dup2(saved_fd, 1)
        os.close(saved_fd)
        os.close(devnull)


def _run_one_worker(
    test_name: str,
    rom_str: str,
    base_sram: bytes,
    artifacts_dir: str | None,
) -> tuple[str, bool, float, str]:
    lookup = dict(_all_tests())
    fn = lookup[test_name]
    rom_path = Path(rom_str)
    if artifacts_dir is not None:
        set_failure_artifact_target(artifacts_dir, test_name.replace(".", "_"))
    else:
        set_failure_artifact_target(None)

    t0 = time.perf_counter()
    try:
        _quiet_c_stdout(fn, rom_path, base_sram)
        return (test_name, True, time.perf_counter() - t0, "")
    except Exception:
        return (test_name, False, time.perf_counter() - t0, traceback.format_exc())
    finally:
        set_failure_artifact_target(None)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "rom",
        nargs="?",
        default=str(ROOT / "pokered.gbc"),
        help="Path to built ROM (default: pokered.gbc)",
    )
    parser.add_argument(
        "--filter",
        "-k",
        default="",
        help="Only run tests whose name contains this substring",
    )
    parser.add_argument(
        "--jobs",
        "-j",
        type=int,
        default=min(os.cpu_count() or 1, 8),
        help="Parallel worker processes (default: min(cpus, 8))",
    )
    parser.add_argument(
        "--artifacts-dir",
        default=None,
        help="Directory to write PNG + register/trace dumps on failure",
    )
    parser.add_argument(
        "--build",
        action="store_true",
        help="Run tools/romtest/build.sh if libromtest is not built yet",
    )
    parser.add_argument(
        "--sweep",
        action="store_true",
        help="Also enter and win every R4 themed fight (slow; see test_fight_sweep.py)",
    )
    parser.add_argument(
        "--sweep-seeds",
        default="ABCD",
        help="Comma-separated seeds for --sweep (default: ABCD)",
    )
    parser.add_argument(
        "--shots",
        default=None,
        help="Save screenshots for checking by eye under this directory: each enemy "
        "Pokemon in --sweep fights, and each line naming a gift",
    )
    parser.add_argument(
        "--upstream-rom",
        default=None,
        help="Unmodified Pure RGB ROM (same colour, .sym beside it): also continue its save here",
    )
    args = parser.parse_args()
    # workers inherit these, and build the same test list from them
    if args.upstream_rom:
        os.environ["EMUTEST_UPSTREAM_ROM"] = str(Path(args.upstream_rom).resolve())
    if args.sweep:
        os.environ["EMUTEST_SWEEP"] = "1"
        os.environ["EMUTEST_SWEEP_SEEDS"] = args.sweep_seeds
    if args.shots:
        os.environ["EMUTEST_SHOTS"] = str(Path(args.shots).resolve())

    rom_path = Path(args.rom).resolve()
    if not rom_path.is_file():
        print(f"error: ROM not found: {rom_path}", file=sys.stderr)
        return 2

    lib_path = _default_lib_path()
    if not lib_path.is_file():
        if args.build:
            subprocess.run([str(ROOT / "tools" / "romtest" / "build.sh")], check=True)
        else:
            print(
                f"error: {lib_path} not built. Run `tools/romtest/build.sh` first "
                f"(or pass --build).",
                file=sys.stderr,
            )
            return 2

    tests = _all_tests()
    if args.filter:
        tests = [(n, fn) for n, fn in tests if args.filter in n]
    if not tests:
        print(f"error: no tests matched filter {args.filter!r}", file=sys.stderr)
        return 2

    suite_start = time.perf_counter()
    t_base = time.perf_counter()
    base_sram = _quiet_c_stdout(make_base_save, rom_path)
    print(
        f"base save ready for {rom_path.name} in {time.perf_counter() - t_base:.2f}s "
        f"(running {len(tests)} tests on {min(args.jobs, len(tests))} workers)"
    )

    failures: list[tuple[str, str]] = []
    workers = max(1, min(args.jobs, len(tests)))
    if workers == 1:
        for name, _ in tests:
            tname, ok, dt, tb = _run_one_worker(
                name, str(rom_path), base_sram, args.artifacts_dir
            )
            status = "PASS" if ok else "FAIL"
            print(f"  {status} {tname} ({dt:.2f}s)")
            if not ok:
                failures.append((tname, tb))
    else:
        with concurrent.futures.ProcessPoolExecutor(max_workers=workers) as pool:
            futs = {
                pool.submit(
                    _run_one_worker, name, str(rom_path), base_sram, args.artifacts_dir
                ): name
                for name, _ in tests
            }
            for fut in concurrent.futures.as_completed(futs):
                tname, ok, dt, tb = fut.result()
                status = "PASS" if ok else "FAIL"
                print(f"  {status} {tname} ({dt:.2f}s)")
                if not ok:
                    failures.append((tname, tb))

    total = time.perf_counter() - suite_start
    if failures:
        print(f"\n{len(failures)}/{len(tests)} FAILED in {total:.2f}s:")
        for tname, tb in failures:
            print(f"\n--- {tname} ---\n{tb.rstrip()}")
        if args.artifacts_dir:
            print(f"\nFailure PNGs and traces written to: {args.artifacts_dir}")
        return 1

    print(f"\nALL {len(tests)} PASSED for {rom_path.name} in {total:.2f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
