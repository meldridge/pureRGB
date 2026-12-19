#!/usr/bin/env python3
"""Check the randomizer in a built ROM by running its routines.

The tests live in tools/randotest, one module per group. This runs the groups,
each in its own process, and reports every check. CI runs each group as its
own job.

Usage: tools/test_randomizer.py [rom.gbc] [-g GROUP ...] [-j JOBS]
"""

import argparse
import contextlib
import importlib
import io
import os
import sys
import time
import traceback
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from randotest import GROUPS
from randotest.harness import *  # noqa: F401,F403  (the old single-file API)
from randotest.harness import load_symbols, set_cpu_backend


def run_group(name, rom_path):
    """(output, failures, seconds) for one group."""
    sym_path = rom_path.with_suffix(".sym")
    ctx = SimpleNamespace(rom=rom_path.read_bytes(), syms=load_symbols(sym_path),
                          sym_path=sym_path)
    failures, out, start = [], io.StringIO(), time.monotonic()

    def check(label, ok, detail=""):
        print(f"  [{'PASS' if ok else 'FAIL'}] {label}{(' -- ' + detail) if detail and not ok else ''}")
        if not ok:
            failures.append(label)

    with contextlib.redirect_stdout(out):
        try:
            importlib.import_module(f"randotest.{name}").run(ctx, check)
        except Exception:
            traceback.print_exc(file=out)
            failures.append(f"{name} stopped with an exception")
    return out.getvalue(), failures, time.monotonic() - start


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("rom", type=Path, nargs="?",
                        default=Path(__file__).resolve().parent.parent / "pokered.gbc")
    parser.add_argument("-g", "--group", action="append", choices=GROUPS,
                        help="run only this group (repeatable); default all")
    parser.add_argument("-j", "--jobs", type=int,
                        help="groups to run at once; default one per CPU")
    lib_ext = ".dylib" if sys.platform == "darwin" else ".so"
    has_lib = (Path(__file__).resolve().parent / "romtest" / f"libromtest{lib_ext}").is_file()
    default_cpu = os.environ.get("RANDOTEST_CPU") or ("binjgb" if has_lib else "python")
    parser.add_argument("--cpu", choices=("python", "binjgb"),
                        default=default_cpu,
                        help="CPU backend for routine tests (default: binjgb if built, else python)")
    args = parser.parse_args()
    os.environ["RANDOTEST_CPU"] = args.cpu
    set_cpu_backend(args.cpu)
    groups = args.group or list(GROUPS)
    jobs = max(1, min(args.jobs or os.cpu_count() or 1, len(groups)))

    print(f"rom: {args.rom.name}   cpu: {args.cpu}   groups: {', '.join(groups)}\n", flush=True)
    if jobs == 1:
        results = [run_group(name, args.rom) for name in groups]
    else:
        with ProcessPoolExecutor(jobs) as pool:
            results = list(pool.map(run_group, groups, [args.rom] * len(groups)))

    failures, checks = [], 0
    for name, (output, failed, seconds) in zip(groups, results):
        print(f"== {name} ({seconds:.0f}s)\n{output}")
        failures += failed
        checks += output.count("  [PASS] ") + output.count("  [FAIL] ")
    print(f"{checks} checks in {len(groups)} groups")
    print(f"{'ALL CHECKS PASSED' if not failures else 'FAILURES: ' + ', '.join(failures)}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
