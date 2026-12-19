; PureRGBnote: ADDED: randomizer mode. Wild palettes, encounter tables and the
; Super Rod list. Included by randomizer.asm.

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
