"""Small EPUB reader. Avoids EbookLib, whose AGPL license would affect a public release."""
import io
import posixpath
import re
import zipfile
from collections import Counter
from typing import NamedTuple
from urllib.parse import unquote

from lxml import etree, html

from .css import Look, Looks
from .text import clean, printed

MAX_UNPACKED = 200 * 1024 * 1024
_SKIP = {"script", "style", "svg", "math", "head", "rt", "rp", "nav", "template"}
_BLOCK = set("p div h1 h2 h3 h4 h5 h6 li ul ol blockquote section article aside header "
             "footer table tr td th dl dt dd pre figure figcaption hr body main".split())
_QUOTE_NAME = re.compile(r"quot|extract|epigraph|poem|poetry|stanza|\bbq|\bext\b")
_LISTED = re.compile(r"\b(?:toc|contents|index|lof|lot)|note|\bnt|biblio|caption|credit|copyright")
_HEADING_NAME = re.compile(r"head|title|\b(?:h[1-6]|[abc]h|c[tn])\b")
_FIXED = {"li", "table", "dl", "pre", "figure", "figcaption"}
_FONT_ENCRYPTION = {"http://www.idpf.org/2008/embedding", "http://ns.adobe.com/pdf/enc#RC"}


class EpubError(ValueError):
    """Message is shown to the user."""


class _Book:
    def __init__(self, data: bytes):
        try:
            self.zip = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise EpubError("This file isn't a valid EPUB.")
        self.budget = MAX_UNPACKED

    def read(self, name: str) -> bytes:
        try:
            info = self.zip.getinfo(name)
        except KeyError:
            raise EpubError(f"The EPUB is missing a file it refers to: {name}")
        self.budget -= info.file_size
        if self.budget < 0:
            raise EpubError("This EPUB is too large to open.")
        return self.zip.read(info)

    def xml(self, name: str):
        parser = etree.XMLParser(resolve_entities=False, no_network=True, recover=True)
        root = etree.fromstring(self.read(name), parser)
        if root is None:
            raise EpubError(f"Couldn't read part of the EPUB: {name}")
        return root


def _tag(el) -> str:
    return re.split("[}:]", el.tag)[-1].lower() if isinstance(el.tag, str) else ""


def _find(root, name):
    return [e for e in root.iter() if _tag(e) == name]


def _is_note_marker(el) -> bool:
    kind = " ".join(v for k, v in el.attrib.items() if k.endswith("type") or k == "role")
    if "noteref" in kind:
        return True
    text = "".join(el.itertext()).strip()
    return _tag(el) == "sup" and bool(_find(el, "a")) and bool(re.fullmatch(r"[\[(]?[\d*†‡]+[\])]?", text))


def _style(tag, outer) -> str:
    """How a block should look. Anything inside a heading or quotation looks like it."""
    if tag == "h1":
        return "title"
    if re.fullmatch("h[2-6]", tag):
        return "heading"
    return "quote" if tag == "blockquote" else outer


class _Block(NamedTuple):
    tag: str
    text: str
    style: str
    marks: list
    look: Look
    names: str = ""  # its classes and types, and those of what it's directly inside
    loose: bool = True  # not part of a list, table or the like, which are indented for other reasons


def _marks(pieces) -> list[tuple[int, int, str]]:
    """Italics ("i") and line breaks ("br", or "gap" for more than one) in a block of text.

    Places are counted in printed characters, since the spacing changes as the text is cleaned up.
    """
    marks, at = [], 0
    for text, look in pieces:
        if text is None:
            if marks and marks[-1][0] == at and marks[-1][2] != "i":
                marks[-1] = (at, at, "gap")
            elif at:
                marks.append((at, at, "br"))
            continue
        end = at + printed(clean(text))
        if look.italic and end > at:
            if marks and marks[-1][1:] == (at, "i"):
                marks[-1] = (marks[-1][0], end, "i")
            else:
                marks.append((at, end, "i"))
        at = end
    return [m for m in marks if m[2] == "i" or m[0] < at]


def _overall(pieces, look) -> Look:
    """How a block looks: the size of most of its letters, and bold only if all of them are."""
    sizes, bold = Counter(), True
    for text, own in pieces:
        letters = sum(c.isalnum() for c in text or "")
        if letters:
            sizes[own.size] += letters
            bold = bold and own.bold
    return look._replace(size=sizes.most_common(1)[0][0], bold=bold) if sizes else look


def _names(el) -> str:
    return " ".join(v for k, v in el.attrib.items() if k == "class" or k.endswith("type") or k == "role").lower()


