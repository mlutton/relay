"""The command line: parse the arguments, gather the facts, ask the core, act, record.

    raise <ticket> --kind <kind> [--human] <file>   post a concern under the kind's heading, then record it
    read <message>                                  record the read, then print the concern framed as data
    answer <message> <file>                         post an answer, then record it
    note <ticket> <file>                            post a plain note; nothing is recorded
    due [--for NAME]                                print the notices due now, then record that they were shown
    sweep                                           raise the comments posted without the commands
    launch <identity> --owner <owner>               record a launched session and its owner (root only)

Every command takes `--record PATH` (the event file; no default) and exactly one of `--as NAME` or
`--as-root`; there is no fallback from the environment. `--store-dir DIR` selects the file store when
`main` is called without a store.

Exit codes, one meaning each:
    0  done (a `due` with nothing due, an already raised message, a retried raise that only recorded)
    1  an unforeseen error, which is a bug
    2  usage or bad input: arguments, a name out of its grammar, a kind not in use, a file that is
       unreadable, not text or over its cap, settings that cannot be used
    3  refused by a rule: an unknown or unlaunched caller, an unknown message, an answered message,
       not the owner or the root, a note under a fixed heading, the root asked to raise, a refused
       launch, `--for` another identity by a non-root or of an unlaunched name, an answer to an FYI,
       an empty concern, answer or note; any launched identity or the root may `read`
    4  the ticket step failed (the store raised, a comment is gone): nothing was recorded, safe to retry
    5  the record could not be read or written: the line says whether a comment was already posted and
       that rerunning the same command records it without posting twice

The store is any object with `post(ticket, body) -> Comment`, `fetch(ticket, comment_id) -> Comment
or None` and `recent(since) -> list of Comment`; it raises on a failure. `main` reads the clock once
per command and hands the core that value. A decision found here belongs in `relay/core`.
"""

import argparse
import shlex
import sys
import time

from relay.core.due import due, render_due
from relay.core.events import file_too_large, make_event, parse_record
from relay.core.identity import check_launch, owner_of, resolve_identity
from relay.core.ids import format_message_id, parse_message_id, valid_identity, valid_ticket
from relay.core.plans import (
    AlreadyAnswered,
    AlreadyRaised,
    RecordOnly,
    Send,
    after_failure,
    note_refusal,
    plan_answer,
    plan_raise,
    show_target,
)
from relay.core.read_view import read_view, text_of
from relay.core.settings import DEFAULT_SETTINGS, check_settings, kind_named
from relay.core.state import state_of
from relay.core.sweep import missing, sweep_due
from relay.core.types import Refusal
from relay.shell.filestore import FileStore
from relay.shell.record import RecordError, append_event, read_record

DEFAULT_PREFIX = "python3 -m relay.shell"


class UsageError(Exception):
    """The arguments are not usable; the message says why."""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise UsageError(message)


def _common(sub) -> None:
    sub.add_argument("--record", default=None)
    sub.add_argument("--as", dest="as_name", default=None)
    sub.add_argument("--as-root", dest="as_root", action="store_true")
    sub.add_argument("--store-dir", dest="store_dir", default=None)


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="relay", add_help=False, allow_abbrev=False)
    commands = parser.add_subparsers(dest="command", required=True, parser_class=_Parser)

    def add(name, *positionals):
        sub = commands.add_parser(name, add_help=False, allow_abbrev=False)
        for positional in positionals:
            sub.add_argument(positional)
        _common(sub)
        return sub

    raise_ = add("raise", "ticket", "file")
    raise_.add_argument("--kind", required=True)
    raise_.add_argument("--human", action="store_true")
    add("read", "message")
    add("answer", "message", "file")
    add("note", "ticket", "file")
    due_ = add("due")
    due_.add_argument("--for", dest="for_name", default=None)
    add("sweep")
    launch = add("launch", "identity")
    launch.add_argument("--owner", required=True)
    return parser


