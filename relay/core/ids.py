"""The grammars of the names the record holds. Each pattern is matched whole and is ASCII only.

A name that fails its grammar never reaches the record, a notice or a command line. The message id is
`<ticket>:<comment id>`; neither part can hold a colon, so splitting at the last colon is exact.
"""

import re

_IDENTITY = re.compile(r"[a-z0-9][a-z0-9._-]{0,63}")
_TICKET = re.compile(r"[A-Za-z0-9._/#-]{1,64}")
_COMMENT = re.compile(r"[A-Za-z0-9_-]{1,32}")
_KIND = re.compile(r"[a-z][a-z0-9_-]{0,31}")
_HASH64 = re.compile(r"[0-9a-f]{64}")
_HASH16 = re.compile(r"[0-9a-f]{16}")

UNKNOWN = "unknown"
ROOT_WORD = "root"


def valid_identity(name: str) -> bool:
    """A session's name: lower-case letters, digits, dot, underscore, hyphen; 1 to 64 characters; no leading punctuation."""
    return _IDENTITY.fullmatch(name) is not None


def valid_ticket(name: str) -> bool:
    """A ticket's name: 1 to 64 characters from letters, digits and `._/#-`, at least one not a dot."""
    if _TICKET.fullmatch(name) is None:
        return False
    return name.strip(".") != ""


def valid_comment_id(name: str) -> bool:
    """A comment id: 1 to 32 characters from letters, digits, underscore and hyphen."""
    return _COMMENT.fullmatch(name) is not None


def valid_kind_name(name: str) -> bool:
    """A kind's name in the record: a lower-case letter, then up to 31 of letters, digits, underscore, hyphen."""
    return _KIND.fullmatch(name) is not None


def valid_hash64(text: str) -> bool:
    """A sha256 in lower-case hex."""
    return _HASH64.fullmatch(text) is not None


def valid_hash16(text: str) -> bool:
    """A nonce: the first 16 hex characters of a sha256."""
    return _HASH16.fullmatch(text) is not None


def format_message_id(ticket: str, comment_id: str) -> str | None:
    """`<ticket>:<comment id>`, or None when either part fails its grammar."""
    if not valid_ticket(ticket) or not valid_comment_id(comment_id):
        return None
    return ticket + ":" + comment_id


def parse_message_id(text: str) -> tuple[str, str] | None:
    """The ticket and comment id of a message id, split at the last colon, or None when the text is not one."""
    ticket, colon, comment_id = text.rpartition(":")
    if colon == "" or not valid_ticket(ticket) or not valid_comment_id(comment_id):
        return None
    return (ticket, comment_id)
