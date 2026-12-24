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


_STATES = dict(p.split("=") for p in """AL=Alabama AK=Alaska AZ=Arizona AR=Arkansas CA=California CO=Colorado CT=Connecticut
DE=Delaware DC=D_C FL=Florida GA=Georgia HI=Hawaii ID=Idaho IL=Illinois IN=Indiana IA=Iowa KS=Kansas KY=Kentucky LA=Louisiana
ME=Maine MD=Maryland MA=Massachusetts MI=Michigan MN=Minnesota MS=Mississippi MO=Missouri MT=Montana NE=Nebraska NV=Nevada
NH=New_Hampshire NJ=New_Jersey NM=New_Mexico NY=New_York NC=North_Carolina ND=North_Dakota OH=Ohio OK=Oklahoma OR=Oregon
PA=Pennsylvania PR=Puerto_Rico RI=Rhode_Island SC=South_Carolina SD=South_Dakota TN=Tennessee TX=Texas UT=Utah VT=Vermont
VA=Virginia WA=Washington WV=West_Virginia WI=Wisconsin WY=Wyoming
Ala.=Alabama Ariz.=Arizona Ark.=Arkansas Calif.=California Colo.=Colorado Conn.=Connecticut Del.=Delaware Fla.=Florida
Ga.=Georgia Ill.=Illinois Ind.=Indiana Kan.=Kansas Ky.=Kentucky Mass.=Massachusetts Md.=Maryland Mich.=Michigan
Minn.=Minnesota Miss.=Mississippi Mo.=Missouri Mont.=Montana Neb.=Nebraska Nev.=Nevada Okla.=Oklahoma Ore.=Oregon
Pa.=Pennsylvania Tenn.=Tennessee Tex.=Texas Va.=Virginia Vt.=Vermont Wash.=Washington Wis.=Wisconsin Wyo.=Wyoming
N.C.=North_Carolina N.D.=North_Dakota N.H.=New_Hampshire N.J.=New_Jersey N.M.=New_Mexico N.Y.=New_York R.I.=Rhode_Island
S.C.=South_Carolina S.D.=South_Dakota W.Va.=West_Virginia D.C.=D_C""".split())
# These are often something else after a comma: a degree (Jane Roe, MD), a Bible text (the MT), or a word (Yes, Pa.).
# Without a ZIP code they need one of these cities in front, or a colon after, as in "Peabody, MA: Hendrickson".
_CITIES = {"MA": "Boston|Cambridge|Springfield|Worcester|Peabody|Salem|Amherst|Northampton|Lowell|Plymouth|South Hamilton",
           "MD": "Baltimore|Bethesda|Rockville|Annapolis|Frederick|Silver Spring|Lanham|College Park|Gaithersburg",
           "PA": "Philadelphia|Pittsburgh|Harrisburg|Carlisle|Lancaster|Gettysburg|Scranton|Allentown|Bethlehem|Erie|Hershey|Glenside",
           "MS": "Jackson|Biloxi|Gulfport|Hattiesburg|Tupelo|Oxford|Vicksburg|Natchez",
           "MO": "St. Louis|Saint Louis|Kansas City|Springfield|Columbia|Independence|Joplin|Jefferson City",
           "MT": "Billings|Missoula|Bozeman|Helena|Kalispell|Great Falls|Butte",
           "LA": "New Orleans|Baton Rouge|Shreveport|Lafayette|Lake Charles|Monroe",
           "OK": "Oklahoma City|Tulsa|Norman|Stillwater|Edmond|Lawton|Broken Arrow",
           "PR": "San Juan|Ponce|Bayamon",
           "HI": "Honolulu|Hilo|Kailua|Kahului|Lihue|Waikiki",
           "TX": "Dallas|Houston|Austin|San Antonio|Fort Worth|El Paso|Waco|Lubbock|Plano|Tyler"}
_SOMETIMES = {**{c: c for c in ("MA", "MD", "PA", "MS", "MT", "LA", "OK", "HI", "PR")},
              "Mass.": "MA", "Md.": "MD", "Pa.": "PA", "Miss.": "MS", "Mo.": "MO", "Tex.": "TX"}
# After a comma, only when punctuation or nothing follows: these are words, initials (CT Studd) or directions (NE of Egypt) too.
_WORDS = {"IN", "OR", "ME", "OH", "ID", "CT", "NE"}
_PLAIN = "MN|WI|NJ|NY|TX|TN|KY|KS|FL|NC|WV|WY|NV|AZ|CA"  # hardly ever anything else, so "in MN" is enough
_STATE = "|".join(re.escape(k) for k in sorted(_STATES, key=len, reverse=True))
_WITH_ZIP = re.compile(rf"(?<=[\w.,] )({_STATE}),? (\d{{5}})(?:[-–](\d{{4}}))?(?![\w-]|[.,]\d)")
_AFTER_CITY = re.compile(rf"((?:[A-Z][\w.'’-]* ){{0,2}}[A-Z][\w'’-]*[a-z][\w'’-]*), ({_STATE})(?!\w|[’'-]\w)(?=(\W*)(\w?))")
_AFTER_IN = re.compile(rf"(?<=[a-z] )((?:in|from|to|near|across|throughout|outside|of) )({_PLAIN})(?![\w.-])")
_DIGITS = "oh one two three four five six seven eight nine".split()


