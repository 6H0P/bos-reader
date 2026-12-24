import io
import pytest
from reportlab.lib.enums import TA_JUSTIFY
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.pdfencrypt import StandardEncryption
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfgen import canvas
from reportlab.platypus import BaseDocTemplate, Frame, PageBreak, PageTemplate, Paragraph
from app import pdf

WORDS = ("the old keeper climbed every evening to light the lamp and wrote down what he saw in a "
         "thick green book while the harbor below him went quiet and the boats came home one by one").split()

def prose(n, sentences=5):
    """Different, checkable text each time."""
    out = []
    for i in range(sentences):
        k = 8 + (n * 7 + i * 5) % 17
        start = (n * 3 + i) % 9
        out.append(" ".join([f"Item{n}x{i}"] + (WORDS * 2)[start:start + k]) + ".")
    return " ".join(out)

def book(paras, columns=1, header=True, outline=(), indent=0, space=0, align=TA_JUSTIFY, size=11, **kw):
    b = io.BytesIO()
    d = BaseDocTemplate(b, pagesize=LETTER, **kw)
    w, h = LETTER
    gap = 24
    cw = (w - 144 - gap * (columns - 1)) / columns
    def furniture(c, doc):
        if header:
            c.setFont("Times-Italic", 9)
            c.drawCentredString(w / 2, h - 40, "The Lamp Keeper" if doc.page % 2 else "A. Writer")
            c.drawCentredString(w / 2, 36, str(doc.page))
    d.addPageTemplates(PageTemplate(frames=[Frame(72 + i * (cw + gap), 60, cw, h - 130, 0, 0, 0, 0) for i in range(columns)], onPage=furniture))
    normal = ParagraphStyle("n", fontName="Times-Roman", fontSize=size, leading=size * 1.25, firstLineIndent=indent, spaceAfter=space, alignment=align)
    head = ParagraphStyle("h", fontName="Times-Bold", fontSize=18, leading=24, spaceAfter=12)
    class Heading(Paragraph):
        def draw(self):
            if outline:
                self.canv.bookmarkPage(self.text)
                self.canv.addOutlineEntry(self.text, self.text, 0)
            super().draw()
    d.build([PageBreak() if p is None else Heading(p[1:], head) if p[0] == "#" else Paragraph(p, normal) for p in paras])
    return b.getvalue()

@pytest.mark.parametrize("layout", [
    dict(indent=16), dict(space=9), dict(indent=16, columns=2), dict(space=9, columns=2),
    dict(indent=16, align=0), dict(space=9, align=0, columns=2), dict(indent=20, size=13)])
def test_paragraphs_come_back_whole(layout):
    paras = [prose(n) for n in range(40)]
    got = pdf.parse(book(paras, **layout), "x.pdf")
    assert [c[0] for c in got["chapters"]] == ["Start"]
    text = got["chapters"][0][1]
    assert " ".join(text) == " ".join(paras)  # every word once, in order, with no page numbers or headers
    # Where a paragraph ends exactly at the edge there's nothing to go by, so allow for a few.
    assert len(set(text) & set(paras)) >= 36

def test_chapters_from_bookmarks_and_from_headings():
    parts = [x for c in range(4) for x in (*([None] if c else []), f"#Chapter {c + 1}", *(prose(c * 10 + i) for i in range(8)))]
    for outline in (True, False):
        got = pdf.parse(book(parts, indent=16, outline=outline, title="The Lamp Keeper", author="Ann Writer"), "x.pdf")
        assert [c[0] for c in got["chapters"]] == [f"Chapter {n}" for n in (1, 2, 3, 4)]
        assert got["chapters"][2][1][0] == "Chapter 3" and got["chapters"][2][1][1] == prose(20)
        assert (got["title"], got["author"]) == ("The Lamp Keeper", "Ann Writer")

def page(draw, pages=1, **kw):
    b = io.BytesIO()
    c = canvas.Canvas(b, pagesize=LETTER, **kw)
    for n in range(pages):
        draw(c, n)
        c.showPage()
    c.save()
    return b.getvalue()

def rows(c, lines, y, size=11, x=72, font="Times-Roman"):
    c.setFont(font, size)
    for l in lines:
        c.drawString(x, y, l)
        y -= size * 1.25

def test_split_words_and_footnotes():
    def draw(c, n):
        if n == 0:
            rows(c, ["It was a well-known story in the village, and that after-", "noon the well-",
                     "known keeper told it again."], 700)
            c.setFont("Times-Roman", 11)
            c.drawString(72, 620, "He had heard it from his father")
            w = c.stringWidth("He had heard it from his father", "Times-Roman", 11)
            c.setFont("Times-Roman", 7); c.drawString(72 + w, 624.5, "1")
            c.setFont("Times-Roman", 11); c.drawString(72 + w + 4, 620, " in the winter of 1912, when the")
            rows(c, ["1 See the parish record."], 80, size=8)
        else:
            rows(c, ["snow lay deep and nobody could leave.", "Nobody minded at all."], 700)
    text = pdf.parse(page(draw, 2), "x.pdf")["chapters"][0][1]
    assert text[0] == "It was a well-known story in the village, and that afternoon the well-known keeper told it again."
    assert text[1:] == ["He had heard it from his father in the winter of 1912, when the snow lay deep and nobody could leave.",
                        "1 See the parish record.", "Nobody minded at all."]

def test_pdfs_that_cannot_be_read():
    with pytest.raises(pdf.PdfError, match="damaged"):
        pdf.parse(b"nope", "x.pdf")
    with pytest.raises(pdf.PdfError, match="pictures"):
        pdf.parse(page(lambda c, n: c.rect(50, 50, 300, 300, fill=1), 3), "x.pdf")
    words = lambda c, n: rows(c, ["Some words that anyone could read here."], 700)
    with pytest.raises(pdf.PdfError, match="password"):
        pdf.parse(page(words, encrypt=StandardEncryption("secret")), "x.pdf")
    # Only restricted, not locked.
    assert pdf.parse(page(words, encrypt=StandardEncryption("", ownerPassword="o")), "My_Notes.pdf")["title"] == "My Notes"
