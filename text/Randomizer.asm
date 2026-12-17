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

_RandoMagikarpOfferText::
	text "MAN: Hello, there!"
	line "Have I got a deal"
	cont "just for you!"

	para "I'll let you have"
	line "a swell #MON"
	cont "for just ¥500!"
	cont "What do you say?"
	done

_RandoSnorlaxWokeUpText::
	text "#MON woke up!"

	para "It attacked in a"
	line "grumpy rage!"
	done

_RandoSnorlaxCalmedDownText::
	text "#MON calmed"
	line "down! With a big"
	cont "yawn, it returned"
	cont "to the mountains!"
	done

_RandoSnorlaxWentBackToSleepText::
	text "Looking bored,"
	line "#MON went back"
	cont "to sleep."
	done

_RandoHitmonleeOfferText::
	text "You want the"
	line "#MON in this"
	cont "# BALL?"
	done

_RandoHitmonchanOfferText::
	text "You want the"
	line "#MON in this"
	cont "# BALL?"
	done

_RandoLaprasDescriptionText::
	text "This #MON is"
	line "very intelligent."

	para "We kept it in our"
	line "lab, but it will"
	cont "be much better"
	cont "off with you!"

	para "I think you will"
	line "be a good trainer"
	cont "for this #MON!"
	done

_RandoLaprasAlreadyText::
	text "Hey! It's you!"
	line "How's your #MON"
	cont "doing?"
	para "I guess you're"
	line "saving us from"
	cont "<TEAM><ROCKET>"
	cont "again, huh?"
	para "We're in good"
	line "hands then!"
	para "Take this!"
	prompt

_RandoOmanytePaperText::
	text "Your research"
	line "into reviving"
	cont "a fossil will"
	cont "not go unnoticed."
	done

_RandoKabutoPaperText::
	text "Your research"
	line "into reviving"
	cont "a fossil will"
	cont "not go unnoticed."
	done

_RandoPrizeKingText::
	text "@"
	text_ram_namebuffer
	text " is a"
	line "fine prize!"
	para "Let's take a look"
	line "at its moves!"
	done

_RandoForeignSaveText::
	text "This save was made"
	line "by a different"
	cont "randomizer build."

	para "Continue it with"
	line "the build that"
	cont "made it."
	prompt
