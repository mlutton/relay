"""The settings of this slice: one frozen value of constants. An adapter passes its own to the shell.

Times are whole seconds. A time exactly at a limit counts as past it: a message raised at 0 with a
read clock of 600 is overdue at 600.
"""

from dataclasses import dataclass

from relay.core.ids import ROOT_WORD, UNKNOWN, valid_identity, valid_kind_name
from relay.core.types import Refusal


@dataclass(frozen=True)
class Kind:
    """A kind of message: its name in the record, the exact first line of its comment, whether it needs an answer."""

    name: str
    heading: str
    label: str
    needs_answer: bool


@dataclass(frozen=True)
class Settings:
    read: int
    fyi_read: int
    answer: int
    repeat: int
    sweep_interval: int
    sweep_window: int
    repair_window: int
    record_cap: int
    text_cap: int
    print_cap: int
    notices_cap: int
    root: str
    trusted: tuple[str, ...]
    kinds: tuple[Kind, ...]
    answer_heading: str


DEFAULT_SETTINGS = Settings(
    read=600,
    fyi_read=3600,
    answer=1800,
    repeat=600,
    sweep_interval=300,
    sweep_window=86400,
    repair_window=86400,
    record_cap=16777216,
    text_cap=16384,
    print_cap=32768,
    notices_cap=20,
    root="person",
    trusted=("relay-store",),
    kinds=(
        Kind(name="help", heading="## Relay: help", label="help needed", needs_answer=True),
        Kind(name="fyi", heading="## Relay: fyi", label="for your information", needs_answer=False),
    ),
    answer_heading="## Relay: answer",
)


def kind_named(settings: Settings, name: str) -> Kind | None:
    """The kind with this name, or None."""
    for kind in settings.kinds:
        if kind.name == name:
            return kind
    return None


def kind_with_heading(settings: Settings, heading: str) -> Kind | None:
    """The kind whose comment starts with exactly this heading, or None."""
    for kind in settings.kinds:
        if kind.heading == heading:
            return kind
    return None


def all_headings(settings: Settings) -> tuple[str, ...]:
    """Every fixed heading: each kind's and the answer's."""
    return tuple(kind.heading for kind in settings.kinds) + (settings.answer_heading,)


def read_clock(settings: Settings, kind: Kind) -> int:
    """Seconds an owner has to read a message of this kind: `read` if the kind needs an answer, else `fyi_read`."""
    if kind.needs_answer:
        return settings.read
    return settings.fyi_read


def check_settings(settings: Settings) -> Refusal | None:
    """None when these settings can be used, else why not. An adapter's settings are checked once, before any command runs.

    Refused: a root that is not a valid identity, `unknown` or the word `root`; no kind; a kind name
    outside the kind grammar or repeated; an empty or repeated heading, or one with edge whitespace or a line break (the answer's included); a label that is empty or has a line break; a
    non-positive time or cap; no trusted author.
    """
    if not valid_identity(settings.root) or settings.root in (UNKNOWN, ROOT_WORD):
        return Refusal("the root's name is not usable as an identity")
    if not settings.kinds:
        return Refusal("no kind of message is defined")
    names = [kind.name for kind in settings.kinds]
    if not all(valid_kind_name(name) for name in names) or len(set(names)) != len(names):
        return Refusal("a kind name is outside the kind grammar or repeated")
    headings = list(all_headings(settings))
    if any(h != h.strip() or h == "" or "\n" in h or "\r" in h for h in headings) or len(set(headings)) != len(headings):
        return Refusal("a heading is empty, repeated, has edge whitespace or holds a line break")
    if any(k.label.strip() == "" or "\n" in k.label or "\r" in k.label for k in settings.kinds):
        return Refusal("a kind's label is empty or holds a line break")
    numbers = (settings.read, settings.fyi_read, settings.answer, settings.repeat, settings.sweep_interval,
               settings.sweep_window, settings.repair_window, settings.record_cap, settings.text_cap,
               settings.print_cap, settings.notices_cap)
    if not all(isinstance(n, int) and not isinstance(n, bool) and n > 0 for n in numbers):
        return Refusal("a time or a cap is not a positive whole number")
    if not settings.trusted or any(a.strip() == "" for a in settings.trusted):
        return Refusal("no author is trusted, or a trusted author is empty")
    return None
