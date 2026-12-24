"""Just enough CSS to tell which parts of an EPUB are in italics."""
import re

_ITALIC_TAGS = {"i", "em", "cite", "dfn", "var", "address"}
_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")
_COMPOUND = re.compile(r"([\w-]+|\*)?((?:[.#][\w-]+)*)")


def _slant(declarations) -> bool | None:
    """Whether the declarations turn italics on or off. None if they say nothing about it."""
    found = None
    for prop, value in re.findall(r"([\w-]+)\s*:\s*([^;]+)", declarations.lower()):
        if prop == "font-style" and re.match(r"italic|oblique|normal", value):
            found = not value.startswith("normal")
        elif prop == "font" and not value.startswith("inherit"):
            found = bool(re.search(r"\b(italic|oblique)\b", value))
    return found


def _compound(text):
    m = _COMPOUND.fullmatch(text)
    if not m:
        return None
    names = re.findall(r"([.#])([\w-]+)", m[2])
    return ((m[1] or "*").lower(), {n for k, n in names if k == "."}, {n for k, n in names if k == "#"})


def _fits(el, compound) -> bool:
    tag, classes, ids = compound
    return isinstance(el.tag, str) and tag in ("*", el.tag.lower()) \
        and classes <= set(el.get("class", "").split()) and ids <= {el.get("id")}


class Italics:
    """Rules from a book's style sheets. Selectors with anything unusual in them are ignored."""

    def __init__(self, sheets):
        self.rules = []
        for sheet in sheets:
            sheet = re.sub(r"/\*.*?\*/|<!--|-->|@(?:import|charset|namespace)[^;{]*;", "", sheet, flags=re.S)
            for selectors, declarations in _RULE.findall(sheet):
                slant = _slant(declarations)
                if slant is None or "@" in selectors:
                    continue
                for selector in selectors.split(","):
                    path = [_compound(part) for part in selector.replace(">", " > ").split() if part != ">"]
                    if path and None not in path:
                        weight = (sum(len(i) for _, _, i in path), sum(len(c) for _, c, _ in path),
                                  sum(t != "*" for t, _, _ in path))
                        self.rules.append((weight, len(self.rules), path, slant))
        self.rules.sort(key=lambda r: r[:2], reverse=True)  # the first that fits wins

    def applies(self, el, outer: bool) -> bool:
        """Whether an element's text is in italics, given whether the text around it is."""
        own = _slant(el.get("style", ""))
        if own is not None:
            return own
        for _, _, path, slant in self.rules:
            if _fits(el, path[-1]) and self._inside(el, path[:-1]):
                return slant
        return outer or el.tag in _ITALIC_TAGS

    @staticmethod
    def _inside(el, path) -> bool:
        path = list(path)
        for parent in el.iterancestors():
            if not path:
                break
            if _fits(parent, path[-1]):
                path.pop()
        return not path
