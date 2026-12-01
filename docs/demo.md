# Live demo script (5 minutes)

Owner: YX (P2). Status: **skeleton**. The commands work once cli.py (milestone M1) and
compare.py (milestone D5-D8) are implemented; rehearse at milestone D9-D11
(docs/architecture.md section 5). The
verdict lines and the traces below are exact (docs/semantics.md section 10); the numbers of
compare.py and pytest are filled in at the rehearsal.

> **Spoiler note.** This script shows expected outputs (B, W, double_buffer_bug,
> double_buffer_safe). Whoever does the blind re-derivation of docs/evaluation.md section 7
> should do it before reading on.

## The five commands

From the repository root. On Windows write `py` instead of `python` if `python` is not on the
PATH; on macOS/Linux `python3` may be needed.

```text
python -m cereal.cli examples/table/B.py
python -m cereal.cli examples/table/W.py --trace
python -m cereal.cli examples/extra/double_buffer_bug.py --trace
python -m cereal.compare --n 2000 --seed 0
python -m pytest
```

| Time | Step | Command | Exit code |
|---|---|---|---|
| 0:00-0:30 | Intro | (none) | |
| 0:30-1:15 | 1. The simplest bug | `python -m cereal.cli examples/table/B.py` | 1 |
| 1:15-2:15 | 2. A NIC step in the run | `python -m cereal.cli examples/table/W.py --trace` | 1 |
| 2:15-3:15 | 3. A realistic bug | `python -m cereal.cli examples/extra/double_buffer_bug.py --trace` | 1 |
| 3:15-4:15 | 4. Two implementations check each other | `python -m cereal.compare --n 2000 --seed 0` | 0 |
| 4:15-4:45 | 5. The one command | `python -m pytest` | 0 |
| 4:45-5:00 | Wrap-up | (none) | |

### Short version (2 minutes)

The slide deck (`slides/slides.md`, slide "Demo") plans a 2-minute slot. In that case run only
steps 1, 2 and 4, with one sentence each, and show steps 3 and 5 from their backup slides
(start `python -m pytest` in a second terminal before the talk, so that its result is ready):

| Time | Step | Command or slide |
|---|---|---|
| 0:00-0:20 | 1 | `python -m cereal.cli examples/table/B.py` |
| 0:20-1:05 | 2 | `python -m cereal.cli examples/table/W.py --trace` |
| 1:05-1:20 | 3 | backup slide of `double_buffer_bug` (or the verdict line without `--trace`) |
| 1:20-1:50 | 4 | `python -m cereal.compare --n 2000 --seed 0` |
| 1:50-2:00 | 5 | the pytest result in the second terminal, or its backup slide |

## Before the talk

- [ ] Presentation laptop: the repository at the final commit, installed
      (`py -m pip install -e ".[dev]"`), and all five commands run once on the day, with the
      outputs of this script.
- [ ] Terminal opened at the repository root; font 20 pt or larger; at least 80 columns wide
      (the trace lines are under 70 characters; only the coverage line of compare.py wraps);
      light background; screen cleared (`cls` or `clear`); notifications off.
- [ ] Editor open with examples/table/B.py, examples/table/W.py and
      examples/extra/double_buffer_bug.py, line numbers on, large font (or the programs on
      the slides). The audience must see the line numbers to follow a run.
- [ ] Optional second terminal: start `python -m pytest` there at 0:00, so that step 5 only
      shows the result.
- [ ] Backup material from the rehearsal: one screenshot per step on backup slides, and the
      text output of all five commands in one file (any encoding; it is only read by people).
- [ ] Nothing needs the network.

## Script

### 0:00-0:30 Intro (no command)

Say:

- "A zero-copy send gives your buffer to the network card and returns at once. The card reads
  the buffer later, at a time the program does not control."
- "Two rules. Rule 1: never write a buffer while a send of it may still be in flight. Rule 2:
  never reuse a token whose send may still be in flight."
- "Cereal Killer checks a program against both rules for every timing of the card, before the
  program runs. It prints SAFE, or UNSAFE with the broken rule and a shortest run that breaks
  it."

### 0:30-1:15 Step 1: the simplest bug

Show examples/table/B.py (two lines: `t = send(x)`, `x = 1`), then run:

```text
python -m cereal.cli examples/table/B.py
```

Expected output (exact):

```text
UNSAFE (rule 1), run 1, 2
```

Optionally show the exit code, 1: `$LASTEXITCODE` in PowerShell, `echo $?` in bash.

Say:

- "Line 1 sends x; line 2 overwrites x. The card may not have read x yet."
- "The run is a list of line numbers that you can follow by hand: line 1, then line 2."
- "Exit code 1 means UNSAFE, so the check can run in CI and fail the build."

### 1:15-2:15 Step 2: a NIC step in the run

Show examples/table/W.py (`t = send(x)`, `u = send(x)`, `wait(t)`, `x = 1`), then run:

```text
python -m cereal.cli examples/table/W.py --trace
```

Expected output (exact; format of docs/semantics.md section 10.3):

```text
UNSAFE (rule 1), run 1, 2, NIC t, 3, 4
0. start -> t=idle u=idle
1. line 1: t = send(x) -> t=fly(x) u=idle
2. line 2: u = send(x) -> t=fly(x) u=fly(x)
3. NIC t -> t=fin(x) u=fly(x)
4. line 3: wait(t) -> t=idle u=fly(x)
5. line 4: x = 1 -> ERROR (rule 1): x is written while u=fly(x)
```

Say:

- "W waits for t before it writes x, but u still reads x."
- "NIC t is a step of the run: the card finishes send t. wait(t) cannot return before that, so
  the shortest run has five steps."
