# Pure RGB Randomizer

An unofficial randomizer for [Pure RGB](https://github.com/Vortyne/pureRGB), Vortyne's purist enhancement of Pokémon Red, Green and Blue. It is maintained separately: please report randomizer bugs [here](https://github.com/meldridge/pureRGB/issues), not to Pure RGB.

**[Download the latest release](https://github.com/meldridge/pureRGB/releases/latest)**: patches for PureRed, PureBlue and PureGreen, with a readme covering patching, settings and saves.

## What it randomizes

Pick categories when starting a new game, then a seed. The same build, settings and seed always give the same game.

- **WILD**: wild Pokémon.
- **STATIC**: the Pokémon hiding as items in the Power Plant.
- **GIFTS**: gift Pokémon and Game Corner prizes.
- **TRADES**: both sides of in-game trades.
- **TRAINERS**: trainers' teams. Gym leaders, the Elite Four, the Champion and other bosses each field one of a few predefined themed teams.
- **STARTERS**: the three starters, with your rival's following yours.
- **TMS**, **ITEMS** and **SHOPS**: TM rewards, item balls and hidden items, and part of each shop's stock.

Legendary Pokémon are never randomized. Turn RANDOM off on OPTION page 5 to play ordinary Pure RGB.

## The base game

Everything else is Pure RGB: see its [README](../README.md), [FEATURES.md](../FEATURES.md) and [wiki](https://github.com/Vortyne/pureRGB/wiki). Upstream Pure RGB releases are [here](https://github.com/Vortyne/pureRGB/releases).

## Building and contributing

Build as for Pure RGB ([INSTALL.md](../INSTALL.md)), on the `randomizer` branch. How the randomizer hooks into the game, and how to test it, is in [docs/randomizer-integration.md](../docs/randomizer-integration.md) and [AGENTS.md](../AGENTS.md).
