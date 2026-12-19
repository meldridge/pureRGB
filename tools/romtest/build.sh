#!/bin/sh
# Builds libromtest.{so,dylib} against binjgb, cloning it on first use.
#
# binjgb is only ever fetched, never vendored, so nothing third party lands in
# this repo. It is pinned so a failing run means the rom changed, not the
# emulator.
set -eu

BINJGB_COMMIT=c60e138da5a795ebb55e56b11b7e90024e41112c
BINJGB_URL=https://github.com/binji/binjgb.git

here=$(cd "$(dirname "$0")" && pwd)
src="$here/binjgb"

if [ ! -d "$src" ]; then
	echo "cloning binjgb into $src"
	git clone --quiet "$BINJGB_URL" "$src"
fi

current=$(git -C "$src" rev-parse HEAD 2>/dev/null || true)
if [ "$current" != "$BINJGB_COMMIT" ]; then
	git -C "$src" fetch --quiet --depth 1 origin "$BINJGB_COMMIT" 2>/dev/null || true
	git -C "$src" checkout --quiet "$BINJGB_COMMIT"
fi

case "$(uname -s)" in
	Darwin)
		out="$here/libromtest.dylib"
		shared_flag="-dynamiclib"
		;;
	*)
		out="$here/libromtest.so"
		shared_flag="-shared"
		;;
esac

# libromtest.c includes emulator-debug.c directly so routine-runner functions can
# access registers, banked breakpoints, and execute_instruction without patching binjgb.
cc -O2 "$shared_flag" -fPIC -I"$src/src" -o "$out" \
	"$here/libromtest.c" \
	"$src/src/common.c" \
	"$src/src/memory.c" \
	-lm

echo "built $out"
