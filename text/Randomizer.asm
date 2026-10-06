; PureRGBnote: ADDED: randomizer mode.
; text_start is required after a text_ram_* command before prompt or done.
_RandomizerSeedText::
	text "Randomizer seed"
	line "@"
	text_ram_stringbuffer
	text_start
	prompt

_RandomizerInfoText::
	text "If ON, you'll be"
	line "asked for a seed"
	cont "when you start a"
	cont "new game."
	para "Leave it blank"
	line "for a random one."
	para "A seed only comes"
	line "out the same on"
	cont "this game version."
	para "Updating the game"
	line "may change a world"
	cont "in progress."
	prompt

_OaksLabYouWantRandomizedText::
	text "So! You want"
	line "this #MON,"
	cont "@"
	text_ram_namebuffer
	text "?"
	done

_CeladonMartCallDadRandomizedText::
	text "A fine partner!"
	line "Take good care"
	cont "of each other."
	prompt
