; PureRGBnote: ADDED: randomizer mode.
; Species are remapped at lookup time. The save owns the seed and settings;
; SRAM only holds derived tables and scratch space. Species arguments use e
; because rst _Bankswitch clobbers a and bc.

INCLUDE "data/randomizer/species_pool.asm"
INCLUDE "data/randomizer/trade_requests.asm"

; nz if this save is a randomizer game. Does not require SRAM.
RandoEnabled::
	ld a, [wRandoSeedText]
	and a
	ret

; e = species in, e = species out, for a wild encounter.
; Left alone if the randomizer or the category is off, or if the species is
; NO_MON or an index outside the pool.
ApplyRandoSpecies::
	ld a, 1 << RANDO_WILD
	jr ApplyRandoCategory

; As above, for a gift whose species a script shows before handing it over.
ApplyRandoGiftSpecies::
	ld a, 1 << RANDO_GIFTS
	; fall through

; a = the category's flag mask.
ApplyRandoCategory:
	push hl
	push bc
	push af
	call RandoSramOn
	call RandoEnabled
	pop bc ; b = the mask
	jr z, .sramOff
	ld a, b
	call RandoMapCategory
.sramOff
	call RandoSramOff
	pop bc
	pop hl
	ret

; e = a TM's number less one, 0 to NUM_TMS - 1; e = the TM handed over in its
; place, likewise. Left alone unless this game randomizes TMs. Clobbers a and d.
RandoRemapTm::
	call RandoEnabled
	ret z
	ld a, [wRandoFlags]
	bit RANDO_TMS, a
	ret z
	push hl
	push bc
	call RandoSramOn
	push de
	call EnsureSpeciesMap ; the TM order is built with the species tables
	pop de
	ld hl, sRandoTms
	ld d, 0
	add hl, de
	ld e, [hl]
	call RandoSramOff
	pop bc
	pop hl
	ret

; Remaps the item in wNamedObjectIndex if it is a TM. The Game Corner names its
; TM prizes from ROM, so without this it would show one TM and hand over
; another.
RandoRemapNamedTm::
	ld a, [wNamedObjectIndex]
	sub TM01
	cp NUM_TMS
	ret nc
	ld e, a
	call RandoRemapTm
	ld a, e
	add TM01
	ld [wNamedObjectIndex], a
	ret

; e = species in, e = species out, through the wild table for each category
; whose species it decides. Assumes sram is enabled and the randomizer is
; already known to be on.
RandoMapSpecies:
	ld a, 1 << RANDO_WILD
	jr RandoMapCategory
RandoMapGiftSpecies:
	ld a, 1 << RANDO_GIFTS
	jr RandoMapCategory
RandoMapStaticSpecies:
	ld a, 1 << RANDO_STATICS
	jr RandoMapCategory
RandoMapTradeSpecies:
	ld a, 1 << RANDO_TRADES
	; fall through

; a = the category's flag mask.
RandoMapCategory:
	ld hl, wRandoFlags
	and [hl]
	ret z ; category switched off for this game, so the species stands
	ld bc, sRandoShuffle
	jr RandoMapThrough

; As above, but through the table used for opposing teams.
RandoMapTrainerSpecies:
	ld a, [wRandoFlags]
	bit RANDO_TRAINERS, a
	ret z
	ld bc, sRandoShuffleTrainer
	; fall through

RandoMapThrough:
	ld a, e
	and a
	ret z
	cp NUM_POKEMON_INDEXES + 1
	ret nc
	push bc
	push de
	call EnsureSpeciesMap
	pop de
	pop bc
	ld hl, RandoPoolPos
	ld d, 0
	add hl, de
	ld a, [hl]
	cp RANDO_POOL_SIZE
	ret nc ; outside the pool, so it stands for itself
	ld h, b
	ld l, c
	ld e, a
	add hl, de
	ld e, [hl]
	ret

; e = species in, e = the species whose slot it was put in, a = the category's
; flag mask. The inverse of RandoMapCategory, found by scanning: the map is a
; permutation of the pool, so a pool member appears as a replacement exactly
; once. Assumes sram is enabled and the randomizer is already known to be on.
RandoUnmapSpecies:
	ld hl, wRandoFlags
	and [hl]
	ret z ; nothing was mapped, so nothing to undo
	push bc
	push de
	call EnsureSpeciesMap
	pop de
	pop bc
	ld hl, sRandoShuffle
	ld b, 0
.loop
	ld a, [hli]
	cp e
	jr z, .found
	inc b
	ld a, b
	cp RANDO_POOL_SIZE
	jr c, .loop
	ret ; nothing was mapped to it, so it stands for itself
