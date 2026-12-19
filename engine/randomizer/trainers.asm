; PureRGBnote: ADDED: randomizer mode. Trainer parties, the rival's starter and
; the moves kept across the custom moveset pass. Included by randomizer.asm.

; Remaps wCurPartySpecies in place, for callers that are holding a data pointer
; and can't spare registers for an argument. A themed lineup gives the slot's
; species; otherwise an ordinary party goes through the opposing team table.
RandoRemapPartySpecies::
	call RandoSramOn
	call RandoEnabled
	jr z, .done
	call RivalStarterSlot
	jr c, .done ; his starter, already substituted
	ld a, [sRandoRoster]
	ld l, a
	ld a, [sRandoRoster + 1]
	ld h, a
	or l
	jr nz, .roster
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
.roster
	ld a, [wEnemyPartyCount] ; the slot this mon is about to fill
	ld c, a
	cp [hl] ; the lineup's slot count
	jr nc, .done
	inc hl
	ld b, 0
	add hl, bc
	ld a, [hl]
	and a
	jr z, .done ; the party's own
	ld hl, wCurPartySpecies
	cp [hl]
	jr z, .done
	ld [hl], a
	ld a, c
	call RandoKeepSlotMoves
	jr .done

; a = a party slot that changed species: a custom moveset for the party must
; not reach it, so it keeps the moves AddPartyMon gives it. Keeps de.
RandoKeepSlotMoves:
	ld b, a
	inc b
	xor a
	scf
.shift
	rla
	dec b
	jr nz, .shift
	ld hl, sRandoKeptMask
	or [hl]
	ld [hl], a
	ret

; ReadTrainer's special move for a Gym leader's or Elite Four member's ace:
; d = the move, e = party slot x 4 + move index. Writes it there, as the
; ordinary game does, unless a themed lineup changed the slot's species and
; it already knows the move: then that copy and its PP trade places with the
; move there, so the mon doesn't lose a move to a second copy.
RandoGiveSpecialMove::
	call RandoSramOn
	ld a, e
	and NUM_MOVES - 1
	ld c, a
	ld a, e
	srl a
	srl a
	ld b, a ; b = the slot, c = the move index
	push bc
	ld hl, wEnemyMon1Moves
	ld bc, PARTYMON_STRUCT_LENGTH
	call AddNTimes
	pop bc
	ld a, [sRandoKeptMask]
	inc b
.bit
	rrca
	dec b
	jr nz, .bit
	jr nc, .write ; the party's own species
	push hl
	ld e, 0
.find
	ld a, [hli]
	cp d
	jr z, .found
	inc e
	ld a, e
	cp NUM_MOVES
	jr c, .find
	pop hl
.write
	ld b, 0
	add hl, bc
	ld [hl], d
	jp RandoSramOff
.found
	pop hl ; e = where it knows the move
	call .swap
	push de
	ld de, wEnemyMon1PP - wEnemyMon1Moves
	add hl, de
	pop de
	call .swap
	jp RandoSramOff
; swaps [hl + c] and [hl + e]; keeps bc, de and hl
.swap
	push bc
	push de
	push hl
	ld b, 0
	add hl, bc
	push hl
	pop bc ; bc = hl + c
	pop hl
	push hl
	ld d, 0
	add hl, de
	ld a, [bc]
	ld d, [hl]
	ld [hl], a
	ld a, d
	ld [bc], a
	pop hl
	pop de
	pop bc
	ret

; ReadTrainer, once it has found the party, e = the party's first byte.
; Decides whether the TRAINERS switch may change this party's species. Only
; ordinary classes qualify: bosses keep the teams they were built with, as do
; parties with hand-picked moves ($FD), which would keep moves the new species
; can't learn, and fitness battles, which choose their own species. A fight
; RandoRosterKeys lists gets a themed lineup instead, whatever its class.
RandoBeginTrainerParty::
	call RandoSramOn
	xor a
	ld [sRandoKeptMask], a
	ld [sRandoRoster], a
	ld [sRandoRoster + 1], a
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
	call RandoSelectRoster
	jp RandoSramOff

; Picks the themed lineup for the party ReadTrainer is reading, if TRAINERS is
; on and RandoRosterKeys lists this map, class and party: one of the
; encounter's options, from stream 8 keyed by the encounter id, so the same
; fight always gets the same one. Options are tried in order from a random
; start, passing over any that already fields what the party's starter has
; become; if all do, the first tried stands. Leaves sRandoRoster 0 otherwise.
; Requires SRAM.
RandoSelectRoster:
	call RandoEnabled
	ret z
	ld a, [wRandoFlags]
	bit RANDO_TRAINERS, a
	ret z
	CheckEvent EVENT_IN_FITNESS_BATTLE
	ret nz
	ld a, [wCurOpponent]
	sub OPP_ID_OFFSET
	ld d, a
	ld a, [wTrainerNo]
	ld e, a
	ld hl, RandoRosterKeys
.key
	ld a, [hli]
	cp $FF
	ret z
	ld b, a
	ld a, [wCurMap]
	cp b
	jr nz, .skip3
	ld a, [hli]
	cp d
	jr nz, .skip2
	ld a, [hli]
	cp e
	jr nz, .skip1
	ld a, [hl] ; the encounter id
	push af
	call EnsureSpeciesMap ; before seeding: a rebuild would draw over the stream
	ld a, RANDO_STREAM_ROSTERS
	call RandoSeedStream
	; xorshift is linear, so an id mixed into the state only shifts every
	; fight's draw by a constant: one seed's teams would predict the rest.
	; Each encounter draws from its own place in the stream instead, 8 + 3 x
	; id draws in (distinct for every id, as 3 has an inverse mod 256)
	pop af
	push af
	ld b, a
	add a
	add b
	add 8
	ld b, a
