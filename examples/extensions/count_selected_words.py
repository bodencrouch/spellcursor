"""Trusted-code demonstration. Requires an explicit selected-text grant."""


def run(context):
    text = context.read_selection_text()
    return f"The selected text contains {len(text.split())} whitespace-separated words."
