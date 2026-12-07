"""The plans the shell must not make for itself."""

import unittest

from relay.core.body import answer_nonce, parse_body, raise_nonce, text_hash
from relay.core.identity import Identity
from relay.core.plans import (
    AlreadyAnswered,
    AlreadyRaised,
    RecordOnly,
    Send,
    Target,
    after_failure,
    compose_answer,
    compose_raise,
    note_refusal,
    plan_answer,
    plan_raise,
    show_target,
)
from relay.core.settings import DEFAULT_SETTINGS
from relay.core.types import Refusal
from support import answered, comment, launched, raised

S = DEFAULT_SETTINGS
LAUNCHED = (launched(0, "bob", "person"), launched(0, "alice", "bob"))
TEXT = "May I delete the branch?"


def raise_plan(events=LAUNCHED, comments=(), asker="alice", ticket="t1", kind="help", human=False, text=TEXT, now=100):
    return plan_raise(tuple(events), tuple(comments), asker, ticket, kind, human, text, now, S)


class Compose(unittest.TestCase):
    def test_a_raise_has_the_heading_the_headers_a_blank_line_and_the_text(self):
        post = compose_raise("alice", "t1", "help", False, TEXT, S)
        nonce = raise_nonce("alice", "t1", "help", text_hash(TEXT))
        self.assertEqual(post.body, "## Relay: help\nrelay-from: alice\nrelay-nonce: " + nonce + "\n\n" + TEXT)
        self.assertEqual((post.nonce, post.digest), (nonce, text_hash(TEXT)))
        flagged = compose_raise("alice", "t1", "help", True, TEXT, S)
        self.assertIn("\nrelay-human: yes\n\n", flagged.body)
        self.assertEqual(parse_body(flagged.body).text, TEXT)

    def test_an_answer_names_the_message_it_answers(self):
        post = compose_answer("bob", "t1:c1", "Yes", S)
        self.assertEqual(post.nonce, answer_nonce("bob", "t1:c1", text_hash("Yes")))
        self.assertTrue(post.body.startswith("## Relay: answer\nrelay-from: bob\nrelay-nonce: "))
        self.assertIn("\nrelay-answers: t1:c1\n\nYes", post.body)

    def test_a_kind_not_in_use_is_refused(self):
        self.assertIsInstance(compose_raise("alice", "t1", "nonesuch", False, TEXT, S), Refusal)


class PlanRaise(unittest.TestCase):
    def test_a_first_raise_sends_the_post(self):
        plan = raise_plan()
        self.assertIsInstance(plan, Send)
        self.assertEqual(plan.post, compose_raise("alice", "t1", "help", False, TEXT, S))

    def test_a_retry_whose_nonce_is_on_the_ticket_and_not_in_the_record_only_records(self):
        post = compose_raise("alice", "t1", "help", False, TEXT, S)
        posted = comment(body=post.body, at=90)
        plan = raise_plan(comments=(posted,))
        self.assertEqual(plan, RecordOnly(posted, post, False))

    def test_a_comment_with_the_nonce_but_other_words_is_not_a_retry(self):
        post = compose_raise("alice", "t1", "help", False, TEXT, S)
        forged = comment(body=post.body.replace(TEXT, "other words"), at=90)
        self.assertIsInstance(raise_plan(comments=(forged,)), Send)

    def test_a_retry_whose_body_was_converted_to_crlf_still_counts_and_another_askers_same_words_do_not(self):
        post = compose_raise("alice", "t1", "help", False, TEXT + "\n\n", S)
        crlf = comment(body=post.body.replace("\n", "\r\n"), at=90)
        self.assertIsInstance(raise_plan(comments=(crlf,)), RecordOnly)
        bobs = compose_raise("bob", "t1", "help", False, TEXT, S)
        self.assertIsInstance(raise_plan(comments=(comment(body=bobs.body, at=90),)), Send)

    def test_a_retry_takes_the_flag_from_the_comment_that_was_posted(self):
        post = compose_raise("alice", "t1", "help", True, TEXT, S)
        posted = comment(body=post.body, at=90)
        self.assertEqual(raise_plan(comments=(posted,), human=True), RecordOnly(posted, post, True))
        self.assertTrue(raise_plan(comments=(posted,), human=True).human)

    def test_a_retry_whose_nonce_is_in_the_record_is_already_raised(self):
        post = compose_raise("alice", "t1", "help", False, TEXT, S)
        events = LAUNCHED + (raised(50, message="t1:c1", nonce=post.nonce),)
        self.assertEqual(raise_plan(events=events, comments=(comment(body=post.body),)), AlreadyRaised("t1:c1"))

    def test_the_same_words_twice_are_already_raised_and_a_changed_word_is_a_new_raise(self):
        post = compose_raise("alice", "t1", "help", False, TEXT, S)
        events = LAUNCHED + (raised(50, nonce=post.nonce),)
        self.assertIsInstance(raise_plan(events=events), AlreadyRaised)
        self.assertIsInstance(raise_plan(events=events, text=TEXT + "?"), Send)
        self.assertIsInstance(raise_plan(events=events, ticket="t2"), Send)

    def test_a_comment_older_than_the_repair_window_or_by_a_foreign_author_is_not_a_retry(self):
        post = compose_raise("alice", "t1", "help", False, TEXT, S)
        old = comment(body=post.body, at=100 - S.repair_window - 1)
        foreign = comment(body=post.body, author="mallory", at=90)
        other_ticket = comment(ticket="t2", body=post.body, at=90)
        for c in (old, foreign, other_ticket):
            with self.subTest(author=c.author, ticket=c.ticket):
                self.assertIsInstance(raise_plan(comments=(c,)), Send)
        edge = comment(body=post.body, at=100 - S.repair_window)
        self.assertIsInstance(raise_plan(comments=(edge,)), RecordOnly)

    def test_each_refusal(self):
        rows = {
            "the root raising": raise_plan(asker="person"),
            "the word root": raise_plan(asker="root"),
            "an asker never launched": raise_plan(asker="carol"),
            "an asker out of grammar": raise_plan(asker="Al ice"),
            "a kind not in use": raise_plan(kind="nonesuch"),
            "a ticket out of grammar": raise_plan(ticket="t 1"),
            "an empty concern": raise_plan(text="\n \n"),
            "an empty record": raise_plan(events=()),
        }
        for label, plan in rows.items():
            with self.subTest(label):
                self.assertIsInstance(plan, Refusal)