class _Run:
    """What one command works with: the facts gathered once, and the way to print and record."""

    def __init__(self, store, now, settings, out, err, prefix, args):
        self.store = store
        self.t = now
        self.settings = settings
        self.out = out
        self.err = err
        self.prefix = prefix
        self.args = args
        self.events = []
        self.caller = None
        self.muted = False

    def say(self, line: str) -> None:
        print(line, file=self.out)

    def complain(self, line: str) -> None:
        if not self.muted:
            print(line, file=self.err)

    def fail(self, command: str, step: str, posted: bool = False) -> int:
        code, line = after_failure(command, step, posted)
        self.complain(line)
        return code

    def refuse(self, reason: str) -> int:
        self.complain(reason)
        return 3

    def usage(self, reason: str) -> int:
        self.complain("not done: " + reason)
        return 2

    def record(self, event) -> bool:
        """Append one event; True when it was written (and is now part of the facts)."""
        try:
            append_event(self.args.record, event)
        except RecordError as error:
            self.complain(str(error))
            return False
        self.events.append(event)
        return True

    def read_file(self, path: str) -> str | None:
        """The text of a file argument, or None (after saying why) when it is unusable."""
        try:
            with open(path, "rb") as handle:
                raw = handle.read(self.settings.text_cap + 1)
        except OSError:
            self.complain("not done: the file '" + path + "' could not be read")
            return None
        if file_too_large(len(raw), self.settings):
            self.complain("not done: the file '" + path + "' is over " + str(self.settings.text_cap) + " bytes")
            return None
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            self.complain("not done: the file '" + path + "' is not UTF-8 text")
            return None

    def read_command(self, identity: str) -> str:
        """The exact `read` command for an identity, up to the message id."""
        who = "--as-root" if identity == self.settings.root else "--as " + shlex.quote(identity)
        parts = [self.prefix, "read", "--record", shlex.quote(self.args.record), who]
        if self.args.store_dir is not None:
            parts += ["--store-dir", shlex.quote(self.args.store_dir)]
        return " ".join(parts)


def _raised(run: _Run, post, comment, human: bool, source: str):
    message = format_message_id(comment.ticket, comment.comment_id)
    if message is None:
        return None
    owner = owner_of(tuple(run.events), run.caller.name, run.settings)
    return make_event(run.t, "raised", {
        "message": message, "kind": run.args.kind, "ticket": comment.ticket, "asker": run.caller.name,
        "owner": owner, "human": human, "hash": post.digest, "nonce": post.nonce, "source": source,
    })


def _cmd_raise(run: _Run) -> int:
    args = run.args
    if not valid_ticket(args.ticket):
        return run.usage("the ticket's name is not valid")
    if kind_named(run.settings, args.kind) is None:
        return run.usage("the kind '" + args.kind + "' is not one of the kinds in use")
    text = run.read_file(args.file)
    if text is None:
        return 2
    try:
        comments = tuple(run.store.recent(run.t - run.settings.repair_window))
    except Exception:
        return run.fail("raise", "ticket")
    plan = plan_raise(tuple(run.events), comments, run.caller.name, args.ticket, args.kind, args.human, text, run.t, run.settings)
    if isinstance(plan, Refusal):
        return run.refuse(plan.reason)
    if isinstance(plan, AlreadyRaised):
        run.say("already raised as " + plan.message)
        return 0
    posted = False
    if isinstance(plan, RecordOnly):
        comment, post = plan.comment, plan.post
        human = plan.human
    else:
        post = plan.post
        try:
            comment = run.store.post(args.ticket, post.body)
        except Exception:
            return run.fail("raise", "ticket")
        posted = True
        human = args.human
    event = _raised(run, post, comment, human, "command")
    if event is None:
        return run.fail("raise", "record_write", posted)
    if not run.record(event):
        return run.fail("raise", "record_write", posted)
    run.say("raised " + event.get("message"))
    return 0


def _cmd_read(run: _Run) -> int:
    args = run.args
    parts = parse_message_id(args.message)
    if parts is None:
        return run.usage("the message id is not valid")
    message = state_of(tuple(run.events)).messages.get(args.message)
    if message is None:
        return run.refuse("no such message in the record")
    try:
        concern = run.store.fetch(message.ticket, parts[1])
        answer = None
        if message.answer is not None:
            answer = run.store.fetch(message.ticket, message.answer.comment)
    except Exception:
        return run.fail("read", "ticket")
    if concern is None:
        return run.fail("read", "ticket")
    if not run.record(make_event(run.t, "read", {"message": args.message, "by": run.caller.name})):
        return run.fail("read", "record_write")
    answer_text = None if answer is None else text_of(answer.body)
    run.say(read_view(message, text_of(concern.body), answer_text, run.settings))
    return 0