def _states(s: str) -> str:
    """State abbreviations as names, only where they're clearly states: "Minneapolis, MN 55402"."""
    name = lambda code: _STATES[code].replace("_", " ")

    def with_zip(m):
        return f"{name(m[1])}, " + ", ".join(" ".join(_DIGITS[int(d)] for d in part) for part in m.groups()[1:] if part)

    def after_city(m):
        city, code, gap, following = m.groups()
        if code in _SOMETIMES:
            if not gap.startswith(":") and not re.search(rf"\b(?:{_CITIES[_SOMETIMES[code]]})$", city):
                return m[0]
        elif code in _WORDS and following and not re.match(r"[:;,.)]", gap):
            return m[0]
        elif code == "NE" and re.search(r"\b(?:Street|Avenue|Road|Drive|Boulevard|Lane|Place|Court|Way|Parkway|Highway|Circle|St|Ave|Rd|Dr|Blvd)$", city):
            return m[0]  # the northeast part of town
        # The period of "Minn." is also the end of the sentence when nothing follows.
        end = "" if not code.endswith(".") or gap.strip() else "." if not following else "," if following.isupper() else ""
        return f"{city}, {name(code)}{end}"

    s = _WITH_ZIP.sub(with_zip, s)
    s = _AFTER_CITY.sub(after_city, s)
    return _AFTER_IN.sub(lambda m: m[1] + name(m[2]), s)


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


# A dash that breaks off a thought: an em dash, two hyphens, or a short dash with spaces. Not the ones in 12–15 or 1910—1915.
_DASH = re.compile(r"(?<=[\w.,;:!?…\"'”’)\]])(?<!\d)\s*(?:—+|(?<!-)--(?!-))\s*(?=[\w\"'“‘(\[$£€])|(?<=\d)\s*—\s*(?=[^\W\d]|[\"'“‘(])|(?<=\S)\s+[–—]\s+(?=[\w\"'“‘(\[$£€])")


def _dash(m) -> str:
    """Written so that the voice makes the most of it. Speech then makes sure the pause is long enough."""
    return " — " if m.string[m.start() - 1] in ".,;:!?…”\"" else ", — "


_LABEL = re.compile(r"(?:(?:chapter|part|book|section|week|day|lesson|appendix|unit|step|session)\s+)?(?:\d{1,3}|[ivxl]+|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)", re.I)
_UNFINISHED = re.compile(r"\b(?:a|an|the|of|to|in|on|at|by|for|from|with|and|or|but|is|are|was|be|his|her|our|your|my|their|its|not|who|that|this|you|we|as|can|do|does)$", re.I)


def _like_a_title(line: str) -> bool:
    """Not the first line of a sentence that carries on below."""
    words = re.findall(r"[^\W\d_][\w'’-]*", line)
    long = [w for w in words if len(w) >= 4]
    return bool(words) and not _UNFINISHED.search(line) and (len(words) <= 4 or sum(w[0].isupper() for w in long) >= 0.75 * len(long))


def subheads(s: str, marks) -> list[str]:
    """A sentence, split after each subhead that sits on a line of its own above the text it belongs to.

    In a poem, or a title on two lines, the lines are short, so there a break isn't taken for the end of a subhead.
    """
    breaks = [start for start, _, kind in marks if kind != "i" and 0 < start < len(s)]
    parts, begin = [], 0
    for at, after in zip(breaks, breaks[1:] + [len(s)]):
        line, below = s[begin:at].strip(), s[at:after].strip()
        long = re.findall(r"[^\W\d_][\w'’-]{3,}", line)
        if line.endswith(":") and len(line) <= 120 and re.match(r"\W*[A-Z0-9]", below) and long \
                and sum(w[0].isupper() for w in long) >= 0.75 * len(long):  # a title above its subtitle
            parts.append(line)
            begin = at
            continue
        if len(line) <= 80 and re.match(r"\W*[A-Z0-9]", line) and not re.search(r"[.!?…:;,—–-][\"'”’)\]]*$", line) \
                and re.match(r"\W*[A-Z0-9]", below) and (
                _LABEL.fullmatch(line) or _like_a_title(line) and (
                    len(below) >= 70 or len(breaks) == 1 and len(line.split()) <= 3
                    and re.search(r"[a-z].*[.!?]\W*$", below) and len(below.split()) >= 5)):
            parts.append(line)
            begin = at
    return parts + [s[begin:].strip()]


def spoken(s: str, entries: list[dict]) -> str:
    """What the voice reads, with the listed pronunciations. Those for symbols come first, before symbols are tidied away."""
    for e in entries:
        if is_symbol(e["word"]):
            s = s.replace(e["word"], f" {e['say']} ")
    return pronounce(for_speech(s), [e for e in entries if not is_symbol(e["word"])])


def for_speech(s: str) -> str:
    """What the voice reads. Empty means there is nothing to say (e.g. '* * *')."""
    s = _states(s)
    s = re.sub(r"([\w.+-]+)@(?=[\w-]+\.\w)", r"\1 at ", s)
    s = _SITE.sub(_site, s)
    s = re.sub(r"https?://(?:www\.)?([^\s/]+)\S*", r"\1", s)
    s = _symbols(s)
    s = re.sub(r"\[\d+\]", "", s)
    s = _DASH.sub(_dash, s)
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
