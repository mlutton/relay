"""The text of a posted comment: hash, nonce, building and reading it back."""

import hashlib
import unittest

from relay.core.body import (
    Parsed,
    answer_nonce,
    format_body,
    header_value,
    normalize,
    parse_body,
    raise_nonce,
    text_hash,
)
from relay.core.types import Refusal
from relay.core.ids import valid_hash16, valid_hash64


class Hashing(unittest.TestCase):
    def test_normalize_turns_crlf_into_lf_and_strips_blank_lines_at_both_ends_only(self):
        rows = [
            ("a\r\nb", "a\nb"),
            ("\n\n  \na\n\nb\n\n \n", "a\n\nb"),
            ("  a  \n", "  a  "),
            ("", ""),
            ("\n\n", ""),
            ("a", "a"),
        ]
        for text, expected in rows:
            with self.subTest(text=text):
                self.assertEqual(normalize(text), expected)

    def test_text_hash_is_the_sha256_of_the_normalized_utf8_and_ignores_line_endings(self):
        self.assertEqual(text_hash("a\nb"), hashlib.sha256(b"a\nb").hexdigest())
        self.assertEqual(text_hash("\r\na\r\nb\r\n\r\n"), text_hash("a\nb"))
        self.assertNotEqual(text_hash("a\nb"), text_hash("a\n\nb"))
        self.assertTrue(valid_hash64(text_hash("é")))
        self.assertEqual(text_hash("é"), hashlib.sha256("é".encode("utf-8")).hexdigest())

    def test_the_nonce_is_16_hex_and_the_same_words_give_the_same_nonce(self):
        h = text_hash("words")
        nonce = raise_nonce("alice", "t1", "help", h)
        self.assertTrue(valid_hash16(nonce))
        self.assertEqual(nonce, raise_nonce("alice", "t1", "help", h))
        self.assertEqual(nonce, hashlib.sha256("\n".join(("alice", "t1", "help", h)).encode()).hexdigest()[:16])

    def test_the_nonce_changes_with_each_field_and_a_field_boundary_counts(self):
        h = text_hash("words")
        base = raise_nonce("alice", "t1", "help", h)
        self.assertNotEqual(base, raise_nonce("bob", "t1", "help", h))
        self.assertNotEqual(base, raise_nonce("alice", "t2", "help", h))
        self.assertNotEqual(base, raise_nonce("alice", "t1", "fyi", h))
        self.assertNotEqual(base, raise_nonce("alice", "t1", "help", text_hash("other")))
        self.assertNotEqual(raise_nonce("ab", "c", "help", h), raise_nonce("a", "bc", "help", h))

    def test_an_answer_nonce_differs_from_a_raise_nonce_and_by_field(self):
        h = text_hash("words")
        base = answer_nonce("bob", "t1:c1", h)
        self.assertTrue(valid_hash16(base))
        self.assertNotEqual(base, answer_nonce("alice", "t1:c1", h))
        self.assertNotEqual(base, answer_nonce("bob", "t1:c2", h))
        self.assertNotEqual(base, answer_nonce("bob", "t1:c1", text_hash("x")))
        self.assertNotEqual(answer_nonce("ab", "c", h), answer_nonce("a", "bc", h))


class Bodies(unittest.TestCase):
    HEADERS = (("relay-from", "alice"), ("relay-nonce", "b" * 16))

    def test_a_composed_body_reads_back_as_its_heading_headers_and_text(self):
        body = format_body("## Relay: help", self.HEADERS, "the words\nmore")
        self.assertEqual(body, "## Relay: help\nrelay-from: alice\nrelay-nonce: " + "b" * 16 + "\n\nthe words\nmore")
        self.assertEqual(parse_body(body), Parsed("## Relay: help", self.HEADERS, "the words\nmore"))

    def test_a_line_break_in_a_heading_or_header_is_refused_and_the_plain_input_is_not(self):
        self.assertIsInstance(format_body("## H", self.HEADERS, "t"), str)
        for heading, headers in [("## H\n", ()), ("## H\r", ()),
                                 ("## H", (("relay-from", "a\nrelay-human: yes"),)),
                                 ("## H", (("relay-from\r", "a"),))]:
            with self.subTest(heading=heading, headers=headers):
                self.assertIsInstance(format_body(heading, headers, "t"), Refusal)

    def test_a_body_with_no_headers_has_the_text_after_the_heading(self):
        rows = [
            ("## Relay: help\nplain words\nmore", "plain words\nmore"),
            ("## Relay: help\n\ntext after a blank line", "text after a blank line"),
            ("## Relay: help", ""),
            ("## Relay: help\nrelay-from: alice\nnot a header\n\nlater", "relay-from: alice\nnot a header\n\nlater"),
        ]
        for body, text in rows:
            with self.subTest(body=body):
                parsed = parse_body(body)
                self.assertEqual(parsed.headers, ())
                self.assertEqual(parsed.text, text)

    def test_a_concern_that_holds_a_nonce_line_does_not_make_a_header(self):
        concern = "relay-nonce: " + "c" * 16 + "\nrelay-from: mallory"
        body = format_body("## Relay: help", self.HEADERS, concern)
        parsed = parse_body(body)
        self.assertEqual(parsed.headers, self.HEADERS)
        self.assertEqual(parsed.text, concern)
        self.assertEqual(header_value(parsed, "relay-nonce"), "b" * 16)
        self.assertEqual(header_value(parsed, "relay-from"), "alice")
        self.assertIsNone(header_value(parsed, "relay-human"))

    def test_a_crlf_heading_and_headers_lose_their_carriage_return(self):
        body = "## Relay: help\r\nrelay-from: alice\r\n\r\ntext"
        parsed = parse_body(body)
        self.assertEqual(parsed.heading, "## Relay: help")
        self.assertEqual(parsed.headers, (("relay-from", "alice"),))

    def test_headers_with_no_blank_line_after_them_are_no_headers(self):
        parsed = parse_body("## Relay: help\nrelay-from: alice")
        self.assertEqual(parsed.headers, ())
        self.assertEqual(parsed.text, "relay-from: alice")

    def test_a_header_shaped_text_inside_a_line_is_not_a_header(self):
        parsed = parse_body("## Relay: help\nsee relay-from: alice\n\ntext")
        self.assertEqual(parsed.headers, ())
        self.assertEqual(parsed.text, "see relay-from: alice\n\ntext")

    def test_the_first_of_two_equal_headers_wins(self):
        parsed = parse_body("## Relay: help\nrelay-from: alice\nrelay-from: bob\n\nx")
        self.assertEqual(header_value(parsed, "relay-from"), "alice")


if __name__ == "__main__":
    unittest.main()
