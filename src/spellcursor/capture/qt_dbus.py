"""Compatibility for completed asynchronous calls across Qt Python bindings."""


def completed_reply(call):
    """PySide exposes replies on watchers; PyQt requires a reply wrapper."""
    if hasattr(call, 'reply'):
        return call
    from qtpy.QtDBus import QDBusPendingReply
    return QDBusPendingReply(call)
