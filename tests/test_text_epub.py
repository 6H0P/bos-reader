import io, zipfile
import pytest
from app import epub
from app.text import for_speech, is_symbol, paragraphs, place, plain_chapters, sentences, spoken

LONG = "This one is a long enough sentence to stand alone."

@pytest.mark.parametrize("text,count", [
    (f"{LONG} {LONG}", 2),
    ("I went to see Dr. Smith about the cough that would not leave me.", 1),
    ("The author J. R. R. Tolkien wrote for many years at his desk.", 1),
    ("“What on earth are you doing here?” he asked, stepping back in alarm.", 1),
    ("It cost 3.50 dollars, which was more than anyone had expected to pay.", 1),
    (f"She finally answered him and simply said no. {LONG}", 2),
])
def test_sentence_count(text, count):
    assert len(sentences(text)) == count

def test_nothing_is_lost_or_oversized():
    text = "word, " * 400 + "x" * 900 + " End. Yes. No. " + LONG
    parts = sentences(text)
    assert "".join("".join(parts).split()) == "".join(text.split())
    assert max(map(len, parts)) <= 300

def test_strong_language_is_untouched():
    s = "Well, damn it all to hell, you magnificent bastard, that fucking worked."
    assert sentences(s) == [s] and for_speech(s) == s

def test_paragraphs_and_chapters():
    assert paragraphs("a line\nwrapped here\n\nnext") == ["a line wrapped here", "next"]
    assert paragraphs("one\ntwo") == ["one", "two"]
    assert [c[0] for c in plain_chapters("hi\n\nChapter 1\n\nfoo\n\nChapter Two\n\nbar")] == ["Start", "Chapter 1", "Chapter Two"]
    assert plain_chapters(" \n ") == []

def test_spoken_cleanup():
    assert for_speech("* * *") == ""
    assert for_speech("See https://www.example.com/a/b?c now [12]") == "See example dot com now"

