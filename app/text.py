"""Turn raw text into paragraphs, sentences, and speakable strings.

Nothing here filters content. The displayed text is what was imported;
`for_speech` only changes how symbols are pronounced.
"""
import re
import unicodedata

MAX_LEN = 300
MIN_LEN = 25

_INVISIBLE = dict.fromkeys(map(ord, "\u00ad\u200b\u200c\u200d\u2060\ufeff"))
_LIGATURES = {"ﬀ": "ff", "ﬁ": "fi", "ﬂ": "fl", "ﬃ": "ffi", "ﬄ": "ffl"}
_ABBREV = set("mr mrs ms dr st prof rev hon sr jr gen col capt lt sgt vs messrs mt ft".split())
_ABBREV_BEFORE_NUMBER = set("no nos p pp ch v vv vol fig sec".split())
_BOUNDARY = re.compile(r"[.!?…]+[\"'”’)\]]*\s+")
_INITIALS = re.compile(r"(?:[A-Za-z]\.)+[A-Za-z]$|^[A-HJ-Z]$")
_CHAPTER = re.compile(
    r"^(?:chapter|part|book)\s+(?:\d+|[ivxlcdm]+|[a-z]+(?:-[a-z]+)?)\b[^\n]{0,80}$"
    r"|^(?:prologue|epilogue)$", re.I)


def clean(text: str) -> str:
    text = text.translate(_INVISIBLE)
    for k, v in _LIGATURES.items():
        text = text.replace(k, v)
    return re.sub(r"\s+", " ", text).strip()


def printed(text: str) -> int:
    """How many characters there are, without the spaces."""
    return sum(not c.isspace() for c in text)


def place(parts: list[str], marks) -> list[tuple[int, int, int, str]]:
    """Moves marks counted in printed characters of a paragraph into its sentences: (sentence, start, end, kind)."""
    if not marks:
        return []
    where = [(n, i) for n, s in enumerate(parts) for i, c in enumerate(s) if not c.isspace()]
    out = []
    for start, end, kind in marks:
        if kind != "i":
            if start < len(where):
                out.append((*where[start], where[start][1], kind))
            continue
        spots = where[start:end]
        for n in sorted({n for n, _ in spots}):
            here = [i for m, i in spots if m == n]
            out.append((n, here[0], here[-1] + 1, kind))
    return out


def paragraphs(raw: str) -> list[str]:
    raw = raw.replace("\r\n", "\n").replace("\r", "\n").strip()
    if re.search(r"\n\s*\n", raw):
        # Blank lines separate paragraphs, so single newlines are line wraps.
        parts = re.split(r"\n\s*\n", raw)
    else:
        parts = raw.split("\n")
    return [p for p in (clean(x) for x in parts) if p]


def plain_chapters(raw: str) -> list[tuple[str, list[str]]]:
    return split_chapters(paragraphs(raw))


def split_chapters(paras, skip=lambda p: False) -> list[tuple[str, list[str]]]:
    """Starts a chapter at each line like "Chapter 4", except those that `skip` says are something else."""
    chapters: list[tuple[str, list[str]]] = [("Start", [])]
    for p in paras:
        if _CHAPTER.match(p) and not skip(p):
            chapters.append((p, [p]))
        else:
            chapters[-1][1].append(p)
    return [c for c in chapters if c[1]]


def _is_boundary(before: str, after: str) -> bool:
    first = re.search(r"\w", after)
    if first and first.group().islower():
        return False
    if before.endswith("."):
        words = before[:-1].split()
        word = words[-1].lstrip("\"'“‘([") if words else ""
        if word.lower() in _ABBREV or _INITIALS.search(word):
            return False
        if word.lower() in _ABBREV_BEFORE_NUMBER and first and first.group().isdigit():
            return False
    return True


