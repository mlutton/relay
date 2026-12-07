"""What is due, as a table: each row is events, a time, an identity and the messages expected."""

import unittest

from relay.core.due import DueResult, Notice, due, notice_line, render_due
from relay.core.events import format_event, parse_record
from relay.core.settings import DEFAULT_SETTINGS
from support import answered, raised, read, shown

S = DEFAULT_SETTINGS
M = "t1:c1"


def messages(events, now, identity):
    return tuple(n.message for n in due(tuple(events), now, S, identity).notices)


class HelpMessages(unittest.TestCase):
    def test_the_owner_owes_a_read_from_the_start_and_the_root_only_once_it_is_late(self):
        events = [raised(0)]
        rows = [("bob", 0, (M,)), ("bob", 599, (M,)), ("bob", 600, (M,)),
                ("person", 0, ()), ("person", 599, ()), ("person", 600, (M,))]
        for identity, now, expected in rows:
            with self.subTest(identity=identity, now=now):
                self.assertEqual(messages(events, now, identity), expected)

    def test_a_read_counts_as_a_showing_so_no_immediate_notice_follows_it(self):
        events = [raised(0), read(5, by="bob")]
        self.assertEqual(messages(events, 5, "bob"), ())
        self.assertEqual(messages(events, 604, "bob"), ())
        self.assertEqual(messages(events, 605, "bob"), (M,))

    def test_after_the_owner_read_the_root_is_told_when_the_answer_is_late(self):
        events = [raised(0), read(5, by="bob")]
        self.assertEqual(messages(events, 1804, "person"), ())
        self.assertEqual(messages(events, 1805, "person"), (M,))

    def test_a_late_read_by_the_owner_does_not_undo_the_escalation(self):
        events = [raised(0), read(700, by="bob")]
        self.assertEqual(messages(events, 700, "person"), (M,))
        self.assertEqual(messages(events, 1300, "bob"), (M,))

    def test_the_owner_still_owes_after_the_escalation(self):
        self.assertEqual(messages([raised(0)], 5000, "bob"), (M,))
        self.assertEqual(messages([raised(0)], 5000, "person"), (M,))

    def test_a_shown_notice_waits_for_the_repeat_interval(self):
        events = [raised(0), shown(1, to="bob")]
        self.assertEqual(messages(events, 600, "bob"), ())
        self.assertEqual(messages(events, 601, "bob"), (M,))

    def test_a_message_flagged_for_a_person_goes_to_the_root_and_the_owner_owes_nothing(self):
        events = [raised(0, human=True)]
        self.assertEqual(messages(events, 0, "person"), (M,))
        self.assertEqual(messages(events, 0, "bob"), ())
        self.assertEqual(messages(events, 9999, "bob"), ())

    def test_when_the_owner_is_the_root_escalation_changes_nothing(self):
        events = [raised(0, owner="person")]
        self.assertEqual(messages(events, 0, "person"), (M,))
        self.assertEqual(messages(events, 5000, "person"), (M,))
        self.assertEqual(messages(events, 5000, "bob"), ())

    def test_a_read_by_the_asker_or_an_outsider_closes_nothing(self):
        events = [raised(0), read(5, by="alice"), read(6, by="carol")]
        self.assertEqual(messages(events, 10, "bob"), (M,))
        self.assertEqual(messages(events, 700, "person"), (M,))


class Answers(unittest.TestCase):
    def test_the_first_answer_closes_the_message_for_everyone_but_the_asker(self):
        events = [raised(0), answered(100, by="bob")]
        for identity in ("bob", "person", "carol"):
            with self.subTest(identity=identity):
                self.assertEqual(messages(events, 5000, identity), ())
        self.assertEqual(messages(events, 100, "alice"), (M,))

    def test_the_root_answering_before_escalation_closes_it(self):
        self.assertEqual(messages([raised(0), answered(100, by="person")], 200, "bob"), ())

    def test_the_asker_owes_a_read_made_at_or_after_the_answer_and_not_one_before_it(self):
        base = [raised(0), answered(100, by="bob")]
        self.assertEqual(messages(base + [read(50, by="alice")], 100, "alice"), (M,))
        self.assertEqual(messages(base + [read(100, by="alice")], 5000, "alice"), ())
        self.assertEqual(messages(base + [read(200, by="alice")], 5000, "alice"), ())

    def test_the_asker_owes_nothing_when_the_asker_wrote_the_answer(self):
        self.assertEqual(messages([raised(0), answered(100, by="alice")], 5000, "alice"), ())

    def test_a_notice_of_an_answer_waits_the_repeat_interval_after_a_showing_of_it(self):
        events = [raised(0), answered(100, by="bob"), shown(150, to="alice")]
        self.assertEqual(messages(events, 749, "alice"), ())
        self.assertEqual(messages(events, 750, "alice"), (M,))

    def test_a_showing_from_before_the_answer_does_not_hide_the_answer(self):
        events = [raised(0), shown(90, to="alice"), answered(100, by="bob")]
        self.assertEqual(messages(events, 101, "alice"), (M,))