class PlanAnswer(unittest.TestCase):
    EVENTS = LAUNCHED + (raised(10, message="t1:c1", asker="alice", owner="bob"),)

    def answer_plan(self, events=None, comments=(), by="bob", message="t1:c1", text="Yes", now=100):
        return plan_answer(tuple(self.EVENTS if events is None else events), tuple(comments), by, message, text, now, S)

    def test_the_owner_and_the_root_may_answer_and_the_post_is_sent(self):
        for by in ("bob", "person"):
            with self.subTest(by=by):
                plan = self.answer_plan(by=by)
                self.assertEqual(plan, Send(compose_answer(by, "t1:c1", "Yes", S)))

    def test_the_owner_may_answer_a_message_flagged_for_a_person(self):
        events = LAUNCHED + (raised(10, human=True, owner="bob"),)
        self.assertIsInstance(self.answer_plan(events=events, by="bob"), Send)

    def test_the_asker_and_a_stranger_may_not_answer(self):
        for by in ("alice", "carol"):
            with self.subTest(by=by):
                self.assertIsInstance(self.answer_plan(by=by), Refusal)

    def test_an_unknown_message_a_bad_id_a_fyi_and_an_empty_answer_are_refused(self):
        self.assertIsInstance(self.answer_plan(message="t9:c9"), Refusal)
        self.assertIsInstance(self.answer_plan(message="nonsense"), Refusal)
        fyi = LAUNCHED + (raised(10, kind="fyi"),)
        self.assertIsInstance(self.answer_plan(events=fyi), Refusal)
        self.assertIsInstance(self.answer_plan(text=" \n"), Refusal)

    def test_an_answered_message_is_refused_with_who_answered(self):
        events = tuple(self.EVENTS) + (answered(20, by="person"),)
        self.assertEqual(self.answer_plan(events=events), AlreadyAnswered("t1:c1", "person"))
        self.assertEqual(self.answer_plan(events=events, by="carol"), AlreadyAnswered("t1:c1", "person"))

    def test_an_answer_comment_with_the_nonce_but_other_words_is_not_a_retry(self):
        post = compose_answer("bob", "t1:c1", "Yes", S)
        forged = comment(comment_id="c2", body=post.body.replace("Yes", "No"), at=90)
        self.assertIsInstance(self.answer_plan(comments=(forged,)), Send)

    def test_a_retry_whose_nonce_is_on_the_ticket_only_records(self):
        post = compose_answer("bob", "t1:c1", "Yes", S)
        posted = comment(comment_id="c2", body=post.body, at=90)
        self.assertEqual(self.answer_plan(comments=(posted,)), RecordOnly(posted, post, False))
        elsewhere = comment(ticket="t2", comment_id="c2", body=post.body, at=90)
        self.assertIsInstance(self.answer_plan(comments=(elsewhere,)), Send)


