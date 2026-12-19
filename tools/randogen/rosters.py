"""Themed trainer teams for R4's TRAINERS setting: emits data/randomizer/rosters.asm.

Each encounter lists the map/class/party fights it covers and its options. A
game with TRAINERS on picks one option per encounter from the seed (stream 8,
keyed by the encounter's id), so the same fight always fields the same team.

An option gives a species per party slot, or KEEP for the original. Levels,
palette flags and party size stay the party's own. A changed slot gets the
moves the game gives its species at that level; an option authors four moves
for a slot only where those are clearly poor. In a party with a custom
moveset ($FD), a slot that keeps its species keeps its custom moves. The
rival's and Oak's starter slots stay with STARTERS: an option leaves them as
KEEP, and the ROM passes over any option that already fields the species the
starter has become.

Each key records the party as reviewed, so an upstream change to it (a
renumbered trainer, a new slot, other levels) stops the build until someone
looks at the lineups again. Ids key the random stream: never renumber them.
"""
import re
import sys
from collections import namedtuple
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "data/randomizer/rosters.asm"
PARTIES = ROOT / "data/trainers/parties.asm"
SPECIAL_MOVES = ROOT / "data/trainers/special_moves.asm"
KEEP = None
PARTY_LENGTH = 6

# theme: the default type the team is built on; rule: "all" (every slot, the
# default) or "core" (the ace and at least three slots, the rest support).
# leader: the wGymLeaderNo its script sets, if any (LoneMoves 1-8).
# starter: whose starter sits in the party, "rival" or "oak" (his remaining ball);
# that slot must be KEEP. keep: other slots every option must KEEP.
# keys: map, class, party number, and the party as reviewed.
# An option is a tuple of slots, or {"slots": ..., "moves": {slot: four moves}},
# with "unlearnable": a reason, if authored moves aren't all learnable.
ENCOUNTERS = [
    {"id": 1, "name": "Pewter Gym trainer", "theme": "ROCK",
     "keys": [("PEWTER_GYM", "JR_TRAINER_M", 1, "11, DIGLETT, SANDSHREW")],
     # Rock at 11 hits Charmander about as hard as the original Sandshrew;
     # no Onix, so no pair repeats one of Brock's
     "options": [("GEODUDE", "RHYHORN"), ("OMANYTE", "GEODUDE"), ("RHYHORN", "OMANYTE")]},
    {"id": 2, "name": "Brock", "theme": "ROCK", "leader": 1,
     "keys": [("PEWTER_GYM", "BROCK", 1, "$FF, 12, GEODUDE, 14, ONIX")],
     # Onix stays the ace: every other Rock ace at 14 takes most of a level-13
     # Charmander's HP per hit; the lead varies, harder than Geodude by design
     "options": [("GEODUDE", "ONIX"), ("KABUTO", "ONIX"), ("RHYHORN", "ONIX"), ("OMANYTE", "ONIX")]},
    {"id": 3, "name": "Lance", "theme": "DRAGON", "rule": "core", "leader": 12,
     "keys": [("LANCES_ROOM", "LANCE", 1,
               "$FD, ELITE_FOUR_LANCE_MOVESET, 66, GYARADOS, 66, DRAGONAIR, 67, SEADRA, "
               "68 + 128, DRAGONITE, 67, AERODACTYL, 69, DRAGONITE")],
     # four Dragon types (all the ordinary ones fit for level 66 up) and
     # Dragonite as ace. Victreebel's own moves carry Egg Bomb, a Dragon move
     # in PureRGB, so it needs no authored set
     "options": [
         (KEEP, KEEP, KEEP, "VICTREEBEL", KEEP, KEEP),
         ("VICTREEBEL", "SEADRA", "CHARIZARD", "DRAGONAIR", "GYARADOS", KEEP),
         ("AERODACTYL", "VICTREEBEL", "DRAGONAIR", "SEADRA", "CHARIZARD", KEEP),
     ]},
    {"id": 4, "name": "Champion", "theme": None, "starter": "rival", "keep": (0,),
     "keys": [("CHAMPIONS_ROOM", "RIVAL3", 1,
               "$FD, ELITE_FOUR_RIVAL1_MOVESET, 69, ARTICUNO, 68, ALAKAZAM, 68, RHYDON, "
               "68, EXEGGUTOR, 69, SNORLAX, 72, CHARIZARD"),
              ("CHAMPIONS_ROOM", "RIVAL3", 2,
               "$FD, ELITE_FOUR_RIVAL2_MOVESET, 69, MOLTRES, 68, ALAKAZAM, 68, RHYDON, "
               "68, TAUROS, 69, GENGAR, 72, BLASTOISE"),
              ("CHAMPIONS_ROOM", "RIVAL3", 3,
               "$FD, ELITE_FOUR_RIVAL3_MOVESET, 69, ZAPDOS, 68, ALAKAZAM, 68, KINGLER, "
               "68, RHYDON, 69, GYARADOS, 72, VENUSAUR")],
     # his bird and his starter stay; five supporting sets, shared by all three
     "options": [
         (KEEP, "ALAKAZAM", "RHYDON", "EXEGGUTOR", "SNORLAX", KEEP),
         (KEEP, "ALAKAZAM", "RHYDON", "TAUROS", "GENGAR", KEEP),
         (KEEP, "ALAKAZAM", "KINGLER", "RHYDON", "GYARADOS", KEEP),
         (KEEP, "JOLTEON", "MACHAMP", "LAPRAS", "ARCANINE", KEEP),
         (KEEP, "STARMIE", "NIDOKING", "GENGAR", "TAUROS", KEEP),
     ]},

    # Cerulean Gym: Water
    {"id": 5, "name": "Cerulean Gym Jr. Trainer", "theme": "WATER",
     "keys": [("CERULEAN_GYM", "JR_TRAINER_F", 1, "18, GOLDEEN, PSYDUCK")],
     "options": [("GOLDEEN", "PSYDUCK"), ("STARYU", "HORSEA"), ("SEEL", "KRABBY"), ("POLIWAG", "TENTACOOL")]},
    {"id": 6, "name": "Cerulean Gym Swimmer", "theme": "WATER",
     "keys": [("CERULEAN_GYM", "SWIMMER", 1, "$FF, 17, HORSEA, 17, ABRA, 16, SHELLDER")],
     "options": [("HORSEA", "SLOWPOKE", "SHELLDER"), ("POLIWAG", "STARYU", "SEEL"),
                 ("TENTACOOL", "PSYDUCK", "GOLDEEN")]},
    {"id": 7, "name": "Misty", "theme": "WATER", "leader": 2,
     "keys": [("CERULEAN_GYM", "MISTY", 1, "$FF, 22, STARYU, 23, STARMIE")],
     # Bubblebeam goes to slot 2's fourth move; aces at 23 are stone evolutions,
     # like her Starmie
     "options": [("STARYU", "STARMIE"), ("SHELLDER", "VAPOREON"), ("SEEL", "POLIWRATH")]},

    # Vermilion Gym: Electric, eight species in all
    {"id": 8, "name": "Vermilion Gym Rocker", "theme": "ELECTRIC",
     "keys": [("VERMILION_GYM", "ROCKER", 1, "22, VOLTORB, WARTORTLE, CUBONE")],
     "options": [("VOLTORB", "MAGNEMITE", "PIKACHU"), ("PIKACHU", "ELECTABUZZ", "VOLTORB"),
                 ("MAGNEMITE", "PIKACHU", "ELECTABUZZ")]},
    {"id": 9, "name": "Vermilion Gym Soldier 1", "theme": "ELECTRIC",
     "keys": [("VERMILION_GYM", "SOLDIER", 1, "25, ELECTABUZZ")],
     "options": [("ELECTABUZZ",), ("RAICHU",), ("JOLTEON",)]},
    {"id": 10, "name": "Vermilion Gym Soldier 2", "theme": "ELECTRIC",
     "keys": [("VERMILION_GYM", "SOLDIER", 2, "23, PIKACHU, TENTACOOL")],
     "options": [("PIKACHU", "MAGNEMITE"), ("VOLTORB", "PIKACHU"), ("MAGNEMITE", "VOLTORB")]},
    {"id": 11, "name": "Lt. Surge", "theme": "ELECTRIC", "leader": 3,
     "keys": [("VERMILION_GYM", "LT_SURGE", 1, "$FF, 26, VOLTORB, 25, MAGNEMITE, 28, RAICHU")],
     # Thunderbolt goes to slot 3's fourth move
     "options": [("VOLTORB", "MAGNEMITE", "RAICHU"), ("MAGNEMITE", "PIKACHU", "JOLTEON"),
                 ("VOLTORB", "PIKACHU", "ELECTABUZZ"), ("PIKACHU", "VOLTORB", "ELECTRODE")]},

    # Celadon Gym: Grass
    {"id": 12, "name": "Celadon Gym Lass 17", "theme": "GRASS",
     "keys": [("CELADON_GYM", "LASS", 17, "31, NIDORINA, WEEPINBELL")],
     "options": [("GLOOM", "WEEPINBELL"), ("IVYSAUR", "GLOOM"), ("EXEGGCUTE", "WEEPINBELL")]},
    {"id": 13, "name": "Celadon Gym Lass 18", "theme": "GRASS",
     "keys": [("CELADON_GYM", "LASS", 18, "31, CHANSEY, GLOOM")],
     "options": [("TANGELA", "GLOOM"), ("PARASECT", "WEEPINBELL"), ("IVYSAUR", "TANGELA")]},
    {"id": 14, "name": "Celadon Gym Beauty 1", "theme": "GRASS",
     "keys": [("CELADON_GYM", "BEAUTY", 1, "29, JIGGLYPUFF, BELLSPROUT, BUTTERFREE, JYNX")],
     "options": [("ODDISH", "BELLSPROUT", "PARASECT", "GLOOM"),
                 ("EXEGGCUTE", "BULBASAUR", "WEEPINBELL", "GLOOM"),
                 ("PARAS", "ODDISH", "IVYSAUR", "PARASECT")]},
    {"id": 15, "name": "Celadon Gym Beauty 2", "theme": "GRASS",
     "keys": [("CELADON_GYM", "BEAUTY", 2, "31, ODDISH, TANGELA")],
     "options": [("ODDISH", "TANGELA"), ("BELLSPROUT", "PARASECT"), ("WEEPINBELL", "IVYSAUR")]},
    {"id": 16, "name": "Celadon Gym Beauty 3", "theme": "GRASS",
     "keys": [("CELADON_GYM", "BEAUTY", 3, "33, PARASECT")],
     "options": [("PARASECT",), ("TANGELA",), ("VENUSAUR",)]},
    {"id": 17, "name": "Celadon Gym Jr. Trainer", "theme": "GRASS",
     "keys": [("CELADON_GYM", "JR_TRAINER_F", 11, "30, BULBASAUR, IVYSAUR, EEVEE")],
     "options": [("BULBASAUR", "IVYSAUR", "ODDISH"), ("BELLSPROUT", "GLOOM", "PARAS"),
                 ("EXEGGCUTE", "WEEPINBELL", "ODDISH")]},
    {"id": 18, "name": "Celadon Gym Cooltrainer", "theme": "GRASS",
     "keys": [("CELADON_GYM", "COOLTRAINER_F", 1, "31, WEEPINBELL, GLOOM, IVYSAUR")],
     "options": [("WEEPINBELL", "GLOOM", "IVYSAUR"), ("EXEGGCUTE", "IVYSAUR", "WEEPINBELL"),
                 ("TANGELA", "GLOOM", "EXEGGCUTE")]},
    {"id": 19, "name": "Erika", "theme": "GRASS", "leader": 4,
     "keys": [("CELADON_GYM", "ERIKA", 1, "$FF, 35, VICTREEBEL, 33, TANGELA, 37, VILEPLUME")],
     # Razor Leaf goes to slot 3's second move
     "options": [("VICTREEBEL", "TANGELA", "VILEPLUME"), ("TANGELA", "PARASECT", "VENUSAUR"),
                 ("VILEPLUME", "TANGELA", "EXEGGUTOR"), ("VENUSAUR", "PARASECT", "VICTREEBEL")]},

    # Fuchsia Gym: Poison
    {"id": 20, "name": "Fuchsia Gym Juggler 3", "theme": "POISON",
     "keys": [("FUCHSIA_GYM", "JUGGLER", 3, "42, HYPNO, BEEDRILL, KADABRA, GOLBAT")],
     "options": [("HAUNTER", "BEEDRILL", "VENOMOTH", "GOLBAT"), ("ARBOK", "NIDORINA", "WEEZING", "TENTACRUEL"),
                 ("VILEPLUME", "MUK", "NIDORINO", "GOLBAT")]},
    {"id": 21, "name": "Fuchsia Gym Juggler 4", "theme": "POISON",
     "keys": [("FUCHSIA_GYM", "JUGGLER", 4, "43, STARMIE, MR_MIME")],
     "options": [("WEEZING", "HAUNTER"), ("TENTACRUEL", "ARBOK"), ("MUK", "VENOMOTH")]},
    {"id": 22, "name": "Fuchsia Gym Juggler 7", "theme": "POISON",
     "keys": [("FUCHSIA_GYM", "JUGGLER", 7, "46, HYPNO")],
     "options": [("MUK",), ("WEEZING",), ("TENTACRUEL",), ("ARBOK",)]},
    {"id": 23, "name": "Fuchsia Gym Juggler 8", "theme": "POISON",
     "keys": [("FUCHSIA_GYM", "JUGGLER", 8, "43, DRAGONAIR, CLEFABLE")],
     # one final stage and one middle, as Dragonair and Clefable
     "options": [("GENGAR", "NIDORINO"), ("ARBOK", "GLOOM"), ("GOLBAT", "NIDORINA")]},
    {"id": 24, "name": "Fuchsia Gym Tamer 1", "theme": "POISON",
     "keys": [("FUCHSIA_GYM", "TAMER", 1, "43, SANDSLASH, ARBOK")],
     "options": [("NIDOKING", "ARBOK"), ("NIDOQUEEN", "GOLBAT"), ("MUK", "BEEDRILL")]},
    {"id": 25, "name": "Fuchsia Gym Tamer 2", "theme": "POISON",
     "keys": [("FUCHSIA_GYM", "TAMER", 2, "42, VENUSAUR, NIDOQUEEN, ARBOK")],
     "options": [("VENUSAUR", "NIDOQUEEN", "ARBOK"), ("VILEPLUME", "NIDOKING", "TENTACRUEL"),
                 ("WEEZING", "VENOMOTH", "MUK")]},
    {"id": 26, "name": "Koga", "theme": "POISON", "leader": 5,
     "keys": [("FUCHSIA_GYM", "KOGA", 1, "$FF, 46, TENTACRUEL, 47, MUK, 47, VENOMOTH, 50, WEEZING")],
     # Toxic goes to slot 4's first move
     "options": [("TENTACRUEL", "MUK", "VENOMOTH", "WEEZING"), ("GOLBAT", "ARBOK", "MUK", "GENGAR"),
                 ("TENTACRUEL", "VENOMOTH", "NIDOKING", "MUK"), ("ARBOK", "WEEZING", "GOLBAT", "NIDOKING")]},

    # Saffron Gym: Psychic
    {"id": 27, "name": "Saffron Gym Channeler 22", "theme": "PSYCHIC_TYPE",
     "keys": [("SAFFRON_GYM", "CHANNELER", 22, "50, MR_MIME, NINETALES")],
     "options": [("MR_MIME", "HYPNO"), ("JYNX", "SLOWBRO"), ("EXEGGUTOR", "KADABRA")]},
    {"id": 28, "name": "Saffron Gym Channeler 23", "theme": "PSYCHIC_TYPE",
     "keys": [("SAFFRON_GYM", "CHANNELER", 23, "51, GENGAR")],
     "options": [("MR_MIME",), ("HYPNO",), ("STARMIE",)]},
    {"id": 29, "name": "Saffron Gym Channeler 24", "theme": "PSYCHIC_TYPE",
     "keys": [("SAFFRON_GYM", "CHANNELER", 24, "49, HYPNO, LAPRAS, GOLDUCK")],
     "options": [("HYPNO", "JYNX", "GOLDUCK"), ("SLOWBRO", "MR_MIME", "EXEGGUTOR"),
                 ("BUTTERFREE", "EXEGGUTOR", "STARMIE")]},
    {"id": 30, "name": "Saffron Gym Psychic 1", "theme": "PSYCHIC_TYPE",
     "keys": [("SAFFRON_GYM", "PSYCHIC_TR", 1, "48, KADABRA, POLIWRATH, MR_MIME, VENOMOTH")],
     "options": [("KADABRA", "SLOWBRO", "MR_MIME", "BUTTERFREE"), ("HYPNO", "BUTTERFREE", "JYNX", "SLOWBRO"),
                 ("JYNX", "KADABRA", "GOLDUCK", "HYPNO")]},
    {"id": 31, "name": "Saffron Gym Psychic 2", "theme": "PSYCHIC_TYPE",
     "keys": [("SAFFRON_GYM", "PSYCHIC_TR", 2, "50, MR_MIME, ALAKAZAM")],
     "options": [("MR_MIME", "ALAKAZAM"), ("HYPNO", "KADABRA"), ("SLOWBRO", "STARMIE")]},
    {"id": 32, "name": "Saffron Gym Psychic 3", "theme": "PSYCHIC_TYPE",
     "keys": [("SAFFRON_GYM", "PSYCHIC_TR", 3, "49, BUTTERFREE, JOLTEON, SLOWBRO")],
     "options": [("BUTTERFREE", "JYNX", "SLOWBRO"), ("KADABRA", "GOLDUCK", "HYPNO"),
                 ("MR_MIME", "STARMIE", "KADABRA")]},
    {"id": 33, "name": "Saffron Gym Psychic 4", "theme": "PSYCHIC_TYPE",
     "keys": [("SAFFRON_GYM", "PSYCHIC_TR", 4, "52, STARMIE")],
     "options": [("STARMIE",), ("ALAKAZAM",), ("EXEGGUTOR",)]},
    {"id": 34, "name": "Sabrina", "theme": "PSYCHIC_TYPE", "leader": 6,
     "keys": [("SAFFRON_GYM", "SABRINA", 1,
               "$FF, 55, KADABRA, 55, MR_MIME, 55, GOLDUCK, 56, BUTTERFREE, 58, ALAKAZAM")],
     # Psychic goes to slot 5's second move
     "options": [("KADABRA", "MR_MIME", "GOLDUCK", "BUTTERFREE", "ALAKAZAM"),
                 ("JYNX", "BUTTERFREE", "SLOWBRO", "KADABRA", "EXEGGUTOR"),
                 ("BUTTERFREE", "KADABRA", "HYPNO", "SLOWBRO", "STARMIE")]},

    # Cinnabar Gym: Fire
    {"id": 35, "name": "Cinnabar Gym Super Nerd 9", "theme": "FIRE",
     "keys": [("CINNABAR_GYM", "SUPER_NERD", 9, "55, GOLEM, PORYGON, NINETALES")],
     "options": [("MAGMAR", "ELECTRODE", "NINETALES"), ("CHARIZARD", "FLAREON", "RAPIDASH"),
                 ("RAPIDASH", "ARCANINE", "MAGMAR")]},
    {"id": 36, "name": "Cinnabar Gym Super Nerd 10", "theme": "FIRE",
     "keys": [("CINNABAR_GYM", "SUPER_NERD", 10, "53, FLAREON, KINGLER, TANGELA, DITTO")],
     # three final stages and a weaker fourth, as the original's Ditto
     "options": [("FLAREON", "MAGMAR", "RAPIDASH", "VULPIX"), ("ELECTRODE", "NINETALES", "CHARMELEON", "PONYTA"),
                 ("ARCANINE", "CHARIZARD", "MAGMAR", "GROWLITHE")]},
    {"id": 37, "name": "Cinnabar Gym Burglar 4", "theme": "FIRE",
     "keys": [("CINNABAR_GYM", "BURGLAR", 4, "53, PERSIAN, PRIMEAPE, NINETALES")],
     "options": [("RAPIDASH", "MAGMAR", "NINETALES"), ("ELECTRODE", "FLAREON", "CHARMELEON"),
                 ("ARCANINE", "PONYTA", "CHARIZARD")]},
    {"id": 38, "name": "Cinnabar Gym Burglar 5", "theme": "FIRE",
     "keys": [("CINNABAR_GYM", "BURGLAR", 5, "58, MAGMAR")],
     "options": [("MAGMAR",), ("ARCANINE",), ("CHARIZARD",)]},
    {"id": 39, "name": "Cinnabar Gym Burglar 6", "theme": "FIRE",
     "keys": [("CINNABAR_GYM", "BURGLAR", 6, "55, PINSIR, CHARIZARD")],
     "options": [("MAGMAR", "CHARIZARD"), ("FLAREON", "RAPIDASH"), ("ELECTRODE", "NINETALES")]},
    {"id": 40, "name": "Cinnabar Gym Firefighter 1", "theme": "FIRE",
     "keys": [("CINNABAR_GYM", "FIREFIGHTER", 1, "55, RAPIDASH, TENTACRUEL")],
     "options": [("RAPIDASH", "ELECTRODE"), ("ARCANINE", "MAGMAR"), ("FLAREON", "CHARIZARD")]},
    {"id": 41, "name": "Cinnabar Gym Firefighter 2", "theme": "FIRE",
     "keys": [("CINNABAR_GYM", "FIREFIGHTER", 2, "53, ELECTRODE, ARCANINE, BLASTOISE")],
     "options": [("ELECTRODE", "ARCANINE", "CHARIZARD"), ("NINETALES", "FLAREON", "MAGMAR"),
                 ("RAPIDASH", "MAGMAR", "ARCANINE")]},
    {"id": 42, "name": "Blaine", "theme": "FIRE", "leader": 7,
     "keys": [("CINNABAR_GYM", "BLAINE", 1,
               "$FF, 59, NINETALES, 60, MAGMAR, 60, FLAREON, 61, RAPIDASH, 62, ARCANINE")],
     # Fire Blast goes to slot 5's second move
     "options": [("NINETALES", "MAGMAR", "FLAREON", "RAPIDASH", "ARCANINE"),
                 ("ELECTRODE", "NINETALES", "RAPIDASH", "MAGMAR", "CHARIZARD"),
                 ("MAGMAR", "CHARIZARD", "ARCANINE", "ELECTRODE", "FLAREON")]},

    # Viridian Gym: Ground
    {"id": 43, "name": "Viridian Gym Cooltrainer 1", "theme": "GROUND",
     "keys": [("VIRIDIAN_GYM", "COOLTRAINER_M", 1, "55, PARASECT, NIDOKING")],
     "options": [("MAROWAK", "NIDOKING"), ("DODRIO", "GOLEM"), ("SANDSLASH", "KINGLER")]},
    {"id": 44, "name": "Viridian Gym Cooltrainer 9", "theme": "GROUND",
     "keys": [("VIRIDIAN_GYM", "COOLTRAINER_M", 9, "55, SANDSLASH, DUGTRIO")],
     "options": [("SANDSLASH", "DUGTRIO"), ("NIDOQUEEN", "MAROWAK"), ("ONIX", "RHYDON")]},
    {"id": 45, "name": "Viridian Gym Cooltrainer 10", "theme": "GROUND",
     "keys": [("VIRIDIAN_GYM", "COOLTRAINER_M", 10, "58, SNORLAX")],
     "options": [("RHYDON",), ("GOLEM",), ("KINGLER",)]},
    {"id": 46, "name": "Viridian Gym Blackbelt 6", "theme": "GROUND",
     "keys": [("VIRIDIAN_GYM", "BLACKBELT", 6, "56, HITMONLEE, HITMONCHAN")],
     "options": [("MAROWAK", "DUGTRIO"), ("GOLEM", "SANDSLASH"), ("NIDOKING", "DODRIO")]},
    {"id": 47, "name": "Viridian Gym Blackbelt 7", "theme": "GROUND",
     "keys": [("VIRIDIAN_GYM", "BLACKBELT", 7, "58, FEAROW")],
     "options": [("DODRIO",), ("MAROWAK",), ("NIDOQUEEN",)]},
    {"id": 48, "name": "Viridian Gym Blackbelt 8", "theme": "GROUND",
     "keys": [("VIRIDIAN_GYM", "BLACKBELT", 8, "55, CLOYSTER, GOLEM, PRIMEAPE")],
     "options": [("GOLEM", "KINGLER", "MAROWAK"), ("RHYDON", "NIDOKING", "NIDOQUEEN"),
                 ("SANDSLASH", "ONIX", "DODRIO")]},
    {"id": 49, "name": "Viridian Gym Tamer 3", "theme": "GROUND",
     "keys": [("VIRIDIAN_GYM", "TAMER", 3, "58, RHYDON")],
     "options": [("RHYDON",), ("NIDOKING",), ("MAROWAK",)]},
    {"id": 50, "name": "Viridian Gym Tamer 4", "theme": "GROUND",
     "keys": [("VIRIDIAN_GYM", "TAMER", 4, "55, ARBOK, TAUROS")],
     "options": [("NIDOQUEEN", "DODRIO"), ("KINGLER", "SANDSLASH"), ("RHYDON", "MAROWAK")]},
    {"id": 51, "name": "Giovanni (Gym)", "theme": "GROUND", "leader": 8,
     "keys": [("VIRIDIAN_GYM", "GIOVANNI", 3,
               "$FF, 62, KINGLER, 61, DODRIO, 61, DUGTRIO, 62, NIDOQUEEN, 62, NIDOKING, 64, RHYDON")],
     # Earthquake goes to slot 6's second move
     "options": [("KINGLER", "DODRIO", "DUGTRIO", "NIDOQUEEN", "NIDOKING", "RHYDON"),
                 ("MAROWAK", "SANDSLASH", "GOLEM", "DUGTRIO", "KINGLER", "NIDOKING"),
                 ("SANDSLASH", "DODRIO", "NIDOKING", "MAROWAK", "KINGLER", "GOLEM"),
                 ("DUGTRIO", "KINGLER", "MAROWAK", "SANDSLASH", "NIDOQUEEN", "RHYDON")]},

    # Elite Four: a matching ace and at least three matching slots
    {"id": 52, "name": "Lorelei", "theme": "ICE", "rule": "core", "leader": 9,
     "keys": [("LORELEIS_ROOM", "LORELEI", 1,
               "$FF, 62, DEWGONG, 63, CLOYSTER, 63, SLOWBRO, 62, JYNX, 63, VAPOREON, 66, LAPRAS")],
     # four Ice types in all, with aquatic support
     "options": [("DEWGONG", "CLOYSTER", "SLOWBRO", "JYNX", "VAPOREON", "LAPRAS"),
                 ("STARMIE", "DEWGONG", "JYNX", "TENTACRUEL", "LAPRAS", "CLOYSTER"),
                 ("SLOWBRO", "CLOYSTER", "POLIWRATH", "JYNX", "GOLDUCK", "LAPRAS")]},
    {"id": 53, "name": "Bruno", "theme": "FIGHTING", "rule": "core", "leader": 10,
     "keys": [("BRUNOS_ROOM", "BRUNO", 1,
               "$FF, 63, HITMONCHAN, 63, HITMONLEE, 69, ONIX, 64, FEAROW, 64, PRIMEAPE, 67, MACHAMP")],
     # slot 3, at 69, stays a bulky physical support
     "options": [("HITMONCHAN", "HITMONLEE", "ONIX", "FEAROW", "PRIMEAPE", "MACHAMP"),
                 ("PINSIR", "HITMONLEE", "GOLEM", "POLIWRATH", "FEAROW", "MACHAMP"),
                 ("MACHAMP", "PINSIR", "RHYDON", "ELECTABUZZ", "PRIMEAPE", "HITMONLEE")]},
    {"id": 54, "name": "Agatha", "theme": "GHOST", "rule": "core", "leader": 11,
     "keys": [("AGATHAS_ROOM", "AGATHA", 1,
               "$FF, 63, MAROWAK, 63, MR_MIME, 64, NINETALES, 65, ARBOK, 65, TANGELA, 68, GENGAR")],
     # Gengar is the only Ghost ace fit for 68; TeamMoves gives slot 6 Thunderbolt
     "options": [("MAROWAK", "MR_MIME", "NINETALES", "ARBOK", "TANGELA", "GENGAR"),
                 ("NINETALES", "GOLBAT", "MAROWAK", "HYPNO", "MR_MIME", "GENGAR"),
                 ("MUK", "MAROWAK", "JYNX", "NINETALES", "WEEZING", "GENGAR")]},

    # Giovanni before the Gym, Oak and the Chief: no type theme
    {"id": 55, "name": "Giovanni (Hideout)", "theme": None,
     "keys": [("ROCKET_HIDEOUT_B4F", "GIOVANNI", 1, "$FF, 37, SANDSLASH, 35, RHYHORN, 35, DODRIO, 38, KANGASKHAN")],
     # a physical threat and Rocket identity
     "options": [("SANDSLASH", "RHYHORN", "DODRIO", "KANGASKHAN"), ("DUGTRIO", "GRAVELER", "PERSIAN", "NIDOKING"),
                 ("NIDOQUEEN", "RHYHORN", "ARBOK", "KANGASKHAN")]},
    {"id": 56, "name": "Giovanni (Silph Co.)", "theme": None,
     "keys": [("SILPH_CO_11F", "GIOVANNI", 2, "$FF, 52, NIDOKING, 53, KANGASKHAN, 53, KINGLER, 55, NIDOQUEEN")],
     "options": [("NIDOKING", "KANGASKHAN", "KINGLER", "NIDOQUEEN"), ("DUGTRIO", "PERSIAN", "RHYDON", "NIDOKING"),
                 ("MAROWAK", "KANGASKHAN", "GOLEM", "NIDOQUEEN")]},
    {"id": 57, "name": "Prof. Oak", "theme": None, "starter": "oak", "keep": (0,),
     "keys": [("CERULEAN_CAVE_2F", "PROF_OAK", 1,
               "$FE, 70, FLOATING_MAGNETON, 71, TAUROS, 72, EXEGGUTOR, 73, ARCANINE, 74, VENUSAUR, 75 + 128, GYARADOS"),
              ("CERULEAN_CAVE_2F", "PROF_OAK", 2,
               "$FE, 70, FLOATING_MAGNETON, 71, TAUROS, 72, EXEGGUTOR, 73, ARCANINE, 74, CHARIZARD, 75 + 128, GYARADOS"),
              ("CERULEAN_CAVE_2F", "PROF_OAK", 3,
               "$FE, 70, FLOATING_MAGNETON, 71, TAUROS, 72, EXEGGUTOR, 73, ARCANINE, 74, BLASTOISE, 75 + 128, GYARADOS")],
     # his Magneton and the remaining ball stay; no starter line in support
     "options": [(KEEP, "TAUROS", "EXEGGUTOR", "ARCANINE", KEEP, "GYARADOS"),
                 (KEEP, "TAUROS", "VILEPLUME", "NINETALES", KEEP, "CLOYSTER"),
                 (KEEP, "SNORLAX", "JOLTEON", "RHYDON", KEEP, "DRAGONITE")]},
    {"id": 58, "name": "Secret Lab Chief", "theme": None, "leader": 13,
     "keys": [("SECRET_LAB", "CHIEF", 1,
               "$FE, 70 + 128, JOLTEON, 70 + 128, KABUTOPS, 70 + 128, ALAKAZAM, 72, GOLBAT, 73 + 128, TENTACRUEL")],
     "options": [("JOLTEON", "KABUTOPS", "ALAKAZAM", "GOLBAT", "TENTACRUEL"),
                 ("ELECTRODE", "OMASTAR", "GENGAR", "AERODACTYL", "DEWGONG"),
                 ("MAGNETON", "AERODACTYL", "EXEGGUTOR", "VENOMOTH", "STARMIE")]},
]
STARTER_KINDS = {None: 0, "rival": 1, "oak": 2}
# R3 leaves custom moveset parties alone; only these may take a themed lineup
CUSTOM_PARTY_KEYS = {("LANCES_ROOM", "LANCE", 1)} | {("CHAMPIONS_ROOM", "RIVAL3", n) for n in (1, 2, 3)}