.found
	ld c, b
	ld b, 0
	ld hl, RandoPool
	add hl, bc
	ld e, [hl]
	ret

; Copies the saved seed to wStringBuffer for the start menu player row.
; Returns e nonzero for a randomizer game and adds the display terminator.
RandoCopySeedText::
	push hl
	call RandoEnabled
	jr z, .off
	ld hl, wRandoSeedText
	ld de, wStringBuffer
	ld c, RANDO_SEED_LENGTH
	call RandoCopyBytes
	ld a, '@'
	ld [de], a
	ld e, 1
	jr .done
.off
	ld e, 0
.done
	pop hl
	ret

; SELECT on the start menu player row shows the settings screen as it was filled
; in, with the seed in place of START: everything needed to play it again.
RandoShowSeed::
	call RandoCopySeedText
	ld a, e
	and a
	ret z
	call SaveScreenTilesToBuffer2
	call GBPalWhiteOut
	ldh a, [hTileAnimations]
	push af
	xor a
	ldh [hTileAnimations], a
	ld a, [wCurrentMenuItem]
	push af
	call RandoDrawSettings
	call UpdateSprites ; with the menu up, this hides them
	ld a, RANDO_CONFIRM_ROW
	ld [wCurrentMenuItem], a
	call RandoDrawArrows
	hlcoord 1, RANDO_CONFIRM_ARROW_Y
	ld de, .seedLabel
	call PlaceString
	hlcoord 7, RANDO_CONFIRM_ARROW_Y
	ld de, wStringBuffer
	call PlaceString
	ld d, SET_PAL_GENERIC
	call RunPaletteCommand
	call GBPalNormal
	call WaitForTextScrollButtonPress
	call GBPalWhiteOut
	call LoadScreenTilesFromBuffer2
	call RunDefaultPaletteCommand
	call ReloadMapData
	pop af
	ld [wCurrentMenuItem], a
	pop af
	ldh [hTileAnimations], a
	ret

.seedLabel
	db " SEED @" ; as wide as " START", which it covers

; e = nonzero if the starters were shuffled in this game. Oak's line names a
; species and its type, which only stops being true once they move.
RandoStartersRandomizedFar::
	push hl
	call RandoEnabled
	jr z, .no
	ld a, [wRandoFlags]
	bit RANDO_STARTERS, a
	jr z, .no
	ld e, 1
	jr .done
.no
	ld e, 0
.done
	pop hl
	ret

; e = 0 if this save is a normal game, nonzero if it's a randomizer game.
; The answer comes back in e rather than the flags because
; callers reach this through a bank switch.
RandoEnabledFar::
	push hl
	call RandoEnabled
	ld e, a
	pop hl
	ret

; Remaps b species bytes starting at hl, stepping c bytes between them.
; Assumes sram is enabled and the randomizer is already known to be on.
RandoRemapBuffer:
.loop
	ld e, [hl]
	push hl
	push bc
	call RandoMapSpecies
	pop bc
	pop hl
	ld a, e
	ld [hl], a
	ld a, c
	add l
	ld l, a
	jr nc, .noCarry
	inc h
.noCarry
	dec b
	jr nz, .loop
	ret

; Remaps wCurPartySpecies in place, for callers that are holding a data pointer
; and can't spare registers for an argument. Uses the opposing team table.
RandoRemapPartySpecies::
	call RandoSramOn
	call RandoEnabled
	jr z, .done
	call RivalStarterSlot
	jr c, .done ; his starter, already substituted
	ld a, [sRandoPartyOrdinary]
	and a
	jr z, .done
	ld a, [wCurPartySpecies]
	ld e, a
	call RandoMapTrainerSpecies
	ld a, e
	ld [wCurPartySpecies], a
.done
	jp RandoSramOff

; ReadTrainer, once it has found the party, e = the party's first byte.
; Decides whether the TRAINERS switch may change this party's species. Only
; ordinary classes qualify: bosses keep the teams they were built with, as do
; parties with hand-picked moves ($FD), which would keep moves the new species
; can't learn, and fitness battles, which choose their own species.
RandoBeginTrainerParty::
	call RandoSramOn
	ld a, $FF
	ld [sRandoKeptSlot], a
	ld a, e
	cp $FD
	jr z, .exempt
	CheckEvent EVENT_IN_FITNESS_BATTLE
	jr nz, .exempt
	ld a, [wCurOpponent]
	sub OPP_ID_OFFSET
	ld hl, RandoOrdinaryTrainerClasses
	ld de, 1
	call IsInArray
	ld a, 0
	jr nc, .store
	inc a
	jr .store
.exempt
	xor a
