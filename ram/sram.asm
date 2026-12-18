SECTION "Sprite Buffers", SRAM

sSpriteBuffer0:: ds SPRITEBUFFERSIZE
sSpriteBuffer1:: ds SPRITEBUFFERSIZE
sSpriteBuffer2:: ds SPRITEBUFFERSIZE

	ds 206 ; used to be $100 = 256

; PureRGBnote: ADDED: byte array of whether each pokemon in current hall of fame team data should use an alt color palette
; only uses bits 0-5 in each byte, since the party size is 6.
sHallOfFamePalettes:: ds HOF_TEAM_CAPACITY 

; hall of fame data, contains species, level, and nickname of each pokemon for each team
sHallOfFame:: ds HOF_TEAM * HOF_TEAM_CAPACITY

sCustomBallNames:: ds NAME_LENGTH * NUM_CUSTOM_BALLS ; 176

	ds 256 ; extra space in case more custom balls are added later

; used to restore music to previous point after battle
sAudioRamBackup:: ds wAudioWRAMEnd - wAudioWRAMStart

	ds 100 ; extra space in case audio wram increases in size later

sBoxRenamedFlags:: flag_array NUM_BOXES ; 2 bytes
sBoxRenamedFlagsEnd::
sBoxNames:: ds NUM_BOXES * BOX_NAME_LENGTH ; 72 bytes

; PureRGBnote: ADDED: randomizer mode.
; Earlier randomizer builds kept their state from here on: the first prototype
; and randomizer-mode their seed, behind "RAND" in sRandoLegacyMagic. Their
; saves are refused, but must stay intact for the builds that made them, so
; nothing here is written until this build has saved over the game they belong to.
sRandoLegacyMagic:: ds 4
	ds $BD46 - $BBB5 - 4 ; randomizer-mode reached $BD45, the furthest of them
sRandoLegacyEnd::
	; those builds wrote to these fixed addresses
	ASSERT sRandoLegacyMagic == $BBB5
	ASSERT sRandoLegacyEnd == $BD46

; Derived cache only. The authoritative seed and settings live in wMainData.
sRandoCacheKey:: ds RANDO_SEED_LENGTH + 3 ; seed text, generation version, data fingerprint
sRandoShuffle:: ds RANDO_POOL_SIZE
sRandoShuffleTrainer:: ds RANDO_POOL_SIZE
sRandoStarters:: ds 3
sRandoRngState:: ds 4
sRandoRngTemp:: ds 4
sRandoLo:: db
sRandoI:: db
sRandoJ:: db
sRandoWindows:: dw ; the Lo window table the current shuffle uses
sRandoPI:: db
sRandoPJ:: db
sRandoPartyOrdinary:: db ; nonzero if the trainer party being read may change
sRandoKeptSlot:: db ; the party slot whose starter changed species, or $FF
sRandoKeptMoves:: ds NUM_MOVES ; its own moves and PP, kept through a custom moveset
sRandoKeptPP:: ds NUM_MOVES

; still quite a bit of space left here, around 1000 bytes



SECTION "Save Data", SRAM

	ds $598

sGameData::
sPlayerName::  ds NAME_LENGTH
UNION
sMainData::    ds wMainDataEnd - wMainDataStart
NEXTU
ds wSpriteOptions - wMainDataStart
sSpriteOptions:: db
sSpriteOptions2:: db
sOptions2:: db
sSpriteOptions3:: db
sSpriteOptions4:: db
sOptions3::db
NEXTU
ds wOptions - wMainDataStart
sOptions::db
NEXTU
ds wWorldOptions - wMainDataStart
sWorldOptions::db
sOptions4::db
NEXTU
ds wSpriteOptions5 - wMainDataStart
sSpriteOptions5::db
NEXTU
ds wOptionsInitialized - wMainDataStart
sOptionsInitialized::db
ENDU

sSpriteData::  ds wSpriteDataEnd - wSpriteDataStart
sPartyData::   ds wPartyDataEnd - wPartyDataStart
sCurBoxData::  ds wBoxDataEnd - wBoxDataStart
sTileAnimations:: db
sGameDataEnd::
sMainDataCheckSum:: db


; The PC boxes will not fit into one SRAM bank,
; so they use multiple SECTIONs
DEF box_n = 0
MACRO boxes
	REPT \1
		DEF box_n += 1
	sBox{d:box_n}:: ds wBoxDataEnd - wBoxDataStart
	ENDR
ENDM

SECTION "Saved Boxes 1", SRAM

; sBox1 - sBox6
	boxes 6
sBank2AllBoxesChecksum:: db
sBank2IndividualBoxChecksums:: ds 6

SECTION "Saved Boxes 2", SRAM

; sBox7 - sBox12
	boxes 6
sBank3AllBoxesChecksum:: db
sBank3IndividualBoxChecksums:: ds 6

; All 12 boxes fit within 2 SRAM banks
	ASSERT box_n == NUM_BOXES, \
		"boxes: Expected {d:NUM_BOXES} total boxes, got {d:box_n}"

ENDSECTION
