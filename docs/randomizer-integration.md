# Randomizer integration points

Where the randomizer fork hooks into upstream pureRGB code, and what each hook
relies on. Use it when merging a new upstream release: a merge Git reports as
clean can still bypass a hook or break an assumption listed here.

Upstream incorporated: `be5fcab3` (Vortyne/pureRGB master, 2026-12-07). Check
it with `git merge-base HEAD upstream/master`.

The fork's own code lives in `engine/randomizer/`, `data/randomizer/`,
`constants/randomizer_constants.asm`, `text/Randomizer.asm` and `tools/`.
Everything below is a change to an upstream file. Test groups are
`tools/test_randomizer.py -g <group>`.

## Saves, initialization and menus

| Upstream path: label | Fork routine | Must stay true | Check |
|---|---|---|---|
| `engine/menus/main_menu.asm`: `MainMenu` | `RandoCheckSaveBytes`, `RandoContinue` | The save is already in WRAM when its format is checked. The check comes before anything writes the save back: OPTION's re-save, CONTINUE, and `SaveFileUpdateCheck`. A refused save is left untouched | saves (`option_guard`, `save_format`) |
| `engine/menus/main_menu.asm`: `StartNewGameDebug`; `engine/movie/oak_speech/oak_speech.asm`: `PrepareOakSpeech`, `InitNewGameData` | `RandoNewGame` | `PrepareOakSpeech`'s clear stops at `wRandoSeedText` and resumes after `wRandoSaveFormat`. `InitPlayerData` clears the 4-byte extension `wRandoExtension` along with the progress flags, so `InitNewGameData` saves it on the stack first and restores it afterwards | saves (`new_game`, `save_lifecycle`) |
| `ram/wram.asm` | `wRandoSeedText`, `wRandoFlags`, `wRandoSaveFormat`, `wRandoExtension` (`$D65C`, among the game progress flags) | Their places in the save file are fixed by R1–R3 saves: never move them, nor anything before them in the save. A new clear or updater over the progress flags must skip the extension | saves (`released_layout`, `save_lifecycle`, `cold_reload`) |
| `ram/sram.asm` | `sRando*` scratch and caches | Derived data only; the save owns seed and settings | replay (`cache_key`) |
| `home/overworld.asm`: `LoadMapHeader` | none (fix) | After a save load, the map header is still copied from this ROM | saves (`cold_reload`) |
| `home/start_menu.asm`: `RedisplayStartMenu`; `engine/menus/custom_list_menu.asm`: `GetStartMenuPrompt` | `RandoShowSeed`, `RandoEnabledFar` | SEED shows only in a randomizer game | manual |
| `engine/menus/naming_screen.asm`, `constants/menu_constants.asm` (`NAME_SEED_SCREEN`), `constants/charmap.asm` ($76/$77) | settings screen | Seed entry is `RANDO_SEED_LENGTH` long; the SEED prompt tiles stay free | saves (`settings_input`) |
| `engine/menus/options_menu3.asm`: `Options3InfoTextJumpTable` | `RandomizerInfoText` | | saves (`options_page5`) |

## Wild encounters, rods, AREA and palettes

| Upstream path: label | Fork routine | Must stay true | Check |
|---|---|---|---|
| `engine/overworld/wild_mons.asm`: `LoadWildDataCommon` | `RandoRemapWildData` | Every encounter path reads the RAM copy after this; the map is the one in `e` (the Town Map preview passes another map) | species (`wild_data`) |
| `engine/overworld/wild_mons.asm`: `BillsGardenPondHasMon` | `ApplyRandoSpecies` | Bill's Garden keeps its Pikachu | species |
| `engine/items/item_effects.asm`: `RodResponse` | `ApplyRandoSpecies` | Old, Good and Super Rod bites all pass through here | species |
| `data/wild/super_rod.asm`: `CopySuperRodEncounters` | `RandoRemapSuperRodData` | The browser shows what the rod catches | species |
| `engine/menus/map_pokemon_areas.asm`: `DisplayWildLocations` | `RandoUnmapPokedexNum`, `RandoRemapPokedexNum` | AREA searches by original species and returns the page's species | species (`unmap`) |
| `engine/overworld/wild_mon_alt_palettes.asm`: `GetWildPokemonPalettes` | `RandoRollWildPalettes` | Runs after the hand-placed flags are copied; slot order unchanged | species (`palette`) |

