; PureRGBnote: ADDED: randomizer mode.
; text_start is required after a text_ram_* command before prompt or done.
_RandomizerSeedText::
	text "Randomizer seed"
	line "@"
	text_ram_stringbuffer
	text_start
	prompt

_RandomizerInfoText::
	text "If ON, a new game"
	line "asks what to mix"
	cont "up, then for a"
	cont "seed."
	para "Leave it blank"
	line "for a random one."
	para "SELECT on your"
	line "name in the menu"
	cont "shows them again."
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
	line "a swell @"
	text_ram_namebuffer
	text_start
	cont "for just ¥500!"
	cont "What do you say?"
	done

_RandoMagikarpGladText::
	text "WHAT?"
	para "Is that a"
	line "GYARADOS?!"
	para "I've heard many"
	line "legends about"
	cont "that #MON!"
	prompt

_RandoDojoOfferText::
	text "You want the"
	line "@"
	text_ram_namebuffer
	text "?"
	done

_RandoLaprasDescriptionText::
	text "It's @"
	text_ram_namebuffer
	text "!"

	para "It's very"
	line "intelligent."

	para "We kept it in our"
	line "lab, but it will"
	cont "be much better"
	cont "off with you!"

	para "I think you will"
	line "be a good trainer"
	cont "for @"
	text_ram_namebuffer
	text "!"
	done

_RandoLaprasAlreadyText::
	text "Hey! It's you!"
	line "How's @"
	text_ram_namebuffer
	text_start
	cont "doing?"
	para "I guess you're"
	line "saving us from"
	cont "<TEAM><ROCKET>"
	cont "again, huh?"
	para "We're in good"
	line "hands then!"
	para "Take this!"
	prompt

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

; TM explanations, when the seed changed which TM a source hands over: the TM's
; name is in wStringBuffer and its move in wNameBuffer.
_RandoTmTeachesText::
	text "@"
	text_ram_stringbuffer
	text " teaches"
	line "@"
	text_ram_namebuffer
	text "!"
	done

; after the giver's own lines, as the original explanations are
_RandoTmContainsText::
	text_start
	para "@"
	text_ram_stringbuffer
	text " contains"
	line "@"
	text_ram_namebuffer
	text "!"
	done

; inside the received text, which waits for a button afterwards
_RandoTmContainsMidText::
	text_start
	para "@"
	text_ram_stringbuffer
	text " contains"
	line "@"
	text_ram_namebuffer
	text "!@"
	text_end

; The robbed house in CERULEAN, and the gym leaders' advice afterwards, when
; the TM in question changed: as above, TM name and move in the buffers.
_RandoCeruleanTheyStoleText::
	text "Those miserable"
	line "<ROCKET>s!"

	para "Look what they"
	line "did here!"

	para "They stole my"
	line "@"
	text_ram_stringbuffer
	text "!"

	para "That cost me a"
	line "bundle, it did!"
	done

_RandoCeruleanLostIsLostText::
	text "I figure what's"
	line "lost is lost!"

	para "I'll just have to"
	line "do without @"
	text_ram_stringbuffer
	text "!"
	done

_RandoKogaAdviceText::
	text "@"
	text_ram_namebuffer
	text " is"
	line "yours now!"

	para "A ninja makes use"
	line "of every tool he"
	cont "is given!"
	done

_RandoBlaineAdviceText::
	text "@"
	text_ram_namebuffer
	text " is"
	line "yours now!"

	para "Use it with the"
	line "fire of a true"
	cont "trainer!"
	done

; Brock's explanation keeps what he says about TMs in general.
_RandoBrockTmText::
	text_start

	para "A <TM> contains a"
	line "technique that"
	cont "can be taught to"
	cont "#MON!"

	para "A <TM> is good only"
	line "once! So when you"
	cont "use one to teach"
	cont "a new technique,"
	cont "pick the #MON"
	cont "carefully!"

	para "@"
	text_ram_stringbuffer
	text " contains"
	line "@"
	text_ram_namebuffer
	text "!"
	done
