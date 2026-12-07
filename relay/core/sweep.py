"""Finding comments that carry a fixed heading but were posted without the commands, and when to look.

A comment is a repair when its first line (one trailing carriage return removed) equals a kind's
heading, its author is trusted, its message id has no `raised` event, and its nonce is not already on a raised message (a retry that posted twice is raised once). The nonce is recomputed from the comment's own asker, ticket, kind and text, never read from its header, so a copied header block gives no cover (). The asker and human flag come from the headers under the heading when they are there and well formed; otherwise
the asker is `unknown`, the message goes to the root and is flagged for a person.
"""

from dataclasses import dataclass

from relay.core.body import header_value, parse_body, raise_nonce, text_hash
from relay.core.ids import UNKNOWN, format_message_id, valid_identity
from relay.core.settings import Settings, kind_with_heading
from relay.core.state import state_of
from relay.core.types import Comment, Event


@dataclass(frozen=True)
class Repair:
    """A comment to record as raised: the fields of its `raised` event."""

    message: str
    ticket: str
    kind: str
    asker: str
    owner: str
    human: bool
    digest: str
    nonce: str


def missing(comments: tuple[Comment, ...], events: tuple[Event, ...], settings: Settings) -> tuple[Repair, ...]:
    """The comments that must be raised, oldest first."""
    known = state_of(events)
    found = {}
    seen_nonces = {m.nonce for m in known.messages.values()}
    for comment in sorted(comments, key=lambda c: (c.at, c.ticket, c.comment_id)):
        parsed = parse_body(comment.body)
        kind = kind_with_heading(settings, parsed.heading)
        if kind is None or comment.author not in settings.trusted:
            continue
        message = format_message_id(comment.ticket, comment.comment_id)
        if message is None or message in known.messages or message in found:
            continue
        asker = header_value(parsed, "relay-from")
        human = header_value(parsed, "relay-human") == "yes"
        if asker is None or not valid_identity(asker) or asker == UNKNOWN:
            asker = UNKNOWN
            human = True
        digest = text_hash(parsed.text)
        nonce = raise_nonce(asker, comment.ticket, kind.name, digest)
        owner = known.launched.get(asker)
        if owner is None:
            owner = settings.root
            human = True
        if nonce in seen_nonces:
            continue
        seen_nonces.add(nonce)
        found[message] = Repair(message, comment.ticket, kind.name, asker, owner, human, digest, nonce)
    return tuple(found.values())


def sweep_due(events: tuple[Event, ...], now: int, settings: Settings) -> bool:
    """Whether a sweep is due: none was recorded within the sweep interval (exactly the interval ago counts as past)."""
    last = [event.t for event in events if event.name == "swept"]
    return not last or now - max(last) >= settings.sweep_interval
