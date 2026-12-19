; PureRGBnote: ADDED: randomizer mode. The SHOPS setting.

INCLUDE "data/randomizer/shops.asm"

; e = the ROM bank of the stock list LoadItemList has just copied into
; wItemList. With SHOPS on, a known list has its changeable slots rerolled
; in place. A pure function of the seed and the shop, so a shop sells the same
; things on every visit; the count and terminator never change. The purchase
; reads wItemList, so the price, hover text and item bought all follow.
RandoShuffleShop::
	call RandoEnabled
	ret z
	ld a, [wRandoFlags2]
	bit RANDO_SHOPS, a
	ret z
	ld hl, RandoShopLists
	ld c, RANDO_NUM_SHOPS
.find
	ld a, [hli]
	ld b, a ; the shop's id
	ld a, [hli]
	cp e
	jr nz, .skip4
	ld a, [wItemListPointer + 1] ; stored high byte first
	cp [hl]
	jr nz, .skip4
	inc hl
	ld a, [wItemListPointer]
	cp [hl]
	jr nz, .skip3
	inc hl
	ld a, [hli]
	ld h, [hl]
	ld l, a
	jr .found
.skip4
	inc hl
.skip3
	inc hl
	inc hl
	inc hl
	dec c
	jr nz, .find
	ret ; not a shop SHOPS changes

.found
	push hl
	push bc
	call RandoSramOn
	ld a, RANDO_STREAM_SHOPS
	call RandoSeedStream
	pop bc
	ld hl, sRandoRngState
	ld a, [hl]
	xor b
	ld [hl], a
	call RandoStateNonzero
	call RandoRand
	call RandoRand
	pop hl
	push hl
; empty the rolled slots, so the duplicate check sees only the fixed items and
; the slots rolled so far
.clear
	ld a, [hli]
	cp -1
	jr z, .cleared
	push hl
	call RandoShopSlotAddr
	pop hl
	xor a
	ld [de], a
	inc hl
	inc hl
	jr .clear
.cleared
	pop hl
	push hl
.roll
	ld a, [hli]
	cp -1
	jr z, .done
	push hl
	call RandoShopSlotAddr
	pop hl
	push de
	ld a, [hli] ; the slot's pool
	inc hl ; past the original item
	push hl
	call RandoShopPoolAddr
	call RandoShopPick
	pop hl
	pop de
	and a
	jr z, .restore ; tools/rando_shops.py proves this can't happen
	ld [de], a
	jr .roll
.done
	pop hl
	jp RandoSramOff

.restore
	pop hl
.restoreLoop
	ld a, [hli]
	cp -1
	jp z, RandoSramOff
	push hl
	call RandoShopSlotAddr
	pop hl
	inc hl
	ld a, [hli]
	ld [de], a
	jr .restoreLoop

; a = a slot; de = its entry in wItemList. Clobbers hl.
RandoShopSlotAddr:
	ld hl, wItemList + 1 ; past the count
	add l
	ld l, a
	adc h
	sub l
	ld h, a
	ld d, h
	ld e, l
	ret

; a = a pool; de = its items, c = how many.
RandoShopPoolAddr:
	ld l, a
	ld h, 0
	ld d, h
	ld e, l
	add hl, hl
	add hl, de ; three bytes an entry
	ld de, RandoShopPools
	add hl, de
	ld a, [hli]
	ld e, a
	ld a, [hli]
	ld d, a
	ld c, [hl]
	ret

; de = a pool's items, c = how many. a = the first, from a random start, that
; wItemList doesn't already hold; 0 if it holds them all.
RandoShopPick:
	call RandoRandRange ; keeps bc and de
	ld b, c
.probe
	push af
	ld l, a
	ld h, 0
	add hl, de
	ld a, [hl]
	push bc
	call RandoShopHasItem
	pop bc
	jr nz, .found
	pop af
	inc a
	cp c
	jr c, .inRange
	xor a
.inRange
	dec b
	jr nz, .probe
	xor a
	ret
.found
	pop hl ; the start index, no longer needed
	ret

; a = an item; z if wItemList holds it. Keeps a.
RandoShopHasItem:
	ld hl, wItemList
	ld b, [hl]
	inc hl
	ld c, a
.loop
	ld a, [hli]
	cp c
	jr z, .yes
	dec b
	jr nz, .loop
	inc b ; nz
.yes
	ld a, c
	ret
