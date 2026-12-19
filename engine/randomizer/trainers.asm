; PureRGBnote: ADDED: randomizer mode. Trainer parties, the rival's starter and
; the moves kept across the custom moveset pass. Included by randomizer.asm.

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
