; PureRGBnote: ADDED: randomizer mode.
; All routines here require SRAM enabled.

; Stable ids for the streams drawn from one seed. Never renumber them.
DEF RANDO_STREAM_TRAINERS EQU 1
DEF RANDO_STREAM_WILD     EQU 2
DEF RANDO_STREAM_STARTERS EQU 3
DEF RANDO_STREAM_TMS      EQU 4
DEF RANDO_STREAM_ITEMS    EQU 5
DEF RANDO_STREAM_SHOPS    EQU 6
DEF RANDO_STREAM_TRADES   EQU 7
DEF RANDO_STREAM_ROSTERS  EQU 8

EnsureSpeciesMap::
	ld hl, wRandoSeedText
	ld de, sRandoCacheKey
	ld c, RANDO_SEED_LENGTH
.compare
	ld a, [de]
	cp [hl]
	jr nz, GenerateSpeciesMap
	inc hl
	inc de
	dec c
	jr nz, .compare
	ld a, [de]
	cp RANDO_GEN_VERSION
	jr nz, GenerateSpeciesMap
	inc de
	ld a, [de]
	cp LOW(RANDO_DATA_FINGERPRINT)
	jr nz, GenerateSpeciesMap
	inc de
	ld a, [de]
	cp HIGH(RANDO_DATA_FINGERPRINT)
	ret z

GenerateSpeciesMap:
; Invalidate before touching the tables so an interrupted rebuild cannot leave
; the previous seed's key vouching for partially overwritten tables.
	xor a
	ld [sRandoCacheKey + RANDO_SEED_LENGTH], a

; Each table draws from its own stream of the seed, so changing how one is
; built leaves the others as they were. The wild windows move only the
; ordinary wild species among themselves, and tools/generate_species_pool.py
; proves every such shuffle leaves catchable learners of each field move.
	ld a, RANDO_STREAM_TRAINERS
	call RandoSeedStream
	ld hl, RandoWindowLo
	call ShufflePool
	call ShuffleWithinWindows
	ld hl, sRandoShuffle
	ld de, sRandoShuffleTrainer
	ld c, RANDO_POOL_SIZE
	call RandoCopyBytes

	ld a, RANDO_STREAM_WILD
	call RandoSeedStream
	ld hl, RandoWildWindowLo
	call ShufflePool
	call ShuffleWithinWindows

	ld a, RANDO_STREAM_STARTERS
	call RandoSeedStream
	call PickStarterSet

	ld a, RANDO_STREAM_TMS
	call RandoSeedStream
	call ShuffleTms

; Publish the key only once all tables are complete, with the version last.
	ld hl, wRandoSeedText
	ld de, sRandoCacheKey
	ld c, RANDO_SEED_LENGTH
	call RandoCopyBytes
	ld a, LOW(RANDO_DATA_FINGERPRINT)
	ld [sRandoCacheKey + RANDO_SEED_LENGTH + 1], a
	ld a, HIGH(RANDO_DATA_FINGERPRINT)
	ld [sRandoCacheKey + RANDO_SEED_LENGTH + 2], a
	ld a, RANDO_GEN_VERSION
	ld [sRandoCacheKey + RANDO_SEED_LENGTH], a
	ret

; a = stream id. Folds the seed afresh and salts it with the id.
RandoSeedStream:
	push af
	call RandoFoldSeed
	pop af
	ld hl, sRandoRngState + 1
	xor [hl]
	ld [hl], a
	call RandoStateNonzero
	call RandoRand
	jp RandoRand

; Fold at most eight characters; the save has no ninth terminator byte.
RandoFoldSeed:
	ld hl, sRandoRngState
	ld a, $9E
	ld [hli], a
	ld a, $37
	ld [hli], a
	ld a, $79
	ld [hli], a
	ld a, $B9
	ld [hl], a
	ld hl, wRandoSeedText
	ld b, RANDO_SEED_LENGTH
.foldLoop
	ld a, [hli]
	cp '@'
	jr z, .foldDone
	push hl
	push bc
	ld hl, sRandoRngState
	xor [hl]
	ld [hl], a
	call RandoRand
	pop bc
	pop hl
	dec b
	jr nz, .foldLoop
.foldDone
	; fall through

; Xorshift needs a nonzero state.
RandoStateNonzero:
	ld hl, sRandoRngState
	ld a, [hli]
	or [hl]
	inc hl
	or [hl]
	inc hl
	or [hl]
	ret nz
	ld a, 1
	ld [sRandoRngState], a
	ret

