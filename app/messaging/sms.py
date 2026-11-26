"""How many parts a text is sent in, by the encoding it will use
(3GPP TS 23.038), and the plain equivalents of curly quotes and dashes
(decision 0134).

- GSM-7, the standard text alphabet: 160 characters in one part, or 153 a
  part when split. The extension characters ^ { } \\ [ ] ~ | and the euro
  sign take two places each, and a pair is never split between parts.
- Any character outside GSM-7, such as a curly apostrophe or an emoji, makes
  the whole text UCS-2: 70 a part in one, or 67 a part when split, counted
  in UTF-16 units, so an emoji takes two, and a pair is never split.
"""

from dataclasses import dataclass

GSM_BASIC = frozenset(
    "@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !\"#¤%&'()*+,-./0123456789:;<=>?"
    "¡ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà"
)
GSM_EXTENSION = frozenset("^{}\\[]~|€\f")
GSM_SINGLE, GSM_PART = 160, 153
UCS2_SINGLE, UCS2_PART = 70, 67

# Curly quotes, apostrophes and dashes, as their plain equivalents.
PLAIN = {
    "‘": "'", "’": "'", "‚": "'", "‛": "'", "′": "'",
    "“": '"', "”": '"', "„": '"', "‟": '"', "″": '"',
    "‐": "-", "‑": "-", "‒": "-", "–": "-", "—": "-", "―": "-",
}
NAMES = {
    "‘": "curly opening apostrophe", "’": "curly apostrophe", "‚": "low curly apostrophe",
    "‛": "reversed curly apostrophe", "′": "prime", "“": "curly opening quote",
    "”": "curly closing quote", "„": "low curly quote", "‟": "reversed curly quote",
    "″": "double prime", "‐": "hyphen", "‑": "non-breaking hyphen", "‒": "figure dash",
    "–": "en dash", "—": "em dash", "―": "horizontal bar",
}


def plain(text):
    """(text with curly quotes, apostrophes and dashes made plain,
    [(character, its name, replacement, how many)], in the order each first
    appears)."""
    found = sorted((text.index(character), character) for character in PLAIN if character in text)
    changes = [(character, NAMES[character], PLAIN[character], text.count(character)) for _, character in found]
    for character, _, replacement, _ in changes:
        text = text.replace(character, replacement)
    return text, changes


def is_gsm(text):
    return all(character in GSM_BASIC or character in GSM_EXTENSION for character in text)


def not_gsm(text):
    """The characters, in order and once each, that make the text UCS-2."""
    return list(dict.fromkeys(character for character in text if character not in GSM_BASIC and character not in GSM_EXTENSION))


def split(sizes, single, part):
    """How many parts units of these sizes take, never splitting one."""
    if sum(sizes) <= single:
        return 1
    parts, used = 1, 0
    for size in sizes:
        if used + size > part:
            parts, used = parts + 1, 0
        used += size
    return parts


@dataclass(frozen=True)
class Parts:
    encoding: str  # "GSM-7" or "UCS-2"
    count: int
    length: int  # in the encoding's units: septets or UTF-16 units
    per_part: int

    def describe(self):
        unit = "characters" if self.encoding == "GSM-7" else "UTF-16 units"
        return f"{self.count} part{'s' if self.count != 1 else ''}, {self.encoding}, {self.length} {unit}"


def parts(text):
    if is_gsm(text):
        sizes = [2 if character in GSM_EXTENSION else 1 for character in text]
        count = split(sizes, GSM_SINGLE, GSM_PART)
        return Parts("GSM-7", count, sum(sizes), GSM_SINGLE if count == 1 else GSM_PART)
    sizes = [2 if ord(character) > 0xFFFF else 1 for character in text]
    count = split(sizes, UCS2_SINGLE, UCS2_PART)
    return Parts("UCS-2", count, sum(sizes), UCS2_SINGLE if count == 1 else UCS2_PART)
