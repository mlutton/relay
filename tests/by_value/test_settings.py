"""The default settings are the numbers the design gives, and the lookups over kinds."""

import unittest

from dataclasses import replace

from relay.core.settings import (
    Kind,
    check_settings,
    DEFAULT_SETTINGS,
    all_headings,
    kind_named,
    kind_with_heading,
    read_clock,
)

S = DEFAULT_SETTINGS


class Defaults(unittest.TestCase):
    def test_the_numbers_are_the_designs(self):
        self.assertEqual((S.read, S.answer, S.fyi_read, S.repeat), (600, 1800, 3600, 600))
        self.assertEqual((S.sweep_interval, S.sweep_window, S.repair_window), (300, 86400, 86400))
        self.assertEqual((S.record_cap, S.text_cap, S.print_cap, S.notices_cap), (16777216, 16384, 32768, 20))
        self.assertEqual((S.root, S.trusted), ("person", ("relay-store",)))

    def test_the_two_kinds_and_the_answer_heading(self):
        self.assertEqual([(k.name, k.heading, k.needs_answer) for k in S.kinds],
                         [("help", "## Relay: help", True), ("fyi", "## Relay: fyi", False)])
        self.assertEqual(S.answer_heading, "## Relay: answer")

    def test_the_settings_cannot_be_changed(self):
        with self.assertRaises(AttributeError):
            S.read = 1


class Lookups(unittest.TestCase):
    def test_a_kind_is_found_by_name_and_by_heading(self):
        self.assertEqual(kind_named(S, "help").heading, "## Relay: help")
        self.assertIsNone(kind_named(S, "nonesuch"))
        self.assertEqual(kind_with_heading(S, "## Relay: fyi").name, "fyi")
        self.assertIsNone(kind_with_heading(S, "## Relay: answer"))
        self.assertIsNone(kind_with_heading(S, "## Relay: help "))

    def test_every_heading_includes_the_answer_heading(self):
        self.assertEqual(all_headings(S), ("## Relay: help", "## Relay: fyi", "## Relay: answer"))

    def test_the_read_clock_depends_on_whether_the_kind_needs_an_answer(self):
        self.assertEqual(read_clock(S, kind_named(S, "help")), 600)
        self.assertEqual(read_clock(S, kind_named(S, "fyi")), 3600)


class CheckSettings(unittest.TestCase):
    def test_the_defaults_are_usable_and_each_bad_change_is_refused(self):
        self.assertIsNone(check_settings(S))
        good = Kind("ask", "## X: ask", "ask", True)
        rows = [
            replace(S, root="Person"),
            replace(S, root="unknown"),
            replace(S, root="root"),
            replace(S, kinds=()),
            replace(S, kinds=(Kind("Bad Name", "## X", "x", True),)),
            replace(S, kinds=(good, Kind("ask", "## X: other", "ask", True))),
            replace(S, kinds=(good, Kind("other", "## X: ask", "ask", True))),
            replace(S, kinds=(Kind("ask", "## X\n## Y", "x", True),)),
            replace(S, kinds=(Kind("ask", "## X ", "x", True),)),
            replace(S, kinds=(Kind("ask", "## X", "a\nb", True),)),
            replace(S, trusted=("",)),
            replace(S, kinds=(Kind("ask", "", "x", True),)),
            replace(S, kinds=(Kind("ask", S.answer_heading, "x", True),)),
            replace(S, read=0),
            replace(S, notices_cap=-1),
            replace(S, repeat=True),
            replace(S, trusted=()),
        ]
        for settings in rows:
            with self.subTest(settings=settings):
                self.assertIsNotNone(check_settings(settings))
        self.assertIsNone(check_settings(replace(S, kinds=(good,))))


if __name__ == "__main__":
    unittest.main()