## Starters, trainers and custom moves

| Upstream path: label | Fork routine | Must stay true | Check |
|---|---|---|---|
| `engine/battle/read_trainer_party.asm`: `ReadTrainer` | `RandoBeginTrainerParty` (which calls `RandoSelectRoster`), `RandoRemapPartySpecies`, `RandoSaveKeptMoves`, `RandoRestoreKeptMoves`, `RandoGiveSpecialMove` | Begin runs once the party is found, after a training session has swapped in its proxy party, and picks any themed lineup; remap runs before `AddPartyMon`, indexing the lineup by `wEnemyPartyCount`; the custom moveset pass sits between save and restore, so a changed slot keeps the moves of its new species; `LoneMoves` and `TeamMoves` are written after, by slot, through `RandoGiveSpecialMove`, which swaps in a changed slot's own copy of the move rather than write a second | trainers (`trainer_party`, `rival_chain`, `champion_moves`, `brock_moves`), rosters |
| `data/trainers/parties.asm`, `data/trainers/special_moves.asm`, the Gyms' `data/maps/objects/` | `tools/randogen/rosters.py` `ENCOUNTERS`, emitting `data/randomizer/rosters.asm` | Each themed fight is keyed by map, class and party number, and records its party as reviewed. A changed or renumbered party, a new trainer in a Gym, or a special move on a slot that no longer exists stops the generator | rosters (`generator`), `generate_species_pool.py --check` |
| Scripts that set `wTrainerNo` and `wGymLeaderNo`: the Gyms, the Elite Four rooms, `ChampionsRoom`, `CeruleanCave2F` (Oak), `SecretLab` (the Chief), Giovanni's, and `ChampArena` | `RandoSelectRoster` | A fight's map, class and party number pick its lineup, and the starter balls pick the rival's and Oak's party; Arena parties (tiers 2 and 3) keep R3's teams because no key names them | rosters (`baseline`, `themed`, `starter_slot`), emulator (`themed`) |
| `scripts/VermilionFitnessClub.asm` and the other training sessions; `engine/battle/get_fitness_trainer_party.asm` | `RandoBeginTrainerParty`, `RandoSelectRoster` | `EVENT_IN_FITNESS_BATTLE` is set for the whole session: both routines leave its proxy parties alone, even for a class and party number a Gym uses | rosters (`exclusions`) |
| `scripts/OaksLab.asm`: `OaksLabSelectedPokeBallScript`, `OaksLabShowPokeBallPokemonScript`, `OaksLabMonChoiceMenu`, `OaksLabRivalChoosesStarterScript` | `RandoRemapStarters`, `RandoStartersRandomizedFar`, `RandoRecordPlayerStarter`, `RandoRemapCurStarter` | `wPlayerStarter`/`wRivalStarter` hold the ball (STARTER1–3), not the species | trainers (`player_starter`, `starter_sets`) |
| `engine/events/starter_dex.asm`: `StarterDex` | | Marks the displayed species as well as the three slots | trainers |
| `scripts/CeladonMart1F.asm`: `CallHome`, `CallOak`; `scripts/ChampionsRoom.asm`: `ChampionsRoomOakCongratulatesPlayerText` | `RandoRemapNamedObject`, `RandoStartersRandomizedFar` | Text names the species the starter became | trainers (`species_hooks`) |
| `scripts/PowerPlant.asm`: `InitVoltorbBattleCommon` | `RandoRemapStaticOpponent` | Only map-object Pokemon remap; story battles that name a species keep it | trainers (`encounter_rule`) |

