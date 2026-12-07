"""Who is calling and who may be launched: the plain input is accepted, then each refusal."""

import unittest

from relay.core.identity import Identity, check_launch, owner_of, resolve_identity
from relay.core.settings import DEFAULT_SETTINGS
from relay.core.types import Refusal
from support import launched

S = DEFAULT_SETTINGS
RECORD = (launched(1, "alice", "person"), launched(2, "bob", "alice"))


class Resolve(unittest.TestCase):
    def test_a_launched_name_is_the_caller_and_is_not_the_root(self):
        self.assertEqual(resolve_identity(RECORD, "bob", S), Identity("bob", False))

    def test_the_root_claim_gives_the_roots_name_even_with_an_empty_record(self):
        self.assertEqual(resolve_identity((), "", S, as_root=True), Identity("person", True))
        self.assertEqual(resolve_identity(RECORD, "alice", S, as_root=True), Identity("person", True))

    def test_only_the_bool_true_makes_the_root(self):
        for truthy in (1, "yes", "false", "root", ["x"]):
            with self.subTest(truthy=truthy):
                self.assertIsInstance(resolve_identity(RECORD, "carol", S, as_root=truthy), Refusal)
        with self.assertRaises(TypeError):
            resolve_identity(RECORD, "carol", S, "yes")

    def test_the_word_root_as_a_name_claim_is_refused_even_when_a_record_launches_it(self):
        self.assertIsInstance(resolve_identity(RECORD, "root", S), Refusal)
        forged = RECORD + (launched(3, "root", "person"),)
        self.assertIsInstance(resolve_identity(forged, "root", S), Refusal)

    def test_every_other_claim_is_refused_with_a_line_that_says_what_would_fix_it(self):
        rows = [
            (RECORD, "carol"),
            (RECORD, "unknown"),
            (RECORD, "person"),
            (RECORD, ""),
            (RECORD, "Bob"),
            (RECORD, "bob\n"),
            ((), "bob"),
            ((), "unknown"),
            ((), ""),
        ]
        for events, claim in rows:
            with self.subTest(claim=claim, launched=len(events)):
                result = resolve_identity(events, claim, S)
                self.assertIsInstance(result, Refusal)
                self.assertNotIn("\n", result.reason)
                self.assertTrue(result.reason)

    def test_an_unlaunched_name_is_told_to_launch_or_run_as_the_root(self):
        reason = resolve_identity(RECORD, "carol", S).reason
        self.assertIn("no launch record", reason)
        self.assertIn("launch", reason)
        self.assertIn("root", reason)

    def test_unknown_is_refused_even_when_it_was_written_into_the_record(self):
        record = RECORD + (launched(3, "unknown", "person"),)
        self.assertIsInstance(resolve_identity(record, "unknown", S), Refusal)
        self.assertIsNotNone(check_launch(RECORD, "unknown", "person", S))


class Owner(unittest.TestCase):
    def test_the_owner_is_the_launched_owner_or_the_root_when_there_is_none(self):
        self.assertEqual(owner_of(RECORD, "bob", S), "alice")
        self.assertEqual(owner_of(RECORD, "alice", S), "person")
        self.assertEqual(owner_of(RECORD, "carol", S), "person")
        self.assertEqual(owner_of((), "bob", S), "person")


class TheRootsName(unittest.TestCase):
    def test_a_forged_launch_of_the_roots_name_does_not_make_a_non_root_caller(self):
        self.assertIsInstance(resolve_identity(RECORD, "person", S), Refusal)
        forged = RECORD + (launched(3, "person", "alice"),)
        self.assertIsInstance(resolve_identity(forged, "person", S), Refusal)


class Launch(unittest.TestCase):
    def test_a_new_name_with_a_launched_owner_or_the_root_is_accepted(self):
        self.assertIsNone(check_launch(RECORD, "carol", "bob", S))
        self.assertIsNone(check_launch(RECORD, "carol", "person", S))
        self.assertIsNone(check_launch((), "carol", "person", S))

    def test_each_refusal(self):
        rows = [
            ("a name out of grammar", "Carol", "bob"),
            ("an empty name", "", "bob"),
            ("unknown", "unknown", "bob"),
            ("the root's name", "person", "bob"),
            ("the word root", "root", "bob"),
            ("an identity already launched", "alice", "bob"),
            ("an owner out of grammar", "carol", "Bob"),
            ("an owner not launched", "carol", "dave"),
        ]
        for label, identity, owner in rows:
            with self.subTest(label):
                self.assertIsInstance(check_launch(RECORD, identity, owner, S), Refusal)

    def test_an_owner_named_unknown_that_was_never_launched_is_refused(self):
        self.assertIsInstance(check_launch(RECORD, "carol", "unknown", S), Refusal)


if __name__ == "__main__":
    unittest.main()
