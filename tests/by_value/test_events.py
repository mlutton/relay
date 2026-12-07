"""The event record: round trip of every type, what a bad line does, and the caps."""

import json
import unittest

from relay.core.events import (
    LINE_LIMIT,
    file_too_large,
    format_event,
    make_event,
    parse_event,
    parse_record,
    record_too_large,
)
from relay.core.settings import DEFAULT_SETTINGS
from relay.core.types import Corrupt, CorruptLine, Event, Refusal
from support import answered, launched, raised, read, shown, swept


def all_types():
    return [launched(5), raised(6), read(7), answered(8), shown(9), swept(10, ok=False, count=3)]


class EventLines(unittest.TestCase):
    def test_every_type_round_trips_through_its_line(self):
        for event in all_types():
            with self.subTest(type=event.name):
                text = format_event(event)
                self.assertIsInstance(text, str)
                self.assertTrue(text.startswith("\n") and text.endswith("\n"))
                self.assertEqual(parse_event(text.strip("\n")), event)

    def test_a_line_has_sorted_keys_and_the_version(self):
        text = format_event(read(7, message="t1:c1", by="bob"))
        self.assertEqual(text, '\n{"by":"bob","message":"t1:c1","t":7,"type":"read","v":1}\n')

    def test_a_write_over_4096_bytes_is_refused_and_one_at_the_limit_is_not(self):
        # names are held to their grammars, so a real event is far under the limit; only a swept
        # event's count (an integer of 4200 digits, under Python's own 4300-digit limit) can pass it
        small = format_event(swept(1, ok=True, count=1))
        self.assertIsInstance(small, str)
        self.assertLessEqual(len(small.encode("utf-8")), LINE_LIMIT)
        too_big = make_event(1, "swept", {"ok": True, "count": 10 ** 4200})
        self.assertIsInstance(format_event(too_big), Refusal)

    def test_the_limit_is_exact_a_write_of_4096_bytes_is_kept_and_4097_is_refused(self):
        sizes = {}
        for digits in range(4000, 4100):
            text = format_event(make_event(1, "swept", {"ok": True, "count": 10 ** (digits - 1)}))
            if isinstance(text, str):
                sizes[len(text.encode("utf-8"))] = text
        self.assertIn(LINE_LIMIT, sizes)
        self.assertNotIn(LINE_LIMIT + 1, sizes)
        self.assertEqual(parse_record(sizes[LINE_LIMIT]).corrupt, ())
        self.assertEqual(len(parse_record(sizes[LINE_LIMIT]).events), 1)

    def test_an_event_that_would_not_read_back_as_itself_is_refused(self):
        rows = [
            make_event(1, "nonesuch", {}),
            make_event(1, "read", {"message": "t1:c1"}),
            make_event(1, "read", {"message": "t1:c1", "by": "Bob"}),
            make_event(1, "read", {"message": "t1:c1", "by": "bob", "extra": "x"}),
            make_event(-1, "read", {"message": "t1:c1", "by": "bob"}),
            make_event(1, "swept", {"ok": 1, "count": 0}),
            make_event(1, "read", {"message": "t1:c1", "by": {"a"}}),
        ]
        for event in rows:
            with self.subTest(event=event):
                self.assertIsInstance(format_event(event), Refusal)

    def test_the_plain_event_is_accepted_before_the_bad_ones_are_refused(self):
        self.assertIsInstance(format_event(read(1)), str)


