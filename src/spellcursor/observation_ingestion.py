"""Qt-free snapshot mapping and durable spool-to-journal ingestion.

The caller owns capture lifecycle and presentation. It must enqueue the whole
snapshot before writing capture coverage or draining the spool. This module
never discards a pending row until the journal has accepted it.
"""

from datetime import datetime, timezone


class QueueReadError(RuntimeError):
    """The next pending row could not be read."""


class JournalWriteError(RuntimeError):
    """The journal rejected a row; it remains pending."""


class QueueAcknowledgeError(RuntimeError):
    """The journal accepted a row, but its queue acknowledgement failed."""


def snapshot_observations(snapshot, *, source, identity):
    """Map a scoped snapshot to observations sharing one capture timestamp.

    Per-message provenance takes precedence over provider defaults. Validation
    and atomic batch persistence remain the spool's responsibility.
    """
    at = datetime.now(timezone.utc).isoformat()
    return [dict(scope=snapshot['scope'], message_id=message['id'],
        text=message['text'], author=message.get('author', ''),
        source_time=message.get('source_time', ''),
        source=message.get('source', source),
        identity=message.get('identity', identity), observed_at=at,
        accessible_details=message.get('accessible_details'))
        for message in snapshot['messages']]


def flush_observations(spool, journal):
    """Drain in queue order, stopping at the first storage failure.

    Phase-specific exceptions preserve the storage error as their cause so the
    caller can distinguish a retained write from an uncertain acknowledgement.
    This function does not close either store or change capture state.
    """
    while True:
        try:
            pending = spool.peek()
        except Exception as error:
            raise QueueReadError(str(error)) from error
        if pending is None:
            return
        sequence, observation = pending
        try:
            journal.observe(**observation)
        except Exception as error:
            raise JournalWriteError(str(error)) from error
        try:
            # A crash before acknowledgement replays the identical observation;
            # Journal.observe coalesces identical current state.
            spool.acknowledge(sequence)
        except Exception as error:
            raise QueueAcknowledgeError(str(error)) from error
