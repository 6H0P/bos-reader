"""Small EPUB reader. Avoids EbookLib, whose AGPL license would affect a public release."""
import io
import posixpath
import re
import zipfile
from urllib.parse import unquote

from lxml import etree, html

from .text import clean

MAX_UNPACKED = 200 * 1024 * 1024
_SKIP = {"script", "style", "svg", "math", "head", "rt", "rp", "nav", "template"}
_BLOCK = set("p div h1 h2 h3 h4 h5 h6 li ul ol blockquote section article aside header "
             "footer table tr td th dl dt dd pre figure figcaption hr body main".split())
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
    return etree.QName(el).localname.lower() if isinstance(el.tag, str) else ""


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


def _blocks(body) -> list[tuple[str, str, str]]:
    """(tag, text, style) for each block of text, in reading order."""
    out, buf = [], []

    def flush(tag, style):
        text = clean("".join(buf))
        buf.clear()
        if text:
            out.append((tag, text, style))

    def walk(el, block, style):
        tag = _tag(el)
        if tag and tag not in _SKIP and not _is_note_marker(el):
            is_block = tag in _BLOCK
            if is_block:
                flush(block, style)
            inner = tag if is_block else block
            looks = _style(tag, style) if is_block else style
            if tag == "br":
                buf.append(" ")
            buf.append(el.text or "")
            for child in el:
                walk(child, inner, looks)
            if is_block:
                flush(inner, looks)
        buf.append(el.tail or "")

    walk(body, "body", "")
    flush("body", "")
    return out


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
    styles: list[str] = []  # one for each paragraph, counted through the whole book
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
        body = html.document_fromstring(text).find("body")
        if body is None:
            continue
        blocks = _blocks(body)
        if not blocks:
            continue
        heading = next((t for tag, t, _ in blocks if tag in ("h1", "h2", "h3")), "")
        title = toc.get(item["path"]) or heading
        paras = [t for _, t, _ in blocks]
        styles.extend(s for _, _, s in blocks)
        if title or not chapters:
            chapters.append((title or "Start", paras))
        else:
            # An untitled file continues the chapter before it.
            chapters[-1][1].extend(paras)
    if not chapters:
        raise EpubError("No readable text was found in this EPUB. It may contain only images.")
    return {"title": meta("title") or "Untitled", "author": meta("creator"), "chapters": chapters, "styles": styles}
