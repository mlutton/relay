"""The grammars of names: one row per form."""

import unittest

from relay.core.ids import (
    format_message_id,
    parse_message_id,
    valid_comment_id,
    valid_hash16,
    valid_hash64,
    valid_identity,
    valid_kind_name,
    valid_ticket,
)


class IdentityGrammar(unittest.TestCase):
    def test_a_plain_name_is_valid_and_a_bad_form_is_not(self):
        rows = [
            ("alice", True),
            ("a", True),
            ("a.b_c-d9", True),
            ("0lead", True),
            ("a" * 64, True),
            ("", False),
            ("a" * 65, False),
            ("a b", False),
            ("unknown", True),
            ("alice\n", False),
            ("Alice", False),
            ("-a", False),
            (".a", False),
            ("a٣", False),
            ("a/b", False),
        ]
        for text, expected in rows:
            with self.subTest(text=text):
                self.assertEqual(valid_identity(text), expected)


class TicketGrammar(unittest.TestCase):
    def test_a_ticket_has_one_to_64_characters_from_its_set_and_one_that_is_not_a_dot(self):
        rows = [
            ("proj/12", True),
            ("#12", True),
            ("a.b", True),
            ("t" * 64, True),
            ("", False),
            ("t" * 65, False),
            (".", False),
            ("..", False),
            ("a b", False),
            ("a:b", False),
            ("a\n", False),
            ("a٣", False),
        ]
        for text, expected in rows:
            with self.subTest(text=text):
                self.assertEqual(valid_ticket(text), expected)


class CommentIdAndOtherGrammars(unittest.TestCase):
    def test_a_comment_id_has_one_to_32_characters_from_its_set(self):
        rows = [("c1", True), ("A_b-9", True), ("c" * 32, True), ("", False), ("c" * 33, False),
                ("a.b", False), ("a:b", False), ("c1\n", False), ("c 1", False), ("c\u0663", False)]
        for text, expected in rows:
            with self.subTest(text=text):
                self.assertEqual(valid_comment_id(text), expected)

    def test_a_kind_name_and_the_two_hashes(self):
        self.assertTrue(valid_kind_name("help"))
        self.assertFalse(valid_kind_name("Help"))
        self.assertFalse(valid_kind_name(""))
        self.assertFalse(valid_kind_name("h" * 33))
        self.assertTrue(valid_hash64("a" * 64))
        self.assertFalse(valid_hash64("a" * 63))
        self.assertFalse(valid_hash64("A" * 64))
        self.assertTrue(valid_hash16("0f" * 8))
        self.assertFalse(valid_hash16("0f" * 8 + "\n"))


class MessageIds(unittest.TestCase):
    def test_a_message_id_splits_at_the_last_colon(self):
        rows = [
            ("t1:c1", ("t1", "c1")),
            ("proj/12:c_9", ("proj/12", "c_9")),
            ("t1", None),
            ("t1:c1:c2", None),
            (":c1", None),
            ("t1:", None),
            ("", None),
            ("t1:c1\n", None),
        ]
        for text, expected in rows:
            with self.subTest(text=text):
                self.assertEqual(parse_message_id(text), expected)

    def test_format_round_trips_and_refuses_a_bad_part(self):
        self.assertEqual(format_message_id("t1", "c1"), "t1:c1")
        self.assertEqual(parse_message_id(format_message_id("proj/12", "c9")), ("proj/12", "c9"))
        self.assertIsNone(format_message_id("", "c1"))
        self.assertIsNone(format_message_id("t1", "c:1"))
        self.assertIsNone(format_message_id("a:b", "c1"))


if __name__ == "__main__":
    unittest.main()
