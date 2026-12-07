"""Who is calling, and who may be launched. Nobody is the root by default, and an unknown caller is refused.

The commands cannot prove who is calling: every session runs as the same user. The guard is the
launch record (only a launcher writes it) and a rule that no session claims the root.
"""

from dataclasses import dataclass

from relay.core.ids import ROOT_WORD, UNKNOWN, valid_identity
from relay.core.settings import Settings
from relay.core.state import launched_map
from relay.core.types import Event, Refusal


@dataclass(frozen=True)
class Identity:
    """A resolved caller: its name and whether it is the root."""

    name: str
    is_root: bool


def resolve_identity(events: tuple[Event, ...], claim: str, settings: Settings, *, as_root: bool = False) -> Identity | Refusal:
    """The caller a claim names. `as_root` is its own argument (the shell's `--as-root`); a name claim is never the root.

    A name with no `launched` event is refused, with one line saying what was not established and
    what would fix it. `unknown` and the root's name are refused even when a record holds a launch for them.
    """
    if as_root is True:
        return Identity(settings.root, True)
    if not valid_identity(claim):
        return Refusal("the caller's name is not a valid identity; give the name the session was launched with")
    if claim in (UNKNOWN, ROOT_WORD, settings.root):
        return Refusal(
            "'" + claim + "' is reserved and cannot be a caller by name; "
            "run as the root with the root's own option, or use the name the session was launched with"
        )
    if claim not in launched_map(events):
        return Refusal(
            "cannot establish who is calling: '" + claim + "' has no launch record; "
            "launch the session so its identity is recorded, or run as the root"
        )
    return Identity(claim, False)


def check_launch(events: tuple[Event, ...], identity: str, owner: str, settings: Settings) -> Refusal | None:
    """None when this launch may be recorded, else the reason it may not.

    Refused: a name out of grammar, `unknown`, the root's name, the word `root`, an identity already
    launched, and an owner that is neither launched nor the root.
    """
    if not valid_identity(identity):
        return Refusal("the identity is not a valid name")
    if identity == UNKNOWN:
        return Refusal("the identity 'unknown' is reserved and cannot be launched")
    if identity == settings.root or identity == ROOT_WORD:
        return Refusal("the identity names the root and cannot be launched")
    launched = launched_map(events)
    if identity in launched:
        return Refusal("the identity is already launched")
    if not valid_identity(owner):
        return Refusal("the owner is not a valid name")
    if owner != settings.root and owner not in launched:
        return Refusal("the owner is neither launched nor the root")
    return None


def owner_of(events: tuple[Event, ...], identity: str, settings: Settings) -> str:
    """The owner recorded when `identity` was launched; the root when there is none."""
    return launched_map(events).get(identity, settings.root)
