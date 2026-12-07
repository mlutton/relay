"""Builders of whole events for the tests of the record: one place that makes a full, valid input.

Each builder returns an `Event` with every key its type needs, so a test names only what it varies.
Not a test module: the suite finds tests by the `test_` prefix.
"""

from relay.core.events import make_event

H64 = "a" * 64
H16 = "b" * 16


def launched(t=0, identity="alice", owner="person"):
    return make_event(t, "launched", {"identity": identity, "owner": owner})


def raised(t=0, message="t1:c1", kind="help", asker="alice", owner="bob", human=False,
           digest=H64, nonce=H16, source="command"):
    ticket = message.rpartition(":")[0]
    return make_event(t, "raised", {
        "message": message, "kind": kind, "ticket": ticket, "asker": asker, "owner": owner,
        "human": human, "hash": digest, "nonce": nonce, "source": source,
    })


def read(t=0, message="t1:c1", by="bob"):
    return make_event(t, "read", {"message": message, "by": by})


def answered(t=0, message="t1:c1", by="bob", answer="c2", digest=H64):
    return make_event(t, "answered", {"message": message, "by": by, "answer": answer, "hash": digest})


def shown(t=0, message="t1:c1", to="bob"):
    return make_event(t, "shown", {"message": message, "to": to})


def swept(t=0, ok=True, count=0):
    return make_event(t, "swept", {"ok": ok, "count": count})


def comment(ticket="t1", comment_id="c1", author="relay-store", body="", at=0):
    from relay.core.types import Comment

    return Comment(ticket, comment_id, author, body, at)