class Notes(unittest.TestCase):
    def test_a_note_under_any_fixed_heading_is_refused_and_a_plain_one_is_not(self):
        self.assertIsNone(note_refusal("status: done", S))
        for heading in ("## Relay: help", "## Relay: fyi", "## Relay: answer"):
            for text in (heading + "\nbody", heading + "\r\nbody", heading + " \nbody"):
                with self.subTest(text=text):
                    self.assertIsInstance(note_refusal(text, S), Refusal)
        self.assertIsNone(note_refusal("see ## Relay: help later", S))
        self.assertIsNone(note_refusal("first line\n## Relay: help", S))
        self.assertIsInstance(note_refusal("\n \n## Relay: help\nx", S), Refusal)
        self.assertIsInstance(note_refusal("  \n", S), Refusal)


class ShowTarget(unittest.TestCase):
    ALICE = Identity("alice", False)
    ROOT = Identity("person", True)

    def test_each_caller_and_target(self):
        rows = [
            (self.ALICE, None, Target("alice", True)),
            (self.ALICE, "alice", Target("alice", True)),
            (self.ROOT, None, Target("person", True)),
            (self.ROOT, "person", Target("person", True)),
            (self.ROOT, "alice", Target("alice", False)),
        ]
        for caller, asked, expected in rows:
            with self.subTest(caller=caller.name, asked=asked):
                self.assertEqual(show_target(caller, asked, S), expected)
        self.assertIsInstance(show_target(self.ALICE, "bob", S), Refusal)
        self.assertIsInstance(show_target(self.ALICE, "person", S), Refusal)
        self.assertIsInstance(show_target(self.ROOT, "Bad Name", S), Refusal)


class Failures(unittest.TestCase):
    def test_every_command_and_step_has_one_code_and_one_line(self):
        commands = ("raise", "read", "answer", "note", "due", "sweep", "launch")
        for command in commands:
            for step in ("argument", "record_read", "ticket", "record_write"):
                for posted in (False, True):
                    with self.subTest(command=command, step=step, posted=posted):
                        code, line = after_failure(command, step, posted)
                        self.assertIn(code, (1, 2, 4, 5))
                        self.assertTrue(line)
                        self.assertNotIn("\n", line)

    def test_the_codes_for_the_steps_that_exist(self):
        self.assertEqual(after_failure("raise", "argument", False)[0], 2)
        self.assertEqual(after_failure("raise", "record_read", False)[0], 5)
        self.assertEqual(after_failure("raise", "ticket", False)[0], 4)
        self.assertEqual(after_failure("raise", "record_write", True)[0], 5)
        self.assertEqual(after_failure("due", "record_write", False)[0], 5)
        self.assertEqual(after_failure("read", "ticket", False)[0], 4)
        self.assertEqual(after_failure("sweep", "ticket", False)[0], 4)

    def test_the_exact_code_of_every_command_and_step(self):
        expected = {"argument": 2, "record_read": 5, "ticket": 4, "record_write": 5}
        no_ticket_step = {"due", "launch"}
        no_record_step = {"note"}
        for command in ("raise", "read", "answer", "note", "due", "sweep", "launch"):
            for step, code in expected.items():
                with self.subTest(command=command, step=step):
                    if (step == "ticket" and command in no_ticket_step) or (step == "record_write" and command in no_record_step):
                        code = 1
                    self.assertEqual(after_failure(command, step, False)[0], code)

    def test_a_step_a_command_does_not_have_is_a_bug_code(self):
        for command, step in (("note", "record_write"), ("due", "ticket"), ("launch", "ticket"), ("raise", "nonesuch")):
            with self.subTest(command=command, step=step):
                self.assertEqual(after_failure(command, step, False)[0], 1)
        self.assertEqual(after_failure("nonesuch", "ticket", False)[0], 1)

    def test_the_line_says_whether_a_comment_was_already_posted_and_that_a_rerun_does_not_post_twice(self):
        posted = after_failure("raise", "record_write", True)[1]
        self.assertIn("the comment was posted", posted)
        self.assertIn("without posting twice", posted)
        unposted = after_failure("raise", "record_write", False)[1]
        self.assertNotIn("the comment was posted", unposted)
        self.assertIn("this run posted no comment", unposted)
        self.assertIn("will show again", after_failure("due", "record_write", False)[1])
        self.assertIn("nothing of the text is printed", after_failure("read", "record_write", False)[1])


if __name__ == "__main__":
    unittest.main()
