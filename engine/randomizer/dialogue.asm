; PureRGBnote: ADDED: randomizer mode. Choosing and printing the lines that name
; a gift, prize or TM. Included by randomizer.asm.

; PureRGBnote: ADDED: randomizer mode. Keep the original line, which names the
; gift, unless this game hands over something else; then the randomizer line,
; with the species it became in wNameBuffer. Both text pointers must belong to
; the same bank. hl = original text, de = randomizer text, c = the gift's
; vanilla species; returns hl = selected text.
RandoSelectGiftText::
	push de
	push hl
	push bc
	ld e, c
	call ApplyRandoGiftSpecies
	pop bc
	pop hl
	ld a, e
	pop de
	cp c
	ret z ; unchanged, so the original line still holds
	ld [wNamedObjectIndex], a
	push de
	call GetMonName
	pop hl
	ret

RandoPrintGiftText:
	call RandoSelectGiftText
	jp PrintText

; PureRGBnote: ADDED: randomizer mode.
; de = vanilla prize text in the caller's bank; returns hl in that same bank.
; Recognition uses the original prize species in wPokedexNum, but dialogue
; names the mon in hand. wNamedObjectIndex aliases wPokedexNum, so restore it
; after text lookup.
RandoSelectPrizeKingText::
	ld h, d
	ld l, e
	ld de, RandoPrizeKingGenericText
	ld a, [wPokedexNum]
	ld c, a
	call RandoSelectGiftText
	ld a, [wCurPartySpecies]
	ld [wNamedObjectIndex], a
	jp GetMonName ; preserves the selected text pointer in hl

MACRO rando_gift_text
; label, the gift's vanilla species, original text, randomizer text
\1::
	text_asm
	ld c, \2
	ld hl, .original
	ld de, .randomized
	call RandoPrintGiftText
	rst TextScriptEnd
.original
	text_far_end \3
.randomized
	text_far_end \4
ENDM

	rando_gift_text RandoMagikarpOfferText, MAGIKARP, _MtMoonPokecenterMagikarpSalesmanIGotADealText, _RandoMagikarpOfferText
	rando_gift_text RandoHitmonleeOfferText, HITMONLEE, _FightingDojoHitmonleePokeBallText, _RandoDojoOfferText
	rando_gift_text RandoHitmonchanOfferText, HITMONCHAN, _FightingDojoHitmonchanPokeBallText, _RandoDojoOfferText
	rando_gift_text RandoLaprasDescriptionText, LAPRAS, _SilphCo7FSilphWorkerM1LaprasDescriptionText, _RandoLaprasDescriptionText
	rando_gift_text RandoLaprasAlreadyText, LAPRAS, _LaprasGuySilphCoAlreadyText, _RandoLaprasAlreadyText

; PureRGBnote: ADDED: randomizer mode. Keep a TM's original explanation unless
; this game hands over a different TM from that source; then the randomizer
; line, with that TM's name in wStringBuffer and its move in wNameBuffer.
; a = the source's TM, hl = original text, de = randomizer text, both in this
; bank. Prints the selected text into the text box already showing: most of
; these follow a received line, which a new box would wipe.
RandoPrintTmText:
	push de
	push hl
	sub TM01
	ld e, a
	push af
	call RandoRemapTm
	pop af ; the source's own TM
	pop hl
	pop bc ; the randomizer text
	cp e
	jp z, PrintText_NoCreatingTextBox ; unchanged, so the original line holds
	ld a, e
	push bc
	push de
	add TM01
	ld [wNamedObjectIndex], a
	call GetItemName
	call CopyToStringBuffer
	pop de
	ld a, e
	inc a ; TMToMove counts from one
	ld [wTempTMHM], a
	callfar TMToMove
	ld a, [wTempTMHM]
	ld [wNamedObjectIndex], a
	call GetMoveName
	pop hl
	jp PrintText_NoCreatingTextBox

MACRO rando_tm_text
; label, the source's TM, original text, randomizer text
\1::
	text_asm
	ld a, \2
	ld hl, .original
	ld de, .randomized
	call RandoPrintTmText
	rst TextScriptEnd
.original
	text_far \3
	text_end
.randomized
	text_far \4
	text_end
