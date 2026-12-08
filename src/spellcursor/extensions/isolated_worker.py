"""Opt-in trusted-Python runner. Process isolation is NOT an OS sandbox.

There is no manifest discovery, startup loading or connection to Spellcursor's journal.
The host must obtain fresh, informed approval for exact source and data grants.
Approved Python retains the user's OS privileges and must be trusted.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Protocol

RUNTIME_API_VERSION = "0.1"
SELECTION_READ_TEXT = "selection.read_text"
SUPPORTED_CAPABILITIES = frozenset({SELECTION_READ_TEXT})
MAX_SOURCE_BYTES = 64 * 1024
MAX_SELECTION_BYTES = 32 * 1024
MAX_RESULT_BYTES = 16 * 1024
MAX_PROCESS_OUTPUT_BYTES = 128 * 1024
TRUST_WARNING = (
    "This runs trusted Python without an OS sandbox. It can read or change your "
    "files, access the network, and run other programs with your account's "
    "privileges. Capability grants only control data Spellcursor explicitly supplies; "
    "they do not restrict Python's OS access. Only run code you trust."
)


class ExtensionContext(Protocol):
    """Typing contract for run(context); enforcement is cooperative, not security."""

    capabilities: frozenset[str]

    def read_selection_text(self) -> str: ...


@dataclass(frozen=True, slots=True)
class ReviewRequest:
    source_sha256: str
    source: str
    requested_capabilities: tuple[str, ...]
    warning: str = TRUST_WARNING
    api_version: str = RUNTIME_API_VERSION


@dataclass(frozen=True, slots=True)
class Approval:
    """Fresh host/user decision for one exact source digest, never a saved grant."""

    source_sha256: str
    allow_unsandboxed_code: bool = False
    granted_capabilities: frozenset[str] = frozenset()


@dataclass(frozen=True, slots=True)
class RunResult:
    status: str
    source_sha256: str
    text: str = ""
    error: str = ""


def _kill_group(process: subprocess.Popen) -> None:
    if process.poll() is not None:
        return
    try:
        if os.name == "posix" and hasattr(os, "killpg"):
            os.killpg(process.pid, signal.SIGKILL)
        elif os.name == "nt":
            subprocess.run(
                ["taskkill", "/F", "/T", "/PID", str(process.pid)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=2.0,
                check=False,
            )
            if process.poll() is None:
                process.kill()
        else:
            process.kill()
    except (OSError, subprocess.SubprocessError):
        try:
            process.kill()
        except OSError:
            pass


def _read_regular_file(path: str | Path, max_bytes: int, label: str) -> bytes:
    """Safely open and bound-read a regular file across POSIX and Windows."""
    file_path = Path(path)
    if file_path.is_symlink():
        raise ValueError(f"{label} must be a regular file")
    flags = (
        os.O_RDONLY
        | getattr(os, "O_NONBLOCK", 0)
        | getattr(os, "O_NOFOLLOW", 0)
        | getattr(os, "O_BINARY", 0)
        | getattr(os, "O_CLOEXEC", 0)
    )
    descriptor = os.open(file_path, flags)
    with os.fdopen(descriptor, "rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError(f"{label} must be a regular file")
        return stream.read(max_bytes + 1)


def _worker_env(environ=None) -> dict[str, str]:
    """Minimal isolated environment preserving OS runtime variables cleanly."""
    source_env = os.environ if environ is None else environ
    if os.name != "nt":
        return {"PATH": os.defpath, "LANG": "C.UTF-8"}
    folded = {k.upper(): v for k, v in source_env.items()}
    env = {"PATH": os.defpath, "PYTHONUTF8": "1"}
    for key in ("SYSTEMROOT", "COMSPEC", "TEMP", "TMP"):
        if key in folded:
            env[key] = folded[key]
    return env


def _worker_command() -> list[str]:
    """Use a fixed bundled worker, never treat the Spellcursor bootloader as Python.

    The AppImage contains two independent onedir bundles. The worker owns its
    embedded interpreter and libraries; no installed Python or PATH lookup is
    needed. Other frozen layouts fail closed rather than guessing an executor.
    """
    if getattr(sys, "frozen", False):
        exe_name = "spellcursor-extension-worker.exe" if os.name == "nt" else "spellcursor-extension-worker"
        worker = (Path(sys.executable).resolve().parent.parent /
                  "spellcursor-extension-worker" / exe_name)
        if not worker.is_file() or not os.access(worker, os.X_OK):
            raise RuntimeError(
                "Trusted Python runner unavailable in frozen builds without "
                "the bundled spellcursor-extension-worker executable")
        return [str(worker)]
    worker = os.path.join(os.path.dirname(os.path.abspath(__file__)), "_isolated_worker_main.py")
    if not os.path.isfile(worker):
        raise RuntimeError("Trusted Python worker source is missing")
    return [sys.executable, "-I", "-S", worker]


def runtime_available() -> bool:
    """Non-executing availability check; not consent or a sandbox guarantee."""
    try:
        _worker_command()
    except (OSError, RuntimeError):
        return False
    return True


def _invoke(payload: bytes, timeout: float, cancelled=None) -> tuple[str, bytes]:
    """Bound pipe reads and wall time across POSIX and Windows hosts.

    Group cleanup is best effort: arbitrary code can escape the process group.
    No memory limit, filesystem/network isolation or adversarial containment is
    promised. This is a trusted-code failure boundary only.
    """
    command = _worker_command()
    popen_kwargs: dict[str, object] = {}
    if os.name == "posix":
        popen_kwargs["start_new_session"] = True
    elif hasattr(subprocess, "CREATE_NEW_PROCESS_GROUP"):
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    with tempfile.TemporaryFile() as input_file, tempfile.TemporaryDirectory(
        prefix="spellcursor-python-", ignore_cleanup_errors=True
    ) as workdir:
        input_file.write(payload)
        input_file.seek(0)
        process = subprocess.Popen(
            command,
            stdin=input_file, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            cwd=workdir, env=_worker_env(),
            **popen_kwargs,
        )
        assert process.stdout is not None and process.stderr is not None
        output = bytearray()
        state = {"total": 0, "overflow": False, "open_pipes": 2}
        lock = threading.Lock()
        done = threading.Event()
        stop = threading.Event()

        def _drain(pipe, capture_stdout: bool) -> None:
            try:
                while not stop.is_set():
                    chunk = os.read(pipe.fileno(), 4096)
                    if not chunk:
                        break
                    with lock:
                        state["total"] += len(chunk)
                        if state["total"] > MAX_PROCESS_OUTPUT_BYTES:
                            state["overflow"] = True
                            done.set()
                            return
                        if capture_stdout:
                            output.extend(chunk)
            except OSError:
                pass
            finally:
                with lock:
                    state["open_pipes"] -= 1
                    if state["open_pipes"] <= 0:
                        done.set()

        t_out = threading.Thread(target=_drain, args=(process.stdout, True), daemon=True)
        t_err = threading.Thread(target=_drain, args=(process.stderr, False), daemon=True)
        t_out.start()
        t_err.start()

        deadline = time.monotonic() + timeout
        try:
            while not done.is_set():
                if cancelled is not None and cancelled():
                    return "cancelled", b""
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return "timeout", b""
                done.wait(min(remaining, 0.02))
            with lock:
                if state["overflow"]:
                    return "output_limit", b""
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                return "timeout", b""
            while process.poll() is None:
                if cancelled is not None and cancelled():
                    return "cancelled", b""
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return "timeout", b""
                try:
                    process.wait(timeout=min(remaining, 0.02))
                except subprocess.TimeoutExpired:
                    pass
            if process.returncode != 0:
                return "error", b""
            return "ok", bytes(output)
        finally:
            stop.set()
            _kill_group(process)
            try:
                process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                pass
            t_out.join(timeout=0.3)
            t_err.join(timeout=0.3)
            for stream in (process.stdout, process.stderr):
                try:
                    stream.close()
                except OSError:
                    pass


def run_extension(
    source_path: str | Path,
    *,
    approve: Callable[[ReviewRequest], Approval | None],
    requested_capabilities: tuple[str, ...] = (),
    selected_text_provider: Callable[[], str] | None = None,
    timeout: float = 5.0,
    cancelled: Callable[[], bool] | None = None,
) -> RunResult:
    """Run one snapshotted source file only after explicit per-run approval.

    The trusted host must show ReviewRequest.warning and the requested data
    access before approving. Provider access happens after approval and only
    for granted selection.read_text. A denied optional grant does not prevent
    code execution; reading through context then raises PermissionError.
    Results are plain text and must never be interpreted as host commands/HTML.
    This API has no persistent approval cache, installer or discovery hook.
    An optional host cancellation predicate stops waiting/worker processing with
    best-effort process-group cleanup; it cannot roll back code side effects or
    contain trusted code that escapes its group.
    """
    _worker_command()  # Fail before asking for approval or requesting selected data.
    if (type(timeout) not in (int, float) or not math.isfinite(timeout)
            or not 0 < timeout <= 60):
        raise ValueError("timeout must be finite and between 0 and 60 seconds")
    if (not isinstance(requested_capabilities, tuple)
            or any(not isinstance(item, str) or item not in SUPPORTED_CAPABILITIES
                   for item in requested_capabilities)
            or len(set(requested_capabilities)) != len(requested_capabilities)):
        raise ValueError("Unknown or duplicate requested capability")
    if cancelled is not None and not callable(cancelled):
        raise TypeError("Cancellation must be a callable or None")
    if not callable(approve):
        raise TypeError("An explicit approval callback is required")
    raw = _read_regular_file(source_path, MAX_SOURCE_BYTES, "Extension source")
    if len(raw) > MAX_SOURCE_BYTES:
        raise ValueError("Extension source exceeds 64 KiB")
    source = raw.decode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    review = ReviewRequest(digest, source, requested_capabilities)
    decision = approve(review)
    if (not isinstance(decision, Approval)
            or decision.allow_unsandboxed_code is not True
            or decision.source_sha256 != digest):
        return RunResult("denied", digest)
    grants = decision.granted_capabilities
    if (not isinstance(grants, frozenset)
            or any(not isinstance(item, str) for item in grants)
            or not grants <= set(requested_capabilities)):
        return RunResult("denied", digest, error="invalid_grant")
    if cancelled is not None and cancelled():
        return RunResult("cancelled", digest)
    payload = {"source": source, "capabilities": sorted(grants),
               "max_result_bytes": MAX_RESULT_BYTES}
    if SELECTION_READ_TEXT in grants:
        if selected_text_provider is None:
            return RunResult("error", digest, error="selection_unavailable")
        # Provider errors deliberately propagate to the trusted host. Never
        # fall back to journal reads, clipboard reads or a broader data source.
        selected_text = selected_text_provider()
        if not isinstance(selected_text, str):
            raise TypeError("Selected text provider must return a string")
        if len(selected_text.encode("utf-8")) > MAX_SELECTION_BYTES:
            return RunResult("error", digest, error="selection_too_large")
        payload["selected_text"] = selected_text
    if cancelled is not None and cancelled():
        return RunResult("cancelled", digest)
    encoded = json.dumps(payload).encode("utf-8")
    status, raw_result = (_invoke(encoded, float(timeout)) if cancelled is None
                          else _invoke(encoded, float(timeout), cancelled))
    if status != "ok":
        return RunResult(status, digest)
    try:
        response = json.loads(raw_result)
        if not isinstance(response, dict):
            raise ValueError("invalid response")
        if response.get("status") == "ok" and set(response) == {"status", "text"}:
            text = response["text"]
            if not isinstance(text, str) or len(text.encode("utf-8")) > MAX_RESULT_BYTES:
                return RunResult("output_limit", digest)
            return RunResult("ok", digest, text=text)
        if response == {"status": "output_limit"}:
            return RunResult("output_limit", digest)
        if (response.get("status") == "error" and set(response) == {"status", "error"}
                and isinstance(response["error"], str)
                and len(response["error"]) <= 80
                and response["error"].isidentifier()):
            return RunResult("error", digest, error=response["error"])
    except (ValueError, UnicodeError, RecursionError):
        pass
    return RunResult("error", digest, error="invalid_response")


def main(argv: list[str] | None = None) -> int:
    """Explicit terminal opt-in demo, not part of Spellcursor startup or menus."""
    parser = argparse.ArgumentParser(description=TRUST_WARNING)
    parser.add_argument("source", type=Path, help="Trusted Python source defining run(context)")
    parser.add_argument("--selection-file", type=Path,
                        help="Offer this UTF-8 text file as explicit selected-text input")
    args = parser.parse_args(argv)

    def approve(review: ReviewRequest) -> Approval | None:
        print(review.warning)
        print("Source SHA-256:", review.source_sha256)
        print("Requested capabilities:", ", ".join(review.requested_capabilities) or "none")
        # JSON escaping prevents terminal controls in source from becoming UI.
        print("Exact source (JSON-escaped):", json.dumps(review.source))
        try:
            if input('Type "run unsandboxed Python" to approve this run: ') != "run unsandboxed Python":
                return None
            grants = frozenset()
            if SELECTION_READ_TEXT in review.requested_capabilities:
                print("This supplies the entire chosen text file to this Python code.")
                if input('Type "share selected text" to grant it, or Enter to deny: ') == "share selected text":
                    grants = frozenset({SELECTION_READ_TEXT})
            return Approval(review.source_sha256, True, grants)
        except EOFError:
            return None

    def selected_text() -> str:
        raw = _read_regular_file(args.selection_file, MAX_SELECTION_BYTES, "Selected text input")
        if len(raw) > MAX_SELECTION_BYTES:
            return "x" * (MAX_SELECTION_BYTES + 1)
        return raw.decode("utf-8")

    try:
        result = run_extension(args.source, approve=approve,
            requested_capabilities=(SELECTION_READ_TEXT,) if args.selection_file else (),
            selected_text_provider=selected_text if args.selection_file else None)
    except (OSError, ValueError, RuntimeError) as error:
        print("Runner failed:", type(error).__name__, file=sys.stderr)
        return 1
    # Escape terminal control characters; return values are data, not commands.
    print(json.dumps({"status": result.status, "text": result.text, "error": result.error}))
    return 0 if result.status == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
