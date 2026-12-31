# relay

Early. Nothing is stable.

Relay is an outbox for coding-agent sessions. A session that needs a decision, or has something its supervisor must see, raises a message with one command. The owner reads it with a second command and answers with a third. A message nobody reads, or a request for help nobody answers, goes on from the owner to the root of the owner tree, which is a person.

The top-level Python package `relay` is not published, and it shares its name with an unrelated package on PyPI. Do not install that one in its place.

## The command line

```
python3 -m relay.shell <command> ... --record <event file> (--as <name> | --as-root) --store-dir <folder>
```

| Command | What it does |
|---|---|
| `raise <ticket> --kind <kind> [--human] <file>` | posts the file under the kind's heading, then records it |
| `read <message>` | records the read, then prints the concern framed as another session's words |
| `answer <message> <file>` | posts an answer under the answer heading, then records it |
| `note <ticket> <file>` | posts a plain note; nothing is recorded; a note may not start with a fixed heading |
| `due [--for <name>]` | prints the notices due now, then records that they were shown; only the root may ask for another identity with `--for` |
| `sweep` | raises the comments that carry a fixed heading but were posted without the commands |
| `launch <identity> --owner <owner>` | records a launched session and its owner; only the root may run it |

There is no default for `--record` and no fallback from the environment for the caller. `--store-dir` selects the folder store, which is for tests and for trying the tool out. An adapter calls `relay.shell.cli.main(argv, store=..., now=..., settings=..., out=..., err=...)` with its own store (any object with `post`, `fetch` and `recent`) and its own settings.

Exit codes, one meaning each: 0 done; 1 an unforeseen error (a bug); 2 usage or bad input; 3 refused by a rule; 4 the ticket step failed, nothing recorded, safe to retry; 5 the record could not be read or written (the line says whether a comment was already posted, and that rerunning the same command records it without posting twice). The design is in `docs/design.md`.

No tracker store and no launcher ship here: a store for a particular tracker, and the program that starts a session and records its owner with `launch`, belong to whoever runs Relay.

Delivery hooks, which would tell a session that a message is waiting, are not built.

## Layout

- `relay/core`: decisions, as pure modules. The shared check `tests/by_value/test_the_core_has_no_effects.py` reads their source and fails on an effect. Its data is `tests/by_value/core_check_data.json`. Time is passed in as a value.
- `relay/shell`: everything that reads a file, a clock or the network.

## Checking a change

Python 3.12 or later, standard library only. The supported versions, 3.12, 3.13 and 3.14, are listed in `checks/python-versions`.

```
./checks/all.sh
```

The stages, in order: `imports` (every module imports, and every import written inside a function resolves), `core` (the shared core check), `tests` (the whole suite, `python3 -m unittest discover -s tests/by_value`), then `tests on X.Y` for each other listed version. Every listed version must be installed: `pythonX.Y` on `PATH`, or one that `uv python find` finds (`uv python install X.Y`). Exit 0 means it passed, 1 that a stage failed, 2 that it could not run, 3 that an argument was given. The hosted job (`.github/workflows/check.yml`) runs the same file for every pull request, one job per listed version.

Each stage runs under a file-size limit of 200,000 blocks, an address-space limit of 4,000,000 KB and a 300-second timeout, so a runaway test is stopped instead of using up the machine's memory.

The tests alone: `python3 -m unittest discover -s tests/by_value`.

## Commit hooks

Once per clone: `git config core.hooksPath .githooks`, and `git config relay.privateScan <the private-text scan program>`. The hooks refuse a commit whose author or committer is not the clone's GitHub no-reply address, and a commit whose message or staged files fail the scan. `git commit --no-verify` and commits made by rebase or cherry-pick are not covered.