.store
	ld [sRandoPartyOrdinary], a
	jp RandoSramOff

; Classes whose parties are ordinary. An allowlist, so a class added later
; keeps its team until someone decides otherwise.
RandoOrdinaryTrainerClasses:
	db YOUNGSTER, BUG_CATCHER, LASS, SAILOR, JR_TRAINER_M, JR_TRAINER_F
	db POKEMANIAC, SUPER_NERD, HIKER, BIKER, BURGLAR, ENGINEER, FISHER
	db SWIMMER, CUE_BALL, GAMBLER, BEAUTY, PSYCHIC_TR, ROCKER, JUGGLER
	db TAMER, BIRD_KEEPER, BLACKBELT, RIVAL1, SCIENTIST, ROCKET
	db COOLTRAINER_M, COOLTRAINER_F, GENTLEMAN, RIVAL2, CHANNELER
	db COOL_KID, FIREFIGHTER, RANGER, RANGER_F, ROOKIE, SOLDIER
	db -1

; Carries the rival's starter across his battles.
; His parties name the species by stage -- Rival1Data holds CHARMANDER,
; Rival2Data CHARMELEON and CHARIZARD -- and those are separate constants that
; would otherwise map independently, so his signature mon would change species
; between fights. The stage cannot come from the trainer class either, since
; SS Anne and Silph Co are both OPP_RIVAL2 at different stages.
; So walk the chain the vanilla starter would have taken, and if the species
; being mapped is any of those, substitute the matching stage of the chain his
; actual starter takes. Carry set if it was substituted.
; Oak fields the third ball, the one neither of them took, the same way.
RivalStarterSlot:
	ld a, [wCurOpponent]
	cp OPP_PROF_OAK
	jr z, .isOak
	cp OPP_RIVAL1
	jr z, .isRival
	cp OPP_RIVAL2
	jr z, .isRival
	cp OPP_RIVAL3
	jr nz, .no
.isRival
	ld a, [wRivalStarter] ; the positional constant, not the species
	jr .haveBall
.isOak
	ld a, [wPlayerStarter]
	ld d, a
	ld a, [wRivalStarter]
	xor d
	xor STARTER1 ^ STARTER2 ^ STARTER3
.haveBall
	ld d, a
	call RandoStarterSpecies
	ld e, a ; his actual starter
	ld a, [wCurPartySpecies]
	ld c, a
	ld b, 3 ; base, first evolution, second
.walk
	ld a, d
	cp c
	jr z, .matched
	ld a, d
	call RandoEvolutionOf
	ld d, a
	ld a, e
	call RandoEvolutionOf
	ld e, a
	dec b
	jr nz, .walk
.no
	and a
	ret
.matched
	ld a, e
	cp c
	jr z, .same
	; a custom moveset for the party must not reach the new species
	ld a, [wEnemyPartyCount] ; the slot this mon is about to fill
	ld [sRandoKeptSlot], a
	ld a, e
	ld [wCurPartySpecies], a
.same
	scf
	ret

; Around ReadTrainer's custom moveset pass: a starter slot that changed species
; keeps the moves and PP AddPartyMon gave the new species.
RandoSaveKeptMoves::
	xor a
	jr RandoCopyKeptMoves

RandoRestoreKeptMoves::
	ld a, 1
	; fall through

; a = 0 to save the slot's moves and PP, nonzero to put them back.
RandoCopyKeptMoves:
	ld c, a
	call RandoSramOn
	ld a, [sRandoKeptSlot]
	cp PARTY_LENGTH
	jp nc, RandoSramOff ; no slot changed species
	push bc
	ld hl, wEnemyMon1Moves
	ld bc, wEnemyMon2 - wEnemyMon1
	call AddNTimes
	pop bc
	push hl
	ld de, sRandoKeptMoves
	call .four
	pop hl
	ld de, wEnemyMon1PP - wEnemyMon1Moves
	add hl, de
	ld de, sRandoKeptPP
	call .four
	jp RandoSramOff

; hl = the party's four bytes, de = the kept copy, c = the direction.
.four
	ld b, NUM_MOVES
.loop
	ld a, c
	and a
	jr nz, .restore
	ld a, [hl]
	ld [de], a
	jr .next
.restore
	ld a, [de]
	ld [hl], a
.next
	inc hl
	inc de
	dec b
	jr nz, .loop
	ret

; a = species, returns a = what it evolves into, or itself if it does not.
RandoEvolutionOf:
	push hl
	push de
	ld hl, RandoEvolvesTo
	ld d, 0
	ld e, a
	add hl, de
	ld a, [hl]
	and a
	jr nz, .evolves
	ld a, e ; nothing to evolve into, so stay put
