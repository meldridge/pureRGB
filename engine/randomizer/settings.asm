; PureRGBnote: ADDED: randomizer mode.
; New-game choices remain in WRAM until SaveGameData commits them.
RandoNewGame::
	call RandoClearSaveBytes
	ld a, [wOptions3]
	bit BIT_RANDOMIZER, a
	ret z
	call RandoSettingsMenu
	ld a, [wRandoFlags2]
	ld b, a
	ld a, [wRandoFlags]
	or b
	ret z ; every category off is an ordinary game
	ld a, NAME_SEED_SCREEN
	ld [wNamingScreenType], a
	callfar DisplayNamingScreen
	call RandoSeedFromBuffer
; the extension's settings need format 2; without them, format 1 keeps the
; save playable on builds that predate it
	ld a, [wRandoFlags2]
	and a
	ld a, RANDO_SAVE_FORMAT
	jr z, .tag
	ld a, RANDO_SAVE_FORMAT_EXT
.tag
	ld [wRandoSaveFormat], a
	ret

RandoClearSaveBytes:
	ld hl, wRandoSeedText
	ld b, wRandoSaveFormat + 1 - wRandoSeedText
	call RandoClearBytes
	; fall through
RandoClearExtension:
	ld hl, wRandoExtension
	ld b, RANDO_EXTENSION_SIZE
	; fall through
; Zeroes b bytes from hl. Clears carry.
RandoClearBytes:
	xor a
.clear
	ld [hli], a
	dec b
	jr nz, .clear
	ret

; Carry if the save just loaded has randomizer bytes this build can't read:
; an unknown format tag, or a malformed seed, flags or extension. All ten bytes
; zero is an ordinary game. A readable save without format 2 gets its
; extension zeroed, whatever an older build left in those bytes.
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
	jr z, RandoClearExtension
	ld a, [wRandoSaveFormat]
	cp RANDO_SAVE_FORMAT
	jr z, .format1
	cp RANDO_SAVE_FORMAT_EXT
	jr nz, .foreign
; format 2: a known setting in the second flags byte, nothing in the rest
	ld hl, wRandoFlags2
	ld a, [hli]
	and a
	jr z, .foreign
	and ~RANDO_KNOWN_FLAGS2
	jr nz, .foreign
	ld a, [hli] ; wRandoHmLayout
	or [hl]
	inc hl
	or [hl]
	jr nz, .foreign
	jr RandoCheckSeedText
.format1
	ld a, [wRandoFlags]
	and a
	jr z, .foreign
	and ~RANDO_KNOWN_FLAGS
	jr nz, .foreign
	call RandoCheckSeedText
	ret c
	jr RandoClearExtension
.foreign
	scf
	ret

; Carry unless the seed is one to eight printable characters, then nothing but
; padding.
RandoCheckSeedText:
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

; Choose the categories for this save, straight into wRandoFlags and
; wRandoFlags2. B backs out to an ordinary game.
RandoSettingsMenu:
	ld a, 1
	ldh [hAutoBGTransferEnabled], a
	xor a
	ld [wCurrentMenuItem], a
	ld a, RANDO_KNOWN_FLAGS ; every category on
	ld [wRandoFlags], a
	ld a, RANDO_KNOWN_FLAGS2
	ld [wRandoFlags2], a
	call RandoDrawSettings ; the parts that never change, drawn the once
.redraw
	call RandoDrawArrows
.waitInput
	rst _DelayFrame
	call JoypadLowSensitivity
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
	ret
.cancel
	xor a
	ld [wRandoFlags], a
	ld [wRandoFlags2], a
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

; Flips the setting on the row the cursor is on.
RandoToggleSetting:
	ld a, [wCurrentMenuItem]
	ld e, a
	call RandoSettingBit
	xor [hl]
	ld [hl], a
	ret

; hl = the flags byte holding row e's setting, a = its bit. Rows past the
; first byte's settings go on into wRandoFlags2. Leaves de alone.
RandoSettingBit:
	ld hl, wRandoFlags
	ld a, e
	cp RANDO_NUM_SETTINGS
	jr c, .gotByte
	sub RANDO_NUM_SETTINGS
	ld hl, wRandoFlags2
.gotByte
	ld b, a
	inc b
	ld a, 1
.mask
	dec b
	ret z
	add a
	jr .mask

; The border and the labels, which nothing later disturbs.
RandoDrawSettings:
	call ClearScreen
	hlcoord 0, 0
	lb bc, RANDO_CONFIRM_ARROW_Y + 1, 18
	call TextBoxBorder
	ld hl, hUILayoutFlags
	set BIT_SINGLE_SPACED_LINES, [hl]
	hlcoord 1, 1
	ld de, RandoSettingsText
	call PlaceString
	ld hl, hUILayoutFlags
	res BIT_SINGLE_SPACED_LINES, [hl]
	ret

; Settings from wRandoFlags and wRandoFlags2, wCurrentMenuItem = the row the
; cursor is on. Only the arrows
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
	cp RANDO_NUM_ROWS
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

; hl = where row e's arrow goes, given its setting. Leaves de alone.
RandoSettingArrowCoord:
	call RandoSettingBit
	and [hl]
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
FOR n, RANDO_NUM_ROWS
	dwcoord 11, 3 + n
	dwcoord 15, 3 + n
ENDR

; Drawn single spaced, so next moves one row: the title, a gap, the settings
; from row 3 in bit order, another gap, then confirmation.
RandoSettingsText:
	db   "  RANDOMIZER"
	next " "
	next " WILD      ON  OFF"
	next " STATIC    ON  OFF"
	next " GIFTS     ON  OFF"
	next " TRADES    ON  OFF"
	next " TRAINERS  ON  OFF"
	next " STARTERS  ON  OFF"
	next " TMS       ON  OFF"
	next " ITEMS     ON  OFF"
	next " SHOPS     ON  OFF"
	next " "
	next " START@"
ASSERT RANDO_WILD == 0 && RANDO_STATICS == 1 && RANDO_GIFTS == 2 \
	&& RANDO_TRADES == 3 && RANDO_TRAINERS == 4 && RANDO_STARTERS == 5 \
	&& RANDO_TMS == 6 && RANDO_ITEMS == 7 && RANDO_SHOPS == 0 \
	&& RANDO_NUM_ROWS == 9