## Gifts, prizes, TMs, pickups and dialogue

| Upstream path: label | Fork routine | Must stay true | Check |
|---|---|---|---|
| `engine/events/give_pokemon.asm`: `_GivePokemon` | `RandoRemapGift` | Mapped once, at the award | trainers (`species_hooks`) |
| `engine/events/prize_menu.asm`: `GetPrizeMenuId`, `HandlePrizeChoice`; `scripts/GameCornerPrizeRoom.asm`: `GameCornerPrizeRoomPrizeKingText` | `RandoRemapNamedGift`, `RandoRemapNamedTm`, `RandoUnmapPrizeNum`, `RandoSelectPrizeKingText` | The menu shows what the award gives | trainers (`prize_king`), items (`tm_prize`) |
| `engine/events/cinnabar_lab.asm`: `LoadFossilItemAndMonName` | `RandoRemapNamedGift` | | trainers |
| `scripts/FightingDojo.asm`: Hitmonlee/Hitmonchan ball texts | `ApplyRandoGiftSpecies` | | trainers (`presentation`) |
| `home/give.asm`: `GiveItem`; `scripts/CeruleanTrashedHouse.asm`: `CeruleanTrashedHouseFishingGuruText` | `RandoRemapTm` | Every TM award passes through `GiveItem`; mapped once | items (`tm_give`, `cerulean_robbery`) |
| `engine/events/pick_up_item.asm`: `PickUpItemCommon`; `engine/events/hidden_items.asm`: `HiddenItemsInit` | `RandoRollGroundItem`, `RandoRollHiddenItem` | | items (`pickup_hook`) |
| `engine/items/tms.asm`: `TMToMove` | exported for dialogue | | items (`tm_text`) |
| Text wrappers: the gym and NPC TM texts in `scripts/*Gym.asm`, `CeladonMart3F`, `CeladonMartRoof`, `MrPsychicsHouse`, `SilphCo2F`, `CinnabarLabMetronomeRoom`, `ViridianCity`, `Route12Gate2F`, `CeruleanTrashedHouse`; gift texts in `MtMoonPokecenter`, `FightingDojo`, `CeladonHotel`, `SilphCo7F`; `engine/overworld/learnset_scripts.asm` (Magikarp) | `rando_tm_text`, `rando_gift_text`, `RandoMagikarpGladText` in `engine/randomizer/dialogue.asm` | Each script points at the wrapper, which keeps the original line unless the reward changed | trainers (`presentation`), items (`tm_text`) |

## Shops and trades

| Upstream path: label | Fork routine | Must stay true | Check |
|---|---|---|---|
| `home/text_script.asm`: `DisplayPokemartNoGreeting` | `RandoShuffleShop` | Every mart, greeting or not, reaches it after `LoadItemList` and before the menu reads the copied list | shops (`shop`, `shop_menu`) |
| `data/items/marts/*.asm` | `tools/rando_shops.py` `POLICIES` | Every stock list has a policy; a new or changed list stops the generator. `IndigoPlateauLobbyClerkText` and `IndigoGymGuideSonShop1` are exported for the table | `generate_species_pool.py --check` |
| `engine/events/in_game_trades.asm`: `DoInGameTradeDialogue`, `AfterTradeChooseText` | `RandoRemapTrade`, `RandoTradesRandomizedFar` | `wWhichTrade` indexes `data/events/trades.asm` and `RandoTradeRequestPools` alike: a reordered or new trade needs its pool | trades (`trade_request`) |
| `constants/script_constants.asm` `TRADE_FOR_*`, `scripts/*` | `TRADE_REQUEST_SOURCES` | Each pool belongs to the trader whose script starts that trade | trades, `tools/check_reachability.py` |
| `data/text/text_7.asm` | `_AfterTradeNeutral2Text`, `_AfterTradeNeutral3Text` | | trades (`after_trade_text`) |

## Conventions inside the fork