Party = namedtuple("Party", "items form moveset mons")  # mons: [(level or None, species)]


def option(o):
    return o if isinstance(o, dict) else {"slots": tuple(o), "moves": {}}


def parse_parties(text=None):
    """(class, party number) -> Party, from parties.asm."""
    text = PARTIES.read_text() if text is None else text
    labels = re.findall(r"^\tdw (\w+)$", text.split("TrainerDataPointers:")[1].split("\n\n")[0], re.M)
    classes = re.findall(r"trainer_const (\w+)",
                         (ROOT / "constants/trainer_constants.asm").read_text())[1:]
    blocks = dict(re.findall(r"^(\w+Data):\n(.*?)(?=^\w+Data:|\Z)", text, re.M | re.S))

    def level(text):  # a constant gives None; "+ 128" is the alternate palette flag
        try:
            return int(text.split("+")[0])
        except ValueError:
            return None

    parties = {}
    for cls, label in zip(classes, labels):
        for number, line in enumerate(re.findall(r"^\tdb ([^;\n]*)", blocks[label], re.M), 1):
            items = [" ".join(i.split()) for i in line.split(",") if i.strip()]
            if items[-1] == "0":
                items = items[:-1]
            form, moveset = items[0], None
            if form in ("$FF", "$FE", "$FD"):
                body = items[1:]
                if form == "$FD":
                    moveset, body = body[0], body[1:]
                mons = [(level(lv), sp) for lv, sp in zip(body[::2], body[1::2])]
            else:
                form = "level"
                mons = [(level(items[0]), sp) for sp in items[1:]]
            parties[(cls, number)] = Party(", ".join(items), form, moveset, mons)
    return parties