class BadLines(unittest.TestCase):
    def line(self, **changes):
        obj = {"v": 1, "t": 1, "type": "read", "message": "t1:c1", "by": "bob"}
        obj.update(changes)
        return json.dumps(obj)

    def test_the_plain_line_is_an_event(self):
        self.assertIsInstance(parse_event(self.line()), Event)

    def test_each_kind_of_bad_line_is_corrupt_with_its_reason(self):
        rows = [
            ("not json", "not JSON"),
            ("[1]", "not a JSON object"),
            ("[" * 100000, "not JSON"),
            (self.line(v=2), "unknown version"),
            (self.line(v=True), "unknown version"),
            (self.line(t="1"), "bad time"),
            (self.line(t=True), "bad time"),
            (self.line(t=-1), "bad time"),
            (self.line(t=1.5), "bad time"),
            (self.line(type="nonesuch"), "unknown type"),
            (self.line(type=3), "unknown type"),
            (self.line(extra="x"), "unexpected key: extra"),
            (json.dumps({"v": 1, "t": 1, "type": "read", "by": "bob"}), "missing key: message"),
            (self.line(by="Bob"), "bad value for by"),
            (self.line(message="t1"), "bad value for message"),
            (self.line(by=None), "bad value for by"),
        ]
        for text, reason in rows:
            with self.subTest(text=text[:40]):
                parsed = parse_event(text)
                self.assertEqual(parsed, Corrupt(reason))

    def test_a_raised_event_whose_message_belongs_to_another_ticket_is_corrupt(self):
        obj = json.loads(format_event(raised(1, message="t1:c1")))
        obj["ticket"] = "t2"
        self.assertEqual(parse_event(json.dumps(obj)), Corrupt("message does not belong to its ticket"))

    def test_a_bool_is_not_a_count_and_a_count_is_not_negative(self):
        base = {"v": 1, "t": 1, "type": "swept", "ok": True, "count": 2}
        self.assertIsInstance(parse_event(json.dumps(base)), Event)
        self.assertEqual(parse_event(json.dumps({**base, "count": True})), Corrupt("bad value for count"))
        self.assertEqual(parse_event(json.dumps({**base, "count": -1})), Corrupt("bad value for count"))
        self.assertEqual(parse_event(json.dumps({**base, "ok": 1})), Corrupt("bad value for ok"))


class Records(unittest.TestCase):
    def text(self, *events):
        return "".join(format_event(e) for e in events)

    def test_a_clean_record_has_every_event_in_order_and_no_corrupt_line(self):
        events = all_types()
        record = parse_record(self.text(*events))
        self.assertEqual(record.events, tuple(events))
        self.assertEqual(record.corrupt, ())

    def test_a_corrupt_line_is_skipped_and_counted_with_its_number(self):
        text = format_event(read(1)) + "garbage\n" + format_event(read(2))
        record = parse_record(text)
        self.assertEqual([e.t for e in record.events], [1, 2])
        # the write starts with a newline: line 1 is blank, line 2 the first event, line 3 the garbage
        self.assertEqual(record.corrupt, (CorruptLine(3, "not JSON"),))

    def test_a_torn_tail_then_an_appended_event_accounts_for_both_lines(self):
        torn = format_event(read(1))[:-10]
        record = parse_record(self.text(raised(0)) + torn + format_event(read(2)))
        self.assertEqual([e.name for e in record.events], ["raised", "read"])
        self.assertEqual(len(record.corrupt), 1)
        self.assertEqual(record.corrupt[0].reason, "not JSON")

    def test_a_blank_line_is_skipped_and_an_empty_record_has_nothing(self):
        self.assertEqual(parse_record(""), parse_record("\n\n  \n"))
        self.assertEqual(parse_record("").events, ())

    def test_a_line_over_the_limit_is_corrupt_even_when_it_is_an_event(self):
        padded = json.dumps({"v": 1, "t": 1, "type": "swept", "ok": True, "count": 10 ** 4200})
        self.assertGreater(len(padded), LINE_LIMIT)
        self.assertIsInstance(parse_event(padded), Event)
        record = parse_record(padded)
        self.assertEqual(record.events, ())
        self.assertEqual(record.corrupt, (CorruptLine(1, "line over the limit"),))

    def test_a_line_of_bytes_that_is_not_text_does_not_stop_the_parse(self):
        record = parse_record("\ud800 broken\n" + format_event(read(3)))
        self.assertEqual([e.t for e in record.events], [3])
        self.assertEqual(len(record.corrupt), 1)


class Caps(unittest.TestCase):
    def test_a_record_over_the_cap_is_too_large_and_one_at_the_cap_is_not(self):
        cap = DEFAULT_SETTINGS.record_cap
        self.assertFalse(record_too_large(cap, DEFAULT_SETTINGS))
        self.assertTrue(record_too_large(cap + 1, DEFAULT_SETTINGS))
        self.assertFalse(record_too_large(0, DEFAULT_SETTINGS))

    def test_a_text_file_over_the_cap_is_too_large_and_one_at_the_cap_is_not(self):
        cap = DEFAULT_SETTINGS.text_cap
        self.assertFalse(file_too_large(cap, DEFAULT_SETTINGS))
        self.assertTrue(file_too_large(cap + 1, DEFAULT_SETTINGS))


if __name__ == "__main__":
    unittest.main()
