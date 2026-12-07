"""The event record: its line format, what a line holds, and what a bad line does.

One event is one JSON object with sorted keys: `v` (1), `t` (whole seconds), `type`, and the keys
its type lists, no others. A write is a newline, the line and a newline, at most 4096 bytes in all,
so a torn tail of an earlier write cannot swallow the next event. A corrupt line is skipped and
counted; it never makes a command refuse.

| type     | keys |
|----------|------|
| launched | identity, owner |
| raised   | message, kind, ticket, asker, owner, human, hash, nonce, source |
| read     | message, by |
| answered | message, by, answer, hash |
| shown    | message, to |
| swept    | ok, count |
"""

import json

from relay.core.ids import (
    parse_message_id,
    valid_comment_id,
    valid_hash16,
    valid_hash64,
    valid_identity,
    valid_kind_name,
    valid_ticket,
)
from relay.core.settings import Settings
from relay.core.types import Corrupt, CorruptLine, Event, Record, Refusal

VERSION = 1
LINE_LIMIT = 4096
SOURCES = ("command", "sweep")

_SCHEMA = {
    "launched": (("identity", "identity"), ("owner", "identity")),
    "raised": (
        ("message", "message"),
        ("kind", "kind"),
        ("ticket", "ticket"),
        ("asker", "identity"),
        ("owner", "identity"),
        ("human", "bool"),
        ("hash", "hash64"),
        ("nonce", "hash16"),
        ("source", "source"),
    ),
    "read": (("message", "message"), ("by", "identity")),
    "answered": (
        ("message", "message"),
        ("by", "identity"),
        ("answer", "comment"),
        ("hash", "hash64"),
    ),
    "shown": (("message", "message"), ("to", "identity")),
    "swept": (("ok", "bool"), ("count", "count")),
}


def event_types() -> tuple[str, ...]:
    """The names of the event types, sorted."""
    return tuple(sorted(_SCHEMA))


def make_event(t: int, name: str, fields: dict) -> Event:
    """An event from its time, type and fields, the fields sorted by key. It does not check them; `format_event` does."""
    return Event(t, name, tuple(sorted(fields.items())))


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _value_ok(tag: str, value: object) -> bool:
    """Whether a value fits the kind of value its key takes."""
    if tag == "bool":
        return isinstance(value, bool)
    if tag == "count":
        return _is_int(value) and value >= 0
    if not isinstance(value, str):
        return False
    if tag == "identity":
        return valid_identity(value)
    if tag == "ticket":
        return valid_ticket(value)
    if tag == "comment":
        return valid_comment_id(value)
    if tag == "kind":
        return valid_kind_name(value)
    if tag == "hash64":
        return valid_hash64(value)
    if tag == "hash16":
        return valid_hash16(value)
    if tag == "source":
        return value in SOURCES
    if tag == "message":
        return parse_message_id(value) is not None
    return False


def parse_event(line: str) -> Event | Corrupt:
    """One line (no newline) as an event, or a marker saying why it is not one."""
    try:
        obj = json.loads(line)
    except (ValueError, RecursionError):
        return Corrupt("not JSON")
    if not isinstance(obj, dict):
        return Corrupt("not a JSON object")
    version = obj.get("v")
    if not _is_int(version) or version != VERSION:
        return Corrupt("unknown version")
    t = obj.get("t")
    if not _is_int(t) or t < 0:
        return Corrupt("bad time")
    name = obj.get("type")
    if not isinstance(name, str) or name not in _SCHEMA:
        return Corrupt("unknown type")
    schema = _SCHEMA[name]
    wanted = {"v", "t", "type"} | {key for key, _ in schema}
    missing = sorted(wanted - set(obj))
    if missing:
        return Corrupt("missing key: " + ", ".join(missing))
    extra = sorted(set(obj) - wanted)
    if extra:
        return Corrupt("unexpected key: " + ", ".join(extra))
    for key, tag in schema:
        if not _value_ok(tag, obj[key]):
            return Corrupt("bad value for " + key)
    if name == "raised":
        parts = parse_message_id(obj["message"])
        if parts is None or parts[0] != obj["ticket"]:
            return Corrupt("message does not belong to its ticket")
    return Event(t, name, tuple(sorted((key, obj[key]) for key, _ in schema)))


def format_event(event: Event) -> str | Refusal:
    """The text to append for one event: a newline, the line, a newline. A Refusal when it would not read back as the same event or is over 4096 bytes."""
    obj = {"v": VERSION, "t": event.t, "type": event.name}
    for key, value in event.fields:
        obj[key] = value
    try:
        line = json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    except (TypeError, ValueError):
        return Refusal("the event cannot be written as a record line")
    parsed = parse_event(line)
    if parsed != Event(event.t, event.name, tuple(sorted(event.fields))):
        return Refusal("the event does not read back as itself: not written")
    text = "\n" + line + "\n"
    if len(text.encode("utf-8", "replace")) > LINE_LIMIT:
        return Refusal("the event line is over " + str(LINE_LIMIT) + " bytes: not written")
    return text


def parse_record(text: str) -> Record:
    """Every event of a record's text, in line order, and the lines that were not events.

    A blank line is skipped. A corrupt line (including a line over the 4096-byte limit, which no
    write makes) is skipped and listed with its number, counting blank lines from 1.
    """
    events = []
    corrupt = []
    for number, line in enumerate(text.split("\n"), start=1):
        if line.strip() == "":
            continue
        if len(line.encode("utf-8", "replace")) + 2 > LINE_LIMIT:
            corrupt.append(CorruptLine(number, "line over the limit"))
            continue
        parsed = parse_event(line)
        if isinstance(parsed, Corrupt):
            corrupt.append(CorruptLine(number, parsed.reason))
        else:
            events.append(parsed)
    return Record(tuple(events), tuple(corrupt))


def record_too_large(size: int, settings: Settings) -> bool:
    """Whether a record of this many bytes is over the cap and must be refused unread."""
    return size > settings.record_cap


def file_too_large(size: int, settings: Settings) -> bool:
    """Whether a concern, answer or note file of this many bytes is over the cap."""
    return size > settings.text_cap
