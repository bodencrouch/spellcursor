"""Trusted selected-text extraction starter for runtime API 0.1.

No OCR, capture, clipboard, filesystem, network or UI calls. Spellcursor supplies only
an explicitly approved text snapshot. The host owns display and font sizing.
"""

# Runtime output is limited to 16 KiB; reserve room for an honest truncation note.
MAX_TEXT_BYTES = 15 * 1024
TRUNCATION_NOTE = "\n[Selection shortened for the preview.]"


def run(context):
    """Return selected text as data, preserving whitespace and Unicode."""
    text = context.read_selection_text()  # PermissionError is intentionally not hidden.
    if not text:
        return "[The selected text is empty.]"
    encoded = text.encode("utf-8")
    if len(encoded) <= MAX_TEXT_BYTES:
        return text
    # Ignore only an incomplete final UTF-8 code point, not errors in the input.
    return encoded[:MAX_TEXT_BYTES].decode("utf-8", errors="ignore") + TRUNCATION_NOTE
