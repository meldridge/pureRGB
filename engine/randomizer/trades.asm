; PureRGBnote: ADDED: randomizer mode. Both sides of in-game trades, under
; TRADES. Included by randomizer.asm.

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
