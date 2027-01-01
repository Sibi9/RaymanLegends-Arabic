# arabic_shape.py -- Arabic pre-shaping for Rayman Legends (Agent 4 prototype)
"""
Convert logical-order Arabic text (as stored in loc8_ar.json) into the
visual-order Presentation-Forms-B string that the dumb per-codepoint
UbiArt renderer needs.

The engine has no shaping and no bidi: it draws codepoints left-to-right
in string order, one atlas glyph per codepoint.  So all Arabic logic must
be done here, offline:

  logical Arabic --reshape--> contextual presentation forms (FE80-FEFF,
                               lam-alef ligatures collapsed to one cp)
                 --bidi-----> visual (left-to-right drawing) order

Policy (see ../reports/agent4_shaping.md for full rationale):

* Tags: substrings matching ``\\[...\\]`` are markup, not text.  They are
  copied through byte-for-byte, in their original (logical) position
  between the same text segments.  They are never shaped, and the text
  on either side of a tag is visualised independently.  This keeps
  e.g. ``[C:fff34701]...word...[C:]`` wrapping its run (open before the
  first drawn glyph, close after the last) and ``[icon:MENU_BACK] word``
  drawing the icon first/leftmost, exactly as the English source lays
  them out.  Trade-off (documented): word order is *not* reversed across
  a tag boundary, so a mid-sentence content tag stays between the same
  two Arabic words in storage order (18/821 strings).  Pure single- and
  bracket-wrapped strings (803/821) are unaffected.
* Numbers / Latin inside a text segment: handled by the Unicode Bidi
  Algorithm within that segment.  Digits keep their internal order and
  grouping (``20,000`` stays ``20,000``, never ``00,02``), Latin words
  keep LTR internal order; the *runs* are placed at their visual
  position: in an RTL Arabic sentence a leading logical number ends up
  at the visual (right) end, a Latin word at the logical end ends up at
  the visual (left) end, trailing punctuation (``.`` ``!`` ``...``)
  mirrors to the visual left edge, etc.
* Guillemets ``«``/``»`` in Arabic segments are swapped after reversal
  (``python-bidi`` does not mirror them): in RTL the opening ``«`` sits
  at the visual right/start, so left-to-right storage must read
  ``»...«``.  6 strings affected.
* Harakat (064B-0652 etc.): kept (not deleted).  ``python-bidi`` reverses
  codepoints, which would strand a harakat *before* its base glyph in
  visual order; we re-attach each harakat run to the Arabic base glyph
  that follows it in visual order, i.e. we reverse base+marks clusters
  rather than raw codepoints.  The font-atlas step must still decide
  how a standalone harakat codepoint is drawn (zero/negative advance
  combining glyph vs. baked into the base glyph) -- see report risks.
* Ligatures: lam-alef family (0644+0627/0623/0625/0622) is mandatory and
  collapses to the single presentation codepoints FEFB-FEFC (isolated/
  final) and FEF5-FEFE (initial/medial variants for hamza forms), per
  context.  All other word/sentence ligatures (ALLAH, BISMILLAH, ...)
  are disabled so output stays inside FE80-FEFF (+ retained harakat /
  Arabic punctuation, which the atlas must also cover).

Dependencies (preinstalled in this environment, Python 3.12):
    pip install arabic-reshaper python-bidi pillow fonttools
"""

from __future__ import annotations

import re
import unicodedata

try:
    from arabic_reshaper import ArabicReshaper
    from bidi.algorithm import get_display
except ImportError as exc:  # pragma: no cover - environment dependent
    raise ImportError(
        "arabic_shape.py needs `arabic-reshaper` and `python-bidi` "
        "(pip install arabic-reshaper python-bidi); original error: %s" % exc
    ) from exc

__all__ = ["shape_ar", "shape_text_segment", "split_tags", "TAG_RE"]

TAG_RE = re.compile(r"\[[^\]]*\]")

_CONFIG = {
    "language": "Arabic",
    "delete_harakat": False,          # keep tashkeel codepoints in output
    "shift_harakat_position": False,  # we re-attach harakat ourselves (below)
    "delete_tatweel": False,
    "support_zwj": True,
    "use_unshaped_instead_of_isolated": False,
    "support_ligatures": True,
    # Only the lam-alef family is allowed as a ligature:
    "ARABIC LIGATURE LAM WITH ALEF": True,
    "ARABIC LIGATURE LAM WITH ALEF WITH HAMZA ABOVE": True,
    "ARABIC LIGATURE LAM WITH ALEF WITH HAMZA BELOW": True,
    "ARABIC LIGATURE LAM WITH ALEF WITH MADDA ABOVE": True,
    "ARABIC LIGATURE ALLAH": False,  # would emit U+FDF2 (outside FE80-FEFF)
}
_RESHAPER = ArabicReshaper(configuration=_CONFIG)