- **Placement:** logic lives in `engine/randomizer/`, tables in
  `data/randomizer/`, all in ROM bank $3D. Upstream files get only thin calls
  marked `PureRGBnote`. Routines that touch save RAM switch it on and off
  themselves with `RandoSramOn` and `RandoSramOff`.
- **Save RAM holds a cache only.** `sRandoCacheKey` through `sRandoScratchEnd`
  in SRAM bank 0 hold results derived from the seed, never choices. The
  saved choices are `wRandoSeedText`, `wRandoFlags` and the format bytes in
  the main save. `EnsureSpeciesMap` rebuilds the tables when the key (seed,
  `RANDO_GEN_VERSION`, `RANDO_DATA_FINGERPRINT`) doesn't match. It
  invalidates the key before rebuilding and publishes it last, so an
  interrupted rebuild is redone.
- **One stream per feature.** `RandoSeedStream` folds the seed afresh for each
  `RANDO_STREAM_*` id, so changing how one feature draws leaves the others as
  they were. Released streams are pinned by the replay tests: changing one
  changes released seeds.
- **Keyed rolls:** the generator is linear over XOR, so XORing a key into the
  state and then drawing a fixed number of times only shifts every key's draw
  by the same amount. One key's result then predicts the rest. Vary the
  number of draws by the key instead, as `RandoSelectRoster` does. Pickups,
  shops and trades still use the XOR form, which their released seeds fix.

## Data the tools read from upstream files

`tools/generate_species_pool.py`, `tools/rando_shops.py`, `tools/randogen/`
and `tools/check_reachability.py` parse upstream assembly with regular
expressions. A change of syntax in these files stops them or, worse, changes
what they read:

- Species, base stats, learnsets, evolutions, moves, type matchups: `constants/pokemon_constants.asm`, `data/pokemon/`, `data/moves/moves.asm`, `data/types/type_matchups.asm`.
- Wild tables and rods: `data/wild/`, and the Old Rod in `engine/items/item_effects.asm`.
- In-game trades: `data/events/trades.asm`.
- Trainer parties and special moves: `data/trainers/parties.asm`, `data/trainers/special_moves.asm`, `constants/trainer_constants.asm`, and the Gyms' map objects.
- Items, prices, key items, TMs: `constants/item_constants.asm`, `data/items/prices.asm`, `data/items/tm_prices.asm`, `data/items/key_items.asm`, `data/items/marts/`.
- Pickups: `data/maps/objects/`, `data/events/hidden_events.asm`, `data/maps/items/`.
- Maps for the reachability check: `constants/map_constants.asm`, map headers and objects, blocksets, collision, ledges and tileset headers.

The tests run routines by `.sym` label, so a renamed label fails them. Most
save tests also take addresses from the build's own symbols, so they
follow a moved variable. Only `released_layout` pins the randomizer's
bytes to their R3 offsets in the `.sav` file: extension at `0x2900`, seed at
`0x29AD`, flags at `0x29B5`, format at `0x29B6`, checksum at `0x3523`.

## Merging a new upstream release

1. Diff the old upstream revision against the new one, and look for new callers of the routines above, such as a new encounter path, mart, gift, trade or save step, even where Git reports no conflict.
2. Merge on a temporary integration branch.
3. Run `python3 tools/generate_species_pool.py`, then `git diff data/randomizer constants/randomizer_constants.asm`. Explain every change in the generated data. If the roster source refuses a changed party, review the new party and its options in `tools/randogen/rosters.py`, then update the reviewed party it records.
4. Run `python3 tools/generate_species_pool.py --check` and `python3 tools/check_reachability.py`. Build the emulator library with `tools/romtest/build.sh`, then run `tools/test_randomizer.py` and `tools/test_emulator.py` on all three colours. With the library built, `test_randomizer.py` runs on binjgb; `--cpu python` runs the slower pure-Python CPU instead.
5. Check new or changed hooks in an emulator, adding a scenario to `tools/emutest/` where a script reaches them.

Review intended upstream changes separately from this maintenance pass.