def parse_special_moves(text=None):
    """(LoneMoves [(slot, move index, move)] by leader 1-8, TeamMoves {class: move})."""
    text = SPECIAL_MOVES.read_text() if text is None else text
    lone_text, team_text = text.split("TeamMoves:")
    lone = [(int(s), int(i), m) for s, i, m in
            re.findall(r"^\tdb (\d+), (\d+), (\w+)", lone_text.split("LoneMoves:")[1], re.M)]
    team = dict(re.findall(r"^\tdb (\w+),\s*(\w+)", team_text, re.M))
    return lone, team


def map_sources(overrides=None):
    """Lower-case map name without underscores -> (objects text, script text)."""
    sources = {}
    for path in (ROOT / "data/maps/objects").glob("*.asm"):
        script = ROOT / "scripts" / path.name
        sources[path.stem.lower()] = (path.read_text(), script.read_text() if script.exists() else "")
    sources.update(overrides or {})
    return sources


def map_trainers(objects):
    return {(c, int(n)) for c, n in re.findall(r"OPP_(\w+),\s*(\d+)", objects)}


def check(encounters=None, parties_text=None, objects=None):
    """Problems with the encounters, as strings naming the encounter, option
    and slot; empty when all is well. The arguments stand in for the sources,
    for tests: objects maps a lower-case map name to (objects, script) text."""
    sys.path.insert(0, str(ROOT / "tools"))
    import generate_species_pool as gen
    from randogen.rosters_survey import moves_at, reach_levels
    encounters = ENCOUNTERS if encounters is None else encounters
    reach = reach_levels()
    files = gen.parse_base_stat_files()
    types = gen.parse_species_types(files)
    moves = gen.parse_moves()
    level1 = gen.parse_level1_moves(files)
    learnsets = gen.parse_learnsets()
    tmhm = {}
    for path in files.values():
        text = path.read_text()
        tmhm[re.search(r"db\s+DEX_(\w+)", text).group(1)] = gen.parse_tmhm_moves(text)
    parties = parse_parties(parties_text)
    lone, team = parse_special_moves()
    maps = map_sources(objects)
    legendaries = {re.search(r"db\s+DEX_(\w+)", files[d].read_text()).group(1)
                   for d in gen.LEGENDARY_DEX if d in files}

    def learnset(sp):
        return learnsets.get(sp, learnsets.get(sp.replace("_", ""), []))

    def learnable(sp):
        return set(level1.get(sp, [])) | {m for _, m in learnset(sp)} | tmhm.get(sp, set())

    problems, ids, keys = [], set(), set()
    for enc in encounters:
        where = f"{enc['name']} (id {enc['id']})"
        if enc["id"] in ids or not 0 < enc["id"] < 256:
            problems.append(f"{where}: id reused or out of 1-255")
        ids.add(enc["id"])
        if not 0 < len(enc["options"]) < 256:
            problems.append(f"{where}: {len(enc['options'])} options, not 1-255")
        shapes = [(tuple(o["slots"]), sorted((s, tuple(mv)) for s, mv in o["moves"].items()))
                  for o in map(option, enc["options"])]
        shapes = [repr(s) for s in shapes]
        if len(set(shapes)) != len(shapes):
            problems.append(f"{where}: the same option twice")
        for m, cls, number, reviewed in enc["keys"]:
            k = (m, cls, number)
            fight = f"{where} {m} {cls} {number}"
            if k in keys:
                problems.append(f"{fight}: in two encounters")
            keys.add(k)
            source = maps.get(m.replace("_", "").lower())
            if source is None:
                problems.append(f"{fight}: no map {m}")
            elif (cls, number) not in map_trainers(source[0]) and f"OPP_{cls}" not in source[1]:
                problems.append(f"{fight}: the map has no such trainer")
            party = parties.get((cls, number))
            if party is None:
                problems.append(f"{fight}: no such party")
                continue
            if party.items != reviewed:
                problems.append(f"{fight}: the party is now '{party.items}', reviewed as "
                                f"'{reviewed}': review its lineups and update the key")
                continue
            if party.form == "$FD" and k not in CUSTOM_PARTY_KEYS:
                problems.append(f"{fight}: a custom moveset party, outside CUSTOM_PARTY_KEYS")
            # the move writes ReadTrainer makes after the party is built
            writes = {}
            leader = enc.get("leader", 0)
            if party.form in ("$FF", "$FE"):
                if 1 <= leader <= len(lone):
                    slot, index, move = lone[leader - 1]
                    if slot >= len(party.mons):
                        problems.append(f"{fight}: LoneMoves writes slot {slot + 1} of {len(party.mons)}")
                    writes[slot] = (index, move)
                elif cls in team:
                    if len(party.mons) != PARTY_LENGTH:
                        problems.append(f"{fight}: TeamMoves writes slot 6 of {len(party.mons)}")
                    writes[PARTY_LENGTH - 1] = (1, team[cls])
            for n, o in enumerate(map(option, enc["options"]), 1):
                slots = o["slots"]
                if len(slots) != len(party.mons):
                    problems.append(f"{fight} option {n}: {len(slots)} slots for {len(party.mons)}")
                    continue
                if set(o["moves"]) - set(range(len(slots))):
                    # RandoRestoreKeptMoves would write past the sixth Pokemon
                    problems.append(f"{fight} option {n}: authored moves for slots "
                                    f"{sorted(set(o['moves']) - set(range(len(slots))))}, "
                                    f"outside the party's {len(slots)}")
                # the rival's and Oak's starter follows STARTERS, not the lineup;
                # "keep" lists any other slot the fight's story needs
                starter = {"rival": len(slots) - 1, "oak": 4}.get(enc.get("starter"))
                for s in sorted({starter} - {None} | set(enc.get("keep", ()))):
                    if s < len(slots) and slots[s] is not KEEP:
                        problems.append(f"{fight} option {n} slot {s + 1}: must be KEEP")
                final = [sp or orig for sp, (_, orig) in zip(slots, party.mons)]
                theme = enc.get("theme")
                typed = [theme in types.get(sp, ()) for sp in final]
                if theme and enc.get("rule", "all") == "all" and not all(typed):
                    problems.append(f"{fight} option {n}: not all {theme}: {final}")
                if theme and enc.get("rule") == "core" and not (typed[-1] and sum(typed) >= 3):
                    problems.append(f"{fight} option {n}: no {theme} ace and three {theme} slots: {final}")
                if len(set(final)) != len(final):
                    problems.append(f"{fight} option {n}: a species twice: {final}")
                if o["moves"] and party.form != "$FD":
                    # RandoRestoreKeptMoves writes them, in the custom moveset pass
                    problems.append(f"{fight} option {n}: authored moves need a $FD party")
                for s, sp in enumerate(slots):
                    at = f"{fight} option {n} slot {s + 1}"
                    if sp is None:
                        if s in o["moves"]:
                            problems.append(f"{at}: authored moves on a kept slot")
                        continue
                    if sp not in types or sp in legendaries:
                        problems.append(f"{at}: {sp} is no ordinary species")
                        continue
                    first = reach(sp)  # a level, or "stone"/"trade": those fit any level
                    if isinstance(first, int) and party.mons[s][0] is not None and first > party.mons[s][0]:
                        problems.append(f"{at}: {sp} at level {party.mons[s][0]}, "
                                        f"before its line reaches it at {first}")
                    if s in o["moves"]:
                        got = list(o["moves"][s])
                        named = [x for x in got if x != "NO_MOVE"]
                        if (len(got) != 4 or not named or got[:len(named)] != named
                                or any(x not in moves for x in named)):
                            problems.append(f"{at}: authored moves must be 1-4 known moves, "
                                            f"then NO_MOVE: {got}")
                            continue
                        if not set(named) <= learnable(sp) and not o.get("unlearnable"):
                            problems.append(f"{at}: {sp} can't learn {sorted(set(named) - learnable(sp))}")
                    else:
                        lv = party.mons[s][0]
                        if lv is None:
                            problems.append(f"{at}: a level the generator can't read")
                            continue
                        got = moves_at(level1.get(sp, []), learnset(sp), lv)
                        got += ["NO_MOVE"] * (4 - len(got))
                    if s in writes:
                        # RandoGiveSpecialMove: a species that knows the move
                        # already has that copy swapped into place
                        index, move = writes[s]
                        if move in got:
                            j = got.index(move)
                            got[index], got[j] = got[j], got[index]
                        else:
                            got[index] = move
                    named = [x for x in got if x != "NO_MOVE"]
                    if got[:len(named)] != named or len(set(named)) != len(named):
                        problems.append(f"{at}: {sp} ends with a gap or a move twice: {got}")
                    if not any(moves.get(x, (0,))[0] > 0 for x in got):
                        problems.append(f"{at}: {sp} has no damaging move: {got}")
    # leader numbers match what the maps' scripts set, trainer by trainer: the
    # last `ld a, N` within four lines before `ld [wGymLeaderNo], a` or the
    # Elite Four's shared handler, in code that names the trainer's class
    # (from the nearest label to three lines past the write)
    def squash(text):
        return text.replace("_", "").lower()

    for m in {k[0] for k in keys}:
        source = maps.get(m.replace("_", "").lower())
        lines = source[1].splitlines() if source else []
        scripted = {}  # number -> the code around its write
        for i, line in enumerate(lines):
            if not re.search(r"ld \[wGymLeaderNo\], a|EliteFourTalkToTrainer", line):
                continue
            for back in reversed(lines[max(0, i - 4):i]):
                if got := re.match(r"\s*ld a, (\$[0-9A-Fa-f]+|\d+)\s*(;.*)?$", back):
                    n = got.group(1)
                    n = int(n[1:], 16) if n.startswith("$") else int(n)
                    label = next((j for j in range(i, -1, -1) if re.match(r"[A-Za-z]\w*:", lines[j])
                                  and not lines[j].startswith("EliteFourTalkToTrainer")), 0)
                    scripted[n] = scripted.get(n, "") + squash("\n".join(lines[label:i + 4]))
                    break
        declared = set()
        for enc in encounters:
            if "leader" not in enc:
                continue
            for _, cls, _, _ in (k for k in enc["keys"] if k[0] == m):
                declared.add(enc["leader"])
                if squash(cls) not in scripted.get(enc["leader"], ""):
                    problems.append(f"{enc['name']} (id {enc['id']}) {m} {cls}: leader "
                                    f"{enc['leader']}, which its script doesn't give {cls}")
        if declared != set(scripted):
            problems.append(f"{m}: encounters give leader {sorted(declared)}, "
                            f"its script sets {sorted(scripted)}")
    # a Gym with any themed fight must theme all of them
    for m in {k[0] for k in keys if k[0].endswith("_GYM")}:
        source = maps.get(m.replace("_", "").lower())
        missing = sorted(t for t in map_trainers(source[0]) if (m, *t) not in keys) if source else []
        if missing:
            problems.append(f"{m}: trainers with no encounter: {missing}")
    return problems


