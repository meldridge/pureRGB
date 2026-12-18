GiveItem::
; Give player quantity c of item b,
; and copy the item's name to wStringBuffer.
; Return carry on success.
;;;;;;;;;; PureRGBnote: ADDED: randomizer mode. A TM is swapped here, before its
; name is copied below, so the message names the TM that arrives. Marts add
; items without coming through here, so they still sell what they show.
	ld a, b
	sub TM01
	cp NUM_TMS
	jr nc, .notATm
	push de
	push bc ; c is the quantity, and the bank switch clobbers bc
	ld e, a
	callfar RandoRemapTm
	pop bc
	ld a, e
	add TM01
	ld b, a
	pop de
.notATm
;;;;;;;;;;
	ld a, b
	ld [wNamedObjectIndex], a
	ld [wCurItem], a
	ld a, c
	ld [wItemQuantity], a
	ld hl, wNumBagItems
	call AddItemToInventory
	ret nc
	call GetItemName
	call CopyToStringBuffer
	scf
	ret

; PureRGBnote: ADDED: when giving a pokemon we can choose what pokeball it is in and whether it is alternate palette by changing a
GivePokemon::
; Give the player monster b at level c.
	xor a
GivePokemonCommon::
	ld [wIsAltPalettePkmnData], a
	ld a, b
	ld [wCurPartySpecies], a
	ld a, c
	ld [wCurEnemyLevel], a
	xor a ; PLAYER_PARTY_DATA
	ld [wMonDataLocation], a
	farjp _GivePokemon