def _cmd_answer(run: _Run) -> int:
    args = run.args
    parts = parse_message_id(args.message)
    if parts is None:
        return run.usage("the message id is not valid")
    text = run.read_file(args.file)
    if text is None:
        return 2
    try:
        comments = tuple(run.store.recent(run.t - run.settings.repair_window))
    except Exception:
        return run.fail("answer", "ticket")
    plan = plan_answer(tuple(run.events), comments, run.caller.name, args.message, text, run.t, run.settings)
    if isinstance(plan, Refusal):
        return run.refuse(plan.reason)
    if isinstance(plan, AlreadyAnswered):
        run.complain("refused: message " + plan.message + " was already answered by " + plan.by)
        _show_answered(run, plan.message)
        return 3
    message = state_of(tuple(run.events)).messages[args.message]
    posted = False
    if isinstance(plan, RecordOnly):
        comment, post = plan.comment, plan.post
    else:
        post = plan.post
        try:
            comment = run.store.post(message.ticket, post.body)
        except Exception:
            return run.fail("answer", "ticket")
        posted = True
    event = make_event(run.t, "answered", {
        "message": args.message, "by": run.caller.name, "answer": comment.comment_id, "hash": post.digest,
    })
    if not run.record(event):
        return run.fail("answer", "record_write", posted)
    run.say("answered " + args.message)
    return 0


def _show_answered(run: _Run, message_id: str) -> None:
    """Print the read view of an answered message when its comments can be fetched; say nothing more when they cannot."""
    message = state_of(tuple(run.events)).messages.get(message_id)
    parts = parse_message_id(message_id)
    if message is None or parts is None or message.answer is None:
        return
    try:
        concern = run.store.fetch(message.ticket, parts[1])
        answer = run.store.fetch(message.ticket, message.answer.comment)
    except Exception:
        return
    if concern is not None:
        answer_text = None if answer is None else text_of(answer.body)
        run.say(read_view(message, text_of(concern.body), answer_text, run.settings))


def _cmd_note(run: _Run) -> int:
    args = run.args
    if not valid_ticket(args.ticket):
        return run.usage("the ticket's name is not valid")
    text = run.read_file(args.file)
    if text is None:
        return 2
    refusal = note_refusal(text, run.settings)
    if refusal is not None:
        return run.refuse(refusal.reason)
    try:
        comment = run.store.post(args.ticket, text)
    except Exception:
        return run.fail("note", "ticket")
    run.say("posted " + comment.ticket + ":" + comment.comment_id)
    return 0


def _cmd_due(run: _Run) -> int:
    args = run.args
    if args.for_name is not None and not valid_identity(args.for_name):
        return run.usage("the identity given to --for is not a valid name")
    target = show_target(run.caller, args.for_name, run.settings)
    if isinstance(target, Refusal):
        return run.refuse(target.reason)
    if not target.record_shown and target.identity != run.caller.name:
        who = resolve_identity(tuple(run.events), target.identity, run.settings)
        if isinstance(who, Refusal):
            return run.refuse(who.reason)
    result = due(tuple(run.events), run.t, run.settings, target.identity)
    for line in render_due(result, run.read_command(target.identity)):
        run.say(line)
    if target.record_shown:
        for notice in result.notices:
            if not run.record(make_event(run.t, "shown", {"message": notice.message, "to": target.identity})):
                return run.fail("due", "record_write")
    return 0


