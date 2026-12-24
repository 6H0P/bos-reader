"""Turn a PDF into flowing text.

A PDF only says where each piece of text sits on the page. This puts the paragraphs back together, and leaves
out what isn't meant to be read aloud: page numbers, headings repeated on every page, and footnote numbers.
Footnotes themselves are kept, after the paragraph they would otherwise interrupt.
"""
import ctypes
import re
import threading
from collections import Counter
from dataclasses import dataclass
from pathlib import PurePath
from statistics import median

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from .text import clean, split_chapters

_lock = threading.Lock()  # PDFium can only do one thing at a time
_HYPHENS = "\u0002\u00ad-\u2010\ufffe"
_ENDS = re.compile(r"[.!?…:;][\"'”’)\]]*$")
_PAGE_NUMBER = re.compile(r"[\W_]*(?:page\s+)?(?:\d{1,4}|[ivxlc]{1,7})(?:\s*(?:of|/)\s*\d{1,4})?[\W_]*", re.I)
_BULLET = re.compile(r"[•▪●■◦‣∙·*–—-]\s")
_NUMBERED = re.compile(r"\(?(?:\d{1,3}|[a-zA-Z]|[ivx]{1,5})[.)]\s")
_NOTE_START = re.compile(r"[\[(]?(?:\d{1,3}|[*†‡§])[\])]?[.\s]*\S")
_CONTENTS_LINE = re.compile(r"(?:\.\s?){3,}\s*\w{1,5}$")
_JUNK_TITLE = re.compile(r"^(?:microsoft \w+|untitled|document\d*$)|\.(?:docx?|pdf|indd|tex|dvi|qxd|rtf|pages|pptx?|txt|html?)$", re.I)


class PdfError(ValueError):
    """Message is shown to the user."""


@dataclass
class _Line:
    text: str
    page: int
    x0: float
    x1: float
    y: float       # baseline, counted up from the bottom of the page
    size: float
    left: float = 0    # edges of the column it's in
    right: float = 0
    block: int = 0


def parse(data: bytes, name: str) -> dict:
    with _lock:
        try:
            doc = pdfium.PdfDocument(data)
        except pdfium.PdfiumError as e:
            if "password" in str(e).lower():
                raise PdfError("This PDF needs a password. Save a copy without one, then open that.")
            raise PdfError("This PDF is damaged and couldn't be read.")
        try:
            pages = [_page_lines(doc, i) for i in range(len(doc))]
            marks = _bookmarks(doc)
            info = doc.get_metadata_dict()
        except pdfium.PdfiumError:
            raise PdfError("This PDF is damaged and couldn't be read.")
        finally:
            doc.close()
    text = "".join(line.text for page in pages for line in page)
    letters = sum(c.isalpha() for c in text)
    if letters < max(20, 15 * len(pages)):
        raise PdfError("This PDF is made of pictures of pages, so there's no text to read. "
                       "Run it through text recognition (OCR) first, then open that copy.")
    if sum(c == "\ufffd" or "\ue000" <= c <= "\uf8ff" for c in text) > 0.2 * len(text):
        raise PdfError("This PDF's text is stored in a way that can't be read, though it looks normal on screen.")

    paras = _paragraphs(pages)
    title = clean(info.get("Title", ""))
    if len(title) < 3 or _JUNK_TITLE.search(title):
        title = clean(PurePath(name).stem.replace("_", " ")) or "Untitled"
    author = clean(info.get("Author", ""))
    return {"title": title[:300], "author": author if " " in author else "", "chapters": _chapters(paras, marks)}


