; PureRGBnote: ADDED: randomizer mode.
; Species are remapped at lookup time. The save owns the seed and settings;
; SRAM only holds derived tables and scratch space. Species arguments use e
; because rst _Bankswitch clobbers a and bc.

INCLUDE "data/randomizer/species_pool.asm"
INCLUDE "data/randomizer/trade_requests.asm"
INCLUDE "data/randomizer/rosters.asm"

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

INCLUDE "engine/randomizer/trainers.asm"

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

INCLUDE "engine/randomizer/trades.asm"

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

INCLUDE "engine/randomizer/wild.asm"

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

INCLUDE "engine/randomizer/dialogue.asm"