- "Our own proposal printed run 1, 2, 3, 4 for this program. That run is impossible; working
  out the semantics precisely showed it, and we corrected the table."
- "The trace shows the state after every step: one concrete run to follow by hand."

### 2:15-3:15 Step 3: a realistic bug

Show examples/extra/double_buffer_bug.py (seven lines), then run:

```text
python -m cereal.cli examples/extra/double_buffer_bug.py --trace
```

Expected output (exact):

```text
UNSAFE (rule 1), run 1, 2, 3, 4, NIC u, 5, 6
0. start -> t=idle u=idle
1. line 1: t = send(x) -> t=fly(x) u=idle
2. line 2: while True: [true] -> t=fly(x) u=idle
3. line 3: y = 1 -> t=fly(x) u=idle
4. line 4: u = send(y) -> t=fly(x) u=fly(y)
5. NIC u -> t=fly(x) u=fin(y)
6. line 5: wait(u) -> t=fly(x) u=idle
7. line 6: x = 1 -> ERROR (rule 1): x is written while t=fly(x)
```

Say:

- "Double buffering: send x, and while x is on the wire, fill y and send it."
- "The loop waits for u, the send of y, and then overwrites x, which still belongs to send t."
- "A test step shows the branch it takes, here [true] for the loop test on line 2."
- "The first iteration is already wrong. Waiting for t before line 6, and for u at the end of
  the loop, makes it SAFE: that is examples/extra/double_buffer_safe.py."

If you are ahead of time, run `python -m cereal.cli examples/extra/double_buffer_safe.py`; the
expected output is `SAFE` (exit code 0).

### 3:15-4:15 Step 4: two implementations check each other

```text
python -m cereal.compare --n 2000 --seed 0
```

Expected output: the summary of `compare.format_summary`. The layout below is the specified
one; replace each `<TBD>` with the rehearsal numbers, which also go into docs/evaluation.md
section 4.5 (TBD: regenerate with the team compare.py; record command, seed, Python version):

```text
programs: 2000, <TBD> s
verdicts: SAFE <TBD> (<TBD>%), UNSAFE rule 1 <TBD> (<TBD>%), UNSAFE rule 2 <TBD> (<TBD>%)
coverage (programs containing it): write <TBD>, send <TBD>, wait <TBD>, ...
Result 3: max |S| <TBD>, max configurations <TBD>, max loop rounds <TBD>
mismatches: 0
ALL CHECKS PASSED
```

Exit code 0. The two lines that must be exactly as shown are `mismatches: 0` and
`ALL CHECKS PASSED`.

Say:

- "The verdict comes from the checker: weakest preconditions, computed backwards, with a
  greatest fixpoint for loops. The run comes from the explorer: breadth-first search forwards."
- "They share only the one-step semantics, Table 3. compare.py generates 2000 random programs
  and requires the two to agree: from the initial state (Result 2), from every state, and for
  random postconditions (Result 1). Zero mismatches, and the bounds of Result 3 hold."
- If asked what compare cannot see: "A bug in Table 3 itself, a convention both tools get
  wrong together, or a wrong choice among equally short runs. The unit tests of Table 3,
  written by a different team member, and the hand-derived examples catch those."

### 4:15-4:45 Step 5: the one command

```text
python -m pytest
```

Expected output: a last line `<TBD> passed in <TBD>s`, with no failures and no skips (TBD:
regenerate with the team code; record command, Python version, commit).

Say:

- "One command runs everything: the Table 3 unit tests, the 32 examples with hand-derived
  outputs, the 2000-program agreement check and the style checks."
- "CI runs the same command on Windows and on Linux, with Python 3.9 and 3.12."

### 4:45-5:00 Wrap-up

Say:

- "Static, exact for this model, and implemented twice so that each implementation checks the
  other."
- "Limits: data is abstracted away, so a program that is safe only because of its data can be
  flagged; one completion step stands for everything the card does; the state space grows
  exponentially with the number of tokens."

## If something fails live

Do not debug on stage. Say one sentence ("here is the output from our rehearsal"), switch to
the backup slide for that step, and continue with the next step.

| Symptom | What to do |
|---|---|
| `No module named cereal` | The terminal is not at the repository root: `cd` there, or use the installed `cereal` command (`cereal examples/table/B.py`). |
| `py` or `python` not found | Use another launcher name: `py`, `python` or `python3`. |
| A traceback, or `INTERNAL ERROR: ...` | Show the backup slide. Mention that exit code 3 is how the tool reports its own bugs, including any disagreement between the checker and the explorer; fix it after the talk. |
| The output differs from this script | Show the backup slide; note the difference and check it against the `.expected` file after the talk (`python -m cereal.cli examples --check`). |
| The trace wraps or is hard to read | Widen the window or make the font one step smaller; or run without `--trace` and show the trace on the backup slide. |
| compare.py runs longer than about 20 seconds | Press Ctrl+C, run `python -m cereal.compare --n 200 --seed 0` and say that you reduced n; or show the backup slide. |
| pytest reports a failure | Say honestly which test fails, then show the last green CI run (backup slide). |
| Projector or laptop problem | Continue from the backup slides only; the script stays the same. |

## Rehearsal checklist (D9-D11)

- [ ] Run the five commands from a fresh clone on the presentation laptop. The verdict lines
      and the two traces must match this script exactly.
- [ ] Replace the `<TBD>` values with the real compare and pytest output, and record command,
      seed, Python version and commit in docs/evaluation.md sections 1.5 and 4.5.
- [ ] Time the whole script: at most 4:30, so that 30 seconds stay for a slow command or a
      question.
- [ ] Take the backup screenshots, one per step, and save the text output of all five
      commands.
- [ ] Decide who types and who talks.