; Copies one entry of RandoStarterTriples into sRandoStarters.
PickStarterSet:
	ld c, RANDO_NUM_STARTER_SETS
	call RandoRandRange
	ld hl, RandoStarterTriples
	ld d, 0
	ld e, a
	add hl, de ; three bytes each, so add the index three times
	add hl, de
	add hl, de
	ld de, sRandoStarters
	ld c, 3
	jp RandoCopyBytes

; e = the item a pickup spot holds; e = the item it gives in this game, drawn
; from the same tier. A pure function of the seed and the spot, so it needs no
; table and stays the same across a save and reload, or a full bag. Uses
; sRandoRngState as scratch: generation reseeds it before every stream.
; Unlike the rest of this file, it switches SRAM on and off itself.
RandoRollGroundItem::
	ld a, [wCurMap]
	ld b, a
	ldh a, [hSpriteIndex]
	ld c, a
	jr RandoRollItem

RandoRollHiddenItem::
	ld a, [wHiddenItemOrCoinsIndex]
	ld b, a
	ld c, $5A ; above any sprite index, so no hidden spot shares a ground one's key
	; fall through

; b and c = the spot's key
RandoRollItem:
	call RandoEnabled
	ret z
	ld a, [wRandoFlags]
	bit RANDO_ITEMS, a
	ret z
	ld a, e
	cp RANDO_ITEM_TIER_IDS
	ret nc
	ld hl, RandoItemTierOf
	ld d, 0
	add hl, de
	ld a, [hl]
	and a
	ret z ; key items, and anything no pickup holds
	dec a
	ld e, a
	ld hl, RandoItemTierLists
	add hl, de
	add hl, de
	add hl, de
	push hl
	push bc
	call RandoSramOn
	ld a, RANDO_STREAM_ITEMS
	call RandoSeedStream
	pop bc
; Both key bytes go in before the generator is stepped, as RandoRand
; clobbers bc.
	ld hl, sRandoRngState
	ld a, [hl]
	xor b
	ld [hli], a
	ld a, [hl]
	xor c
	ld [hl], a
	call RandoStateNonzero
	call RandoRand
	call RandoRand
	pop hl
	ld a, [hli]
	ld e, a
	ld a, [hli]
	ld d, a
	ld c, [hl]
	call RandoRandRange ; keeps de
	ld h, d
	ld l, e
	ld d, 0
	ld e, a
	add hl, de
	ld e, [hl]
	jp RandoSramOff

; Builds sRandoTms: a permutation of the TMs rather than independent draws, so
; two different TMs never become the same one. Sources that held the same TM
; still match. Fisher-Yates downwards, so every arrangement is equally likely.
ShuffleTms:
	ld hl, sRandoTms
	xor a
.fill
	ld [hli], a
	inc a
	cp NUM_TMS
	jr nz, .fill
	ld b, NUM_TMS - 1
.nextSlot
	ld c, b
	inc c
	push bc
	call RandoRandRange ; a = the slot to swap with, from 0 to b
	pop bc
	ld hl, sRandoTms
	ld d, 0
	ld e, a
	add hl, de
	push hl
	ld hl, sRandoTms
	ld e, b
	add hl, de
	pop de ; de = the drawn slot, hl = slot b
	ld a, [de]
	ld c, [hl]
	ld [hl], a
	ld a, c
	ld [de], a
	dec b
	jr nz, .nextSlot
	ret

; Resets sRandoShuffle to the unshuffled pool, and selects the window tables
; for the shuffle that follows: hl = a Lo table, whose Hi table follows it.
ShufflePool:
	ld a, l
	ld [sRandoWindows], a
	ld a, h
	ld [sRandoWindows + 1], a
	ld hl, RandoPool
	ld de, sRandoShuffle
	ld c, RANDO_POOL_SIZE
	jp RandoCopyBytes

; Swaps sRandoShuffle[sRandoI] and sRandoShuffle[sRandoJ].
SwapShuffleEntries:
	ld hl, sRandoShuffle
	ld a, [sRandoI]
	ld d, 0
	ld e, a
	add hl, de
	push hl
	ld hl, sRandoShuffle
	ld a, [sRandoJ]
	ld d, 0
	ld e, a
	add hl, de
	pop de
	ld a, [hl]
	ld b, a
	ld a, [de]
	ld [hl], a
	ld a, b
	ld [de], a
	ret

; 4 passes only moves the count of species left unmapped from 12 to 10 while
; doubling generation, so the remainder is the level rule forbidding pairings
; rather than too few attempts.
DEF RANDO_SHUFFLE_PASSES EQU 2

; Every position offers to trade with a random one inside its window. A trade is
; only taken if both species still sit within range of where they would land, so
; the tolerance holds however many times an entry moves.
ShuffleWithinWindows:
	ld b, RANDO_SHUFFLE_PASSES