.evolves
	pop de
	pop hl
	ret

; Remaps a Pokemon placed on a map as an object, once InitBattleEnemyParameters
; has made it the opponent. Script battles that name a species never come here,
; so story battles keep theirs. Legendaries are outside the pool and stand.
RandoRemapStaticOpponent::
	call RandoSramOn
	call RandoEnabled
	jr z, .done
	ld a, [wCurOpponent]
	ld e, a
	call RandoMapStaticSpecies
	ld a, e
	ld [wCurOpponent], a
	ld [wEnemyMonOrTrainerClass], a
.done
	jp RandoSramOff

; Remaps wCurPartySpecies for a gift.
; The Game Corner reads its prize level by species before getting here, so the
; level stays the one the slot is meant to hand out.
RandoRemapGift::
	call RandoSramOn
	call RandoEnabled
	jr z, .done
	ld a, [wCurPartySpecies]
	ld e, a
	call RandoMapGiftSpecies
	ld a, e
	ld [wCurPartySpecies], a
.done
	jp RandoSramOff

; Remaps both sides of an in-game trade, wWhichTrade. What it hands over goes
; through the shuffle; if that would come out as the original request, the
; trade keeps its vanilla offer. Then the request is drawn afresh, without
; changing the reward: see RandoPickTradeRequest.
RandoRemapTrade::
	call RandoSramOn
	call RandoEnabled
	jr z, .done
	ld a, [wInGameTradeReceiveMonSpecies]
	ld e, a
	call RandoMapTradeSpecies
	ld a, [wInGameTradeGiveMonSpecies]
	cp e
	jr z, .request ; a trade for the same species
	ld a, e
	ld [wInGameTradeReceiveMonSpecies], a
.request
	ld a, [wRandoFlags]
	bit RANDO_TRADES, a
	call nz, RandoPickTradeRequest
.done
	jp RandoSramOff

; Sets wInGameTradeGiveMonSpecies to a species from the trade's request pool,
; one of the land encounters near the trader, as it appears in the grass this
; game. Never the trade's reward or one of this game's starters; and, unless
; nothing else in the pool qualifies, never one of the original requests.
; Candidates are tried in order from a random start, from stream 7 keyed by
; the trade, so the same trade always asks for the same species.
; tools/generate_species_pool.py keeps every pool big enough for the first
; rule to leave a choice. Requires SRAM.
RandoPickTradeRequest:
	call EnsureSpeciesMap ; before seeding: a rebuild would draw over the stream
	ld a, [wInGameTradeGiveMonSpecies]
	push af ; the original request, in case nothing qualifies
	xor a
	ld [wInGameTradeGiveMonSpecies], a ; no fallback yet
	ld a, RANDO_STREAM_TRADES
	call RandoSeedStream
	ld a, [wWhichTrade]
	ld hl, sRandoRngState
	xor [hl]
	ld [hl], a
	call RandoStateNonzero
	call RandoRand
	call RandoRand
	ld a, [wWhichTrade]
	ld l, a
	ld h, 0
	ld d, h
	ld e, l
	add hl, hl
	add hl, de ; three bytes an entry
	ld de, RandoTradeRequestPools
	add hl, de
	ld a, [hli]
	ld e, a
	ld a, [hli]
	ld d, a
	ld c, [hl]
	call RandoRandRange ; keeps bc and de
	ld b, c
.candidate
	push af
	push bc
	push de
	ld l, a
	ld h, 0
	add hl, de
	ld e, [hl]
	call RandoMapSpecies
	call RandoTradeRequestVerdict
	and a
	jr z, .next
	dec a
	jr nz, .take
	ld a, [wInGameTradeGiveMonSpecies]
	and a
	jr nz, .next ; an earlier candidate is already the fallback
	ld a, e
	ld [wInGameTradeGiveMonSpecies], a
.next
	pop de
	pop bc
	pop af
	inc a
	cp c
	jr c, .inRange
	xor a
.inRange
	dec b
	jr nz, .candidate
	pop bc ; b = the original request
	ld a, [wInGameTradeGiveMonSpecies]
	and a
	ret nz
	ld a, b
	ld [wInGameTradeGiveMonSpecies], a
	ret
.take
	ld a, e
	ld [wInGameTradeGiveMonSpecies], a
	pop de
	pop bc
	pop af
	pop af
	ret

