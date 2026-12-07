"""State from events: first raised wins, unknown messages ignored, first answer by time then order."""

import unittest

from relay.core.state import Answer, Read, state
from support import H16, H64, answered, launched, raised, read, shown, swept


class MessageState(unittest.TestCase):
    def test_one_raised_message_has_its_fields_and_nothing_else_yet(self):
        s = state((raised(10, message="t1:c1", kind="fyi", asker="alice", owner="bob", human=True),))
        m = s.messages["t1:c1"]
        self.assertEqual((m.kind, m.ticket, m.asker, m.owner, m.human, m.raised_at),
                         ("fyi", "t1", "alice", "bob", True, 10))
        self.assertEqual((m.digest, m.nonce, m.source), (H64, H16, "command"))
        self.assertEqual((m.reads, m.answer, m.shown), ((), None, ()))

    def test_the_first_raised_for_a_message_wins(self):
        s = state((raised(1, kind="help", owner="bob"), raised(2, kind="fyi", owner="carol")))
        self.assertEqual(s.messages["t1:c1"].kind, "help")
        self.assertEqual(s.messages["t1:c1"].owner, "bob")
        self.assertEqual(s.messages["t1:c1"].raised_at, 1)

    def test_a_read_answer_or_showing_for_an_unknown_message_is_ignored(self):
        s = state((read(1, message="t9:c9"), answered(2, message="t9:c9"), shown(3, message="t9:c9"),
                   raised(4, message="t1:c1")))
        self.assertEqual(set(s.messages), {"t1:c1"})
        self.assertEqual(s.messages["t1:c1"].reads, ())

    def test_reads_are_kept_in_line_order_with_who_and_when(self):
        s = state((raised(1), read(5, by="carol"), read(3, by="bob")))
        self.assertEqual(s.messages["t1:c1"].reads, (Read("carol", 5), Read("bob", 3)))

    def test_the_first_answer_wins_by_time_then_by_line_order(self):
        s = state((raised(1), answered(50, by="bob", answer="c2"), answered(40, by="carol", answer="c3")))
        self.assertEqual(s.messages["t1:c1"].answer, Answer("carol", 40, "c3", H64))
        tied = state((raised(1), answered(40, by="bob", answer="c2"), answered(40, by="carol", answer="c3")))
        self.assertEqual(tied.messages["t1:c1"].answer.by, "bob")

    def test_the_last_showing_to_each_identity_is_kept(self):
        s = state((raised(1), shown(10, to="bob"), shown(30, to="bob"), shown(20, to="bob"), shown(5, to="carol")))
        self.assertEqual(s.messages["t1:c1"].shown, (("bob", 30), ("carol", 5)))

    def test_two_messages_are_kept_apart(self):
        s = state((raised(1, message="t1:c1"), raised(2, message="t2:c1"), read(3, message="t2:c1")))
        self.assertEqual(s.messages["t1:c1"].reads, ())
        self.assertEqual(len(s.messages["t2:c1"].reads), 1)

    def test_an_empty_record_and_events_of_no_message_give_an_empty_state(self):
        self.assertEqual(state(()).messages, {})
        self.assertEqual(state((swept(1),)).messages, {})


class LaunchedMap(unittest.TestCase):
    def test_each_identity_maps_to_its_owner_and_the_first_launch_wins(self):
        s = state((launched(1, "alice", "person"), launched(2, "bob", "alice"), launched(3, "alice", "bob")))
        self.assertEqual(s.launched, {"alice": "person", "bob": "alice"})


if __name__ == "__main__":
    unittest.main()
