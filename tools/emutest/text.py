"""Pure RGB tilemap and string decoding helpers (from constants/charmap.asm)."""

from __future__ import annotations

SCREEN_COLS = 20
SCREEN_ROWS = 18

_BYTE_TO_CHAR: dict[int, str] = {
    0x50: "@",
    0x6D: ":",
    0x74: "·",
    0x75: "…",
    0x79: "┌",
    0x7A: "─",
    0x7B: "┐",
    0x7C: "│",
    0x7D: "└",
    0x7E: "┘",
    0x7F: " ",
    0x9A: "(",
    0x9B: ")",
    0x9C: ":",
    0x9D: ";",
    0x9E: '"',
    0x9F: '"',
    0xBA: "é",
    0xBB: "'d",
    0xBC: "'l",
    0xBD: "'s",
    0xBE: "'t",
    0xBF: "'v",
    0xE0: "'",
    0xE1: "PK",
    0xE2: "MN",
    0xE3: "-",
    0xE4: "'r",
    0xE5: "'m",
    0xE6: "?",
    0xE7: "!",
    0xE8: ".",
    0xE9: "→",
    0xEA: "+",
    0xEB: "%",
    0xEC: "▷",
    0xED: "▶",
    0xEE: "▼",
    0xEF: "♂",
    0xF0: "¥",
    0xF1: "×",
    0xF2: ".",
    0xF3: "/",
    0xF4: ",",
    0xF5: "♀",
}

for _i in range(26):
    _BYTE_TO_CHAR[0x80 + _i] = chr(ord("A") + _i)
    _BYTE_TO_CHAR[0xA0 + _i] = chr(ord("a") + _i)
for _i in range(10):
    _BYTE_TO_CHAR[0xF6 + _i] = chr(ord("0") + _i)


def decode_text(data: bytes, stop_at_terminator: bool = True) -> str:
    """Decode Pure RGB encoded bytes to text."""
    out: list[str] = []
    for b in data:
        if stop_at_terminator and b == 0x50:
            break
        out.append(_BYTE_TO_CHAR.get(b, " "))
    return "".join(out)


def decode_tilemap(tilemap: bytes) -> list[str]:
    """Decode a 20x18 wTileMap buffer into 18 text rows."""
    if len(tilemap) != SCREEN_COLS * SCREEN_ROWS:
        raise ValueError(
            f"Expected {SCREEN_COLS * SCREEN_ROWS} tilemap bytes, got {len(tilemap)}"
        )
    return [
        decode_text(
            tilemap[row * SCREEN_COLS : (row + 1) * SCREEN_COLS],
            stop_at_terminator=False,
        )
        for row in range(SCREEN_ROWS)
    ]


def tilemap_text(tilemap: bytes) -> str:
    """Decode a 20x18 wTileMap buffer into a newline-joined string."""
    return "\n".join(decode_tilemap(tilemap))
