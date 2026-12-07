"""The file store and the record appender: what they keep, what they skip, what they refuse."""

import json
import os
import shutil
import tempfile
import unittest

from relay.core.events import make_event, parse_record
from relay.core.settings import DEFAULT_SETTINGS
from relay.shell.filestore import AUTHOR, FileStore, decode_ticket, encode_ticket
from relay.shell.record import RecordError, append_event, read_record


class Folder(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="relay-test-")
        self.addCleanup(shutil.rmtree, self.dir, True)


class TheStore(Folder):
    def store(self, now=100):
        return FileStore(os.path.join(self.dir, "s"), lambda: now)

    def test_a_post_is_returned_and_can_be_fetched_with_the_fixed_author(self):
        store = self.store()
        posted = store.post("proj/9", "body text")
        self.assertEqual((posted.ticket, posted.comment_id, posted.author, posted.body, posted.at),
                         ("proj/9", "c1", AUTHOR, "body text", 100))
        self.assertEqual(store.fetch("proj/9", "c1"), posted)

    def test_ids_never_repeat_even_for_two_stores_on_one_folder(self):
        a, b = self.store(), self.store()
        ids = [a.post("t1", "x").comment_id, b.post("t1", "y").comment_id, a.post("t1", "z").comment_id]
        self.assertEqual(ids, ["c1", "c2", "c3"])

    def test_a_ticket_is_encoded_so_no_part_of_it_is_a_path(self):
        self.assertEqual(encode_ticket("a/../b"), "a%2F%2E%2E%2Fb")
        self.assertEqual(encode_ticket("#12"), "%2312")
        for ticket in ("a/b", "#1", "a.b", "..x", "-t"):
            with self.subTest(ticket=ticket):
                self.assertEqual(decode_ticket(encode_ticket(ticket)), ticket)
        store = self.store()
        store.post("a/../b", "x")
        self.assertEqual(os.listdir(os.path.join(self.dir, "s")), ["a%2F%2E%2E%2Fb"])
        self.assertFalse(os.path.exists(os.path.join(self.dir, "b")))

    def test_a_fetch_of_nothing_a_bad_name_or_a_bad_file_is_none(self):
        store = self.store()
        store.post("t1", "x")
        self.assertIsNone(store.fetch("t1", "c9"))
        self.assertIsNone(store.fetch("t9", "c1"))
        self.assertIsNone(store.fetch("t1", "../c1"))
        self.assertIsNone(store.fetch("", "c1"))
        with open(os.path.join(self.dir, "s", "t1", "c2.json"), "w") as handle:
            handle.write("not json")
        self.assertIsNone(store.fetch("t1", "c2"))
        with open(os.path.join(self.dir, "s", "t1", "c3.json"), "w") as handle:
            json.dump({"author": 1, "body": "x", "at": 1}, handle)
        self.assertIsNone(store.fetch("t1", "c3"))

    def test_recent_lists_comments_at_or_after_a_time_oldest_first_and_skips_what_is_not_a_comment(self):
        early = FileStore(os.path.join(self.dir, "s"), lambda: 10)
        late = FileStore(os.path.join(self.dir, "s"), lambda: 20)
        early.post("t2", "old")
        late.post("t1", "new")
        os.makedirs(os.path.join(self.dir, "s", "stray folder"))
        with open(os.path.join(self.dir, "s", "t1", "notes.txt"), "w") as handle:
            handle.write("x")
        with open(os.path.join(self.dir, "s", "t1", "bad name.json"), "w") as handle:
            handle.write("{}")
        self.assertEqual([c.body for c in self.store().recent(0)], ["old", "new"])
        self.assertEqual([c.body for c in self.store().recent(20)], ["new"])
        self.assertEqual(self.store().recent(21), [])

    def test_recent_on_a_store_folder_that_does_not_exist_is_empty(self):
        self.assertEqual(FileStore(os.path.join(self.dir, "none"), lambda: 1).recent(0), [])

    def test_a_post_to_a_bad_ticket_is_refused(self):
        with self.assertRaises(ValueError):
            self.store().post("a b", "x")


class TheRecord(Folder):
    def test_an_appended_event_reads_back_and_a_missing_file_is_an_empty_record(self):
        path = os.path.join(self.dir, "events.jsonl")
        self.assertEqual(read_record(path, DEFAULT_SETTINGS), "")
        append_event(path, make_event(1, "swept", {"ok": True, "count": 0}))
        append_event(path, make_event(2, "swept", {"ok": False, "count": 0}))
        record = parse_record(read_record(path, DEFAULT_SETTINGS))
        self.assertEqual([e.t for e in record.events], [1, 2])
        self.assertEqual(record.corrupt, ())

    def test_an_event_that_is_not_valid_is_refused_and_nothing_is_written(self):
        path = os.path.join(self.dir, "events.jsonl")
        with self.assertRaises(RecordError):
            append_event(path, make_event(1, "nonesuch", {}))
        self.assertFalse(os.path.exists(path))

    def test_a_folder_that_is_missing_or_a_file_that_is_a_folder_is_a_record_error(self):
        with self.assertRaises(RecordError):
            append_event(os.path.join(self.dir, "no", "events.jsonl"), make_event(1, "swept", {"ok": True, "count": 0}))
        with self.assertRaises(RecordError):
            read_record(self.dir, DEFAULT_SETTINGS)

    def test_a_record_exactly_at_the_cap_is_read_and_one_byte_over_is_refused(self):
        import dataclasses

        small = dataclasses.replace(DEFAULT_SETTINGS, record_cap=10)
        path = os.path.join(self.dir, "events.jsonl")
        with open(path, "w") as handle:
            handle.write("x" * 10)
        self.assertEqual(read_record(path, small), "x" * 10)
        with open(path, "w") as handle:
            handle.write("x" * 11)
        with self.assertRaises(RecordError):
            read_record(path, small)


if __name__ == "__main__":
    unittest.main()
