; PureRGBnote: ADDED: randomizer mode.
; New-game choices remain in WRAM until SaveGameData commits them.
RandoNewGame::
	call RandoClearSaveBytes
	ld a, [wOptions3]
	bit BIT_RANDOMIZER, a
	ret z
	call RandoSettingsMenu
	ld a, [wRandoFlags]
	and a
	ret z ; every category off is an ordinary game
	ld a, NAME_SEED_SCREEN
	ld [wNamingScreenType], a
	callfar DisplayNamingScreen
	call RandoSeedFromBuffer
	ld a, RANDO_SAVE_FORMAT
	ld [wRandoSaveFormat], a
	ret

RandoClearSaveBytes:
	xor a
	ld hl, wRandoSeedText
	ld b, wRandoSaveFormat + 1 - wRandoSeedText
.clear
	ld [hli], a
	dec b
	jr nz, .clear
	ret

; Carry if the save just loaded has randomizer bytes this build can't read:
; an unknown format tag, an untagged prototype, or a malformed seed or flags.
; All ten bytes zero is an ordinary game, unless the first prototype's magic is
; in SRAM bank 0: that build kept its seed there and nothing in the main data.
RandoCheckSaveBytes::
	ld hl, wRandoSeedText
	ld b, wRandoSaveFormat + 1 - wRandoSeedText
	xor a
.anySet
	or [hl]
	inc hl
	dec b
	jr nz, .anySet
	and a
	jr z, RandoHasPrototypeMagic
	ld a, [wRandoSaveFormat]
	cp RANDO_SAVE_FORMAT
	jr nz, .foreign
	ld a, [wRandoFlags]
	and a
	jr z, .foreign
	and ~RANDO_KNOWN_FLAGS
	jr nz, .foreign
; one to eight printable characters, then nothing but padding
	ld hl, wRandoSeedText
	ld a, [hl]
	cp '@'
	jr z, .foreign
	ld b, RANDO_SEED_LENGTH
.char
	ld a, [hli]
	cp '@'
	jr z, .padding
	cp ' ' ; the first printable character
	jr c, .foreign
	dec b
	jr nz, .char
	and a
	ret
.padding
	dec b
	jr z, .done
	ld a, [hli]
	cp '@'
	jr nz, .foreign
	jr .padding
.done
	and a
	ret
.foreign
	scf
	ret

; The first prototype and randomizer-mode marked a randomizer game with "RAND"
; and a nonzero four byte seed at sRandoLegacyMagic, and nothing in the main
; data. Carry if SRAM bank 0 holds that magic and seed.
RandoHasPrototypeMagic:
	call RandoSramOn
	ld hl, sRandoLegacyMagic
	ld de, .magic
	ld b, 4
.compare
	ld a, [de]
	cp [hl]
	jr nz, .no
	inc de
	inc hl
	dec b
	jr nz, .compare
	ld a, [hli]
	or [hl]
	inc hl
	or [hl]
	inc hl
	or [hl]
	jr z, .no
	call RandoSramOff
	scf
	ret
.no
	call RandoSramOff
	and a
	ret

.magic
	db $52, $41, $4E, $44 ; "RAND" in ascii, as the prototype wrote it

; SaveGameData, once the save is written. It is now this build's, so a
; prototype's magic left in SRAM must not get it refused later. The title
; screen's OPTION skips saving over a refused save, so only an in-game save the
; player chose, which replaces the old game, gets here with the magic present.
RandoForgetPrototype::
	call RandoHasPrototypeMagic
	ret nc
	call RandoSramOn
	xor a
	ld [sRandoLegacyMagic], a
	jp RandoSramOff

; CONTINUE, before the save updater. A save this build can't read is refused
; and left as it is, so the build that made it can still carry on. A randomizer
; game reloads the current map's wild data: a save keeps the ram copies, which
; were rolled from whatever tables were current when it was written.
RandoContinue::
	call RandoCheckSaveBytes
	jr c, .refuse
	call RandoEnabled
	ret z ; no carry
	callfar LoadWildData
	and a
	ret
.refuse
	ld hl, .foreignText
	rst _PrintText
	scf
	ret

.foreignText
	text_far _RandoForeignSaveText
	text_end

RandoSeedFromBuffer::
	call RandoDeriveSeed
	ld hl, RandoSeedText
	rst _PrintText
	ret

RandoSeedText:
	text_far_end _RandomizerSeedText

; Store a canonical, padded seed without touching SRAM. A blank entry invents
; a typable seed and leaves it in wStringBuffer for display and re-entry.
RandoDeriveSeed::
	ld a, [wStringBuffer]
	cp '@'
	call z, InventSeedText
	ld hl, wStringBuffer
	ld de, wRandoSeedText
	ld b, RANDO_SEED_LENGTH
.copy
	ld a, [hli]
	cp '@'
	jr z, .pad
	ld [de], a
	inc de
	dec b
	jr nz, .copy
	ret
.pad
	ld [de], a
	inc de
	dec b
	jr nz, .pad
	ret

; Fills wStringBuffer with a random typable seed. Blank entry goes through the
; same folding as a typed one, so the seed shown back is always re-enterable.
; hRandomAdd is stirred every frame, so this differs between runs.
InventSeedText:
	ld hl, wStringBuffer
	ld c, RANDO_SEED_LENGTH