; e = a species. a = 0 if a trade mustn't ask for it, 1 if only for want of
; anything better, 2 if it may. Keeps e.
RandoTradeRequestVerdict:
	ld a, [wInGameTradeReceiveMonSpecies]
	cp e
	jr z, .no
	ld a, STARTER1
	call .isStarter
	jr z, .no
	ld a, STARTER2
	call .isStarter
	jr z, .no
	ld a, STARTER3
	call .isStarter
	jr z, .no
	ld hl, RandoTradeOriginalRequests
	ld b, RANDO_NUM_TRADE_ORIGINALS
.original
	ld a, [hli]
	cp e
	jr z, .fallbackOnly
	dec b
	jr nz, .original
	ld a, 2
	ret
.fallbackOnly
	ld a, 1
	ret
.no
	xor a
	ret

; z if starter constant a is species e this game
.isStarter
	call RandoStarterSpecies
	cp e
	ret

; e = nonzero if TRADES changes this game's trades, both what they ask for and
; what they hand over.
RandoTradesRandomizedFar::
	ld e, 0
	call RandoEnabled
	ret z
	ld a, [wRandoFlags]
	and 1 << RANDO_TRADES
	ld e, a
	ret

; Remaps wNamedObjectIndex, for text naming a starter. The starter variables
; hold the original constants, so the name has to be mapped before printing.
RandoRemapNamedObject::
	call RandoSramOn
	call RandoEnabled
	jr z, .done
	ld a, [wNamedObjectIndex]
	call RandoStarterSpecies
	ld [wNamedObjectIndex], a
.done
	jp RandoSramOff

; As above, but as a gift, for a name shown for something the player is about to
; be given. The Game Corner draws its prize list straight from ROM,
; so without this the menu advertises a mon the seed will not hand over.
RandoRemapNamedGift::
	call RandoSramOn
	call RandoEnabled
	jr z, .done
	ld a, [wNamedObjectIndex]
	ld e, a
	call RandoMapGiftSpecies
	ld a, e
	ld [wNamedObjectIndex], a
.done
	jp RandoSramOff

; Reads wPokedexNum as a species the seed handed over and turns it back into the
; one it stands in for. The Prize King knows his prizes by species, so a mon
; bought at the counter has to be recognised as the slot it came out of.
RandoUnmapPrizeNum::
	ld a, 1 << RANDO_GIFTS
	jr RandoUnmapPokedexCategory

; As above for wild encounters, for the Pokedex AREA screen, which searches the
; rom's tables for the species this one was put in place of.
RandoUnmapPokedexNum::
	ld a, 1 << RANDO_WILD
	; fall through

; a = the category's flag mask.
RandoUnmapPokedexCategory:
	push af
	call RandoSramOn
	call RandoEnabled
	pop bc ; b = the mask
	jr z, .done
	ld a, [wPokedexNum]
	ld e, a
	ld a, b
	call RandoUnmapSpecies
	ld a, e
	ld [wPokedexNum], a
.done
	jp RandoSramOff

; The reverse of RandoUnmapPokedexNum, for the Pokedex AREA screen to restore the
; species on the page once it has finished searching for the one it replaced.
RandoRemapPokedexNum::
	ld a, [wPokedexNum]
	ld e, a
	call ApplyRandoSpecies
	ld a, e
	ld [wPokedexNum], a
	ret

; Remaps the starter being shown and given in Oak's Lab.
; wPlayerStarter and wRivalStarter are left holding the original constants:
; StarterToPartyID identifies a rival party by comparing against them, so they
; have to stay positional or every rival battle picks the wrong team.
RandoRemapCurStarter::
	call RandoSramOn
	call RandoEnabled
	jr z, .done
	ld a, [wCurPartySpecies]
	call RandoStarterSpecies
	ld [wCurPartySpecies], a
.done
	jp RandoSramOff

; As above, and mirrors it into wPokedexNum for the ball's dex page.
RandoRemapStarters::
	call RandoRemapCurStarter
	ld a, [wCurPartySpecies]
	ld [wPokedexNum], a
	ret

; Records which of the three balls in Oak's Lab was opened, from wSpriteIndex.
; Runs in a normal game too, where STARTER1..3 are the species it replaces.
RandoRecordPlayerStarter::
	ld a, [wSpriteIndex]
	ld b, STARTER1
	cp OAKSLAB_CHARMANDER_POKE_BALL
	jr z, .got
	ld b, STARTER2
	cp OAKSLAB_SQUIRTLE_POKE_BALL
	jr z, .got
	ld b, STARTER3
.got
	ld a, b
	ld [wPlayerStarter], a
	ret

; How thickly alternate palettes are spread on one map: a 1 in N chance per
; encounter slot, or never at all. Fitted to the hand placed data rather than
; picked -- 7 of 16 never, one in 16 wall to wall, mean 17% -- so a seed carries
; about as much colour as the game does, somewhere else.
RandoPaletteDensity:
	db 0, 0, 0, 0, 0, 0, 0, 12, 8, 8, 8, 6, 4, 3, 2, 1
