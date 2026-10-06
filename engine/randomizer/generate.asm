; PureRGBnote: ADDED: randomizer mode.
; All routines here require SRAM enabled.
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
	ret z

GenerateSpeciesMap:
; Invalidate before touching the tables so an interrupted rebuild cannot leave
; the previous seed's key vouching for partially overwritten tables.
	xor a
	ld [sRandoCacheKey + RANDO_SEED_LENGTH], a
	call RandoFoldSeed

; Both tables come from the same seed. The trainer one is built first and set
; aside, then the wild one is built in place from where the generator had got
; to, which is what makes the two disagree. Only the wild table gets the
; guardrail, since it decides what is catchable.
	call ShufflePool
	call ShuffleWithinWindows
	ld hl, sRandoShuffle
	ld de, sRandoShuffleTrainer
	ld c, RANDO_POOL_SIZE
	call RandoCopyBytes

	call ShufflePool
	call ShuffleWithinWindows
	call HmGuardrail
	call PickStarterSet

; Publish the key only once all tables are complete, with the version last.
	ld hl, wRandoSeedText
	ld de, sRandoCacheKey
	ld c, RANDO_SEED_LENGTH
	call RandoCopyBytes
	ld a, RANDO_GEN_VERSION
	ld [de], a
	ret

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
; Xorshift needs a nonzero state.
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

; Resets sRandoShuffle to the unshuffled pool.
ShufflePool:
	ld hl, RandoPool
	ld de, sRandoShuffle
	ld c, RANDO_POOL_SIZE
	jp RandoCopyBytes

; Guarantees at least one species catchable before Surf is needed can learn each
; field move, otherwise a seed can be unwinnable.
HmGuardrail:
	xor a
	ld [sRandoAnchorNext], a
	ld a, 1 ; bit 0 = CUT, 1 = SURF, 2 = STRENGTH
	ld [sRandoHmMask], a
.nextMove
	call AnchorHasMove
	jr c, .satisfied
	call RepairMove
.satisfied
	ld a, [sRandoHmMask]
	add a
	ld [sRandoHmMask], a
	cp 1 << 3
	jr nz, .nextMove
	ret

; carry set if some anchor's replacement learns the move in sRandoHmMask.
AnchorHasMove:
	ld hl, RandoAnchors
	ld b, RANDO_NUM_ANCHORS
.loop
	ld a, [hli]
	push hl
	push bc
	call ImageHasMove
	pop bc
	pop hl
	ret c
	dec b
	jr nz, .loop
	and a ; clear carry
	ret

; a = pool position. Carry set if the species now in that slot learns the move.
ImageHasMove:
	ld hl, sRandoShuffle
	ld d, 0
	ld e, a
	add hl, de
	ld a, [hl]
	ld hl, RandoHmLearners
	ld e, a
	add hl, de
	ld a, [sRandoHmMask]
	and [hl]
	ret z ; no carry
	scf
	ret

; Swaps a learner into an anchor slot, staying inside the anchor's bucket so the
; balance matching still holds. Falls through to the next anchor if that bucket
; has no learner, and each repair spends a different anchor so repairs can't
; undo each other.
RepairMove:
	ld a, RANDO_NUM_ANCHORS
	ld hl, sRandoAnchorNext
	sub [hl]
	ret z ; every anchor already spent
	ld b, a
	ld a, [sRandoAnchorNext]
	ld c, a
	ld hl, RandoAnchors
	ld d, 0
	ld e, a
	add hl, de
.anchorLoop
	ld a, [hli]
	ld [sRandoI], a
	push hl
	push bc
	call FindLearnerInWindow
	pop bc
	pop hl
	jr c, .found
	inc c
	dec b
	jr nz, .anchorLoop
	ret ; no bucket can supply one, leave the seed as it is
.found
	ld [sRandoJ], a
	inc c
	ld a, c
	ld [sRandoAnchorNext], a
	jp SwapShuffleEntries

; Scans the window of the position in sRandoI for a slot whose species learns the
; move and can trade places with it. Carry set and a = that position if found.
FindLearnerInWindow:
	ld a, [sRandoI]
	ld d, 0
	ld e, a
	ld hl, RandoWindowLo
	add hl, de
	ld a, [hl]
	ld [sRandoLo], a
	ld hl, RandoWindowHi
	add hl, de
	ld b, [hl]
.scan
	ld a, [sRandoLo]
	cp b
	jr z, .check
	jr nc, .notFound
.check
	push bc
	call ImageHasMove
	pop bc
	jr nc, .next
	; the swap still has to respect both windows
	push bc
	ld a, [sRandoLo]
	ld [sRandoJ], a
	call SwapFitsWindows
	pop bc
	jr c, .found
.next
	ld hl, sRandoLo
	inc [hl]
	jr .scan
.found
	ld a, [sRandoLo]
	scf
	ret
.notFound
	and a
	ret

; Carry if sRandoI and sRandoJ may exchange occupants.
SwapFitsWindows:
	ld a, [sRandoI]
	call OccupantOrigPos
	ld b, a
	ld a, [sRandoJ]
	call FitsWindow
	ret nc
	ld a, [sRandoJ]
	call OccupantOrigPos
	ld b, a
	ld a, [sRandoI]
	jp FitsWindow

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
	ld hl, RandoWindowLo
	add hl, de
	ld a, [hl]
	ld [sRandoLo], a
	ld hl, RandoWindowHi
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
	ld hl, RandoWindowLo
	add hl, de
	ld a, b
	cp [hl]
	jr c, .no
	ld hl, RandoWindowHi
	add hl, de
	ld a, [hl]
	cp b
	jr c, .no
	scf
	ret
.no
	and a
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