def _blocks(body, looks) -> list[_Block]:
    """Each block of text, in reading order."""
    out, buf = [], []  # buf has (text, look), with None as the text for a line break

    def flush(at):
        tag, style, look, names, loose = at
        text = clean("".join(" " if t is None else t for t, _ in buf))
        if text:
            out.append(_Block(tag, text, style, _marks(buf), _overall(buf, look), names, loose))
        buf.clear()

    def walk(el, at, look):
        """`at` is the block that the element is in: tag, style, look, names and whether it's loose."""
        tag = _tag(el)
        if tag and tag not in _SKIP and not _is_note_marker(el):
            is_block = tag in _BLOCK
            own = looks.of(el, look, is_block)
            inner = at
            if is_block:
                flush(at)
                names = " ".join([at[3].split("|")[-1], "|", _names(el)])
                inner = (tag, _style(tag, at[1]), own, names, at[4] and tag not in _FIXED)
            if tag == "br":
                buf.append((None, own))
            buf.append((el.text or "", own))
            for child in el:
                walk(child, inner, own)
            if is_block:
                flush(inner)
        buf.append((el.tail or "", look))

    start = ("body", "", Look(), "", True)
    walk(body, start, Look())
    flush(start)
    return out


def _is_heading(b, usual) -> bool:
    if len(b.text) > 120 or not b.loose or _LISTED.search(b.names) or re.search(r"[,;:]$|^[—–•(]|\.{4}|(?:\. ){3}|\.\. ?\d+$", b.text):
        return False
    big, bold = b.look.size / usual.size, b.look.bold and not usual.bold
    named = _HEADING_NAME.search(b.names.split("|")[-1])
    if not re.search(r"[^\W\d_]", b.text):  # a number: of a chapter if it's large, but otherwise of a page
        return big >= 1.3 and bool(re.search(r"\d", b.text))
    if big < 1.15 and not bold:
        return bool(named) and b.text[-1] != "."
    # A sentence is more likely to be there for emphasis.
    return bool(named) or bold and big >= 1.3 or not (b.text[0].islower() or re.search(r"[a-z)][.”\"]$", b.text))


def _is_quote(b, usual) -> bool:
    if not b.loose or _LISTED.search(b.names) or b.look.size > usual.size * 1.1:
        return False
    if _QUOTE_NAME.search(b.names):
        return True
    if b.look.align in ("center", "right") or b.look.indent <= -.5 or re.match(r"[•■▪●*]|\[?\d+[.\])]?(?: |$)", b.text):
        return False
    left, right = b.look.left - usual.left, b.look.right - usual.right
    return left >= 1.5 or left >= 1 and (right >= .5 or b.look.size < usual.size * .97)


def _styles(pages) -> list[str]:
    """The style of each block of text, including those that only look like a heading or quotation.

    Many books don't label them, so they're compared with how most of the book's text looks. If too much
    of the book would match, that's just how the book looks, and those blocks stay plain.
    """
    blocks = [b for page, _ in pages for b in page]
    looks = Counter()
    for b in blocks:
        if not b.style:
            looks[b.look._replace(italic=False, align="", indent=0)] += len(b.text)
    if not looks:
        return [b.style for b in blocks]
    usual = looks.most_common(1)[0][0]
    styles = []
    for page, listed in pages:
        opening = listed  # nothing but headings so far, in a file that starts a chapter
        for b in page:
            style = b.style
            if not style and _is_heading(b, usual):
                style = "found title" if opening and b.look.size >= usual.size * 1.3 else "found heading"
            elif not style and _is_quote(b, usual):
                style = "found quote"
            opening = opening and ("title" in style or "heading" in style)
            styles.append(style)
    total = sum(len(b.text) for b in blocks)
    found = Counter()
    for b, style in zip(blocks, styles):
        found[style.split()[-1] if style.startswith("found") else ""] += len(b.text)
    keep = {"title": True, "heading": found["heading"] < total * .06, "quote": found["quote"] < total * .25}
    return [("" if not keep[s.split()[1]] else s.split()[1]) if s.startswith("found") else s for s in styles]


def _toc(book, opf_dir, manifest, spine) -> dict[str, str]:
    """File path -> chapter title. A missing or broken contents list is not fatal."""
    titles: dict[str, str] = {}

    def add(base, href, label):
        path = _resolve(posixpath.dirname(base), href)
        if clean(label):
            titles.setdefault(path, clean(label))

    try:
        for item in manifest.values():
            if "nav" in item["props"].split():
                for a in _find(book.xml(item["path"]), "a"):
                    if a.get("href"):
                        add(item["path"], a.get("href"), "".join(a.itertext()))
        ncx = manifest.get(spine.get("toc", ""))
        if ncx and not titles:
            for point in _find(book.xml(ncx["path"]), "navpoint"):
                label = next((c for c in point if _tag(c) == "navlabel"), None)
                content = next((c for c in point if _tag(c) == "content"), None)
                if label is not None and content is not None:
                    add(ncx["path"], content.get("src", ""), "".join(label.itertext()))
    except (EpubError, etree.XMLSyntaxError):
        pass
    return titles


