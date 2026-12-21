"""Randomizer dialogue: every line fits the text box with the longest name
the game can put in it."""

from .harness import *  # noqa: F401,F403

WIDTH = 18  # a text box line, between its borders
# what a control code or shortcut prints, so its width
SHORTCUTS = (("#MON", "POKéMON"), ("#", "POKé"), ("<TEAM>", "TEAM"), ("<ROCKET>", "ROCKET"),
             ("<TM>", "TM"), ("<PC>", "PC"), ("<TRAINER>", "TRAINER"), ("<...>", "..."),
             ("<PLAYER>", "X" * 7), ("<RIVAL>", "X" * 7), ("<PK>", "P"), ("<MN>", "M"),
             ("'d", "'"), ("'l", "'"), ("'s", "'"), ("'t", "'"), ("'v", "'"), ("'r", "'"),
             ("'m", "'"))
NEW_LINE = ("text", "line", "cont", "para", "next")


def shown(s):
    """s as the text box prints it, a character per tile."""
    for code, out in SHORTCUTS:
        s = s.replace(code, out)
    assert "<" not in s, f"unknown control code in {s!r}"
    return s


def longest(path, pattern):
    return max(len(shown(n)) for n in re.findall(pattern, (ROOT / path).read_text()))


def buffers(label):
    """(wNameBuffer, wStringBuffer) widths at their longest for this text, by
    what its script puts there: a TM's move and the TM, the seed, or the
    species of a gift or prize."""
    species = longest("data/pokemon/names.asm", r'dname "([^"]*)"')
    move = longest("data/moves/names.asm", r'db "([^"@]*)@"')
    tm = len("TM50")  # GetItemName spells a TM or HM out as two letters and two digits
    seed = 8  # wRandoSeedText
    if "Seed" in label:
        return None, seed
    if "Tm" in label or "Advice" in label or "Cerulean" in label:
        return move, tm
    return species, None


def lines(path):
    """{label: [(width, the line as at its longest)]} for each text in path."""
    out, label, cur, parts = {}, None, 0, []

    def end():
        if label is not None and (cur or parts):
            out[label].append((cur, "".join(parts)))

    for raw in (ROOT / path).read_text().splitlines():
        line = raw.split(";", 1)[0].strip()
        if m := re.match(r"(\w+)::$", line):
            end()
            label, cur, parts = m.group(1), 0, []
            out[label] = []
            first = True
            continue
        if label is None or not line:
            continue
        cmd, _, arg = line.partition(" ")
        s = re.match(r'"([^"]*)"', arg.strip())
        s = shown(s.group(1).split("@")[0]) if s else ""
        if cmd in NEW_LINE and not (cmd == "text" and not first):
            end()
            cur, parts = len(s), [s]
        elif cmd == "text":  # after a buffer, text carries on along the line
            cur, parts = cur + len(s), parts + [s]
        elif cmd in ("text_ram_namebuffer", "text_ram_stringbuffer"):
            name, string = buffers(label)
            width = name if cmd == "text_ram_namebuffer" else string
            assert width is not None, f"{label}: no known contents for {cmd}"
            cur, parts = cur + width, parts + ["N" * width]
        elif cmd in ("prompt", "done", "text_end"):
            end()
            cur, parts = 0, []
        first = False
    end()
    return out


def width_test(check):
    texts = lines("text/Randomizer.asm")
    over = [f"{label}: {text!r} ({width})" for label, found in texts.items()
            for width, text in found if width > WIDTH]
    named = sum(1 for found in texts.values() for _, text in found if "N" * 4 in text)
    check(f"dialogue: all {sum(map(len, texts.values()))} lines of {len(texts)} randomizer texts "
          f"fit the text box, the {named} with a name in them at its longest",
          not over and named >= 20, "; ".join(over[:5]) or f"only {named} named lines")


def run(ctx, check):
    print("text box widths")
    width_test(check)
