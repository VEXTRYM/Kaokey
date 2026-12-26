"""Row positions for a continuous, sectioned kaomoji grid."""

from bisect import bisect_right
from dataclasses import dataclass

from kaokey.core.models import Kaomoji
from kaokey.ui.styling.style_constants import GRID_SPACING, KAOMOJI_BUTTON_MIN_HEIGHT

Section = tuple[str, str | None, list[Kaomoji]]


@dataclass(slots=True)
class GridRow:
    start: int
    top: int
    items: list[Kaomoji]
    kind: str
    tag: str | None
    heading: bool


class BrowserGrid:
    """Keep row coordinates independent of which buttons currently have widgets."""

    def __init__(self, sections: list[Section], columns: int, heading_height: int) -> None:
        self.rows: list[GridRow] = []
        self.count = 0
        top = 0
        for kind, tag, items in sections:
            for start in range(0, len(items), columns):
                heading = start == 0 and kind != "search_results"
                if heading:
                    top += heading_height + GRID_SPACING
                cells = items[start:start + columns]
                self.rows.append(GridRow(self.count, top, cells, kind, tag, heading))
                self.count += len(cells)
                top += KAOMOJI_BUTTON_MIN_HEIGHT + GRID_SPACING
        self.height = max(0, top - GRID_SPACING)

    def row_at(self, index: int) -> int:
        return bisect_right(self.rows, index, key=lambda row: row.start) - 1

    def visible_rows(self, top: int, height: int) -> range:
        # Include nearby rows to keep arrow and wheel navigation smooth.
        first = bisect_right(self.rows, top - height, key=lambda row: row.top)
        stop = bisect_right(self.rows, top + 2 * height, key=lambda row: row.top)
        return range(max(0, first - 2), min(len(self.rows), stop + 2))
