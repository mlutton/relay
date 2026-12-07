"""What the events say: for each message, what was asked, who read it, who answered it and who was shown it.

The first `raised` for a message wins. A `read`, `answered` or `shown` for a message with no `raised`
is ignored. The first answer is the earliest by time, then by line order.
"""

from dataclasses import dataclass

from relay.core.types import Event


@dataclass(frozen=True)
class Read:
    by: str
    t: int


@dataclass(frozen=True)
class Answer:
    by: str
    t: int
    comment: str
    digest: str


@dataclass(frozen=True)
class MessageState:
    message: str
    kind: str
    ticket: str
    asker: str
    owner: str
    human: bool
    raised_at: int
    digest: str
    nonce: str
    source: str
    reads: tuple[Read, ...]
    answer: Answer | None
    shown: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class State:
    """`messages` maps a message id to its state; `launched` maps an identity to its owner."""

    messages: dict[str, MessageState]
    launched: dict[str, str]


def launched_map(events: tuple[Event, ...]) -> dict[str, str]:
    """Each launched identity and its owner; the first `launched` for an identity wins."""
    launched = {}
    for event in events:
        if event.name == "launched" and event.get("identity") not in launched:
            launched[event.get("identity")] = event.get("owner")
    return launched


def state(events: tuple[Event, ...]) -> State:
    """The state of every raised message, and the launched map, from the events in line order."""
    raised = {}
    reads = {}
    answers = {}
    shown = {}
    for event in events:
        message = event.get("message")
        if event.name == "raised" and message not in raised:
            raised[message] = event
    for event in events:
        message = event.get("message")
        if message not in raised:
            continue
        if event.name == "read":
            reads.setdefault(message, []).append(Read(event.get("by"), event.t))
        elif event.name == "answered":
            earlier = answers.get(message)
            if earlier is None or event.t < earlier.t:
                answers[message] = Answer(event.get("by"), event.t, event.get("answer"), event.get("hash"))
        elif event.name == "shown":
            seen = shown.setdefault(message, {})
            who = event.get("to")
            seen[who] = max(seen.get(who, event.t), event.t)
    messages = {}
    for message, event in raised.items():
        messages[message] = MessageState(
            message=message,
            kind=event.get("kind"),
            ticket=event.get("ticket"),
            asker=event.get("asker"),
            owner=event.get("owner"),
            human=event.get("human"),
            raised_at=event.t,
            digest=event.get("hash"),
            nonce=event.get("nonce"),
            source=event.get("source"),
            reads=tuple(reads.get(message, ())),
            answer=answers.get(message),
            shown=tuple(sorted(shown.get(message, {}).items())),
        )
    return State(messages, launched_map(events))


def state_of(events: tuple[Event, ...]) -> State:
    """The same as `state`, under a name other modules can import: the core check reads `from relay.core.state import state` as importing a module."""
    return state(events)
