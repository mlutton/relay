"""The text of a comment the tool posts: how it is hashed, how its nonce is made, how it is built and read back.

A posted body is the heading, then header lines, a blank line and the text:

    ## Relay: help
    relay-from: <identity>
    relay-nonce: <nonce>
    relay-human: yes          (only when flagged for a person)
    relay-answers: <message>  (an answer only)

    <text>

Headers are read only directly under the heading, up to the first blank line, so a text that itself
holds a line like `relay-nonce: ...` is never read as a header.
"""

import hashlib
import re
from dataclasses import dataclass

from relay.core.types import Refusal

_HEADER = re.compile(r"(relay-[a-z]+): (.+)")


@dataclass(frozen=True)
class Parsed:
    """A comment body read back: its heading, the headers under it as (name, value) pairs, and the text."""

    heading: str
    headers: tuple[tuple[str, str], ...]
    text: str


def normalize(text: str) -> str:
    """The text with `\\r\\n` turned into `\\n` and blank lines stripped from both ends (inner lines are kept as they are)."""
    lines = text.replace("\r\n", "\n").split("\n")
    while lines and lines[0].strip() == "":
        lines.pop(0)
    while lines and lines[-1].strip() == "":
        lines.pop()
    return "\n".join(lines)


def text_hash(text: str) -> str:
    """The sha256, as 64 lower-case hex characters, of the UTF-8 bytes of the normalized text."""
    return hashlib.sha256(normalize(text).encode("utf-8", "replace")).hexdigest()


def _nonce(fields: tuple[str, ...]) -> str:
    return hashlib.sha256("\n".join(fields).encode("utf-8", "replace")).hexdigest()[:16]


def raise_nonce(asker: str, ticket: str, kind: str, hash_of_text: str) -> str:
    """The first 16 hex of the sha256 of asker, ticket, kind and the text's hash, one a line. The same words raised again give the same nonce."""
    return _nonce((asker, ticket, kind, hash_of_text))


def answer_nonce(answerer: str, message: str, hash_of_text: str) -> str:
    """The first 16 hex of the sha256 of answerer, message id and the text's hash, one a line."""
    return _nonce((answerer, message, hash_of_text))


def format_body(heading: str, headers: tuple[tuple[str, str], ...], text: str) -> str | Refusal:
    """The body to post: the heading, each header as `name: value`, a blank line, the text.

    A Refusal when the heading or a header holds a line break, which would forge another header.
    """
    for part in (heading,) + tuple(name + value for name, value in headers):
        if "\n" in part or "\r" in part:
            return Refusal("a heading or header holds a line break: not posted")
    lines = [heading] + [name + ": " + value for name, value in headers]
    return "\n".join(lines) + "\n\n" + text


def parse_body(body: str) -> Parsed:
    """A comment body read as the heading, the headers directly under it, and the text.

    Headers are the lines `relay-<name>: <value>` that follow the heading with no gap, up to the
    first blank line; the text is what follows that blank line. When a line between the heading and
    the first blank line is not a header, or there is no blank line, there are no headers and the
    text is everything after the heading. The heading loses one trailing carriage return.
    """
    lines = body.split("\n")
    heading = lines[0].removesuffix("\r")
    headers = []
    index = 1
    while index < len(lines):
        line = lines[index].removesuffix("\r")
        match = _HEADER.fullmatch(line)
        if match is None:
            break
        headers.append((match.group(1), match.group(2)))
        index += 1
    if index < len(lines) and lines[index].strip() == "":
        return Parsed(heading, tuple(headers), "\n".join(lines[index + 1 :]))
    return Parsed(heading, (), "\n".join(lines[1:]))


def header_value(parsed: Parsed, name: str) -> str | None:
    """The value of the first header with this name, or None."""
    for header, value in parsed.headers:
        if header == name:
            return value
    return None
