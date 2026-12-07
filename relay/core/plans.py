"""The decisions the shell must not make: what to post, whether a retry posts twice, who may answer,
whom `due --for` may name, and what to say and which code to exit with after each failure.

A plan is a value. The shell gathers the facts (the record, the recent comments, the caller), asks
for a plan, and acts on it.
"""

from dataclasses import dataclass

from relay.core.body import (
    answer_nonce,
    format_body,
    header_value,
    normalize,
    parse_body,
    raise_nonce,
    text_hash,
)
from relay.core.identity import Identity
from relay.core.ids import ROOT_WORD, parse_message_id, valid_identity, valid_ticket
from relay.core.settings import Settings, all_headings, kind_named
from relay.core.state import state_of
from relay.core.types import Comment, Event, Refusal


@dataclass(frozen=True)
class Post:
    """A comment to post: its body, its nonce and the hash of its text."""

    body: str
    nonce: str
    digest: str


@dataclass(frozen=True)
class AlreadyRaised:
    message: str


@dataclass(frozen=True)
class AlreadyAnswered:
    """The message was answered by `by`; the shell refuses and prints the read view."""

    message: str
    by: str


@dataclass(frozen=True)
class RecordOnly:
    """The comment was posted by an earlier try and never recorded: record it, post nothing."""

    comment: Comment
    post: Post
    human: bool


@dataclass(frozen=True)
class Send:
    post: Post


@dataclass(frozen=True)
class Target:
    """Whom `due` prints for, and whether the showings are recorded."""

    identity: str
    record_shown: bool


def compose_raise(asker: str, ticket: str, kind: str, human: bool, text: str, settings: Settings) -> Post | Refusal:
    """The comment that raises a message: the kind's heading, `relay-from`, `relay-nonce`, `relay-human` when flagged, a blank line, the text."""
    found = kind_named(settings, kind)
    if found is None:
        return Refusal("the kind '" + kind + "' is not one of the kinds in use")
    digest = text_hash(text)
    nonce = raise_nonce(asker, ticket, kind, digest)
    headers = (("relay-from", asker), ("relay-nonce", nonce))
    if human:
        headers += (("relay-human", "yes"),)
    body = format_body(found.heading, headers, text)
    if isinstance(body, Refusal):
        return body
    return Post(body, nonce, digest)


def compose_answer(by: str, message: str, text: str, settings: Settings) -> Post | Refusal:
    """The comment that answers a message: the answer heading, `relay-from`, `relay-nonce`, `relay-answers`, a blank line, the text."""
    digest = text_hash(text)
    nonce = answer_nonce(by, message, digest)
    headers = (("relay-from", by), ("relay-nonce", nonce), ("relay-answers", message))
    body = format_body(settings.answer_heading, headers, text)
    if isinstance(body, Refusal):
        return body
    return Post(body, nonce, digest)


def _recent(comments: tuple[Comment, ...], now: int, settings: Settings) -> list[Comment]:
    return [c for c in comments if c.author in settings.trusted and c.at >= now - settings.repair_window]


def plan_raise(
    events: tuple[Event, ...],
    comments: tuple[Comment, ...],
    asker: str,
    ticket: str,
    kind: str,
    human: bool,
    text: str,
    now: int,
    settings: Settings,
) -> Refusal | AlreadyRaised | RecordOnly | Send:
    """What `raise` does. Raising the same words twice from one asker to one ticket is "already raised", whatever the flag for a person: to raise again or to flag it, change a word."""
    if asker == settings.root or asker == ROOT_WORD:
        return Refusal("the root does not raise a message; post a plain note instead")
    if not valid_identity(asker) or asker not in state_of(events).launched:
        return Refusal("the asker has no launch record, so its owner is not known")
    if not valid_ticket(ticket):
        return Refusal("the ticket's name is not valid")
    if normalize(text) == "":
        return Refusal("the concern is empty")
    post = compose_raise(asker, ticket, kind, human, text, settings)
    if isinstance(post, Refusal):
        return post
    for message in state_of(events).messages.values():
        if message.nonce == post.nonce:
            return AlreadyRaised(message.message)
    heading = kind_named(settings, kind).heading
    for comment in _recent(comments, now, settings):
        parsed = parse_body(comment.body)
        if (
            comment.ticket == ticket
            and parsed.heading == heading
            and header_value(parsed, "relay-nonce") == post.nonce
            and text_hash(parsed.text) == post.digest
        ):
            return RecordOnly(comment, post, header_value(parsed, "relay-human") == "yes")
    return Send(post)