def make_epub(encryption=None, body=None):
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("META-INF/container.xml", '<container xmlns="urn:oasis:names:tc:opendocument:xmlns:container"><rootfiles><rootfile full-path="OPS/book.opf"/></rootfiles></container>')
        if encryption:
            z.writestr("META-INF/encryption.xml", f'<encryption><EncryptedData><EncryptionMethod Algorithm="{encryption}"/></EncryptedData></encryption>')
        z.writestr("OPS/book.opf", '<package xmlns="http://www.idpf.org/2007/opf" xmlns:dc="http://purl.org/dc/elements/1.1/"><metadata><dc:title>My Book</dc:title><dc:creator>A. Writer</dc:creator></metadata><manifest><item id="n" href="nav.xhtml" properties="nav"/><item id="a" href="text/one%20a.xhtml"/><item id="b" href="text/two.xhtml"/><item id="c" href="text/three.xhtml"/></manifest><spine><itemref idref="n"/><itemref idref="a"/><itemref idref="b"/><itemref idref="c"/></spine></package>')
        z.writestr("OPS/nav.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml"><body><nav><a href="text/one%20a.xhtml#x">First</a><a href="text/three.xhtml">Third</a></nav></body></html>')
        z.writestr("OPS/text/one a.xhtml", body or '<?xml version="1.0" encoding="utf-8"?><html xmlns="http://www.w3.org/1999/xhtml"><head><title/></head><body><h1>First</h1><div>Loose <i>café</i> text<p>Inside.<sup><a href="#n1">1</a></sup> After</p>tail</div></body></html>')
        z.writestr("OPS/text/two.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>Continued.</p></body></html>')
        z.writestr("OPS/text/three.xhtml", '<html xmlns="http://www.w3.org/1999/xhtml"><body><p>Line<br/>two</p></body></html>')
    return b.getvalue()

def test_epub():
    book = epub.parse(make_epub())
    assert (book["title"], book["author"]) == ("My Book", "A. Writer")
    assert book["chapters"] == [
        ("First", ["First", "Loose café text", "Inside. After", "tail", "Continued."]),
        ("Third", ["Line two"])]

def test_epub_styles():
    body = ("<html><body><h1>One</h1><p>Plain.</p><h2><div>Sub</div></h2><blockquote>Loose<p>Quoted.</p><p>More.</p></blockquote>"
            "after<div><h4>Small</h4>text</div></body></html>")
    book = epub.parse(make_epub(body=body))
    paras = [p for _, ps in book["chapters"] for p in ps]
    assert list(zip(paras, book["styles"], strict=True)) == [
        ("One", "title"), ("Plain.", ""), ("Sub", "heading"), ("Loose", "quote"), ("Quoted.", "quote"), ("More.", "quote"),
        ("after", ""), ("Small", "heading"), ("text", ""), ("Continued.", ""), ("Line two", "")]

def test_epub_unlabeled_styles():
    plain = "<p>" + LONG * 6 + "</p>"
    def styles(inner, css="", around=plain):
        book = epub.parse(make_epub(body=f"<html><head><style>{css}</style></head><body>{inner}{around * 3}</body></html>"))
        paras = [p for _, ps in book["chapters"] for p in ps]
        return [(p, s) for p, s in zip(paras, book["styles"], strict=True) if LONG not in p and p not in ("Continued.", "Line two")]
    css = (".big {font-size: 1.6em} .sub {font-weight: bold} .in {margin: 1em 2em} .left {margin-left: 10%} "
           ".c {text-align: center} .hang {margin-left: 3em; text-indent: -2em}")
    # A large heading that opens a chapter is its title. Later ones, and those that are only bold, are headings.
    assert styles('<p class="big">One</p><p><b>Sub</b></p>' + plain + '<p class="big">Two</p><p class="sub">Three</p>', css) == [
        ("One", "title"), ("Sub", "heading"), ("Two", "heading"), ("Three", "heading")]
    # Bold sentences, partly bold ones, page numbers and contents lists aren't headings.
    assert styles('<p class="sub">This matters a lot.</p><p><b>Note</b> well</p><p class="sub">187</p>'
                  '<div class="toc"><p class="sub">Part One</p></div><p class="sub">— A. Writer</p>', css) == [
        ("This matters a lot.", ""), ("Note well", ""), ("187", ""), ("Part One", ""), ("— A. Writer", "")]
    # Quotations are indented, or have a name that says so. Lists and centered text are indented for other reasons.
    assert styles('<p class="in">Both sides.</p><p class="left">One side.</p><p class="extract">Named.</p><div class="poem"><p>Verse</p></div>'
                  '<ul class="in"><li>Item.</li></ul><p class="in c">Middle.</p><p class="hang">Hanging.</p><p class="in">• Point.</p>', css) == [
        ("Both sides.", "quote"), ("One side.", "quote"), ("Named.", "quote"), ("Verse", "quote"),
        ("Item.", ""), ("Middle.", ""), ("Hanging.", ""), ("• Point.", "")]
    # What most of the book looks like is plain, whatever that is, and so is a style that's used too much.
    assert styles('<p class="in">Same.</p>', css, plain.replace("<p>", '<p class="in">')) == [("Same.", "")]
    assert styles('<p class="in">Odd.</p>', css, plain + plain.replace("<p>", '<p class="left">')) == [("Odd.", "")]

def test_epub_marks():
    def marks(inner, css=""):
        book = epub.parse(make_epub(body=f"<html><head><style>{css}</style></head><body>{inner}</body></html>"))
        out = []
        for (start, end, kind) in book["marks"][0]:
            letters = "".join(book["chapters"][0][1][0].split())
            out.append(letters[start:end] if kind == "i" else (kind, letters[start:start + 3]))
        return out
    assert marks("<p>The <i>Iliad</i> <em>now</em>, and  ﬁne <cite>ﬂow</cite>.</p>") == ["Iliadnow", "flow"]
    assert marks("<p><br/>One<br/>two<br/><br/> three<br/></p>") == [("br", "two"), ("gap", "thr")]
    assert marks("<p><i>One<br/>two</i></p>") == ["One", ("br", "two"), "two"]
    css = "/* x */ @import url(a.css); .it, p.q > b {font-style: italic} span.it.no {font-style:normal} em.plain{font: 1em serif}"
    assert marks('<p>a <span class="it">bcd <span class="it no">ef</span> gh</span> i</p>', css) == ["bcd", "gh"]
    assert marks('<p class="q">a <b>bc</b> <em class="plain">de</em></p>', css) == ["bc"]
    assert marks('<p>a <b>bc</b> <span style="font-style: oblique">de</span></p>', css) == ["de"]

def test_epub_prefixed_tags():
    body = "<html><body><p>Words.</p><svg:svg xmlns:svg='x'><svg:text>Hidden</svg:text></svg:svg></body></html>"
    assert epub.parse(make_epub(body=body))["chapters"][0][1][0] == "Words."

def test_place():
    parts = ["One two.", "Three 😀 four."]
    assert place(parts, [(3, 9, "i"), (7, 7, "br"), (12, 13, "i"), (99, 99, "br")]) == [
        (0, 4, 8, "i"), (1, 0, 2, "i"), (1, 0, 0, "br"), (1, 6, 7, "i")]
    assert place(parts, []) == []

def test_epub_failures():
    with pytest.raises(epub.EpubError, match="valid EPUB"):
        epub.parse(b"nope")
    with pytest.raises(epub.EpubError, match="DRM"):
        epub.parse(make_epub(encryption="http://www.w3.org/2001/04/xmlenc#aes128-cbc"))
    epub.parse(make_epub(encryption="http://www.idpf.org/2008/embedding"))

@pytest.mark.parametrize("text,spoken", [
    ("owes me $3.50.", "owes me 3 dollars and 50 cents."),
    ("$1 or $1,200", "1 dollar or 1,200 dollars"),
    ("$0.99, £2.50, $4.00", "99 cents, 2 pounds and 50 p, 4 dollars"),
    ("$3.5 million", "3.5 million dollars"),
    ("Genesis 3:16-18", "Genesis 3 16 to 18"),
    ("at 10:05 or 7:00 pm", "at 10 oh 5 or 7 pm"),
    ("a 1:02:33 run", "a 1:02:33 run"),
])
def test_money_and_colons(text, spoken):
    assert for_speech(text) == spoken

@pytest.mark.parametrize("text,said", [
    ("any copy: © Desiring God. Website: desiringGod.org", "any copy: copyright Desiring God. Website: desiring God dot org"),
    ("Copyright © 2014, ©2015", "Copyright 2014, copyright 2015"),
    ("© Copyright 2014", "Copyright 2014"),
    ("see § 12 and §§ 4–5", "see section 12 and sections 4–5"),
    ("A Coke®, Kleenex™ and more.", "A Coke, Kleenex and more."),
    ("She smiled 😀 and left 👍🏽.", "She smiled and left."),
    ("It ends.† Then • this", "It ends. Then this"),
    ("Go to www.crossway.org/books/a-b. Then", "Go to crossway dot org. Then"),
    ("(https://a.example.co.uk/x)", "(a dot example dot co dot uk)"),
    ("Write to jo.b@example.com today", "Write to jo.b at example dot com today"),
    # These were fine already, so they and their saved audio stay the same.
    ("72° & 40% of 2 + 2 = 4 × ½ . . . then", "72° & 40% of 2 + 2 = 4 × ½ . . . then"),
])
def test_symbols_and_sites(text, said):
    assert for_speech(text) == said

@pytest.mark.parametrize("text, said", [
    ("Minneapolis, MN 55402", "Minneapolis, Minnesota, five five four oh two"),
    ("Post Office Box 2901 Minneapolis MN 55402-2901.", "Post Office Box 2901 Minneapolis Minnesota, five five four oh two, two nine oh one."),
    ("He lives in Duluth, MN.", "He lives in Duluth, Minnesota."),
    ("Wheaton, IL: Crossway, 1994", "Wheaton, Illinois: Crossway, 1994"),
    ("Eugene, OR: Wipf & Stock", "Eugene, Oregon: Wipf & Stock"),
    ("(Grand Rapids, MI: Baker) and Philadelphia, PA", "(Grand Rapids, Michigan: Baker) and Philadelphia, Pennsylvania"),
    ("She moved to MN last year.", "She moved to Minnesota last year."),
    ("Born in Duluth, Minn. He left early.", "Born in Duluth, Minnesota, He left early."),
    ("Born in Duluth, Minn.", "Born in Duluth, Minnesota."),
    ("Princeton, N.J., is small.", "Princeton, New Jersey, is small."),
    ("Washington, DC 20001", "Washington, D C, two oh oh oh one"),
    # Not states
    ("Jane Roe, MD, and John Roe, MA", "Jane Roe, MD, and John Roe, MA"),
    ("Compare the Vulgate, MT, and LXX.", "Compare the Vulgate, MT, and LXX."),
    ("Yes, OK. Yes, Pa. Yes, Miss.", "Yes, OK. Yes, Pa. Yes, Miss."),
    ("Jesus, IN whom we live", "Jesus, IN whom we live"),
    ("David Brainerd, CT Studd, and others", "David Brainerd, CT Studd, and others"),
    ("12 Monroe Street, NE, Atlanta", "12 Monroe Street, NE, Atlanta"),
    ("He moved to Omaha, NE.", "He moved to Omaha, Nebraska."),
    ("Palestine, NE of Egypt", "Palestine, NE of Egypt"),
    ("LIVE, OR DIE, ME AND YOU", "LIVE, OR DIE, ME AND YOU"),
    ("Take it OR leave it, HI there", "Take it OR leave it, HI there"),
])
def test_states(text, said):
    assert for_speech(text) == said

@pytest.mark.parametrize("text, said", [
    ("He gave it—his life—freely.", "He gave it, — his life, — freely."),
    ("He stopped -- and ran – home.", "He stopped, — and ran, — home."),
    ("Really?—yes,—really", "Really? — yes, — really"),
    ("pp. 12–15 and 1910—1915, the London–Paris train", "pp. 12–15 and 1910—1915, the London–Paris train"),
    ("In 1910—a hard year—he left", "In 1910, — a hard year, — he left"),
    ("“But I—” she said", "“But I—” she said"),
    ("a well-known man", "a well-known man"),
])
def test_dashes(text, said):
    assert for_speech(text) == said


def test_pauses_at_dashes_and_colons():
    import numpy as np
    from app.speech import COLON_PAUSE, DASH_PAUSE, lengthen_pauses
    rate = 24000
    tone, hush = np.full(rate, 0.3, np.float32), np.zeros(rate // 8, np.float32)
    clip = np.concatenate([tone, hush, tone])
    longer = lengthen_pauses("one two three, — one two three", clip, rate)
    assert abs(len(longer) - 2 * rate - rate * DASH_PAUSE) <= rate // 50 and (longer != 0).sum() == 2 * rate
    longer = lengthen_pauses("one two three: one two three", clip, rate)
    assert abs(len(longer) - 2 * rate - rate * COLON_PAUSE) <= rate // 50 and (longer != 0).sum() == 2 * rate
    assert lengthen_pauses("one two 10:30 one two 1", clip, rate) is clip
    assert lengthen_pauses("one two three one two three", clip, rate) is clip
    assert len(lengthen_pauses("a, — one two three one two three one two three", clip, rate)) == len(clip)  # not near the dash
    assert len(lengthen_pauses("one, — two", np.zeros(rate, np.float32), rate)) == rate


def test_subheads():
    from app.text import subheads
    long = "You are permitted and encouraged to reproduce and distribute this material in any format."
    br = lambda *lines: (" ".join(lines), [[sum(len(x) + 1 for x in lines[:n]), 0, "br"] for n in range(1, len(lines))])
    title = "IF GOD IS GLORIFIED IN US WHEN WE ARE SATISFIED IN HIM:"
    assert subheads(*br(title, "FIFTEEN IMPLICATIONS")) == [title, "FIFTEEN IMPLICATIONS"]
    assert subheads(*br("Permissions", long)) == ["Permissions", long]
    assert subheads(*br("Go Now", "He got up and went.")) == ["Go Now", "He got up and went."]
    assert subheads(*br("Chapter 1", "THE TASK")) == ["Chapter 1", "THE TASK"]
    for whole in (br("The Lord is my shepherd", "I shall not want"), br("He said this,", long), br("And the angel said to them:", "Fear not"), br("and so", long), br("There are a lot of things you can do with Project", "Gutenberg " + long), br("THE OBSTACLE OF", "LEGALISM"), br("Judgment", "Is Coming!"), br("CHAPTER", "ONE"),
                  br("Tyger Tyger", "Burning bright", "In the forests of the night"), (long, []), (long, [[0, 0, "br"], [4, 7, "i"]])):
        assert subheads(*whole) == [whole[0]]


def test_pronouncing_symbols():
    e = [{"word": "©", "say": "all rights reserved"}, {"word": "God", "say": "gahd"}]
    assert spoken("© God 😀", e) == "all rights reserved gahd"
    assert spoken("a ™ b", []) == "a b"
    assert is_symbol("©") and is_symbol("&") and not is_symbol(".") and not is_symbol("a©") and not is_symbol("")

def test_pronounce():
    from app.text import pronounce
    e = [{"word": "Pascal", "say": "/pal/"}, {"word": "Blaise Pascal", "say": "blez pass-KAL"}, {"word": "Marx", "say": "/marks/"}]
    assert pronounce("Blaise Pascal, pascal's wager; Pascaline", e) == "blez pass-KAL, ⟦palz⟧ wager; Pascaline"
    assert pronounce("Marx’s", e) == "⟦marksɪz⟧"
    assert pronounce("same", []) == "same"
