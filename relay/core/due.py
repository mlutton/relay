"""Who owes what, and so what is due for an identity now. A pure function of the record and the time.

For a message the first owner `r0` is the message's owner, or the root when the message is flagged
for a person. The chain is `r0`, then the root (a longer tree comes later). A message escalates to
the root at the earliest of:

- `r0` has not read it by its raise time plus the read clock for its kind;
- the kind needs an answer, `r0` read it, and it is still unanswered at that read plus the answer clock.

A time exactly at a limit counts as past it. When `r0` is the root, escalation changes nothing.

Open message: `r0` owes it while it is unanswered (a read, then an answer where the kind needs one);
the root owes the same once escalated, and `r0` still owes after the escalation. An FYI is closed by
the first read by anyone in the chain. A message that needs an answer is closed by the first answer
for everyone. Answered: only the asker owes anything, a read made at or after the answer, unless the
asker wrote the answer. A read by anyone outside the chain closes nothing.

A notice is due for an identity and message when an obligation exists and the identity was last
shown it, or read it, never or at least `repeat` seconds ago. `due` only reads: it records nothing.
"""

from dataclasses import dataclass

from relay.core.settings import Settings, kind_named, read_clock
from relay.core.state import MessageState, state_of
from relay.core.types import Event


@dataclass(frozen=True)
class Notice:
    """One thing due for one identity. `label` comes from the settings, `ticket` and `message` from their grammars."""

    message: str
    ticket: str
    label: str


@dataclass(frozen=True)
class DueResult:
    """The notices to show now (at most the cap) and how many more there are."""

    notices: tuple[Notice, ...]
    more: int


def _first_read(message: MessageState, identity: str) -> int | None:
    times = [read.t for read in message.reads if read.by == identity]
    if not times:
        return None
    return min(times)


def _escalated(message: MessageState, first: str, needs_answer: bool, read_limit: int, now: int, settings: Settings) -> bool:
    """Whether the message has reached the root by `now`."""
    deadline = message.raised_at + read_limit
    read_at = _first_read(message, first)
    if now >= deadline and (read_at is None or read_at >= deadline):
        return True
    if needs_answer and read_at is not None and now >= read_at + settings.answer:
        return True
    return False


def owing(message: MessageState, now: int, settings: Settings) -> tuple[str, ...]:
    """The identities that owe something on this message at `now`, in the order they owe it."""
    kind = kind_named(settings, message.kind)
    if kind is None:
        return ()
    root = settings.root
    first = root if message.human else message.owner
    chain = (first,) if first == root else (first, root)
    answered = message.answer is not None and kind.needs_answer
    if answered:
        if message.answer.by == message.asker:
            return ()
        read_after = [read for read in message.reads if read.by == message.asker and read.t >= message.answer.t]
        if read_after:
            return ()
        return (message.asker,)
    if not kind.needs_answer:
        if any(read.by in chain for read in message.reads):
            return ()
    if len(chain) == 1:
        return chain
    if _escalated(message, first, kind.needs_answer, read_clock(settings, kind), now, settings):
        return chain
    return (first,)


def _last_seen(message: MessageState, identity: str, since: int | None) -> int | None:
    """The latest time this identity was shown the message or read it, counting only times at or after `since`."""
    times = [t for who, t in message.shown if who == identity]
    times += [read.t for read in message.reads if read.by == identity]
    if since is not None:
        times = [t for t in times if t >= since]
    if not times:
        return None
    return max(times)


def due(events: tuple[Event, ...], now: int, settings: Settings, identity: str) -> DueResult:
    """The notices due for `identity` at `now`: at most the settings' cap, oldest message first, and the count beyond."""
    found = []
    ordered = sorted(state_of(events).messages.values(), key=lambda m: (m.raised_at, m.message))
    for message in ordered:
        if identity not in owing(message, now, settings):
            continue
        kind = kind_named(settings, message.kind)
        since = None
        if message.answer is not None and kind.needs_answer:
            since = message.answer.t
        seen = _last_seen(message, identity, since)
        if seen is not None and now - seen < settings.repeat:
            continue
        found.append(Notice(message.message, message.ticket, kind.label))
    return DueResult(tuple(found[: settings.notices_cap]), max(0, len(found) - settings.notices_cap))


def notice_line(notice: Notice, command: str) -> str:
    """One line: the kind's label, the ticket, the message id and the exact read command, the id in single quotes (a ticket may start with `#` or `-`). Nothing the sender wrote."""
    option_end = " --" if notice.message.startswith("-") else ""
    return "[" + notice.label + "] " + notice.ticket + ": " + command + option_end + " '" + notice.message + "'"


def render_due(result: DueResult, command: str) -> tuple[str, ...]:
    """The lines to print for a due result, with a last line `(+N more)` when there are more."""
    lines = [notice_line(notice, command) for notice in result.notices]
    if result.more > 0:
        lines.append("(+" + str(result.more) + " more)")
    return tuple(lines)