def _sheets(book, page, path, seen) -> list[str]:
    """The style sheets a page uses. `seen` keeps the ones already read. A missing one is not fatal."""
    out = []
    for el in page.iter("link", "style"):
        if el.tag == "style":
            out.append(el.text or "")
        elif "stylesheet" in el.get("rel", "").lower().split() and el.get("href"):
            name = _resolve(posixpath.dirname(path), el.get("href"))
            if name not in seen:
                try:
                    seen[name] = book.read(name).decode("utf-8-sig", "replace")
                except EpubError:
                    seen[name] = ""
            out.append(seen[name])
    return out


def _resolve(base, href):
    return posixpath.normpath(posixpath.join(base, unquote(href.split("#")[0])))


def _check_drm(book):
    if "META-INF/encryption.xml" not in book.zip.namelist():
        return
    for m in _find(book.xml("META-INF/encryption.xml"), "encryptionmethod"):
        parent = m.getparent()
        if parent is not None and _tag(parent) == "encrypteddata" \
                and m.get("Algorithm") not in _FONT_ENCRYPTION:
            raise EpubError("This EPUB is copy-protected (DRM), so its text can't be read.")


def parse(data: bytes) -> dict:
    try:
        return _parse(data)
    except (etree.XMLSyntaxError, zipfile.BadZipFile, RuntimeError, NotImplementedError):
        raise EpubError("This EPUB is damaged and couldn't be read.")


def _parse(data: bytes) -> dict:
    book = _Book(data)
    _check_drm(book)
    roots = _find(book.xml("META-INF/container.xml"), "rootfile")
    if not roots:
        raise EpubError("This file isn't a valid EPUB.")
    opf_path = roots[0].get("full-path", "")
    opf, opf_dir = book.xml(opf_path), posixpath.dirname(opf_path)

    def meta(name):
        return next((clean("".join(e.itertext())) for e in _find(opf, name)), "")

    manifest = {i.get("id"): {"path": _resolve(opf_dir, i.get("href", "")),
                              "props": i.get("properties", "")}
                for i in _find(opf, "item")}
    spines = _find(opf, "spine")
    if not spines:
        raise EpubError("This EPUB has no reading order, so it can't be opened.")
    toc = _toc(book, opf_dir, manifest, spines[0])

    chapters: list[tuple[str, list[str]]] = []
    pages: list[tuple[list[_Block], bool]] = []  # the text of each file, and whether the contents list names it
    seen: dict[str, str] = {}
    rules: dict[tuple, Looks] = {}
    for ref in _find(spines[0], "itemref"):
        item = manifest.get(ref.get("idref"))
        if not item or ref.get("linear") == "no" or "nav" in item["props"].split():
            continue
        raw = book.read(item["path"])
        if not raw.strip():
            continue
        # EPUB text is UTF-8 unless the XML declaration names something else.
        m = re.match(rb"\s*(?:\xef\xbb\xbf)?<\?xml[^>]*encoding=[\"']([\w-]+)", raw)
        try:
            text = raw.decode(m.group(1).decode() if m else "utf-8-sig", "replace")
        except LookupError:
            text = raw.decode("utf-8", "replace")
        text = re.sub(r"^\s*\ufeff?\s*<\?xml[^>]*\?>", "", text)
        # The HTML parser would read XHTML's <title/> as an unclosed tag.
        text = re.sub(r"<(title|script|style|a|p|div|span|i|b|em)(\s[^<>]*)?/>", r"<\1\2></\1>", text)
        page = html.document_fromstring(text)
        body = page.find("body")
        if body is None:
            continue
        sheets = tuple(_sheets(book, page, item["path"], seen))
        if sheets not in rules:
            rules[sheets] = Looks(sheets)
        blocks = _blocks(body, rules[sheets])
        if not blocks:
            continue
        heading = next((b.text for b in blocks if b.tag in ("h1", "h2", "h3")), "")
        title = toc.get(item["path"]) or heading
        paras = [b.text for b in blocks]
        pages.append((blocks, item["path"] in toc))
        if title or not chapters:
            chapters.append((title or "Start", paras))
        else:
            # An untitled file continues the chapter before it.
            chapters[-1][1].extend(paras)
    if not chapters:
        raise EpubError("No readable text was found in this EPUB. It may contain only images.")
    return {"title": meta("title") or "Untitled", "author": meta("creator"), "chapters": chapters,
            "styles": _styles(pages), "marks": [b.marks for blocks, _ in pages for b in blocks]}