DEF RANDO_PALETTE_DENSITIES EQU 16

; Rerolls wWildMonPalettes once GetWildPokemonPalettes has copied in the hand
; placed flags. The bits are positional -- slot 0-9 grass, 10-19 water, 20-23
; super rod -- so they land on whatever the shuffle put in each slot.
; A pure function of the seed and the map, so a route looks the same on every
; visit. Nothing gates on the player's alternate palette option: the palette
; lookup already checks it, and rolling regardless keeps a route stable if they
; switch it on part way through.
RandoRollWildPalettes::
	ld a, [wCurMap]
	cp BILLS_GARDEN
	ret z ; its pond is not shuffled, so its hand placed palettes stand
	call RandoSramOn
	call RandoEnabled
	jr z, .done
	ld a, [wRandoFlags]
	bit RANDO_WILD, a
	jr z, .done
	call RandoFoldSeed
	ld hl, sRandoRngState
	ld a, [wCurMap]
	xor [hl]
	ld [hli], a
	ld a, [hl]
	xor $A5 ; palette stream salt
	ld [hl], a
	call RandoRand
	call RandoRand
	ld c, RANDO_PALETTE_DENSITIES
	call RandoRandRange
	ld hl, RandoPaletteDensity
	ld d, 0
	ld e, a
	add hl, de
	ld a, [hl]
	and a
	jr z, .plain
	ld [sRandoLo], a ; this map's divisor, read again for every slot
	ld hl, wWildMonPalettes
	ld b, 3
.nextByte
	ld c, 8
	ld d, 0
.nextBit
	push hl
	push bc
	push de
	ld a, [sRandoLo]
	ld c, a
	call RandoRandRange
	pop de
	pop bc
	pop hl
	and a ; zero is the one outcome in N that marks a slot, and clears carry
	jr nz, .gotBit
	scf
.gotBit
	rl d
	dec c
	jr nz, .nextBit
	ld a, d
	ld [hli], a
	dec b
	jr nz, .nextByte
	jp RandoSramOff
.plain
	xor a
	ld hl, wWildMonPalettes
	ld [hli], a
	ld [hli], a
	ld [hl], a
.done
	jp RandoSramOff

; Remaps the wild data ram copies in place, after LoadWildDataCommon fills them
; for the map in e, which the Town Map preview picks rather than wCurMap.
; Slot order is kept so the WildPalettePointers flags stay aligned, and a rate of
; 0 means that buffer was never copied and still holds the last map's data.
; Bill's Garden pond keeps its Pikachu: the battle, nickname and palette code
; there all expect it.
RandoRemapWildData::
	ld a, e
	cp BILLS_GARDEN
	ret z
	call RandoSramOn
	call RandoEnabled
	jr z, .done
	ld a, [wGrassRate]
	and a
	jr z, .water
	ld hl, wGrassMons + 1
	ld b, NUM_WILDMONS
	ld c, 2
	call RandoRemapBuffer
.water
	ld a, [wWaterRate]
	and a
	jr z, .done
	ld hl, wWaterMons + 1
	ld b, NUM_WILDMONS
	ld c, 2
	call RandoRemapBuffer
.done
	jp RandoSramOff

; Remaps the super rod encounters copied into wSuperRodCount for display. The
; encounter itself is remapped in InitOpponent along with the statics; this is
; the browser screen, which reads the rom table straight through. Count byte
; first, then level/species pairs.
RandoRemapSuperRodData::
	call RandoSramOn
	call RandoEnabled
	jr z, .done
	ld a, [wSuperRodCount]
	and a
	jr z, .done
	ld b, a
	ld hl, wSuperRodCount + 2
	ld c, 2
	call RandoRemapBuffer
.done
	jp RandoSramOff

RandoSramOn::
	ld a, RAMG_SRAM_ENABLE
	ld [rRAMG], a
	ld a, BMODE_ADVANCED
	ld [rBMODE], a
	ld a, BANK("Sprite Buffers")
	ld [rRAMB], a
	ret

RandoSramOff::
	ld a, BMODE_SIMPLE
	ld [rBMODE], a
	ASSERT RAMG_SRAM_DISABLE == BMODE_SIMPLE
	ld [rRAMG], a
	ret