# Arabic combining marks that must travel with their base glyph.
_ARABIC_MARK_RANGES = (
    (0x064B, 0x065F),   # tanwin, harakat, shadda, sukun, ...
    (0x0653, 0x0655),   # maddah / hamza above/below (marks)
    (0x0670, 0x0670),   # superscript alef
    (0x06D6, 0x06DC),
    (0x06DF, 0x06E4),
    (0x06E7, 0x06E8),
    (0x06EA, 0x06ED),
)


def _is_arabic_mark(ch: str) -> bool:
    cp = ord(ch)
    return any(lo <= cp <= hi for lo, hi in _ARABIC_MARK_RANGES)


def _is_arabic_base(ch: str) -> bool:
    cp = ord(ch)
    return 0xFE80 <= cp <= 0xFEFF or 0x0621 <= cp <= 0x064A or 0x066E <= cp <= 0x06D3


def _fix_harakat_visual(visual: str) -> str:
    """Re-attach Arabic marks stranded before their base by codepoint reversal.

    UBA visual order of logical ``base + marks`` inside an RTL run is
    ``marks + base`` (right-to-left reading meets the marks first when
    scanning left-to-right).  For a dumb renderer the base must be drawn
    first and the marks immediately after it, so hold a run of Arabic
    marks and emit it right after the next Arabic base glyph.
    """
    out: list[str] = []
    pending: list[str] = []
    for ch in visual:
        if _is_arabic_mark(ch):
            pending.append(ch)
            continue
        if pending and not _is_arabic_base(ch):
            out.extend(pending)
            pending = []
        out.append(ch)
        if pending:
            out.extend(pending)
            pending = []
    out.extend(pending)
    return "".join(out)


def shape_text_segment(text: str) -> str:
    """Shape one tag-free segment: logical -> visual-order presentation forms.

    Edge whitespace is pinned to its tag-side edge: UBA would mirror a
    logical leading space to the visual end (``[icon] word`` would store
    the space after the word, jamming the icon against it).  Spaces are
    join-breakers, so trimming them before shaping changes no letter
    context; they are re-attached at the storage edge next to the tag.
    """
    if not text or text.isspace():
        return text
    m_lead = re.match(r"\s+", text)
    m_trail = re.search(r"\s+$", text)
    lead = m_lead.group(0) if m_lead else ""
    trail = m_trail.group(0) if m_trail else ""
    core = text[len(lead):len(text) - len(trail) if trail else len(text)]
    shaped = _RESHAPER.reshape(core)          # logical order, presentation forms
    visual = get_display(shaped)              # UBA visual order (per segment)
    visual = _fix_harakat_visual(visual)
    if any(0xFE80 <= ord(c) <= 0xFEFF for c in visual):
        # Arabic guillemet convention: opening mark at visual right/start.
        visual = visual.translate(str.maketrans("«»", "»«"))
    return lead + visual + trail


def split_tags(text: str) -> list[tuple[str, str]]:
    """Split into [('tag'|'text', chunk), ...] preserving order and content."""
    parts: list[tuple[str, str]] = []
    pos = 0
    for m in TAG_RE.finditer(text):
        if m.start() > pos:
            parts.append(("text", text[pos:m.start()]))
        parts.append(("tag", m.group(0)))
        pos = m.end()
    if pos < len(text):
        parts.append(("text", text[pos:]))
    return parts


def shape_ar(text: str) -> str:
    """Return the visual-order presentation-form string for the dumb engine.

    Tags ``[...]`` pass through untouched in their logical position;
    each text segment between tags is shaped and bidi-visualised
    independently (see module docstring for the policy and trade-offs).
    """
    if not text:
        return text
    return "".join(
        chunk if kind == "tag" else shape_text_segment(chunk)
        for kind, chunk in split_tags(text)
    )


if __name__ == "__main__":
    _samples = [
        "رجوع",
        "القائمة الرئيسية",
        "لعبة جديدة",
        "الخيارات",
        "اضغط START",
        "20,000 لومز تحت البحر",
        "6,000 قدم تحت الأرض",
        "[icon:MENU_BACK] مغادرة",
        "[icon:MENU_VALID] إعادة",
        "[C:fff34701]العودة إلى الأصول[C:]",
        "تنتهي التجربة خلال [m:1]",
        "إضافة [Network account ID] كصديق؟",
        "لا",
        "السلام عليكم",
        "مرحبًا، مممه",
        "وصّل Wii U GamePad.",
        "جارٍ الاتصال...",
        "هي-هو موسكيتو!",
    ]
    for _s in _samples:
        _v = shape_ar(_s)
        print("%s\n  -> %s" % (_s, _v))
        print("  hex: %s" % " ".join("U+%04X" % ord(c) for c in _v))