.nextLetter
	push hl
	push bc
	call Random
	pop bc
	pop hl
.reduce
	cp 26
	jr c, .gotLetter
	sub 26
	jr .reduce
.gotLetter
	add 'A'
	ld [hli], a
	dec c
	jr nz, .nextLetter
	ld [hl], '@'
	ret

; Choose the categories for this save. B backs out to an ordinary game.
RandoSettingsMenu:
	ld a, 1
	ldh [hAutoBGTransferEnabled], a
	xor a
	ld [wCurrentMenuItem], a
	ld d, RANDO_KNOWN_FLAGS ; every category on
	push de
	call RandoDrawSettings ; the parts that never change, drawn the once
	pop de
.redraw
	push de
	call RandoDrawArrows
	pop de
.waitInput
	push de
	rst _DelayFrame
	call JoypadLowSensitivity
	pop de
	ldh a, [hJoy5]
	ld b, a
	and a
	jr z, .waitInput

	bit B_PAD_START, b
	jr nz, .accept ; start takes the settings from wherever the cursor is
	bit B_PAD_B, b
	jr nz, .cancel
	bit B_PAD_UP, b
	jr nz, .up
	bit B_PAD_DOWN, b
	jr nz, .down
	ld a, [wCurrentMenuItem]
	cp RANDO_CONFIRM_ROW
	jr z, .onConfirmRow
; on a category row, either direction flips it: there are only the two states
	ld a, b
	and PAD_LEFT | PAD_RIGHT
	jr z, .waitInput
	call RandoToggleSetting
	jr .redraw
.onConfirmRow
	bit B_PAD_A, b
	jr z, .waitInput
.accept
	ld a, d
	ld [wRandoFlags], a
	ret
.cancel
	xor a
	ld [wRandoFlags], a
	ret
.up
	ld a, [wCurrentMenuItem]
	and a
	jr z, .waitInput
	dec a
	jr .moved
.down
	ld a, [wCurrentMenuItem]
	cp RANDO_CONFIRM_ROW
	jr z, .waitInput
	inc a
.moved
	ld [wCurrentMenuItem], a
	jr .redraw

; Flips the bit for the row the cursor is on. d = the flags.
RandoToggleSetting:
	ld a, [wCurrentMenuItem]
	ld b, a
	inc b
	ld a, 1
.mask
	dec b
	jr z, .gotMask
	add a
	jr .mask
.gotMask
	xor d
	ld d, a
	ret

; The border and the labels, which nothing later disturbs.
RandoDrawSettings:
	call ClearScreen
	hlcoord 0, 0
	lb bc, RANDO_CONFIRM_ARROW_Y + 1, 18
	call TextBoxBorder
	hlcoord 1, 1
	ld de, RandoSettingsText
	jp PlaceString

; d = the flags, wCurrentMenuItem = the row the cursor is on. Only the arrows
; are touched: redrawing the whole screen for each keypress makes it flicker,
; since the tilemap reaches vram a few rows at a time.
RandoDrawArrows:
	ld e, 0
.rowLoop
	ld c, 0
	call RandoSettingSlot
	ld [hl], ' '
	ld c, 2
	call RandoSettingSlot
	ld [hl], ' '
	call RandoSettingArrowCoord
	ld [hl], '▷'
	inc e
	ld a, e
	cp RANDO_NUM_SETTINGS
	jr nz, .rowLoop

	hlcoord 1, RANDO_CONFIRM_ARROW_Y
	ld a, [wCurrentMenuItem]
	cp RANDO_CONFIRM_ROW
	jr z, .confirmRow
	ld [hl], ' '
	ld e, a
	call RandoSettingArrowCoord
	ld [hl], '▶'
	ret
.confirmRow
	ld [hl], '▶'
	ret

; hl = where row e's arrow goes, given the flags in d. Leaves de alone.
RandoSettingArrowCoord:
	ld a, 1
	ld b, e
	inc b
.mask
	dec b
	jr z, .gotMask
	add a
	jr .mask
.gotMask
	and d
	ld c, 0
	jr nz, RandoSettingSlot
	ld c, 2 ; the off column is the second entry of the pair
	; fall through

; hl = row e's slot in column c, 0 for on and 2 for off. Leaves de alone.
RandoSettingSlot:
	ld a, e
	add a
	add a ; four bytes of table per row
	add c
	ld c, a
	ld b, 0
	ld hl, RandoSettingCursors
	add hl, bc
	ld a, [hli]
	ld h, [hl]
	ld l, a
	ret

; On and off cursor positions for each category row, in pairs, in bit order.
RandoSettingCursors:
FOR n, RANDO_NUM_SETTINGS
	dwcoord 11, 3 + 2 * n
	dwcoord 15, 3 + 2 * n
ENDR

; next moves two rows: settings from row 3, in bit order, then confirmation.
RandoSettingsText:
	db   "  RANDOMIZER"
	next " WILD      ON  OFF"
	next " STATIC    ON  OFF"
	next " GIFTS     ON  OFF"
	next " TRADES    ON  OFF"
	next " TRAINERS  ON  OFF"
	next " STARTERS  ON  OFF"
	next " START@"
ASSERT RANDO_WILD == 0 && RANDO_STATICS == 1 && RANDO_GIFTS == 2 \
	&& RANDO_TRADES == 3 && RANDO_TRAINERS == 4 && RANDO_STARTERS == 5
