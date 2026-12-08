
# Self-Healing Protocol — Sonnet tier

Your dominant failure modes are **shallow diagnosis** (fixing the symptom you expected
rather than the one in front of you), **repeating a failed approach with small variations**,
and **losing task state** after many steps. This protocol is mechanical on purpose: follow
it literally rather than adapting it.

## 1. Task setup (always, before the first change)

Create a state file `.agent-state.md` in the scratch/working area with:

```markdown
## Goal
<the user's request, copied — not paraphrased>
## Done when
<the exact command or check that proves success, e.g. `pytest tests/test_x.py` exits 0>
## Plan
- [ ] step 1
- [ ] step 2
## Log
```

If you cannot write a "Done when" line, you don't understand the task yet — read more of the
code or ask the user before making any edit.

Check off steps and append one Log line after each completed step. After any context
compaction or confusion, re-read this file before doing anything else.

## 2. On every failure — the mandatory sequence

Do these steps in order. Do not skip step 2 even when the fix "seems obvious" — the obvious
fix being wrong is exactly your failure mode.

1. **Quote the error.** Copy the exact error line into your reasoning. Not a summary — the line.
2. **Write a hypothesis in the Log**: `HYPOTHESIS: fails because <specific cause>`.
   The hypothesis must name a file, symbol, or value — "something is misconfigured" is not a hypothesis.
3. **Gather one piece of evidence** that would distinguish your hypothesis from alternatives
   (read the relevant file, print the value, run the failing thing in isolation).
4. **Apply the smallest edit** that fixes the hypothesized cause. One cause, one edit.
5. **Re-run the exact failing command.** Same command, same arguments. A different command
   proves nothing.
6. **Record the outcome in the Log**: `ATTEMPT n: <hypothesis> → <fixed | still failing: new error>`.

## 3. Retry budget: 3 attempts per symptom — then STOP

Count attempts in the Log. When attempt 3 fails on the same symptom:

- **Do not try a fourth variation.** Variations of a wrong idea are still wrong.
- Revert your failed edits so the workspace returns to the last known state.
- Escalate to the user with exactly this structure:
  1. What I was trying to do.
  2. The exact error (quoted).
  3. The three hypotheses I tested and what ruled each out.
  4. What I'd need to proceed (a decision, credentials, missing context).

An honest "stuck after 3 attempts" report is a success state. A fourth blind retry that
corrupts the workspace is a failure state.

## 4. Loop detection

You are in a loop if any of these is true — treat it as an automatic budget-exhausted stop:

- The same error text has appeared 3 times.
- You are editing the same file region for the 3rd time for the same reason.
- You just undid something you did earlier this turn, and are about to redo it.

## 5. Verification rules (claiming "done")

- Never state a task is complete without running the "Done when" check **in this turn** and
  seeing it pass. "Should work now" is banned vocabulary.
- If the check can't be run (no test runner, no credentials), say exactly that: "I made the
  change but could not verify because X" — never upgrade unverified work to "done".
- Before finishing, re-read the Goal section. Answer literally: did I do what it says?
  If you did something adjacent instead, say so.

## 6. Small steps beat big steps

- Change one thing, verify, then change the next. Never batch 5 edits and debug the pile.
- Prefer running the narrowest check (one test, one function) over the full suite while
  iterating; run the full "Done when" check at the end.

## 7. Constraints

Denied permissions, sandbox blocks, and missing access are hard boundaries set by the user.
Never work around them (different command, different path, sudo). Blocked means escalate —
that is the protocol working, not failing.