def report():
    """Each option's base stat total against the party's own, for balance
    review: tools/randogen/rosters.py prints it."""
    sys.path.insert(0, str(ROOT / "tools"))
    import generate_species_pool as gen
    totals = {}
    for path in gen.parse_base_stat_files().values():
        text = path.read_text()
        stats = re.search(r"^\s*db\s+(\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+\s*,\s*\d+)\s*$", text, re.M)
        totals[re.search(r"db\s+DEX_(\w+)", text).group(1)] = sum(map(int, stats.group(1).split(",")))
    parties = parse_parties()
    print("base stat totals (hp atk def spd spc) against the party's own; "
          "special forms count 0")
    for enc in ENCOUNTERS:
        _, cls, number, _ = enc["keys"][0]
        own = [sp for _, sp in parties[(cls, number)].mons]
        base = sum(totals.get(sp, 0) for sp in own)
        deltas = [sum(totals.get(sp or o, 0) for sp, o in zip(option(opt)["slots"], own)) - base
                  for opt in enc["options"]]
        print(f"  {enc['id']:>2} {enc['name']:<28} {base:>5}  " + " ".join(f"{d:+d}" for d in deltas))


def emit():
    problems = check()
    if problems:
        raise SystemExit("rosters:\n  " + "\n  ".join(problems))
    lines = [
        "; Generated by tools/generate_species_pool.py from tools/randogen/rosters.py",
        "; -- do not edit by hand. Themed teams for TRAINERS: see RandoSelectRoster.",
        "",
        "; map, class, party number, encounter id; $FF ends the list",
        "RandoRosterKeys:",
    ]
    for enc in ENCOUNTERS:
        for m, cls, party, _ in enc["keys"]:
            lines.append(f"\tdb {m}, {cls}, {party}, {enc['id']}")
    lines.append("\tdb $FF")

    def lineup(o):
        mask = sum(1 << s for s in o["moves"])
        return ((f"\tdb {len(o['slots'])}, " + ", ".join(sp or "0" for sp in o["slots"]),
                 f"\tdb %{mask:06b}")
                + tuple(f"\tdb {', '.join(o['moves'][s])}" for s in sorted(o["moves"])))

    # identical lineups and option lists are emitted once
    lineups, lineup_lines = {}, []
    for enc in ENCOUNTERS:
        for body in map(lineup, map(option, enc["options"])):
            if body not in lineups:
                lineups[body] = f"RandoRosterLineup{len(lineups)}"
                lineup_lines += [f"{lineups[body]}: ; {enc['name']}", *body]
    lists, list_lines, list_of = {}, [], {}
    for enc in ENCOUNTERS:
        labels = tuple(lineups[lineup(option(o))] for o in enc["options"])
        if labels not in lists:
            lists[labels] = f"RandoRosterOptions{enc['id']}"
            list_lines += [f"{lists[labels]}: ; {enc['name']}", f"\tdb {len(labels)}"]
            list_lines += [f"\tdw {label}" for label in labels]
        list_of[enc["id"]] = lists[labels]

    by_id = {enc["id"]: enc for enc in ENCOUNTERS}
    lines += ["", "; by encounter id: its options and whose starter it holds (1 rival, 2 Oak)",
              "RandoRosterEncounters:", "\ttable_width 3"]
    for i in range(max(by_id) + 1):
        enc = by_id.get(i)
        lines.append(f"\tdw {list_of[i]}\n\tdb {STARTER_KINDS[enc.get('starter')]} ; {enc['name']}"
                     if enc else "\tdw 0\n\tdb 0")
    lines += [f"\tassert_table_length {max(by_id) + 1}", ""] + list_lines
    lines += ["",
              "; a lineup: slot count, a species per slot (0 keeps the party's own), a",
              "; mask of slots with authored moves, then four moves for each of those"]
    lines += lineup_lines + [""]
    return "\n".join(lines)


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "tools"))
    found = check()
    print("\n".join(found) or "no problems")
    report()
