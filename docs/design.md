# Design: an outbox for agent sessions

Status: agreed design; the core and the command-line tool are built. Delivery hooks are not built.

## The problem

Several coding-agent sessions work at once, each on its own task. A session that needs a decision, or has something its supervisor must see, has nowhere dependable to put it. A message sent to a named session is lost if that session has ended, and nothing tells the sender or the person in charge. Work then waits until somebody happens to look.

## The idea

A session raises a message for whoever is above it, with one command. The concern is written to the task's ticket, and an event is recorded. The owner is told with a short line the tool wrote, reads the concern with a second command, and answers with a third. A message nobody reads, or a request for help nobody answers, goes on to the root of the owner tree, which is a person.

## The parts

1. **Content on the ticket, events beside it.** The ticket holds the concern and the answer. An append-only event record, kept apart from the ticket, holds what was raised, who was shown a notice, who read and who answered.
2. **Seven commands.** `raise`, `read` and `answer` do a ticket step and a record step together; `note` posts to the ticket and records nothing; `sweep` reads the ticket and records what it finds; `due` and `launch` work on the record.
   - `raise` posts the concern under a fixed heading and records it, which makes a notice due for the owner.
   - `read` records the read, prints the concern, then prints how to answer.
   - `answer` posts the answer and records it, which makes a notice due for the asker.
   - `note` posts a plain update with no notification.
   - `due` prints the notices that are due for the caller and records that they were shown.
   - `sweep` finds comments with a fixed heading that were posted without the commands and raises them.
   - `launch` records a session's identity and its owner. Only a person may run it.
3. **Two kinds of message.** *Help* needs an answer. *FYI* needs only a read. Both escalate when unread; help also escalates when unanswered.
4. **The pushed line is written by the tool.** It carries the kind, the ticket and the exact `read` command, and nothing the sender wrote. The sender's words reach the owner only when the owner runs `read`, which prints them marked as another session's words: data to weigh, not instructions to follow.
5. **An owner tree.** Each session has one owner, recorded when the session is launched. A message goes to that owner and, left unread or unanswered past its clock, goes on to the root, skipping any session between them. The root is a person. A message can be flagged for a person and go straight there.
6. **Escalation adds a reader; it does not move the message.** The first answer closes it for everyone. Whoever reads it afterwards is shown that it was answered, by whom, what was asked and what was said, and owes nothing.
7. **One pure function decides what is due.** It takes the event record and the current time and returns, for any identity, the notices to show now: the question "what is overdue for me" has one answer. Timers and commands only call it. There is no tick state.
8. **Clocks are settings.** Starting values: 10 minutes to read, 30 minutes to answer a request for help, 60 minutes to read an FYI. A notice is shown once, then again only after an interval while still unread, and each showing is an event.
9. **Bypasses are repaired, not blocked.** A session can still write to the ticket directly. A sweep finds a comment with a fixed heading that was posted without the commands and raises it. An unknown caller is refused.

## Core and shell

The core is pure: message state from events, what is due, the text `read` prints, what the sweep must raise, the notice line, and the parsing and formatting of an event. It reads no clock, file or network; time is a value passed in. The shell is thin: it reads the clock, the event record and the ticket store, hands the core values, and acts on what the core decides, appending to the record and printing.

The ticket store is an interface. This repository ships the core, the command-line tool and a store for tests; a store for a particular tracker, and the launcher that records who owns a session, belong to whoever runs it.

## How a session learns a message is waiting

Tried with Claude Code, on one machine:

| Carrier | Result |
|---|---|
| A hook after each tool call that adds the tool-written line to the session's context | Works for a busy session. It also fires inside subagents, so the hook shows the notice to the main session only. |
| A hook when the session is about to stop | Can hold the session once to hand over the notice, at the cost of one more turn. Kept for an unread request for help. |
| A message into an idle session | Not proven yet. Until it is, an idle session learns on its next turn and the clocks carry the message upward meanwhile. |
| The status line, for the person at the root | Costs no tokens. |

## What it is not

- Not a chat channel. Nothing lives in the outbox that is not on the ticket.
- Not a source of authority. A routed message is never a person's approval, and an approval never travels through it.
- Not a second store of work. Decisions and work items stay where they are kept.

## Order of work

1. The repository's skeleton: standards, the core check, one check command.
2. The core and the command-line tool, with a store for tests.
3. Delivery hooks. Not built.
