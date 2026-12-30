"""An equation as LaTeX, since its characters alone read a half as 12 and x² as x2.

Not Docling's converter: it drops the A of P(A|B) and all of a boxed equation.
Here a layout with no LaTeX below still gives its characters.
"""

from collections.abc import Iterable
from typing import Any
from unicodedata import decomposition

from worker.ingestion.word_markdown.ooxml_names import (
    M_OMATH,
    M_OMATH_PARA,
    M_R,
    M_T,
    M_VAL,
    m,
    w,
)

# LaTeX's own signs; it drops a bare space or ~, and a table's \| would mean a norm.
_ESCAPES = str.maketrans(
    {sign: f"\\{sign}" for sign in "%#&_{}$ "}
    | {"\\": "\\backslash ", "~": "\\sim ", "|": "\\vert ", "\n": "\\ "}
    | {"^": "\\text{\\textasciicircum}"}
)

_HAT = "\N{COMBINING CIRCUMFLEX ACCENT}"
_ACCENTS = {
    _HAT: "\\hat",
    "^": "\\hat",
    "\N{COMBINING TILDE}": "\\tilde",
    "~": "\\tilde",
    "\N{COMBINING MACRON}": "\\bar",
    "\N{MACRON}": "\\bar",
    "\N{MODIFIER LETTER MACRON}": "\\bar",
    "\N{COMBINING OVERLINE}": "\\overline",
    "\N{OVERLINE}": "\\overline",
    "\N{COMBINING DOT ABOVE}": "\\dot",
    "\N{DOT ABOVE}": "\\dot",
    "\N{COMBINING DIAERESIS}": "\\ddot",
    "\N{COMBINING THREE DOTS ABOVE}": "\\dddot",
    "\N{COMBINING RIGHT ARROW ABOVE}": "\\vec",
    "\N{COMBINING CARON}": "\\check",
    "\N{COMBINING ACUTE ACCENT}": "\\acute",
    "\N{COMBINING GRAVE ACCENT}": "\\grave",
    "\N{COMBINING BREVE}": "\\breve",
    "\N{COMBINING RING ABOVE}": "\\mathring",
}

_DELETED = (w("del"), w("moveFrom"))


def equation_text(math: Any) -> str:
    """An m:oMath as LaTeX, or each one of an m:oMathPara on its own line."""
    if math.tag == M_OMATH_PARA:
        return "\n".join(equation_text(each) for each in math.iter(M_OMATH))
    characters = _characters(math)
    latex = _latex(math)
    if not characters.strip() or latex == _escaped(characters):
        return characters  # a box to fill in, or F=ma, which needs no LaTeX
    latex = latex.replace("}'", "}{}'")  # a prime is a power too: x^{2}' has two
    gap = " " if latex.endswith("$") else ""  # or 30\$ and the end read as three $s
    # Not $...$: a price earlier in the sentence would pair with its first sign.
    return f"$${latex}{gap}$$"


def _characters(element: Any) -> str:
    if element.tag in _DELETED:
        return ""
    if element.tag == M_T:
        return element.text or ""
    return "".join(_characters(child) for child in element.iterchildren())


def _latex(element: Any) -> str:
    if element.tag in _DELETED:
        return ""
    if element.tag == M_T:
        return _escaped(element.text or "")
    layout = _LAYOUTS.get(element.tag)
    if layout is None or _is_deleted(element):
        return "".join(_each(element.iterchildren()))
    return layout(element)


def _is_deleted(layout: Any) -> bool:
    """A fraction or a bracket itself, whose parts are kept unless deleted too."""
    return layout.find(f"{layout.tag}Pr/{m('ctrlPr')}/{w('del')}") is not None


def _each(elements: Iterable[Any]) -> list[str]:
    return [_latex(element) for element in elements]


def _escaped(text: str) -> str:
    return text.translate(_ESCAPES)


def _part(layout: Any, name: str) -> str:
    part = layout.find(m(name))
    return "" if part is None else _latex(part)


