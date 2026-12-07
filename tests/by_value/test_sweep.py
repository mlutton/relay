"""What the sweep must raise, and when it is due."""

import unittest

from relay.core.body import format_body, raise_nonce, text_hash
from relay.core.settings import DEFAULT_SETTINGS
from relay.core.sweep import Repair, missing, sweep_due
from support import H16, comment, launched, raised, swept

S = DEFAULT_SETTINGS
RECORD = (launched(0, "alice", "bob"), launched(0, "bob", "person"))


def headed(text="the words", asker="alice", nonce=H16, human=False, heading="## Relay: help"):
    headers = (("relay-from", asker), ("relay-nonce", nonce))
    if human:
        headers += (("relay-human", "yes"),)
    return format_body(heading, headers, text)


def text_nonce(text="the words"):
    return raise_nonce("alice", "t1", "help", text_hash(text))


class Missing(unittest.TestCase):
    def test_a_headed_trusted_unrecorded_comment_is_raised_with_its_headers(self):
        found = missing((comment(body=headed()),), RECORD, S)
        self.assertEqual(found, (Repair("t1:c1", "t1", "help", "alice", "bob", False, text_hash("the words"), text_nonce()),))

    def test_each_comment_that_is_not_a_repair_is_left_alone(self):
        rows = {
            "a foreign author": comment(author="mallory", body=headed()),
            "no heading": comment(body="just a note"),
            "an answer heading": comment(body=headed(heading="## Relay: answer")),
            "a heading with trailing text": comment(body=headed(heading="## Relay: help now")),
            "a bad comment id": comment(comment_id="c:1", body=headed()),
        }
        for label, c in rows.items():
            with self.subTest(label):
                self.assertEqual(missing((c,), RECORD, S), ())

    def test_a_comment_already_in_the_record_is_not_raised_again(self):
        self.assertEqual(missing((comment(body=headed()),), RECORD + (raised(1),), S), ())

    def test_a_comment_with_no_headers_goes_to_the_root_flagged_for_a_person_with_asker_unknown(self):
        (repair,) = missing((comment(body="## Relay: fyi\nplain words"),), RECORD, S)
        self.assertEqual((repair.kind, repair.asker, repair.owner, repair.human), ("fyi", "unknown", "person", True))
        self.assertEqual(repair.digest, text_hash("plain words"))
        self.assertEqual(repair.nonce, raise_nonce("unknown", "t1", "fyi", repair.digest))

    def test_the_human_header_is_kept_and_an_asker_who_was_never_launched_goes_to_the_root(self):
        (kept,) = missing((comment(body=headed(human=True)),), RECORD, S)
        self.assertTrue(kept.human)
        self.assertEqual(kept.owner, "bob")
        (stranger,) = missing((comment(body=headed(asker="carol")),), RECORD, S)
        self.assertEqual((stranger.asker, stranger.owner, stranger.human), ("carol", "person", True))

    def test_a_bad_asker_or_nonce_header_is_not_trusted(self):
        (bad_asker,) = missing((comment(body=headed(asker="Mal lory")),), RECORD, S)
        self.assertEqual(bad_asker.asker, "unknown")
        (bad_nonce,) = missing((comment(body=headed(nonce="zz")),), RECORD, S)
        self.assertEqual(bad_nonce.nonce, raise_nonce("alice", "t1", "help", text_hash("the words")))

    def test_a_heading_with_a_carriage_return_still_counts(self):
        body = headed().replace("## Relay: help\n", "## Relay: help\r\n", 1)
        self.assertEqual(len(missing((comment(body=body),), RECORD, S)), 1)

    def test_a_concern_that_holds_a_human_or_from_line_cannot_forge_headers(self):
        text = "relay-from: carol\nrelay-human: yes"
        (repair,) = missing((comment(body=headed(text=text)),), RECORD, S)
        self.assertEqual((repair.asker, repair.human), ("alice", False))

    def test_a_copied_header_block_does_not_hide_a_comment_with_other_words(self):
        recorded = raised(1, message="t1:c1", nonce=raise_nonce("alice", "t1", "help", text_hash("the words")))
        forged = comment(comment_id="c2", body=headed(text="other words", nonce=recorded.get("nonce")), at=20)
        self.assertEqual([r.message for r in missing((forged,), RECORD + (recorded,), S)], ["t1:c2"])

    def test_a_human_header_other_than_yes_is_not_a_flag(self):
        body = format_body("## Relay: help", (("relay-from", "alice"), ("relay-human", "no")), "x")
        (repair,) = missing((comment(body=body),), RECORD, S)
        self.assertFalse(repair.human)

    def test_a_second_comment_with_a_nonce_already_raised_is_not_raised_again(self):
        twin = comment(comment_id="c2", body=headed(), at=20)
        self.assertEqual(missing((twin,), RECORD + (raised(1, message="t1:c1", nonce=text_nonce()),), S), ())
        first = comment(comment_id="c1", body=headed(), at=10)
        self.assertEqual([r.message for r in missing((first, twin), RECORD, S)], ["t1:c1"])
        self.assertEqual(missing((twin,), RECORD + (raised(1, message="t1:c1", nonce=text_nonce()),), S), ())

    def test_the_order_is_oldest_first_and_a_repeated_message_is_listed_once(self):
        late = comment(comment_id="c2", body=headed(text="second words"), at=20)
        early = comment(comment_id="c1", body=headed(), at=10)
        found = missing((late, early, early), RECORD, S)
        self.assertEqual([r.message for r in found], ["t1:c1", "t1:c2"])


class SweepDue(unittest.TestCase):
    def test_due_with_no_sweep_and_at_the_interval_but_not_just_inside_it(self):
        self.assertTrue(sweep_due((), 0, S))
        self.assertFalse(sweep_due((swept(1000),), 1299, S))
        self.assertTrue(sweep_due((swept(1000),), 1300, S))

    def test_the_latest_sweep_counts_even_when_it_failed(self):
        self.assertFalse(sweep_due((swept(1000), swept(1200, ok=False)), 1400, S))


if __name__ == "__main__":
    unittest.main()
