"""Private worker for explicitly approved, trusted Python. NOT a sandbox."""

import contextlib
import json
import sys


class ExtensionContext:
    """Cooperative API only; arbitrary Python can bypass this object."""

    def __init__(self, capabilities, selected_text):
        self.capabilities = frozenset(capabilities)
        self._selected_text = selected_text

    def read_selection_text(self):
        if "selection.read_text" not in self.capabilities:
            raise PermissionError("Selected text was not granted for this run")
        return self._selected_text


def main():
    payload = json.load(sys.stdin)
    context = ExtensionContext(payload["capabilities"], payload.get("selected_text"))
    namespace = {"__name__": "spellcursor_extension", "__file__": "<approved extension>"}
    try:
        # Incidental printing must not become the result protocol. The parent
        # bounds stdout and stderr together, including code that writes to fds.
        with contextlib.redirect_stdout(sys.stderr):
            exec(compile(payload["source"], "<approved extension>", "exec"), namespace)
            entry = namespace.get("run")
            if not callable(entry):
                raise TypeError("Extension must define run(context)")
            result = entry(context)
        if not isinstance(result, str):
            raise TypeError("Extension must return text")
        if len(result.encode("utf-8")) > payload["max_result_bytes"]:
            response = {"status": "output_limit"}
        else:
            response = {"status": "ok", "text": result}
    except BaseException as error:
        # Never include arbitrary exception text or tracebacks in host errors.
        response = {"status": "error", "error": type(error).__name__}
    sys.stdout.write(json.dumps(response, ensure_ascii=True))


if __name__ == "__main__":
    main()