def _setting(layout: Any, name: str, default: str) -> str:
    setting = layout.find(f"{layout.tag}Pr/{m(name)}")
    return default if setting is None else setting.get(M_VAL, default)


def _fraction(layout: Any) -> str:
    over, under = _part(layout, "num"), _part(layout, "den")
    if _setting(layout, "type", "bar") == "noBar":  # n over k, not divided by it
        return f"{{{over} \\atop {under}}}"
    return f"\\frac{{{over}}}{{{under}}}"


def _root(layout: Any) -> str:
    degree = _part(layout, "deg")
    index = f"[{{{degree}}}]" if degree else ""  # braced: it may hold a ] itself
    return f"\\sqrt{index}{{{_part(layout, 'e')}}}"


def _scripts(layout: Any) -> str:
    sub, sup = _part(layout, "sub"), _part(layout, "sup")
    return (f"_{{{sub}}}" if sub else "") + (f"^{{{sup}}}" if sup else "")


def _scripted(layout: Any) -> str:
    base, scripts = _part(layout, "e"), _scripts(layout)
    last = base[-1:]
    if scripts and (last in "}'" or decomposition(last).startswith("<su")):
        # Grouped, or it joins the script before: x^{2}^{3}, y'^{2}, x²^{3} are errors.
        return f"{{{base}}}{scripts}"
    return base + scripts


def _limited(layout: Any) -> str:
    base, limit = _part(layout, "e"), _part(layout, "lim")
    # Not a script: a d over an arrow is its label, and as →^{d} a power.
    side = "under" if layout.tag == m("limLow") else "over"
    return f"\\{side}set{{{limit}}}{{{base}}}" if limit else base


def _prescripted(layout: Any) -> str:
    return "{}" + _scripts(layout) + _part(layout, "e")


def _operator(layout: Any) -> str:
    return _setting(layout, "chr", "∫") + _scripts(layout) + _part(layout, "e")


def _bracketed(layout: Any) -> str:
    begin, between, end = (
        _escaped(_setting(layout, name, default))
        for name, default in (("begChr", "("), ("sepChr", "|"), ("endChr", ")"))
    )
    return begin + between.join(_each(layout.iterchildren(m("e")))) + end


def _accented(layout: Any) -> str:
    accent = _ACCENTS.get(_setting(layout, "chr", _HAT))
    base = _part(layout, "e")
    return f"{accent}{{{base}}}" if accent else base


def _barred(layout: Any) -> str:
    side = "over" if _setting(layout, "pos", "bot") == "top" else "under"
    return f"\\{side}line{{{_part(layout, 'e')}}}"


def _matrix(layout: Any) -> str:
    rows = layout.iterchildren(m("mr"))
    return _rows("&".join(_each(row.iterchildren(m("e")))) for row in rows)


def _stacked(layout: Any) -> str:
    return _rows(_aligned(row) for row in layout.iterchildren(m("e")))


def _aligned(part: Any) -> str:
    if part.tag in (m("e"), w("ins")):
        return "".join(_aligned(child) for child in part.iterchildren())
    # An & among a row's own runs marks where rows line up; Word never shows it.
    return _latex(part).replace("\\&", "") if part.tag == M_R else _latex(part)


def _rows(rows: Iterable[str]) -> str:
    # Parted by {}, or a row's own [ is read as the space to leave after \\.
    parted = ("{}" + row if row.startswith("[") else row for row in rows)
    return "\\begin{matrix}" + "\\\\".join(parted) + "\\end{matrix}"


_LAYOUTS = {
    m("f"): _fraction,
    m("rad"): _root,
    m("sSub"): _scripted,
    m("sSup"): _scripted,
    m("sSubSup"): _scripted,
    m("sPre"): _prescripted,
    m("limLow"): _limited,
    m("limUpp"): _limited,
    m("nary"): _operator,
    m("d"): _bracketed,
    m("acc"): _accented,
    m("bar"): _barred,
    m("m"): _matrix,
    m("eqArr"): _stacked,
}