# ---------- reading the page ----------
def _page_lines(doc, number) -> list[_Line]:
    page = doc[number]
    tp = page.get_textpage()
    try:
        x, y = ctypes.c_double(), ctypes.c_double()
        box = raw.FS_RECTF()

        def origin(i):
            raw.FPDFText_GetCharOrigin(tp, i, x, y)
            return x.value, y.value

        def bounds(i):
            raw.FPDFText_GetLooseCharBox(tp, i, box)
            return box.left, box.right, box.top - box.bottom

        rows, row = [], []
        for i in range(raw.FPDFText_CountChars(tp)):
            code = raw.FPDFText_GetUnicode(tp, i)
            if code in (10, 13):
                if row:
                    rows.append(row)
                row = []
            elif code:
                row.append((i, chr(code) if not 0xD800 <= code < 0xE000 else "\ufffd"))
                if code == 2:  # a word split at the end of a line, which isn't marked as a new line
                    rows.append(row)
                    row = []
        if row:
            rows.append(row)

        lines, sideways = [], []
        for row in rows:
            solid = [i for i, c in row if not c.isspace() and not raw.FPDFText_IsGenerated(tp, i)]
            if not solid:
                continue
            size = median(bounds(i)[2] for i in {solid[0], solid[len(solid) // 2], solid[-1]})
            base = origin(solid[len(solid) // 2])[1]
            # A small raised number or symbol straight after a word points to a footnote.
            out = ""
            for i, c in row:
                if (c.isdigit() or c in "*†‡§") and re.search(r"[^\W\d]{3}$|[.,;:!?\"'”’)\]]$|\x00$", out.rstrip()) \
                        and bounds(i)[2] < 0.82 * size and origin(i)[1] > base + 0.12 * size:
                    out += "\x00"
                else:
                    out += c
            line = _Line(re.sub(r"\s*\x00[\x00,\s]*(?=\s|$)|\x00", "", out).strip(), number,
                         bounds(solid[0])[0], bounds(solid[-1])[1], base, size)
            if not line.text:
                continue
            turned = len(solid) > 1 and 0.4 < raw.FPDFText_GetCharAngle(tp, solid[0]) % 3.1416 < 2.7
            (sideways if turned else lines).append(line)
        return _join_rows(lines if len(lines) >= len(sideways) else sideways)
    finally:
        tp.close()
        page.close()


def _join_rows(lines):
    """Text on one row sometimes comes in pieces."""
    out = []
    for b in lines:
        a = out[-1] if out else None
        size = max(a.size, b.size) if a else 0
        if a and abs(a.y - b.y) < 0.5 * size and -0.3 * size < b.x0 - a.x1 < 3 * size:
            small = b.size < 0.82 * a.size and b.y > a.y + 0.12 * a.size and re.fullmatch(r"[\d*†‡§,]{1,4}", b.text)
            if not small:
                a.text += ("" if b.x0 - a.x1 < 0.12 * size else " ") + b.text
                if b.size > a.size:
                    a.size, a.y = b.size, b.y
            a.x1 = b.x1
        else:
            out.append(b)
    return out


def _bookmarks(doc) -> list[tuple[str, int]]:
    """(title, page) for each chapter in the PDF's own contents list."""
    found = []
    for mark in doc.get_toc(max_depth=3):
        dest = mark.get_dest()
        page = dest.get_index() if dest else None
        title = clean(mark.get_title() or "")
        if title and page is not None and page >= 0:
            found.append((mark.level, title, page))
    for level in range(3):  # the first level that divides the book, not one entry holding all the others
        marks = [(t, p) for lv, t, p in found if lv == level]
        if len(marks) > 1:
            return sorted(marks, key=lambda m: m[1])
    return []


# ---------- putting it back together ----------
def _drop_page_furniture(pages, body):
    """Removes page numbers and the headings and footers that repeat from page to page."""
    def key(line):
        return re.sub(r"^\W*(?:\d+|[ivxlc]+)\b|\b(?:\d+|[ivxlc]+)\W*$", "#", line.text.lower())

    # Word for word the same, in the same spot on several pages: furniture at any size.
    spots: dict = {}
    for n, lines in enumerate(pages):
        for l in lines:
            spots.setdefault((l.text, round(l.x0), round(l.y)), set()).add(n)
    fixed = {k for k, on in spots.items() if len(on) >= 3 and any(n + 1 in on for n in on)}
    for lines in pages:
        rows = sorted({round(l.y / 3) for l in lines})
        lines[:] = [l for l in lines if (l.text, round(l.x0), round(l.y)) not in fixed or round(l.y / 3) not in rows[:3] + rows[-3:]]

    edges, seen = [], {}
    for n, lines in enumerate(pages):
        rows = sorted({round(l.y / 3) for l in lines})
        edge = [(l, end) for l in lines if l.size <= 1.15 * body
                for end, near in (("top", rows[-2:]), ("bottom", rows[:2])) if round(l.y / 3) in near]
        edges.append(edge)
        for l, end in edge:
            seen.setdefault((key(l), end), set()).add(n)
    enough = 3 if len(pages) > 3 else 2
    for n, lines in enumerate(pages):
        outer = {min((round(l.y / 3) for l in lines), default=0), max((round(l.y / 3) for l in lines), default=0)}
        heights = sorted({l.y for l in lines})
        drop = set()
        for l, end in edges[n]:
            on = seen[key(l), end]
            others = [abs(y - l.y) for y in heights if abs(y - l.y) > 3]
            apart = round(l.y / 3) in outer and others and min(others) > 1.8 * l.size
            # Repeated nearby, not just "Chapter 4" at the top of a page now and then.
            if len(on) >= (2 if apart else enough) and any(m in on for m in (n - 2, n - 1, n + 1, n + 2)):
                drop.add(id(l))
            elif len(pages) > 1 and round(l.y / 3) in outer and _PAGE_NUMBER.fullmatch(l.text):
                drop.add(id(l))
        lines[:] = [l for l in lines if id(l) not in drop]


def _take_notes(lines, body):
    """Splits off the footnotes: smaller text that runs to the bottom of the page and starts with a mark."""
    low = sorted(lines, key=lambda l: l.y)
    count = 0
    while count < len(low) and low[count].size < 0.93 * body:
        count += 1
    notes = low[:count][::-1]
    while notes and not _NOTE_START.match(notes[0].text):
        notes.pop(0)
    if not notes or len(notes) == len(lines):
        return lines, []
    ids = {id(l) for l in notes}
    return [l for l in lines if id(l) not in ids], [l for l in lines if id(l) in ids]


def _set_columns(lines, start):
    """Finds the left and right edge of the column each line is in. Returns the next free block number."""
    blocks = []
    for l in lines:
        a = blocks[-1][-1] if blocks else None
        if a and l.y < a.y - 0.3 * min(a.size, l.size) and l.x0 < a.x1 and l.x1 > a.x0:
            blocks[-1].append(l)
        else:
            blocks.append([l])
    for n, block in enumerate(blocks):
        left = Counter(round(l.x0) for l in block).most_common(1)[0][0]
        right = max(l.x1 for l in block)
        for l in block:
            l.left, l.right, l.block = left, right, start + n
    return start + len(blocks)


def _paragraphs(pages) -> list[tuple[int, str]]:
    """(page it starts on, text) for each paragraph."""
    sizes = Counter()
    for lines in pages:
        for l in lines:
            sizes[round(l.size * 2) / 2] += len(l.text)
    body = sizes.most_common(1)[0][0]
    _drop_page_furniture(pages, body)

    main, notes, block = [], {}, 0
    for n, lines in enumerate(pages):
        lines, below = _take_notes(lines, body)
        block = _set_columns(lines, block)
        block = _set_columns(below, block)
        main.extend(lines)
        if below:
            notes[n] = below
    # A column with only a line or two doesn't show how wide it is, so go by the others.
    width = median([l.right - l.left for l in main if abs(l.size - body) < 1] or [0])
    rows = Counter(l.block for l in main)
    for l in main:
        if rows[l.block] < 4:
            l.right = max(l.right, l.left + width)
    gaps = [(a.y - b.y) / b.size for a, b in zip(main, main[1:]) if a.block == b.block and a.y - b.y < 3 * b.size]
    pitch = median(gaps or [1.2])
    words = Counter(re.findall(r"[^\W\d_]+(?:-[^\W\d_]+)*", " ".join(l.text for l in main).lower()))

    out = []

    def add(lines):
        groups = []
        for l in lines:
            if groups and not _breaks(groups[-1][-1], l, pitch):
                groups[-1].append(l)
            else:
                groups.append([l])
        return [(g[0].page, _join(g, words)) for g in groups]

    held = sorted(notes)
    current: list[_Line] = []
    for l in [*main, None]:
        if l is not None and current and not _breaks(current[-1], l, pitch):
            current.append(l)
            continue
        if current:
            out.append((current[0].page, _join(current, words)))
            while held and (l is None or held[0] < l.page):
                out.extend(add(notes[held.pop(0)]))
        current = [l]
    return [(p, t) for p, t in out if t]


def _breaks(a, b, pitch) -> bool:
    """Whether line b starts a new paragraph after line a."""
    if len(a.text) == 1 and a.text.isalpha() and a.size > 1.5 * b.size:
        return False  # a large first letter
    if not 0.88 < b.size / a.size < 1.14:
        return True
    ended, lower = bool(_ENDS.search(a.text)), b.text[:1].islower()
    if a.text[-1] in _HYPHENS[:-1] and lower:
        return False
    if _BULLET.match(b.text) or _CONTENTS_LINE.search(a.text):
        return True
    char = (b.x1 - b.x0) / max(1, len(b.text))
    room = a.right - a.x1
    short = room > (len(b.text.split()[0]) + 1.5) * char  # b's first word would have fit on line a
    very_short = room > 0.25 * (a.right - a.left)
    if _NUMBERED.match(b.text) and (ended or very_short):
        return True
    if a.block == b.block:
        if a.y - b.y > 1.4 * pitch * b.size:
            return True
        indented = b.x0 > b.left + 0.7 * b.size and b.x0 > a.x0 + 0.7 * b.size
        hanging = b.x0 < b.left - 0.7 * b.size and b.x0 < a.x0 - 0.7 * b.size
        if (indented or hanging) and (ended or short):
            return True
    elif ended and b.x0 > b.left + 0.7 * b.size:
        return True
    return short and ended or very_short and not lower


def _join(lines, words) -> str:
    out = lines[0].text
    for a, b in zip(lines, lines[1:]):
        if len(a.text) == 1 and a.size > 1.5 * b.size:
            out += b.text
        elif out[-1] in _HYPHENS and len(out) > 1 and out[-2].isalpha() and b.text[:1].isalpha():
            first = re.search(r"[^\W\d_]+$", out[:-1]).group().lower()
            second = re.match(r"[^\W\d_]+", b.text).group().lower()
            # "after-noon" is one word split at the end of a line, but "well-known" really has a hyphen.
            real = b.text[0].isupper() or words[f"{first}-{second}"] > 0 and words[f"{first}-{second}"] >= words[first + second]
            out = out[:-1] + ("-" if real else "") + b.text
        else:
            out += ("" if out[-1] in "—–/" or b.text[0] == "—" else " ") + b.text
    out = re.sub(r"[\x00-\x08\x0b-\x1f\ufffe]", "", re.sub(r"\x02", "-", out))
    return clean(re.sub(r"(?:\s?\.){4,}", " …", out))


def _chapters(paras, marks) -> list[tuple[str, list[str]]]:
    if not marks:
        return split_chapters([t for _, t in paras], skip=lambda t: "…" in t)

    def plain(s):
        return re.sub(r"\W+", "", s.lower())

    starts: dict[int, str] = {}
    at = 0
    for title, page in marks:
        first = next((i for i in range(at, len(paras)) if paras[i][0] >= page), None)
        if first is None:
            break
        want = plain(title)
        for i in range(first, len(paras)):
            if paras[i][0] > page:
                break
            have = plain(paras[i][1])
            if len(have) > 2 and (have in want or have.startswith(want)):
                first = i
                break
        starts.setdefault(first, title)
        at = first
    edges = sorted(starts)
    texts = [t for _, t in paras]
    out = [("Start", texts[:edges[0]])] if edges and edges[0] else []
    for i, j in zip(edges, [*edges[1:], len(texts)]):
        out.append((starts[i], texts[i:j]))
    return out or [("Start", texts)]
