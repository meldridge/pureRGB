#!/usr/bin/env bash
# Install a CLI-only Floating IPS build into ~/.local/bin (no sudo required).
#
# Usage: tools/install_flips.sh
set -euo pipefail

mkdir -p "$HOME/.local/bin"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT

# Flips v198. Fetching by commit makes git verify the source, whichever
# host serves it; GitHub's copy is an archived mirror of disroot's.
FLIPS_COMMIT=359d414cff73b3e0400871d3c288a59b36564834
FLIPS_REPOS=(
	https://git.disroot.org/Sir_Walrus/Flips.git
	https://github.com/Sir-Walrus/Flips.git
)

cd "$tmp"
git init -q flips
cd flips
for repo in "${FLIPS_REPOS[@]}"; do
	git fetch -q --depth 1 "$repo" "$FLIPS_COMMIT" && break
	echo "warning: could not fetch Flips from $repo" >&2
done
git checkout -q "$FLIPS_COMMIT"

TARGET=cli make
install -m 755 flips "$HOME/.local/bin/flips"

if ! grep -q '\.local/bin' "$HOME/.bashrc" 2>/dev/null; then
	echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.bashrc"
fi

export PATH="$HOME/.local/bin:$PATH"
echo "Installed CLI flips to $HOME/.local/bin/flips"
flips --help | head -5
