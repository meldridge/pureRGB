CeruleanTrashedHouse_Script:
	jp EnableAutoTextBoxDrawing

CeruleanTrashedHouse_TextPointers:
	def_text_pointers
	dba_const CeruleanTrashedHouseFishingGuruText, TEXT_CERULEANTRASHEDHOUSE_FISHING_GURU
	dba_const _CeruleanTrashedHouseGirlText,       TEXT_CERULEANTRASHEDHOUSE_GIRL
	dba_const _CeruleanTrashedHouseWallHoleText,   TEXT_CERULEANTRASHEDHOUSE_WALL_HOLE

CeruleanTrashedHouseFishingGuruText:
	text_asm
;;;;;;;;;; PureRGBnote: CHANGED: randomizer mode. Look for the TM the ROCKET
; hands back in this game, which may not be the one he stole.
	ld e, TM_CERULEAN_ROCKET_TM_THIEF - TM01
	callfar RandoRemapTm
	ld a, e
	add TM01
	ld b, a
;;;;;;;;;;
	predef GetQuantityOfItemInBag
	and b
	ld hl, .TheyStoleATMText
	jr z, .printDone
	ld hl, .WhatsLostIsLostText
.printDone
	rst _PrintText
	rst TextScriptEnd

.TheyStoleATMText:
	text_far_end RandoCeruleanTheyStoleText ; PureRGBnote: CHANGED: randomizer mode

.WhatsLostIsLostText:
	text_far_end RandoCeruleanLostIsLostText ; PureRGBnote: CHANGED: randomizer mode