; a = STARTER1, STARTER2 or STARTER3; returns a = what it is this game.
; Anything else is returned unchanged.
RandoStarterSpecies::
	push bc
	push de
	push hl
	; ld a, b rather than pop af, so the bit result survives restoring the input
	ld b, a
	ld a, [wRandoFlags]
	bit RANDO_STARTERS, a
	ld a, b
	jr z, .notAStarter ; left vanilla, and the constants are the vanilla species
	push af
	call EnsureSpeciesMap ; the set is chosen while generating, so make sure it has
	pop af
	ld hl, sRandoStarters
	cp STARTER1
	jr z, .found
	inc hl
	cp STARTER2
	jr z, .found
	inc hl
	cp STARTER3
	jr nz, .notAStarter
.found
	ld a, [hl]
.notAStarter
	pop hl
	pop de
	pop bc
	ret

RandoCopyBytes:
	ld a, [hli]
	ld [de], a
	inc de
	dec c
	jr nz, RandoCopyBytes
	ret

; PureRGBnote: ADDED: randomizer mode. Keep the original line, which names the
; gift, unless this game hands over something else; then the randomizer line,
; with the species it became in wNameBuffer. Both text pointers must belong to
; the same bank. hl = original text, de = randomizer text, c = the gift's
; vanilla species; returns hl = selected text.
RandoSelectGiftText::
	push de
	push hl
	push bc
	ld e, c
	call ApplyRandoGiftSpecies
	pop bc
	pop hl
	ld a, e
	pop de
	cp c
	ret z ; unchanged, so the original line still holds
	ld [wNamedObjectIndex], a
	push de
	call GetMonName
	pop hl
	ret

RandoPrintGiftText:
	call RandoSelectGiftText
	jp PrintText

; PureRGBnote: ADDED: randomizer mode.
; de = vanilla prize text in the caller's bank; returns hl in that same bank.
; Recognition uses the original prize species in wPokedexNum, but dialogue
; names the mon in hand. wNamedObjectIndex aliases wPokedexNum, so restore it
; after text lookup.
RandoSelectPrizeKingText::
	ld h, d
	ld l, e
	ld de, RandoPrizeKingGenericText
	ld a, [wPokedexNum]
	ld c, a
	call RandoSelectGiftText
	ld a, [wCurPartySpecies]
	ld [wNamedObjectIndex], a
	jp GetMonName ; preserves the selected text pointer in hl

MACRO rando_gift_text
; label, the gift's vanilla species, original text, randomizer text
\1::
	text_asm
	ld c, \2
	ld hl, .original
	ld de, .randomized
	call RandoPrintGiftText
	rst TextScriptEnd
.original
	text_far_end \3
.randomized
	text_far_end \4
ENDM

	rando_gift_text RandoMagikarpOfferText, MAGIKARP, _MtMoonPokecenterMagikarpSalesmanIGotADealText, _RandoMagikarpOfferText
	rando_gift_text RandoHitmonleeOfferText, HITMONLEE, _FightingDojoHitmonleePokeBallText, _RandoDojoOfferText
	rando_gift_text RandoHitmonchanOfferText, HITMONCHAN, _FightingDojoHitmonchanPokeBallText, _RandoDojoOfferText
	rando_gift_text RandoLaprasDescriptionText, LAPRAS, _SilphCo7FSilphWorkerM1LaprasDescriptionText, _RandoLaprasDescriptionText
	rando_gift_text RandoLaprasAlreadyText, LAPRAS, _LaprasGuySilphCoAlreadyText, _RandoLaprasAlreadyText

; PureRGBnote: ADDED: randomizer mode. Keep a TM's original explanation unless
; this game hands over a different TM from that source; then the randomizer
; line, with that TM's name in wStringBuffer and its move in wNameBuffer.
; a = the source's TM, hl = original text, de = randomizer text, both in this
; bank. Prints the selected text into the text box already showing: most of
; these follow a received line, which a new box would wipe.
RandoPrintTmText:
	push de
	push hl
	sub TM01
	ld e, a
	push af
	call RandoRemapTm
	pop af ; the source's own TM
	pop hl
	pop bc ; the randomizer text
	cp e
	jp z, PrintText_NoCreatingTextBox ; unchanged, so the original line holds
	ld a, e
	push bc
	push de
	add TM01
	ld [wNamedObjectIndex], a
	call GetItemName
	call CopyToStringBuffer
	pop de
	ld a, e
	inc a ; TMToMove counts from one
	ld [wTempTMHM], a
	callfar TMToMove
	ld a, [wTempTMHM]
	ld [wNamedObjectIndex], a
	call GetMoveName
	pop hl
	jp PrintText_NoCreatingTextBox

MACRO rando_tm_text
; label, the source's TM, original text, randomizer text
\1::
	text_asm
	ld a, \2
	ld hl, .original
	ld de, .randomized
	call RandoPrintTmText
	rst TextScriptEnd