ENDM

	rando_tm_text RandoBrockTmText, TM_BROCK, _TM34ExplanationText, _RandoBrockTmText
	rando_tm_text RandoMistyTmText, TM_MISTY, _CeruleanGymMistyTM11ExplanationText, _RandoTmTeachesText
	rando_tm_text RandoSurgeTmText, TM_SURGE, _TM24ExplanationText, _RandoTmContainsText
	rando_tm_text RandoErikaTmText, TM_ERIKA, _TM21ExplanationText, _RandoTmContainsText
	rando_tm_text RandoKogaTmText, TM_KOGA, _FuchsiaGymKogaTM06ExplanationText, _RandoTmContainsText
	rando_tm_text RandoSabrinaTmText, TM_SABRINA, _TM46ExplanationText, _RandoTmContainsText
	rando_tm_text RandoBlaineTmText, TM_BLAINE, _CinnabarGymBlaineTM38ExplanationText, _RandoTmContainsText
	rando_tm_text RandoGiovanniTmText, TM_GIOVANNI, _ViridianGymGiovanniTM27ExplanationText, _RandoTmContainsText
	rando_tm_text RandoMrPsychicTmText, TM_SAFFRON_CITY_MR_PSYCHIC, _MrPsychicsHouseMrPsychicTM29ExplanationText, _RandoTmTeachesText
	rando_tm_text RandoSilphCo2FTmText, TM_SILPH_CO_2F_HIDING_LADY, _SilphCo2FSilphWorkerFTM50ExplanationText, _RandoTmTeachesText
	rando_tm_text RandoCinnabarLabTmText, TM_CINNABAR_LAB_CENTER_ROOM, _CinnabarLabMetronomeRoomScientist1TM35ExplanationText, _RandoTmTeachesText
	rando_tm_text RandoViridianFisherTmText, TM_VIRIDIAN_CITY_SLEEPING_GUY, _ViridianCityFisherTM42ExplanationText, _RandoTmTeachesText
	rando_tm_text RandoRoute12GateTmText, TM_ROUTE_12_GATE_2F_MOURNING_GIRL, _Route12Gate2FBrunetteGirlTM39ExplanationText, _RandoTmTeachesText
	rando_tm_text RandoCeladonMart3FTmText, TM_CELADON_MART_GAME_SHOP_GUY, _CeladonMart3FClerkTM18ExplanationText, _RandoTmTeachesText
	rando_tm_text RandoRoofFreshWaterTmText, TM_CELADON_MART_ROOF_GIRL_FRESH_WATER, _CeladonMartRoofLittleGirlTM13ExplanationText, _RandoTmContainsMidText
	rando_tm_text RandoRoofSodaPopTmText, TM_CELADON_MART_ROOF_GIRL_SODA_POP, _CeladonMartRoofLittleGirlTM48ExplanationText, _RandoTmContainsMidText
	rando_tm_text RandoKogaAdviceText, TM_KOGA, _FuchsiaGymKogaPostBattleAdviceText, _RandoKogaAdviceText
	rando_tm_text RandoBlaineAdviceText, TM_BLAINE, _CinnabarGymBlainePostBattleAdviceText, _RandoBlaineAdviceText
	rando_tm_text RandoCeruleanTheyStoleText, TM_CERULEAN_ROCKET_TM_THIEF, _CeruleanTrashedHouseFishingGuruTheyStoleATMText, _RandoCeruleanTheyStoleText
	rando_tm_text RandoCeruleanLostIsLostText, TM_CERULEAN_ROCKET_TM_THIEF, _CeruleanTrashedHouseFishingGuruWhatsLostIsLostText, _RandoCeruleanLostIsLostText
	rando_tm_text RandoRoofLemonadeTmText, TM_CELADON_MART_ROOF_GIRL_LEMONADE, _CeladonMartRoofLittleGirlTM49ExplanationText, _RandoTmContainsMidText

; The Magikarp salesman, seeing a Gyarados later on. He can only claim credit
; for it if he sold a Magikarp. No name lookup, unlike the texts above: the
; learnset script that prints this keeps using the name buffer afterwards.
RandoMagikarpGladText::
	text_asm
	ld e, MAGIKARP
	call ApplyRandoGiftSpecies
	ld a, e
	cp MAGIKARP
	ld hl, .original
	jr z, .print
	ld hl, .randomized
.print
	rst _PrintText
	rst TextScriptEnd
.original
	text_far_end _MtMoonPokecenterMagikarpSalesmanArentYouGladText
.randomized
	text_far_end _RandoMagikarpGladText