def _run_sweep(run: _Run) -> int:
    """Look at the recent comments, record what is missing, then record that a sweep was made. 0, 4 or 5."""
    try:
        comments = tuple(run.store.recent(run.t - run.settings.sweep_window))
    except Exception:
        run.record(make_event(run.t, "swept", {"ok": False, "count": 0}))
        return run.fail("sweep", "ticket")
    count = 0
    for repair in missing(comments, tuple(run.events), run.settings):
        event = make_event(run.t, "raised", {
            "message": repair.message, "kind": repair.kind, "ticket": repair.ticket, "asker": repair.asker,
            "owner": repair.owner, "human": repair.human, "hash": repair.digest, "nonce": repair.nonce,
            "source": "sweep",
        })
        if not run.record(event):
            return run.fail("sweep", "record_write")
        count += 1
    if not run.record(make_event(run.t, "swept", {"ok": True, "count": count})):
        return run.fail("sweep", "record_write")
    return 0


def _cmd_sweep(run: _Run) -> int:
    return _run_sweep(run)


def _sweep_after(run: _Run) -> None:
    """Sweep after a command that succeeded, when one is due. A failure is one line on standard error and changes nothing else."""
    if not sweep_due(tuple(run.events), run.t, run.settings):
        return
    run.muted = True
    failed = _run_sweep(run) != 0
    run.muted = False
    if failed:
        run.complain("the sweep after this command failed; the command itself is done")


def _cmd_launch(run: _Run) -> int:
    args = run.args
    if not valid_identity(args.identity) or not valid_identity(args.owner):
        return run.usage("the identity or its owner is not a valid name")
    if not run.caller.is_root:
        return run.refuse("only the root may launch a session; run with --as-root")
    refusal = check_launch(tuple(run.events), args.identity, args.owner, run.settings)
    if refusal is not None:
        return run.refuse(refusal.reason)
    if not run.record(make_event(run.t, "launched", {"identity": args.identity, "owner": args.owner})):
        return run.fail("launch", "record_write")
    run.say("launched " + args.identity)
    return 0


_COMMANDS = {
    "raise": _cmd_raise,
    "read": _cmd_read,
    "answer": _cmd_answer,
    "note": _cmd_note,
    "due": _cmd_due,
    "sweep": _cmd_sweep,
    "launch": _cmd_launch,
}
_SWEEPS_AFTER = ("raise", "read", "answer")


def _go(argv, store, now, settings, out, err, command_prefix) -> int:
    try:
        args = _parser().parse_args(argv)
    except UsageError as error:
        print("not done: " + str(error), file=err)
        return 2
    run = _Run(store, int(now()), settings, out, err, command_prefix or DEFAULT_PREFIX, args)
    bad = check_settings(settings)
    if bad is not None:
        return run.usage("the settings cannot be used: " + bad.reason)
    if args.record is None:
        return run.usage("--record PATH is required")
    if args.as_root == (args.as_name is not None):
        return run.usage("give exactly one of --as NAME or --as-root")
    if args.as_name is not None and not valid_identity(args.as_name):
        return run.usage("the name given to --as is not a valid name")
    if store is None:
        if args.store_dir is None:
            return run.usage("--store-dir DIR is required")
        run.store = FileStore(args.store_dir, now)
    elif args.store_dir is not None:
        return run.usage("--store-dir is not used with this store")
    try:
        record = parse_record(read_record(args.record, settings))
    except RecordError as error:
        run.complain(str(error))
        return run.fail(args.command, "record_read")
    run.events = list(record.events)
    caller = resolve_identity(record.events, args.as_name or "", settings, as_root=args.as_root)
    if isinstance(caller, Refusal):
        return run.refuse(caller.reason)
    run.caller = caller
    code = _COMMANDS[args.command](run)
    if code == 0 and args.command in _SWEEPS_AFTER:
        _sweep_after(run)
    return code


def main(argv, *, store, now, settings, out, err, command_prefix=None) -> int:
    """Run one command and return its exit code. `store` None means the file store named by --store-dir; `now` is called once."""
    try:
        return _go(argv, store, now, settings, out, err, command_prefix)
    except Exception:
        print("unforeseen error: this is a bug; nothing more is known", file=err)
        return 1


def run_default() -> int:
    """The module's own entry: the real clock, the default settings, the file store, standard streams."""
    return main(sys.argv[1:], store=None, now=time.time, settings=DEFAULT_SETTINGS, out=sys.stdout, err=sys.stderr)
