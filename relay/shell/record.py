"""The event record on disk: read it whole (capped), append one event as one write.

Appending is one `os.write` of one line (a newline, the line, a newline, at most 4096 bytes) to a
file opened with `O_APPEND`. On a local file system such a write lands whole and in order even when
two processes append at once, so there is no lock.
"""

import os

from relay.core.events import format_event, record_too_large
from relay.core.settings import Settings
from relay.core.types import Event, Refusal


class RecordError(Exception):
    """The record could not be read or written; the message is one line saying why."""


def read_record(path: str, settings: Settings) -> str:
    """The record's text. A file that does not exist is an empty record. Over the cap, or unreadable, is a RecordError."""
    try:
        with open(path, "rb") as handle:
            raw = handle.read(settings.record_cap + 1)
    except FileNotFoundError:
        return ""
    except OSError as error:
        raise RecordError("the record could not be read") from error
    if record_too_large(len(raw), settings):
        raise RecordError("the record is over " + str(settings.record_cap) + " bytes and is not read")
    return raw.decode("utf-8", "replace")


def append_event(path: str, event: Event) -> None:
    """Append one event as one write. A RecordError when it is not written whole."""
    text = format_event(event)
    if isinstance(text, Refusal):
        raise RecordError(text.reason)
    data = text.encode("utf-8")
    try:
        descriptor = os.open(path, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    except OSError as error:
        raise RecordError("the record could not be opened for appending") from error
    try:
        written = os.write(descriptor, data)
    except OSError as error:
        raise RecordError("the record could not be written") from error
    finally:
        os.close(descriptor)
    if written != len(data):
        raise RecordError("the record was written only in part")