def _split_long(s: str) -> list[str]:
    out = []
    while len(s) > MAX_LEN:
        window = s[:MAX_LEN]
        cuts = [m.end() for m in re.finditer(r"[;:,—–]\s*", window) if m.end() > MAX_LEN // 3]
        cut = cuts[-1] if cuts else window.rfind(" ")
        if cut <= 0:
            cut = MAX_LEN
        out.append(s[:cut].strip())
        s = s[cut:].strip()
    return out + ([s] if s else [])


def sentences(paragraph: str) -> list[str]:
    pieces, start = [], 0
    for m in _BOUNDARY.finditer(paragraph):
        if _is_boundary(paragraph[start:m.end()].rstrip(), paragraph[m.end():]):
            pieces.append(paragraph[start:m.end()].strip())
            start = m.end()
    if paragraph[start:].strip():
        pieces.append(paragraph[start:].strip())

    # Very short clips take as long to generate as to play, so join them up.
    merged: list[str] = []
    for p in pieces:
        if merged and min(len(p), len(merged[-1])) < MIN_LEN \
                and len(p) + len(merged[-1]) < MAX_LEN:
            merged[-1] += " " + p
        else:
            merged.append(p)
    return [x for m in merged for x in _split_long(m)]


_MONEY = re.compile(r"([$£€])(\d[\d,]*)(?:\.(\d+))?(?:\s+(hundred|thousand|million|billion|trillion)\b)?", re.I)
_UNITS = {"$": ("dollar", "cent"), "£": ("pound", "p"), "€": ("euro", "cent")}


def _money(m) -> str:
    symbol, whole, part, scale = m.groups()
    unit, small = _UNITS[symbol]
    if scale:
        return f"{whole}{'.' + part if part else ''} {scale} {unit}s"
    out = f"{whole} {unit}{'' if whole == '1' else 's'}"
    if part and len(part) == 2 and int(part):
        cents = int(part)
        name = small if cents == 1 or small == "p" else small + "s"
        out = f"{cents} {name}" if whole == "0" else f"{out} and {cents} {name}"
    elif part and len(part) != 2:
        out = f"{whole}.{part} {unit}s"
    return out


def _colon(m) -> str:
    """Clock times and chapter:verse references: 3:16-18, 10:05, 7:00."""
    first, second, last = m.groups()
    if second == "00":
        return first
    second = "oh " + second[1] if len(second) == 2 and second[0] == "0" else second
    return f"{first} {second}" + (f" to {last}" if last else "")


# The voice makes up sounds for these. It says others, such as & % + = and the degree sign, correctly.
_SYMBOLS = {"©": "copyright", "℗": "copyright", "§": "section", "¶": "paragraph"}
_SITE = re.compile(r"(?<![\w.-])(?:https?://)?(?:www\.)?([\w-]+(?:\.[\w-]+)*)\.(com|org|net|edu|gov|info|io|tv|co\.uk|org\.uk)\b(?:/[^\s)\]>”\"]*)?")


def _site(m) -> str:
    """desiringGod.org/about as "desiring God dot org"."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", f"{m[1]}.{m[2]}").replace(".", " dot ") \
        + (m[0][-1] if m[0][-1] in ".,;:!?" else "")


def _symbols(s: str) -> str:
    s = re.sub(r"\b(copyright)\s*[(]?[©℗][)]?|[©℗]\s*(copyright)\b", r"\1\2", s, flags=re.I)
    s = re.sub(r"§\s*§", " sections ", s)
    s = re.sub(r"¶\s*¶", " paragraphs ", s)
    s = "".join(f" {_SYMBOLS[c]} " if c in _SYMBOLS else c for c in s)
    # Other pictures and marks, such as emoji and trademark signs, are only for looking at.
    return re.sub(r"\s*(\S)(?=(.?))", lambda m: m[0] if not _is_picture(m[1]) else "" if not m[2].isalnum() else " ", s, flags=re.S)


def _is_picture(c: str) -> bool:
    return c in "†‡•\u200d\ufe0f" or c != "°" and unicodedata.category(c) == "So" or "\U0001f3fb" <= c <= "\U0001f3ff"


def is_symbol(word: str) -> bool:
    """Whether a word is only signs such as © or &, and not letters, numbers or ordinary punctuation."""
    return bool(word) and all(unicodedata.category(c)[0] == "S" or c in "§¶&@%#*†‡•" for c in word if not c.isspace())


def spoken(s: str, entries: list[dict]) -> str:
    """What the voice reads, with the listed pronunciations. Those for symbols come first, before symbols are tidied away."""
    for e in entries:
        if is_symbol(e["word"]):
            s = s.replace(e["word"], f" {e['say']} ")
    return pronounce(for_speech(s), [e for e in entries if not is_symbol(e["word"])])


def for_speech(s: str) -> str:
    """What the voice reads. Empty means there is nothing to say (e.g. '* * *')."""
    s = re.sub(r"([\w.+-]+)@(?=[\w-]+\.\w)", r"\1 at ", s)
    s = _SITE.sub(_site, s)
    s = re.sub(r"https?://(?:www\.)?([^\s/]+)\S*", r"\1", s)
    s = _symbols(s)
    s = re.sub(r"\[\d+\]", "", s)
    s = re.sub(r"[*_#~`|]+", "", s)
    s = _MONEY.sub(_money, s)
    s = re.sub(r"(?<![\d:])(\d{1,3}):(\d{1,3})(?:[-–](\d{1,3}))?(?![\d:])", _colon, s)
    s = re.sub(r"\s+", " ", s).strip()
    return s if re.search(r"\w", s) else ""


def pronounce(s: str, entries: list[dict]) -> str:
    """Swap listed words for how they should be said.

    `say` is a plain respelling ("pass-KAL") or phonetic symbols between slashes.
    Phonetic ones become \u27e6...\u27e7 for the engine to use as they are.
    """
    if not entries:
        return s
    says = {e["word"].lower(): e["say"] for e in entries}
    words = "|".join(re.escape(w) for w in sorted(says, key=len, reverse=True))

    def swap(m):
        say, possessive = says[m.group(1).lower()], m.group(2)
        if len(say) > 2 and say[0] == say[-1] == "/":
            ending = ""
            if possessive:
                ending = "\u026az" if say[-2] in "sz\u0283\u0292" else "s" if say[-2] in "ptkf\u03b8" else "z"
            return f"\u27e6{say[1:-1]}{ending}\u27e7"
        return say + (possessive or "")

    return re.sub(rf"(?<!\w)({words})(['\u2019]s)?(?!\w)", swap, s, flags=re.I)