.mix
	push bc
	call RandoRand
	pop bc
	dec b
	jr nz, .mix
	pop af
	ld l, a
	ld h, 0
	ld d, h
	ld e, l
	add hl, hl
	add hl, de ; three bytes an entry
	ld de, RandoRosterEncounters
	add hl, de
	ld a, [hli]
	ld e, a
	ld a, [hli]
	ld d, a ; de = the encounter's options
	ld a, [hl]
	call RandoRosterStarter ; keeps de
	ld b, a
	ld a, [de]
	ld c, a
	inc de ; de = the option pointers, c = how many
	call RandoRandRange ; keeps bc and de
	push af ; the start, should every option field the starter
	ld h, a
	ld l, c
.try
	push hl
	push de
	ld a, h
	call .lineup
	ld a, b
	and a
	jr z, .take ; no starter to avoid
	call .fields
	jr nz, .take
	pop de
	pop hl
	inc h
	ld a, h
	cp c
	jr c, .inRange
	ld h, 0
.inRange
	dec l
	jr nz, .try
	pop af
	call .lineup
	jr .store
.take
	pop de
	pop de
	pop de ; dropping the start
.store
	ld a, l
	ld [sRandoRoster], a
	ld a, h
	ld [sRandoRoster + 1], a
	ret
.skip3
	inc hl
.skip2
	inc hl
.skip1
	inc hl
	jp .key

; a = an option's number, de = the option pointers; returns hl = its lineup.
; Keeps bc and de.
.lineup
	ld l, a
	ld h, 0
	add hl, hl
	add hl, de
	ld a, [hli]
	ld h, [hl]
	ld l, a
	ret

; z if lineup hl names species b. Keeps bc and hl.
.fields
	push hl
	ld a, [hli]
	ld e, a
.field
	ld a, [hli]
	cp b
	jr z, .fieldsDone
	dec e
	jr nz, .field
	inc e ; nz: not there
.fieldsDone
	pop hl
	ret

; a = whose starter a themed party holds: 0 none, 1 the rival's, 2 Oak's (the
; ball neither of them took). Returns a = that starter in its final form this
; game, or 0. Keeps bc, de and hl.
RandoRosterStarter:
	and a
	ret z
	dec a
	ld a, [wRivalStarter]
	jr z, .ball
	push bc
	ld b, a
	ld a, [wPlayerStarter]
	xor b
	xor STARTER1 ^ STARTER2 ^ STARTER3
	pop bc
.ball
	call RandoStarterSpecies
	call RandoEvolutionOf
	jp RandoEvolutionOf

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
	ld a, [wEnemyPartyCount] ; the slot this mon is about to fill
	call RandoKeepSlotMoves
	ld a, e
	ld [wCurPartySpecies], a
.same
	scf
	ret

; Around ReadTrainer's custom moveset pass: a slot that changed species keeps
; the moves and PP AddPartyMon gave the new species, unless its themed lineup
; authors moves for it.
RandoSaveKeptMoves::
	xor a
	jr RandoCopyKeptMoves

RandoRestoreKeptMoves::
	ld a, 1
	call RandoCopyKeptMoves
	call RandoSramOn
	ld a, [sRandoRoster]
	ld l, a
	ld a, [sRandoRoster + 1]
	ld h, a
	or l
	jp z, RandoSramOff
	ld a, [hli] ; past the species
	ld c, a
	ld b, 0
	add hl, bc
	ld a, [hli]
	ld b, a ; the slots with authored moves
	ld de, wEnemyMon1Moves
.authored
	srl b
	jr nc, .nextAuthored
	push de
	ld c, NUM_MOVES
.move
	ld a, [hli]
	ld [de], a
	inc de
	dec c
	jr nz, .move
	pop de
.nextAuthored
	ld a, b
	and a
	jp z, RandoSramOff
	push hl
	ld hl, wEnemyMon2 - wEnemyMon1
	add hl, de
	ld d, h
	ld e, l
	pop hl
	jr .authored

; a = 0 to save the kept slots' moves and PP, nonzero to put them back.
RandoCopyKeptMoves:
	ld c, a
	call RandoSramOn
	ld a, [sRandoKeptMask]
	ld b, a
	ld hl, wEnemyMon1Moves
	ld de, sRandoKeptMoves
.slot
	srl b
	push bc
	push de
	push hl
	call c, .slotBytes
	pop hl
	pop de
	pop bc
	ld a, b
	and a
	jp z, RandoSramOff
	push bc
	ld bc, wEnemyMon2 - wEnemyMon1
	add hl, bc
	pop bc
	inc de
	inc de
	inc de
	inc de
	jr .slot

; hl = a slot's moves, de = their kept copy, c = the direction.
.slotBytes
	push hl
	push de
	call .four
	pop hl
	ld de, sRandoKeptPP - sRandoKeptMoves
	add hl, de
	ld d, h
	ld e, l
	pop hl
	push de
	ld de, wEnemyMon1PP - wEnemyMon1Moves
	add hl, de
	pop de
	; fall through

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
