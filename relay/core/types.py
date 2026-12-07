"""Plain values that every core module and the shell share. No behaviour beyond reading a field."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Refusal:
    """A decision that says no. `reason` is one line: what was not done and what would fix it."""

    reason: str


@dataclass(frozen=True)
class Corrupt:
    """What `parse_event` returns for a line that is not an event."""

    reason: str


@dataclass(frozen=True)
class CorruptLine:
    """A corrupt line of a record: its number (counting blank lines, from 1) and why."""

    number: int
    reason: str


@dataclass(frozen=True)
class Event:
    """One line of the event record. `fields` holds the keys other than `v`, `t` and `type`, sorted by key."""

    t: int
    name: str
    fields: tuple[tuple[str, str | int | bool], ...]

    def get(self, key: str) -> str | int | bool | None:
        """The value of one field, or None when the event has no such field."""
        for name, value in self.fields:
            if name == key:
                return value
        return None


@dataclass(frozen=True)
class Record:
    """What `parse_record` found: the events in line order and the lines that were not events."""

    events: tuple[Event, ...]
    corrupt: tuple[CorruptLine, ...]


@dataclass(frozen=True)
class Comment:
    """One comment on a ticket, as a store returns it. `at` is whole seconds since the epoch."""

    ticket: str
    comment_id: str
    author: str
    body: str
    at: int
