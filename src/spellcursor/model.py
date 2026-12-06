"""Qt-independent state for Spellcursor capture review and export."""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from typing import Iterable


@dataclass(frozen=True, slots=True)
class PixelRect:
    x: int
    y: int
    width: int
    height: int

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("rectangle must have positive area")

    @classmethod
    def from_corners(
        cls,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        image_width: int,
        image_height: int,
    ) -> PixelRect:
        if image_width <= 0 or image_height <= 0:
            raise ValueError("image must have positive dimensions")
        left, right = sorted((max(0, min(x1, image_width)), max(0, min(x2, image_width))))
        top, bottom = sorted((max(0, min(y1, image_height)), max(0, min(y2, image_height))))
        return cls(left, top, right - left, bottom - top)


@dataclass(frozen=True, slots=True)
class RecognizedRow:
    capture_id: str
    row_id: int
    text: str
    source_bounds: PixelRect

    @property
    def key(self) -> tuple[str, int]:
        return self.capture_id, self.row_id


@dataclass(frozen=True, slots=True)
class CollectionEntry:
    row: RecognizedRow
    source_crop: bytes


class EditedTextConflict(RuntimeError):
    """Raised when a collection change would silently discard reviewed text."""


class SpellcursorModel:
    def __init__(self) -> None:
        self._recognized_rows: tuple[RecognizedRow, ...] = ()
        self._selected: set[int] = set()
        self._anchor: int | None = None
        self._collection: list[CollectionEntry] = []
        self._edited_text: str | None = None
        self._generation = 0

    @property
    def recognized_rows(self) -> tuple[RecognizedRow, ...]:
        return self._recognized_rows

    @property
    def selected_indices(self) -> tuple[int, ...]:
        return tuple(sorted(self._selected))

    @property
    def selection_anchor(self) -> int | None:
        return self._anchor

    @property
    def collection(self) -> tuple[CollectionEntry, ...]:
        return tuple(self._collection)

    @property
    def edited_text(self) -> str | None:
        return self._edited_text

    @property
    def generation(self) -> int:
        return self._generation

    def set_recognized_rows(self, rows: Iterable[RecognizedRow]) -> None:
        rows = tuple(rows)
        if len({row.key for row in rows}) != len(rows):
            raise ValueError("recognized row keys must be unique")
        self._recognized_rows = rows
        self._selected.clear()
        self._anchor = None

    def select_row(self, index: int, *, extend: bool = False, toggle: bool = False) -> None:
        if not 0 <= index < len(self._recognized_rows):
            raise IndexError("recognized row index out of range")
        if extend and toggle:
            raise ValueError("extend and toggle are mutually exclusive")
        if extend and self._anchor is not None:
            start, end = sorted((self._anchor, index))
            self._selected = set(range(start, end + 1))
        elif toggle:
            self._selected.symmetric_difference_update((index,))
            self._anchor = index
        else:
            self._selected = {index}
            self._anchor = index

    def add_selected(self, source_crop: bytes) -> tuple[CollectionEntry, ...]:
        if self._edited_text is not None:
            raise EditedTextConflict("discard or apply edited text before changing the collection")
        additions = tuple(
            CollectionEntry(self._recognized_rows[index], source_crop)
            for index in sorted(self._selected)
        )
        self._collection.extend(additions)
        return additions

    def remove_entries(self, indices: Iterable[int], *, discard_edits: bool = False) -> None:
        if self._edited_text is not None and not discard_edits:
            raise EditedTextConflict("discard edited text explicitly before changing the collection")
        indices = set(indices)
        if any(index < 0 or index >= len(self._collection) for index in indices):
            raise IndexError("collection index out of range")
        self._collection = [entry for index, entry in enumerate(self._collection) if index not in indices]
        if discard_edits:
            self._edited_text = None

    def set_edited_text(self, text: str) -> None:
        self._edited_text = text

    def discard_edits(self) -> None:
        self._edited_text = None

    def export_text(self) -> str:
        if self._edited_text is not None:
            return self._edited_text
        return "\n".join(entry.row.text for entry in self._collection)

    def export_html(self) -> str:
        text = self.export_text()
        return "" if not text else "".join(f"<p>{escape(line)}</p>" for line in text.splitlines())

    def begin_recognition(self) -> int:
        self._generation += 1
        return self._generation

    def accept_recognition(self, generation: int, rows: Iterable[RecognizedRow]) -> bool:
        if generation != self._generation:
            return False
        self.set_recognized_rows(rows)
        return True

    def clear(self) -> None:
        self._generation += 1
        self._recognized_rows = ()
        self._selected.clear()
        self._anchor = None
        self._collection.clear()
        self._edited_text = None