def plan_answer(
    events: tuple[Event, ...],
    comments: tuple[Comment, ...],
    by: str,
    message: str,
    text: str,
    now: int,
    settings: Settings,
) -> Refusal | AlreadyAnswered | RecordOnly | Send:
    """What `answer` does. Only the message's owner or the root may answer, even a message flagged for a person."""
    if parse_message_id(message) is None:
        return Refusal("the message id is not valid")
    known = state_of(events).messages.get(message)
    if known is None:
        return Refusal("no such message in the record")
    kind = kind_named(settings, known.kind)
    if kind is None or not kind.needs_answer:
        return Refusal("this message needs a read only and takes no answer")
    if known.answer is not None:
        return AlreadyAnswered(message, known.answer.by)
    if by != known.owner and by != settings.root:
        return Refusal("only the message's owner or the root may answer it")
    if normalize(text) == "":
        return Refusal("the answer is empty")
    post = compose_answer(by, message, text, settings)
    if isinstance(post, Refusal):
        return post
    for comment in _recent(comments, now, settings):
        parsed = parse_body(comment.body)
        if (
            comment.ticket == known.ticket
            and parsed.heading == settings.answer_heading
            and header_value(parsed, "relay-nonce") == post.nonce
            and header_value(parsed, "relay-answers") == message
            and text_hash(parsed.text) == post.digest
        ):
            return RecordOnly(comment, post, False)
    return Send(post)


def note_refusal(text: str, settings: Settings) -> Refusal | None:
    """None when a plain note may be posted as it is. Refused: an empty note, and one whose first line, or first line that is not blank, is a fixed heading (a store may trim blank lines, and the sweep would raise it)."""
    if normalize(text) == "":
        return Refusal("the note is empty")
    first = ""
    for line in text.split("\n"):
        if line.strip() != "":
            first = line
            break
    if first.strip() in all_headings(settings):
        return Refusal("a note may not start with a fixed heading; use raise or answer")
    return None


def show_target(caller: Identity, asked_for: str | None, settings: Settings) -> Target | Refusal:
    """Whom `due` prints for. Anyone may ask for themselves; only the root may ask for another identity, which prints and records nothing."""
    if asked_for is None or asked_for == caller.name:
        return Target(caller.name, True)
    if not caller.is_root:
        return Refusal("only the root may ask for another identity's notices")
    if not valid_identity(asked_for):
        return Refusal("the identity asked for is not a valid name")
    return Target(asked_for, False)


_STEP_LINES = {
    ("raise", "ticket"): "the comment was not posted and nothing was recorded; run the same command again",
    ("answer", "ticket"): "the answer was not posted and nothing was recorded; run the same command again",
    ("note", "ticket"): "the note was not posted; run the same command again",
    ("read", "ticket"): "the text could not be fetched, so nothing of it is printed and nothing was recorded; run the same command again",
    ("sweep", "ticket"): "the recent comments could not be listed and nothing was recorded; run the same command again",
}

_COMMANDS = ("raise", "read", "answer", "note", "due", "sweep", "launch")


def after_failure(command: str, step: str, posted: bool) -> tuple[int, str]:
    """The exit code and the one line to print when a step failed. `posted` says a ticket step already succeeded.

    Codes: 2 an argument or a file argument is not usable; 4 the ticket step failed, nothing was
    recorded; 5 the record could not be read or written; 1 for a command or step this table does
    not know, which is a bug.
    """
    if command not in _COMMANDS:
        return (1, "unforeseen: no such command in the failure table")
    if step == "argument":
        return (2, "not done: an argument or a file given is not usable; fix it and run the command again")
    if step == "record_read":
        return (5, "not done: the record could not be read; nothing was posted")
    if step == "ticket":
        line = _STEP_LINES.get((command, "ticket"))
        if line is None:
            return (1, "unforeseen: this command has no ticket step")
        return (4, line)
    if step == "record_write":
        if command == "note":
            return (1, "unforeseen: this command has no record step")
        if command in ("raise", "answer"):
            if posted:
                return (5, "the comment was posted but the record could not be written; run the same command again: it records without posting twice")
            return (5, "the record could not be written, and this run posted no comment; run the same command again")
        if command == "due":
            return (5, "the notices above were printed but not recorded; they will show again")
        if command == "read":
            return (5, "the read could not be recorded, so nothing of the text is printed; run the same command again")
        return (5, "the record could not be written; run the same command again")
    return (1, "unforeseen: no such step in the failure table")
