"""Page text with a span index so regex matches map back to bounding boxes."""

from __future__ import annotations

from dataclasses import dataclass, field

from qurylys.core.textnorm import TextView
from qurylys.document_processing.pdf import BBox, TextBlock

# Replaced one-for-one so character offsets stay aligned with the original text.
_SPACE_LIKE = {chr(c): " " for c in (0xA0, 0x202F, 0x2009, 0x2007, 0x2002, 0x2003)}
# Some fonts map the ASCII hyphen to U+00AD in their ToUnicode table; treat it as "-".
_SPACE_LIKE["\u00ad"] = "-"
_TRANS = str.maketrans(_SPACE_LIKE)


@dataclass(frozen=True)
class _Seg:
    start: int
    end: int
    bbox: BBox


@dataclass
class PageText:
    """Concatenated text of one page. Lines are joined with ``\\n``; offsets map to spans."""

    page_no: int
    width: float
    height: float
    text: str = ""
    _segs: list[_Seg] = field(default_factory=list)
    _starts: list[int] = field(default_factory=list)

    @classmethod
    def from_blocks(
        cls, page_no: int, width: float, height: float, blocks: list[TextBlock]
    ) -> PageText:
        parts: list[str] = []
        segs: list[_Seg] = []
        pos = 0
        for block in blocks:
            for line in block.lines:
                for span in line.spans:
                    t = span.text.translate(_TRANS)
                    segs.append(_Seg(pos, pos + len(t), span.bbox))
                    parts.append(t)
                    pos += len(t)
                parts.append("\n")
                pos += 1
        pt = cls(page_no, width, height, "".join(parts))
        pt._segs = segs
        pt._starts = [s.start for s in segs]
        return pt

    def bbox_for(self, start: int, end: int) -> BBox | None:
        """Union of bboxes of all spans overlapping [start, end)."""
        hit = [s for s in self._segs if s.start < end and s.end > start]
        if not hit:
            return None
        return (
            min(s.bbox[0] for s in hit),
            min(s.bbox[1] for s in hit),
            max(s.bbox[2] for s in hit),
            max(s.bbox[3] for s in hit),
        )

    def orig_range(self, start: int, end: int) -> tuple[int, int]:
        """Range in the original page text for ``[start, end)`` (identity unless a view)."""
        return start, end

    def orig_text(self, start: int, end: int) -> str:
        a, b = self.orig_range(start, end)
        return self.text[a:b]


class PageView(PageText):
    """A matching copy of a page (keywords repaired, see ``core.textnorm``).

    ``text`` is the repaired view the rules run on; ``bbox_for`` / ``orig_range`` /
    ``orig_text`` map back to the original page so evidence and raw values never come from the
    repaired copy."""

    def __init__(self, source: PageText, view: TextView) -> None:
        super().__init__(source.page_no, source.width, source.height, view.text)
        self.source = source
        self.view = view

    def bbox_for(self, start: int, end: int) -> BBox | None:
        a, b = self.view.original_range(start, end)
        return self.source.bbox_for(a, b)

    def orig_range(self, start: int, end: int) -> tuple[int, int]:
        return self.view.original_range(start, end)

    def orig_text(self, start: int, end: int) -> str:
        return self.view.original_text(start, end)