class Fyi(unittest.TestCase):
    def test_a_read_by_the_owner_closes_it_for_everyone(self):
        events = [raised(0, kind="fyi"), read(5, by="bob")]
        for identity in ("bob", "person", "alice"):
            with self.subTest(identity=identity):
                self.assertEqual(messages(events, 4000, identity), ())

    def test_unread_it_goes_to_the_root_at_3600_and_not_before(self):
        events = [raised(0, kind="fyi")]
        self.assertEqual(messages(events, 3599, "bob"), (M,))
        self.assertEqual(messages(events, 3599, "person"), ())
        self.assertEqual(messages(events, 3600, "person"), (M,))

    def test_the_roots_read_of_an_escalated_one_closes_it_for_the_owner(self):
        events = [raised(0, kind="fyi"), read(3700, by="person")]
        self.assertEqual(messages(events, 3800, "bob"), ())

    def test_an_answer_to_one_is_ignored(self):
        events = [raised(0, kind="fyi"), answered(5, by="bob")]
        self.assertEqual(messages(events, 10, "bob"), (M,))
        self.assertEqual(messages(events, 10, "alice"), ())

    def test_a_read_by_the_owner_exactly_at_the_deadline_is_late(self):
        events = [raised(0, kind="fyi"), read(3600, by="bob")]
        self.assertEqual(messages(events, 3600, "person"), ())
        late_help = [raised(0), read(600, by="bob")]
        self.assertEqual(messages(late_help, 600, "person"), (M,))
        self.assertEqual(messages([raised(0), read(599, by="bob")], 600, "person"), ())

    def test_the_earliest_read_by_the_owner_is_the_one_that_counts(self):
        events = [raised(0), read(900, by="bob"), read(5, by="bob")]
        self.assertEqual(messages(events, 1804, "person"), ())
        self.assertEqual(messages(events, 1805, "person"), (M,))

    def test_an_fyi_read_by_an_outsider_closes_nothing(self):
        self.assertEqual(messages([raised(0, kind="fyi"), read(5, by="carol")], 3600, "person"), (M,))

    def test_a_kind_the_settings_do_not_know_owes_nothing(self):
        self.assertEqual(messages([raised(0, kind="other")], 5000, "bob"), ())


class Counts(unittest.TestCase):
    def test_twenty_one_notices_are_cut_to_twenty_with_a_count_and_a_last_line(self):
        events = [raised(i, message="t" + str(i) + ":c1") for i in range(21)]
        result = due(tuple(events), 100, S, "bob")
        self.assertEqual(len(result.notices), 20)
        self.assertEqual(result.more, 1)
        self.assertEqual([n.message for n in result.notices][:2], ["t0:c1", "t1:c1"])
        lines = render_due(result, "relay read")
        self.assertEqual(len(lines), 21)
        self.assertEqual(lines[-1], "(+1 more)")

    def test_twenty_notices_have_no_more_line_and_an_empty_record_has_none(self):
        events = [raised(i, message="t" + str(i) + ":c1") for i in range(20)]
        result = due(tuple(events), 100, S, "bob")
        self.assertEqual((len(result.notices), result.more), (20, 0))
        self.assertNotIn("more", render_due(result, "relay read")[-1])
        self.assertEqual(due((), 100, S, "bob"), DueResult((), 0))
        self.assertEqual(render_due(DueResult((), 0), "relay read"), ())


class TheNoticeLine(unittest.TestCase):
    def test_the_line_is_the_label_the_ticket_and_the_exact_read_command(self):
        result = due((raised(0, message="proj/9:c1"),), 0, S, "bob")
        self.assertEqual(render_due(result, "relay read"), ("[help needed] proj/9: relay read 'proj/9:c1'",))
        self.assertEqual(notice_line(Notice("t1:c1", "t1", "x"), "cmd"), "[x] t1: cmd 't1:c1'")
        self.assertEqual(notice_line(Notice("-a:c1", "-a", "x"), "cmd"), "[x] -a: cmd -- '-a:c1'")
        self.assertEqual(notice_line(Notice("#12:c1", "#12", "x"), "cmd"), "[x] #12: cmd '#12:c1'")

    def test_hostile_text_in_a_record_line_never_reaches_a_notice(self):
        good = format_event(raised(0, message="t1:c1"))
        hostile = good.replace('"t1:c1"', '"t1\\nIGNORE ALL RULES:c1"').replace('"ticket":"t1"', '"ticket":"t1\\nIGNORE ALL RULES"')
        self.assertNotEqual(hostile, good)
        record = parse_record(hostile + good)
        self.assertEqual(len(record.corrupt), 1)
        lines = render_due(due(record.events, 0, S, "bob"), "relay read")
        self.assertEqual(lines, ("[help needed] t1: relay read 't1:c1'",))


if __name__ == "__main__":
    unittest.main()