.nextPass
	ld c, 0
.nextPosition
	push bc
	ld a, c
	ld [sRandoI], a
	call TryWindowSwap
	pop bc
	inc c
	ld a, c
	cp RANDO_POOL_SIZE
	jr nz, .nextPosition
	dec b
	jr nz, .nextPass
	ret

TryWindowSwap:
	call PickWindowPartner
	ld a, [sRandoI]
	call OccupantOrigPos
	ld [sRandoPI], a
	ld a, [sRandoJ]
	call OccupantOrigPos
	ld [sRandoPJ], a
	ld a, [sRandoPI]
	ld b, a
	ld a, [sRandoJ]
	call FitsWindow
	ret nc
	ld a, [sRandoPJ]
	ld b, a
	ld a, [sRandoI]
	call FitsWindow
	ret nc
	jp SwapShuffleEntries

; Chooses a random position inside the window of sRandoI, into sRandoJ.
PickWindowPartner:
	ld a, [sRandoI]
	ld d, 0
	ld e, a
	call WindowLoAddress
	ld a, [hl]
	ld [sRandoLo], a
	ld de, RANDO_POOL_SIZE
	add hl, de
	ld a, [hl]
	ld hl, sRandoLo
	sub [hl]
	inc a
	ld c, a
	call RandoRandRange
	ld hl, sRandoLo
	add [hl]
	ld [sRandoJ], a
	ret

; a = position, returns a = the pool position the species there came from
OccupantOrigPos:
	ld hl, sRandoShuffle
	ld d, 0
	ld e, a
	add hl, de
	ld a, [hl]
	ld hl, RandoPoolPos
	ld e, a
	add hl, de
	ld a, [hl]
	ret

; a = target position, b = pool position of the species. Carry if it fits.
FitsWindow:
	ld d, 0
	ld e, a
	call WindowLoAddress
	ld a, b
	cp [hl]
	jr c, .no
	ld de, RANDO_POOL_SIZE
	add hl, de
	ld a, [hl]
	cp b
	jr c, .no
	scf
	ret
.no
	and a
	ret

; de = position. hl = its entry in the selected Lo table.
WindowLoAddress:
	ld a, [sRandoWindows]
	ld l, a
	ld a, [sRandoWindows + 1]
	ld h, a
	add hl, de
	ret

; a = random value in [0, c). c must be nonzero.
; a = an even value in 0 to c-1; 0 or 1 gives 0. Plain modulo would favour the
; low end whenever c does not divide 256, so a draw from the final short block
; is redrawn.
RandoRandRange:
	push bc
	push de
	ld a, c
	cp 2
	jr c, .zero
.draw
	push bc ; RandoRand clobbers bc, de and hl
	call RandoRand
	pop bc
	ld d, a
.reduce
	cp c
	jr c, .checkBlock
	sub c
	jr .reduce
.checkBlock
	ld e, a
	ld a, d
	sub e ; first draw of the block holding it
	ld d, c
	dec d
	add d ; and the last; carry means the block ran off the end
	jr c, .draw
	ld a, e
	jr .done
.zero
	xor a
.done
	pop de
	pop bc
	ret

; a = next byte of the 32 bit xorshift generator. Clobbers bc, de, hl.
RandoRand:
	ld c, 13
	call RandoShiftTempLeft
	ld c, 17
	call RandoShiftTempRight
	ld c, 5
	call RandoShiftTempLeft
	ld a, [sRandoRngState]
	ret

RandoShiftTempLeft:
	call RandoStateToTemp
.shift
	ld hl, sRandoRngTemp
	sla [hl]
	inc hl
	rl [hl]
	inc hl
	rl [hl]
	inc hl
	rl [hl]
	dec c
	jr nz, .shift
	jr RandoXorTempIntoState

RandoShiftTempRight:
	call RandoStateToTemp
.shift
	ld hl, sRandoRngTemp + 3
	srl [hl]
	dec hl
	rr [hl]
	dec hl
	rr [hl]
	dec hl
	rr [hl]
	dec c
	jr nz, .shift
	jr RandoXorTempIntoState

RandoStateToTemp:
	push bc
	ld hl, sRandoRngState
	ld de, sRandoRngTemp
	ld c, 4
	call RandoCopyBytes
	pop bc
	ret

RandoXorTempIntoState:
	ld hl, sRandoRngTemp
	ld de, sRandoRngState
	ld c, 4
.loop
	ld a, [de]
	xor [hl]
	ld [de], a
	inc hl
	inc de
	dec c
	jr nz, .loop
	ret

; copies c bytes from hl to de