.original
	text_far \3
	text_end
.randomized
	text_far \4
	text_end
ENDM

	rando_tm_text RandoBrockTmText, TM_BROCK, _TM34ExplanationText, _RandoBrockTmText
	rando_tm_text RandoMistyTmText, TM_MISTY, _CeruleanGymMistyTM11ExplanationText, _RandoTmTeachesText
	rando_tm_text RandoSurgeTmText, TM_SURGE, _TM24ExplanationText, _RandoTmContainsText
	rando_tm_text RandoErikaTmText, TM_ERIKA, _TM21ExplanationText, _RandoTmContainsText
	rando_tm_text RandoKogaTmText, TM_KOGA, _FuchsiaGymKogaTM06ExplanationText, _RandoTmContainsText
	rando_tm_text RandoSabrinaTmText, TM_SABRINA, _TM46ExplanationText, _RandoTmContainsText
	rando_tm_text RandoBlaineTmText, TM_BLAINE, _CinnabarGymBlaineTM38ExplanationText, _RandoTmContainsText
	rando_tm_text RandoGiovanniTmText, TM_GIOVANNI, _ViridianGymGiovanniTM27ExplanationText, _RandoTmContainsText
	rando_tm_text RandoMrPsychicTmText, TM_SAFFRON_CITY_MR_PSYCHIC, _MrPsychicsHouseMrPsychicTM29ExplanationText, _RandoTmTeachesText
	rando_tm_text RandoSilphCo2FTmText, TM_SILPH_CO_2F_HIDING_LADY, _SilphCo2FSilphWorkerFTM50ExplanationText, _RandoTmTeachesText
	rando_tm_text RandoCinnabarLabTmText, TM_CINNABAR_LAB_CENTER_ROOM, _CinnabarLabMetronomeRoomScientist1TM35ExplanationText, _RandoTmTeachesText
	rando_tm_text RandoViridianFisherTmText, TM_VIRIDIAN_CITY_SLEEPING_GUY, _ViridianCityFisherTM42ExplanationText, _RandoTmTeachesText
	rando_tm_text RandoRoute12GateTmText, TM_ROUTE_12_GATE_2F_MOURNING_GIRL, _Route12Gate2FBrunetteGirlTM39ExplanationText, _RandoTmTeachesText
	rando_tm_text RandoCeladonMart3FTmText, TM_CELADON_MART_GAME_SHOP_GUY, _CeladonMart3FClerkTM18ExplanationText, _RandoTmTeachesText
	rando_tm_text RandoRoofFreshWaterTmText, TM_CELADON_MART_ROOF_GIRL_FRESH_WATER, _CeladonMartRoofLittleGirlTM13ExplanationText, _RandoTmContainsMidText
	rando_tm_text RandoRoofSodaPopTmText, TM_CELADON_MART_ROOF_GIRL_SODA_POP, _CeladonMartRoofLittleGirlTM48ExplanationText, _RandoTmContainsMidText
	rando_tm_text RandoKogaAdviceText, TM_KOGA, _FuchsiaGymKogaPostBattleAdviceText, _RandoKogaAdviceText
	rando_tm_text RandoBlaineAdviceText, TM_BLAINE, _CinnabarGymBlainePostBattleAdviceText, _RandoBlaineAdviceText
	rando_tm_text RandoCeruleanTheyStoleText, TM_CERULEAN_ROCKET_TM_THIEF, _CeruleanTrashedHouseFishingGuruTheyStoleATMText, _RandoCeruleanTheyStoleText
	rando_tm_text RandoCeruleanLostIsLostText, TM_CERULEAN_ROCKET_TM_THIEF, _CeruleanTrashedHouseFishingGuruWhatsLostIsLostText, _RandoCeruleanLostIsLostText
	rando_tm_text RandoRoofLemonadeTmText, TM_CELADON_MART_ROOF_GIRL_LEMONADE, _CeladonMartRoofLittleGirlTM49ExplanationText, _RandoTmContainsMidText

; The Magikarp salesman, seeing a Gyarados later on. He can only claim credit
; for it if he sold a Magikarp. No name lookup, unlike the texts above: the
; learnset script that prints this keeps using the name buffer afterwards.
RandoMagikarpGladText::
	text_asm
	ld e, MAGIKARP
	call ApplyRandoGiftSpecies
	ld a, e
	cp MAGIKARP
	ld hl, .original
	jr z, .print
	ld hl, .randomized
.print
	rst _PrintText
	rst TextScriptEnd
.original
	text_far_end _MtMoonPokecenterMagikarpSalesmanArentYouGladText
.randomized
	text_far_end _RandoMagikarpGladText
