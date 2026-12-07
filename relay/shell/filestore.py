"""A ticket store on disk, for tests and for trying the tool out. Not for real use.

Each comment is a file `<folder>/<ticket, with / # . encoded>/<id>.json` holding `author`, `body`
and `at`. Ids are made by exclusive create, so two posts never share one. Every comment this store
posts has the author `relay-store`; a test makes a foreign comment by writing a file with another
author. The store is the shell's: the core is never handed it.
"""

import json
import os

from relay.core.ids import valid_comment_id, valid_ticket
from relay.core.types import Comment

AUTHOR = "relay-store"
READ_LIMIT = 131072


def encode_ticket(ticket: str) -> str:
    """The folder name of a ticket: `/`, `#` and `.` written as `%2F`, `%23`, `%2E` (a ticket holds no `%`)."""
    return ticket.replace("/", "%2F").replace("#", "%23").replace(".", "%2E")


def decode_ticket(folder: str) -> str:
    """The ticket a folder name stands for."""
    return folder.replace("%2F", "/").replace("%23", "#").replace("%2E", ".")


class FileStore:
    """`post`, `fetch` and `recent` over a folder. `clock` gives the time a post is stamped with."""

    def __init__(self, folder: str, clock) -> None:
        self.folder = folder
        self.clock = clock

    def _ticket_folder(self, ticket: str) -> str:
        return os.path.join(self.folder, encode_ticket(ticket))

    def post(self, ticket: str, body: str) -> Comment:
        """Write a comment and return it. Raises OSError when it cannot."""
        if not valid_ticket(ticket):
            raise ValueError("not a valid ticket name")
        folder = self._ticket_folder(ticket)
        os.makedirs(folder, exist_ok=True)
        at = int(self.clock())
        number = 1
        while True:
            comment_id = "c" + str(number)
            try:
                handle = open(os.path.join(folder, comment_id + ".json"), "x", encoding="utf-8")
            except FileExistsError:
                number += 1
                continue
            with handle:
                json.dump({"author": AUTHOR, "body": body, "at": at}, handle)
            return Comment(ticket, comment_id, AUTHOR, body, at)

    def fetch(self, ticket: str, comment_id: str) -> Comment | None:
        """The comment, or None when there is none (or it is not a comment of this store's shape)."""
        if not valid_ticket(ticket) or not valid_comment_id(comment_id):
            return None
        return self._load(ticket, comment_id, os.path.join(self._ticket_folder(ticket), comment_id + ".json"))

    def recent(self, since: int) -> list[Comment]:
        """Every comment stamped at or after `since`, oldest first. A file that is not a well formed comment is skipped."""
        found = []
        try:
            folders = sorted(os.listdir(self.folder))
        except FileNotFoundError:
            return []
        for name in folders:
            ticket = decode_ticket(name)
            if not valid_ticket(ticket) or encode_ticket(ticket) != name:
                continue
            for entry in sorted(os.listdir(os.path.join(self.folder, name))):
                comment_id, dot, extension = entry.rpartition(".")
                if dot == "" or extension != "json" or not valid_comment_id(comment_id):
                    continue
                comment = self._load(ticket, comment_id, os.path.join(self.folder, name, entry))
                if comment is not None and comment.at >= since:
                    found.append(comment)
        found.sort(key=lambda c: (c.at, c.ticket, c.comment_id))
        return found

    def _load(self, ticket: str, comment_id: str, path: str) -> Comment | None:
        try:
            with open(path, "rb") as handle:
                raw = handle.read(READ_LIMIT + 1)
        except (FileNotFoundError, NotADirectoryError, IsADirectoryError):
            return None
        if len(raw) > READ_LIMIT:
            return None
        try:
            data = json.loads(raw.decode("utf-8", "replace"))
        except ValueError:
            return None
        if not isinstance(data, dict):
            return None
        author, body, at = data.get("author"), data.get("body"), data.get("at")
        if not isinstance(author, str) or not isinstance(body, str):
            return None
        if not isinstance(at, int) or isinstance(at, bool):
            return None
        return Comment(ticket, comment_id, author, body, at)
