import pytest

from spellcursor.model import EditedTextConflict, SpellcursorModel, PixelRect, RecognizedRow


def row(capture_id: str, index: int, text: str = "text") -> RecognizedRow:
    return RecognizedRow(capture_id, index, text, PixelRect(0, index * 10, 40, 10))


def test_pixel_rect_normalizes_clamps_and_rejects_empty_crop() -> None:
    assert PixelRect.from_corners(90, 80, -5, 10, 80, 60) == PixelRect(0, 10, 80, 50)
    with pytest.raises(ValueError, match="positive area"):
        PixelRect.from_corners(10, 10, 10, 20, 80, 60)


def test_range_toggle_and_anchor_selection() -> None:
    model = SpellcursorModel()
    model.set_recognized_rows([row("capture", i) for i in range(5)])

    model.select_row(3)
    model.select_row(1, extend=True)
    assert model.selected_indices == (1, 2, 3)

    model.select_row(4, extend=True)
    assert model.selected_indices == (3, 4)

    model.select_row(3, toggle=True)
    assert model.selected_indices == (4,)
    assert model.selection_anchor == 3


def test_duplicate_text_and_explicit_collection_order() -> None:
    model = SpellcursorModel()
    first = row("one", 0, "same")
    second = row("two", 0, "same")

    model.set_recognized_rows([first])
    model.select_row(0)
    model.add_selected(b"first crop")
    model.set_recognized_rows([second])
    model.select_row(0)
    model.add_selected(b"second crop")

    assert [entry.row.key for entry in model.collection] == [("one", 0), ("two", 0)]
    assert model.export_text() == "same\nsame"


def test_exports_escape_html_empty_selection_and_protect_edits() -> None:
    model = SpellcursorModel()
    assert model.add_selected(b"unused") == ()
    assert model.export_text() == ""
    assert model.export_html() == ""

    model.set_recognized_rows([row("one", 0, "<hello> & goodbye")])
    model.select_row(0)
    model.add_selected(b"crop")
    assert model.export_html() == "<p>&lt;hello&gt; &amp; goodbye</p>"

    model.set_edited_text("custom")
    with pytest.raises(EditedTextConflict):
        model.remove_entries([0])
    assert model.export_text() == "custom"
    model.remove_entries([0], discard_edits=True)
    assert model.export_text() == ""


def test_clear_invalidates_late_recognition_and_removes_owned_content() -> None:
    model = SpellcursorModel()
    generation = model.begin_recognition()
    model.clear()

    assert not model.accept_recognition(generation, [row("stale", 0)])
    assert model.recognized_rows == ()
    assert model.collection == ()
    assert model.edited_text is None
