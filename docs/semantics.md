# Cereal Killer: Semantics (normative)

Owner: BK. Reviewers: CG and GG. Status: frozen at milestone D0.

This document fixes the meaning of every program of the Cereal Killer
language and the exact output of the tool. It refines the proposal
("CS521 Final Proposal: Catching Writes to In-Flight Buffers in Zero-Copy
Sends", Sections 1 and 3). Section 12 lists every decision (D1 to D13) and
section 13 lists every place where the final report corrects the proposal.

Contents:

1. Status of this document
2. Syntax
3. Names
4. States
5. One-step relation (generalized Table 3)
6. NIC points and atomic conditions
7. Relational semantics, KAT encoding, SAFE
8. Weakest preconditions and bounds
9. Runs, the explorer and the tie-break
10. Output format and exit codes
11. Rejected programs
12. Decision log D1-D13
13. Corrections to the proposal

---

## 1. Status of this document

**Normative.** The parser (`cereal/lang.py`), the shared one-step relation
(`cereal/model.py`), the checker (`cereal/checker.py`), the explorer
(`cereal/explorer.py`), the command line (`cereal/cli.py`), the cross-checker
(`cereal/compare.py`) and every hand-computed `.expected` file under
`examples/` follow this document. Docstrings cite it as
"docs/semantics.md section N" and cite its decisions as D1..D13.

**Frozen at D0.** The team freezes this document on day 0 (milestone D0,
docs/architecture.md section 5), before anyone writes the checker, the
explorer or a golden output. The three people who implement the semantics
(BK: lang.py and model.py; CG: checker.py; GG: explorer.py) code against it,
and the proofs of Results 1 to 3 in the report assume it. Result 2 holds
only if both tools let the NIC act at exactly the same points (proposal
Section 3); this document is where those points are fixed.

**Changing it.** A change needs the approval of BK, CG and GG in one pull
request that

1. edits this document,
2. adds or amends a row of the decision log (section 12),
3. re-checks by hand every `.expected` file the change can affect (blind
   re-computation as in docs/architecture.md section 7.3 and
   docs/evaluation.md section 7), and
4. updates the docstrings and the report sections that cite the changed
   section.

Section and decision numbers are never reused: a new decision gets the next
free number (D14, ...).

**Precedence.** Where the proposal and this document differ, this document
wins; section 13 lists the differences and who fixes each one in the report.
Where a docstring and this document differ, the docstring is wrong and is
fixed through review.

**Notation.** ASCII is used throughout (the code base is ASCII only).

| Symbol | Meaning |
|---|---|
| `T`, `B` | the token names and the buffer names of the program (section 3) |
| `s`, `s'`, `s1` | states (section 4); `s0` is the initial state; `S` is the set of all states |
| `s(t)` | the status of token `t` in state `s` |
| `s[t := st]` | the state equal to `s` except that token `t` has status `st` |
| `{}` | the empty set; `U` is union; `subset of` is inclusion |
| `R;R'` | relational composition: first `R`, then `R'` |
| `R*` | reflexive-transitive closure: `Id U R U R;R U ...` |
| `Id` | the identity relation `{(s, s) \| s in S}` |
| `vals(b, s)` | the set of truth values condition `b` can take in state `s` (section 5.3) |
| `N`, `N*` | one NIC step; any number (zero or more) of NIC steps (section 5.4) |
| `1`, `0`, `+`, `;`, `*` | KAT: skip, abort (no run), choice, sequence, iteration |

A test (a set of states `p`) is identified with the relation
`{(s, s) | s in p}`.

---

## 2. Syntax

### 2.1 Grammar (proposal Section 3)

Programs use a small subset of Python syntax, so Python's own parser (the
`ast` module) reads them. Only `cereal/lang.py` touches `ast`.

```
s ::= x = e              write buffer x (the value of e is ignored)
    | t = send(x)        zero-copy send of buffer x, with token t
    | wait(t)            block until the NIC has finished send t
    | pass               do nothing
    | s <newline> s      sequence
    | if b: s else: s    branch
    | while b: s         iteration
b ::= True | False | done(t) | maybe() | not b | b and b | b or b
```

The proposal adds two restrictions: a name cannot be both a token and a
buffer (section 3), and a condition can use each token at most once
(section 2.3).

### 2.2 Statements and their lowering

`lang.parse` lowers the Python AST to the frozen dataclasses of
`cereal/lang.py` (`Write`, `Send`, `Wait`, `If`, `While`; a block is a tuple
of statements). Every node carries its 1-based source line.

| Python form | Lowered to | Decision |
|---|---|---|
| `x = e` with exactly one plain-name target; `e` is any expression that contains no `send(...)` or `wait(...)` call | `Write(line, "x")`; the value `e` is ignored | grammar, D10 |
| `t = send(x)` with exactly one positional plain-name argument and no keywords | `Send(line, "t", "x")` | grammar |
| `wait(t)` used as a statement, exactly one positional plain-name argument, no keywords | `Wait(line, "t")` | grammar |
| `pass` | nothing: no node, no program point, no NIC point, never in a run | D5 |
| statements on consecutive lines | a tuple of nodes in source order; the empty tuple `()` is skip | grammar |
| `if b:` P `else:` Q | `If(line, b, P, Q)` | grammar |
| `if b:` P without `else` | `If(line, b, P, ())`: a missing else is the empty block | D6 |
| `if b1:` P `elif b2:` Q `else:` R | `If(l1, b1, P, (If(l2, b2, Q, R),))`: the elif is an `If` nested as the only statement of `orelse`, with its own line `l2` (the line of the `elif` keyword) and its own NIC point | D6 |
| `while b:` P | `While(line, b, P)` | grammar |
| comments and blank lines | nothing (they still count for line numbers) | - |

A block that contains only `pass` lowers to `()`. For example, lines 3 and 4
of example E (`while True:` / `    pass`) lower to `While(3, Const(True), ())`.

There is no `Pass` node. Removing `pass` in the parser means the two tools
cannot treat it differently (D5, section 6.4).

### 2.3 Conditions

| Python form | Lowered to | Decision |
|---|---|---|
| the literals `True`, `False` (Python type `bool` only) | `Const(True)`, `Const(False)` | grammar, D10 |
| `done(t)`, exactly one positional plain-name argument | `Done("t")` | grammar |
| `maybe()`, no arguments | `Maybe("maybe()")` | grammar |
| `not b` | `Not(b)` | grammar |
| `b1 and b2 and ... and bn` | folded to the left: `And(...And(And(b1, b2), b3)..., bn)` | grammar |
| `b1 or b2 or ... or bn` | folded to the left: `Or(...Or(Or(b1, b2), b3)..., bn)` | grammar |
| any other expression, e.g. `i < n`, `1`, `flag`, `f(x)`, `done(t) == True` | `Maybe(text)` where `text` is the source text, plus one note `line N: '<text>' is read as maybe()` printed on stderr | D10 |
| a `send(...)` or `wait(...)` call anywhere inside a condition | rejected: `send-wait-in-expression` | D10 |

Remarks:

- **Reading an unknown condition as maybe() is sound.** `maybe()` can be true
  and false in every state, so every behaviour of the real condition is
  included. The price is false alarms (proposal Section 5; example
  `examples/coverage/data_false_alarm`).
- **Every Maybe occurrence is independent.** Two occurrences of `i < n` are
  two unrelated tests.
- **Only the literals True and False are constants.** `while 1:` is read as
  `maybe()` (so the loop may exit) and produces a note.
- **Each token at most once per condition.** `done(t) or not done(t)` is
  rejected (`token-twice-in-condition`), because in a real run the NIC may
  finish `t` between the two reads, which no single state can express
  (section 6.2). An `elif` condition is a separate condition. A name inside
  the text of a `Maybe` is not a test and does not count.
- **Short-circuit evaluation plays no role.** The whole condition is
  evaluated atomically in one state (D4, section 6).

### 2.4 Line numbers and program points (D9)

- Line numbers are the physical lines of the source file, starting at 1.
  Comment and blank lines count. The line of a statement is Python's
  `lineno`, i.e. the first line of a statement that spans several lines.
- A **program point** is an action (`Write`, `Send`, `Wait`) or a test (the
  condition of an `if`, of every `elif`, or of a `while`). The line of a test
  is the line of its `if`, `elif` or `while` keyword. `else:` lines and `pass`
  are not program points.
- **D9: at most one program point per line.** `t = send(x); x = 1` and
  `if maybe(): x = 1` are rejected (`two-points-on-one-line`). A run is a list
  of line numbers, and two points on one line would print an ambiguous run
  such as `run 1, 1`. `while True: pass` and `if done(t): pass` stay legal:
  each has only one program point.
- Example files start on line 1 without a header comment, so that their line
  numbers match the proposal's table. Explanations go after the program as
  comments (`# Why: ...`); they do not change any line number of the program.

### 2.5 Everything else is rejected

Every Python construct not listed in sections 2.2 and 2.3 is rejected with a
`LangError` (section 11). This includes `for`, `break`, `continue`, `return`,
`def`, `class`, `import`, `global`, `with`, `try`, `raise`, `assert`, `del`,
`match`, augmented assignment (`x += 1`), annotated assignment, an assignment
with several targets (`a = b = 1`) or a non-name target (`x[i] = 1`,
`a.b = 1`, `a, b = 1, 2`), `while ... else`, any expression statement other
than `wait(t)` (including a docstring and a bare `done(t)`), a bare
`send(x)`, a malformed call of `send`, `wait`, `done` or `maybe` wherever it
appears (also inside a written value or an unknown condition, e.g.
`y = done(1)`), a `send`/`wait` call inside an expression, and a reserved
name used as a token or buffer. Well-formed `done(t)` and `maybe()` calls
inside a written value or an unknown condition are harmless and accepted
(`y = done(t) + 1` is a write of `y`; there `t` is only read and is not
classified, D11).

---

## 3. Names

Decision D11 classifies every name of a program.

- **Tokens** `T` are the targets of sends (`t` in `t = send(x)`) and the
  arguments of `wait(t)` and `done(t)`.
- **Buffers** `B` are the targets of writes (`x` in `x = e`) and the arguments
  of sends (`x` in `t = send(x)`).
- **Not classified** are names that are only read on the right-hand side of a
  write (`y` and `i` in `x = y + i`) and names inside a condition read as
  `maybe()` (`i` and `n` in `i < n`). They play no role in the model.
- **Disjointness.** No name may be both a token and a buffer; otherwise the
  program is rejected with `token-buffer-clash`. The reported line is the
  first line where the name is used in its second role (the later of its
  first use as a token and its first use as a buffer); if several names
  clash, the smallest such line. Examples: `t = send(x)` / `t = 1` is rejected
  at line 2; `t = send(t)` at line 1.
- **Reserved names.** `send`, `wait`, `done` and `maybe`
  (`lang.RESERVED_NAMES`) are the callees of the language's own constructs
  and can never be a token or buffer name. Using one as a token or buffer
  name is rejected with `reserved-name`, e.g. `send = 1`, `done = send(x)`,
  `t = send(maybe)`, `wait(done)`.
- **B holds every buffer name**, including a buffer that is only written and
  never sent; likewise `T` holds every token, including one that is only
  waited for or tested (example `extra/done_idle` tests a token `t` that is
  never sent).
- **Order.** `Program.tokens` and `Program.buffers` are sorted by name (Python's
  default string order) and duplicate-free. The token order is the order of
  statuses inside a state and the order of NIC steps (D2).

With this classification every name has exactly one role, statuses only
mention buffers, and the number of states is the formula of Result 3
(section 4).

---

## 4. States

- **Statuses.** A token is in one of three statuses (proposal Section 3):
  - `idle`: no send of this token is in flight or unwaited;
  - `fly(x)`, for a buffer `x` in `B`: a send of `x` is in flight, so the NIC
    may still read `x`;
  - `fin(x)`, for a buffer `x` in `B`: the NIC is done with `x` (what Linux
    reports as a completion), but the program has not waited yet.
- **States.** A state assigns a status to every token. It is represented as a
  tuple with one status per token, in the order of the sorted token names
  (`model.Universe.tokens`, D2). In code a status is a pair:
  `("idle", None)`, `("fly", "x")` or `("fin", "x")`.
- **Initial state.** `s0` gives every token the status `idle`. Every run
  checked by the CLI starts in `s0`.
- **State space.** `S` is the set of all states, and

  ```
  |S| = (1 + 2|B|) ** |T|
  ```

  because each of the `|T|` tokens has `1 + 2|B|` possible statuses. With no
  tokens, `S = {()}` has exactly one state (the empty tuple), e.g. for the empty
  program or a program that only writes. `model.Universe.all_states`
  enumerates `S` in a fixed order (itertools.product over the per-token list
  `[idle, fly(b1), ..., fly(bk), fin(b1), ..., fin(bk)]`); no output may depend
  on the iteration order of a set.
- **Formatting (ASCII).** A status prints as `idle`, `fly(x)` or `fin(x)`; a
  state prints as `t=fly(x) u=idle` (tokens in token order, separated by one
  space), and as `(no tokens)` when `T` is empty.

Examples: with one token `t` and one buffer `x`,
`S = {idle, fly(x), fin(x)}` (a one-token state is written by its status).
With tokens `t, u` and buffers `x, y`, `|S| = 5 ** 2 = 25`.

---

## 5. One-step relation (generalized Table 3)

This section is implemented exactly once, in `cereal/model.py`
(`action_step`, `test_values`, `nic_steps`, `nic_closure`); both tools are
built from these functions. `tests/test_model.py` checks every cell.

### 5.1 Table 3 of the proposal (one token t, one buffer x)

| Statement | t is idle | t is fly(x) | t is fin(x) |
|---|---|---|---|
| `t = send(x)` | t becomes fly(x) | error | t becomes fly(x) |
| `wait(t)` | no change | blocked | t becomes idle |
| `x = e` | no change | error | no change |
| `done(t)` | true | false | true |
| NIC step | - | t becomes fin(x) | - |

### 5.2 Generalized Table 3 (D8)

For any number of tokens and buffers. Let `s` be a state, `t` and `u` tokens,
and `x` and `y` buffers (`y` may equal `x`).

| Statement | Condition on s | Result |
|---|---|---|
| `t = send(x)` | `s(t) = fly(y)` for some buffer `y` (any buffer, not only `x`) | error, rule 2; reported token `t` |
| `t = send(x)` | `s(t) = idle`, or `s(t) = fin(y)` for some `y` | `s[t := fly(x)]` (a finished send that nobody waited for is dropped) |
| `wait(t)` | `s(t) = fly(y)` | blocked (no program step, see 5.5) |
| `wait(t)` | `s(t) = fin(y)` | `s[t := idle]` |
| `wait(t)` | `s(t) = idle` | `s` (no change) |
| `x = e` | some token `u` has `s(u) = fly(x)` | error, rule 1; reported token: the first such `u` in token order |
| `x = e` | no token has status `fly(x)` (a `fly(y)` with `y != x`, or a `fin(x)`, does not matter) | `s` (no change) |
| `done(t)` | `s(t) = fly(y)` | false |
| `done(t)` | `s(t) = idle`, or `s(t) = fin(y)` | true |
| NIC step on `t` | `s(t) = fly(y)` | `s[t := fin(y)]`, labelled `NIC t` |
| NIC step on `t` | `s(t) = idle`, or `s(t) = fin(y)` | no step on `t` |

The two rules (proposal Section 1):

- **Rule 1.** Never write a buffer while a send of it may still be in flight:
  a write to `x` goes wrong when some token is `fly(x)`.
- **Rule 2.** Never start a send with a token whose previous send may still be
  in flight: `t = send(x)` goes wrong when `t` is `fly(y)` for any buffer `y`.

Examples that need the generalization: R (rule 2 for a different buffer:
`t = send(y)` while `t` is `fly(x)`), W (rule 1 because of `u`, not `t`), C
(two tokens may fly with the same buffer), `extra/poll_then_reuse` (a send
from `fin(x)` is allowed).

### 5.3 Values of a condition

`vals(b, s)` is the set of truth values condition `b` can take when it is
evaluated in the single state `s` (`model.test_values`). It is never empty.

```
vals(True, s)     = {true}
vals(False, s)    = {false}
vals(done(t), s)  = {false} if s(t) = fly(y), else {true}      (row done(t))
vals(Maybe, s)    = {true, false}          (maybe() and every condition read as maybe())
vals(not b, s)    = {not v | v in vals(b, s)}
vals(b1 and b2, s) = {v1 and v2 | v1 in vals(b1, s), v2 in vals(b2, s)}
vals(b1 or b2, s)  = {v1 or v2 | v1 in vals(b1, s), v2 in vals(b2, s)}
```

Each `Maybe` occurrence chooses its value independently.

### 5.4 NIC steps

One NIC step finishes one send in flight:

```
N = {(s, s[t := fin(y)]) | t in T, s(t) = fly(y)}
```

`model.nic_steps(u, s)` lists the NIC steps from `s` as pairs `(t, s')`, in
token order (D2). `model.nic_closure(u, s)` is `N*(s)`, the set of states the
NIC can reach from `s` in zero or more steps; it contains `s` and has exactly
`2 ** k` states, where `k` is the number of tokens in flight in `s`.

Properties used in sections 6 and 8:

1. A NIC step changes only one token, from `fly(y)` to `fin(y)`.
2. NIC steps on different tokens commute: finishing `t` and then `u` gives the
   same state as finishing `u` and then `t`, and finishing one does not
   enable or disable the other.
3. Without program steps in between, each token is finished at most once, so
   every sequence of NIC steps has at most `|T|` steps.

### 5.5 Blocked (D7)

`wait(t)` when `t` is flying has no program step: it is **blocked**. Blocked is
not an error. The NIC step on `t` is always possible exactly in this case,
and after it the wait can run. Hence no configuration is ever stuck: a
configuration whose next statement is a blocked wait still has the successor
`NIC t`.

- The **explorer** generates no program successor for a blocked wait, but
  generates the NIC successors as usual (section 9.2).
- The **checker** counts a state in which the action is blocked as fine
  ("vacuously") in the action rule (section 8.2). This is right because
  `pre_N` also requires every state the NIC can reach to be fine, including
  the state after `NIC t` in which the wait does run.

### 5.6 Errors: reported token and reason

`model.action_step` returns `Err(rule, token, reason)` for an action that goes
wrong.

| Rule | Reported token | Reason text (ASCII, used by `--trace`) |
|---|---|---|
| 1 | the first token in token order whose status is `fly(x)`, where `x` is the written buffer (several tokens may fly with the same buffer) | `<x> is written while <u>=fly(<x>)`, e.g. `x is written while u=fly(x)` |
| 2 | the sending token itself | `<t> is reused while <t>=fly(<y>)`, e.g. `t is reused while t=fly(x)` |

The rule number appears in the verdict line; the token and the reason appear
only in the `--trace` output (section 10.3).

### 5.7 Determinism

An action has at most one outcome (`Ok`, `Blocked` or `Err`). All
nondeterminism comes from the NIC (which send finishes, and when) and from
conditions that can take both values.

---

## 6. NIC points and atomic conditions

### 6.1 Where N* is placed (D4)

The NIC may take any number of steps (`N*`) exactly at these points:

1. immediately before every action (`t = send(x)`, `wait(t)`, `x = e`);
2. immediately before every evaluation of a test: the condition of an `if`,
   of every `elif`, and of a `while`, including every re-test of a loop after
   its body and the final test that exits the loop.

And nowhere else:

3. **not after the program has finished**: the end of the program is not a
   NIC point, and a finished run takes no further steps;
4. **not inside a condition**: the whole condition is evaluated atomically in
   one state;
5. not at `pass` (D5), `else:` or an empty block. All NIC steps between two
   consecutive program points belong to the `N*` of the second one.

In KAT terms every action `a` becomes `N*;a` and every test becomes `N*`
followed by the test (section 7.4). Both tools implement exactly these
points: the checker by one `pre_N` per action and per test evaluation (section
8.2), the explorer by NIC successors in every configuration that is not
finished (section 9.2).

### 6.2 Atomic evaluation is exact for errors

Compare our atomic reading with the "interleaved" reading of a real
execution, in which a condition reads its `done(t)` atoms one at a time and
the NIC may step between two reads. Both readings have the same error runs
(up to the placement of NIC steps), so they give the same verdict, the same
`wp(P, S)` and the same Result 2. The argument:

1. Reading `done(t)` does not change the state, and no action runs while a
   condition is evaluated, so only NIC steps change the state during an
   evaluation.
2. A condition reads each token at most once (section 2.3).
3. NIC steps on different tokens commute, and each token is finished at most
   once during one evaluation (section 5.4).
4. Take an interleaved evaluation that starts in `s`, finishes a set `F` of
   flying tokens, and yields the value `v`. Let `G` (a subset of `F`) be the
   tokens of `F` that the condition reads after the NIC has finished them.
   Finish exactly the tokens of `G` in the `N*` before the test, then
   evaluate atomically in that state. Every atom gets the same value as in
   the interleaved evaluation: a `done(t)` with `t` in `G` reads true (`t` is
   `fin`) in both readings. For every other `done(t)`, the token `t` is
   either not finished during the evaluation or finished only after its
   single read (by 2 it is read only once), so it reads the status of `t` in
   `s` in both readings. Each `maybe()` makes the same choice. Hence the
   condition yields the same `v`.
5. The remaining NIC steps (the tokens of `F` that are not in `G`) can be
   postponed to the `N*` of the next program point: they are still enabled
   there (only NIC steps change a flying token), nothing between the test and
   that point changes the state, and by 3 the order of the NIC steps does not
   matter, so the state reached there is the same.
6. Conversely, every atomic evaluation is an interleaved one in which all NIC
   steps happen before the first read.
7. Errors happen only at actions, and every action has its own `N*` (6.1).
   By 4 to 6 and induction over the program points of a run, both readings
   reach every action with the same set of possible states, so the same
   actions go wrong, with the same rules.

### 6.3 Atomic evaluation is not exact for final states

Step 5 needs a next program point. If the program finishes right after the
test (the chosen branch is empty and nothing follows, or a `while` exits and
nothing follows), the postponed NIC steps have nowhere to go, because the
end is not a NIC point. Counterexample:

```
1 t = send(x)
2 u = send(y)
3 if done(t) or done(u):
4     wait(t)
```

- **Atomic semantics (ours).** The false branch is taken only when both `t`
  and `u` fly at line 3, and the program then ends at once. The final states
  from `s0` are exactly `t=fly(x) u=fly(y)`, `t=idle u=fly(y)` and
  `t=idle u=fin(y)`.
- **A real run.** `done(t)` reads false (t flies), then the NIC finishes `t`,
  then `done(u)` reads false (u flies). The condition is false, the program
  ends, and the final state is `t=fin(x) u=fly(y)`, which is not a final
  state of the atomic semantics.

So for `Q = {t=fly(x) u=fly(y), t=idle u=fly(y), t=idle u=fin(y)}` the
checker has `s0 in wp(P, Q)` although a real run ends outside `Q`.
**Therefore Result 1 is stated for the atomic semantics of this document:**
"s is in wp(P, Q) if and only if no run of P from s goes wrong and every
finished run ends in Q", where runs are the runs of section 9. For `Q = S`
(the verdict) both readings agree by 6.2. `compare.py` check (c) uses the
final states of the explorer, which follow the same atomic semantics.

### 6.4 The proposal's two wordings, and how D5 resolves them

Proposal Section 3 says both

- "The NIC may take any number of steps before each **statement** and before
  each test", and
- "In KAT terms, every **action** and every test is preceded by N*".

The two differ on `pass`. `pass` is a statement of the grammar, but it is
neither a row of Table 3 nor one of the KAT actions (`send_t(x)`, `wait_t`,
`write(x)`). Under the first wording `pass` is a NIC point and a step of a
run; under the second it is KAT `1` (skip). For `if` and `while` the two
wordings agree, because "before the statement" and "before its test" are the
same point (`N*;N* = N*`).

D5 follows the second wording, because it is the formal definition: `pass`
is skip, and `lang.py` drops it, so the two tools cannot treat it
differently. In the prototype both readings gave identical verdicts on 23000
random programs, but different printed runs for 128 of 3000 programs (and a
trailing `pass` would add a NIC point after the last action, which changes
final states). The report replaces "before each statement" by "before each
action (send, wait, write) and each test" (section 13, item 7).

---

## 7. Relational semantics, KAT encoding, SAFE

### 7.1 Two relations

As in incorrectness logic (proposal Section 3), a program `P` denotes two
relations on `S`:

- `ok(P)`: `(s, s')` is in `ok(P)` if and only if some run of `P` from `s` ends
  normally in `s'`;
- `er(P)`: `(s, s')` is in `er(P)` if and only if some run of `P` from `s` goes
  wrong, and `s'` is the state in which the faulty action is attempted.

A blocked action contributes no pair to either relation.

### 7.2 ok and er of every construct

| Construct | ok | er |
|---|---|---|
| action `a` (`Write`, `Send`, `Wait`), without the NIC | `{(s, s') \| action_step(a, s) = Ok(s')}` | `{(s, s) \| action_step(a, s) = Err(...)}` |
| `N` (one NIC step) | `N` (section 5.4) | `{}` |
| test `p` (a set of states) | `{(s, s) \| s in p}` | `{}` |
| `1` (skip: `pass`, the empty block, a missing else) | `Id` | `{}` |
| `0` (no run) | `{}` | `{}` |
| `P;Q` | `ok(P);ok(Q)` | `er(P) U ok(P);er(Q)` |
| `P + Q` | `ok(P) U ok(Q)` | `er(P) U er(Q)` |
| `P*` | `ok(P)*` | `ok(P)*;er(P)` |

The sequence row is the proposal's. The other rows complete it (correction 6
in section 13) and follow from reading `er` as "the runs that go wrong": a
run of `P + Q` is a run of `P` or a run of `Q`; a run of `P*` that goes wrong
finishes some iterations normally and then goes wrong inside one more. Tests
and NIC steps never go wrong.

Consequences:

- `ok(N*) = N*` and `er(N*) = {}`.
- `ok(N*;a) = N*;ok(a)` and `er(N*;a) = N*;er(a)`.
- On `ok` alone this is the relational model of KAT with `N` as one more
  action. With errors the KAT law `P;0 = 0` fails: `er(P;0) = er(P)`. In
  example E, `while True: pass` is `0` on `ok` (it never ends normally), but
  the bad write before it is already in `er`.

### 7.3 Tests that are not predicates: b+ and b-

A KAT test is a predicate on the state: a set of states `p` with a complement
`not p`, such that `p + not p = 1` and `p;not p = 0`. A condition that contains
`maybe()`, or a data condition read as `maybe()` (D10), is not a predicate on
our states: its value is not determined by `s`. (`maybe()` can be true and
false in the same state; `i < n` depends on data the abstract state does not
have.) So the proposal's encoding `if b: P else: Q = b;P + not b;Q` does not
apply to it. Instead every condition `b` is split into two tests:

```
b+ = {s | true  in vals(b, s)}     (b can be true at s)
b- = {s | false in vals(b, s)}     (b can be false at s)
```

- `b+ + b- = 1`, because `vals(b, s)` is never empty.
- `b+;b- = {s | vals(b, s) = {true, false}}` may be non-empty; for `maybe()`
  it is all of `S`.
- If `b` contains no `Maybe`, `vals(b, s)` has exactly one element for every
  `s`, so `b- = not b+` and `b+` is an ordinary KAT test. For example
  `done(t)+ = done_t`, the proposal's test.
- `True+ = 1`, `True- = 0`; `maybe()+ = maybe()- = 1`, so
  `if maybe(): P else: Q` is `N*;(P + Q)`.

### 7.4 Encoding of the language

```
[[x = e]]            = N*; write(x)
[[t = send(x)]]      = N*; send_t(x)
[[wait(t)]]          = N*; wait_t
[[pass]]             = 1
[[()]]               = 1                       (empty block, missing else)
[[S1 ... Sn]]        = [[S1]]; ...; [[Sn]]     (a block)
[[if b: P else: Q]]  = N*; (b+; [[P]] + b-; [[Q]])
[[while b: P]]       = (N*; b+; [[P]])*; N*; b-
```

An `elif` is the `if` nested in the else block (D6). The proposal's
`b;P + not b;Q` and `(b;P)*;not b` are the special case without `N*` and
without `Maybe`.

With section 7.2 this gives, for every construct of the language:

| Construct | ok | er |
|---|---|---|
| action `a` | `N*;ok(a)` | `N*;er(a)` |
| `pass`, `()` | `Id` | `{}` |
| block `S1 ... Sn` | `ok(S1);...;ok(Sn)` | `er(S1) U ok(S1);er(S2 ... Sn)` |
| `if b: P else: Q` | `N*;(b+;ok(P) U b-;ok(Q))` | `N*;(b+;er(P) U b-;er(Q))` |
| `while b: P` | `(N*;b+;ok(P))*;N*;b-` | `(N*;b+;ok(P))*;N*;b+;er(P)` |

### 7.5 SAFE

- A program `P` is **SAFE** if no pair of `er(P)` starts at `s0`, i.e. there is
  no `s'` with `(s0, s') in er(P)`. Otherwise it is **UNSAFE**.
- In Hoare-logic terms, `P` is SAFE if and only if the triple
  `{s = s0} P {true}` is valid, where a valid triple also rules out errors (but
  not endless runs).
- With section 8: `P` is SAFE if and only if `s0 in wp(P, S)` (Result 1 with
  `Q = S`).

---

## 8. Weakest preconditions and bounds

### 8.1 pre_N

For a set of states `A`:

```
pre_N(A) = {s in S | N*(s) subset of A}
```

the states from which every state the NIC can reach is in `A`. It is the
weakest precondition of `N*` (which never goes wrong). It is monotone,
`pre_N(A)` is a subset of `A` (because `s` is in `N*(s)`), `pre_N(S) = S` and
`pre_N({}) = {}`. `checker.py` computes it from `model.nic_closure`.

### 8.2 The four rules

Exactly as in the proposal, for `Q` a subset of `S`:

- **Sequence.** `wp(P1; P2, Q) = wp(P1, wp(P2, Q))`; for the empty block,
  `wp((), Q) = Q` (also for `pass`, a missing else and an empty loop body).
- **Action a.** `wp(a, Q) = pre_N(A)`, where `A` is the set of states at which
  `a` does not go wrong and every result of `a` is in `Q`:
  `A = {s | action_step(a, s) = Blocked, or action_step(a, s) = Ok(s') with s' in Q}`.
- **If.** `wp(if b: P1 else: P2, Q) = pre_N(A)`, where
  `A = {s | (true in vals(b, s) implies s in wp(P1, Q)) and (false in vals(b, s) implies s in wp(P2, Q))}`.
  An `elif` is handled by the same rule on the nested `If`.
- **While.** `wp(while b: P, Q)` is the greatest `X` (a subset of `S`) with
  `X = pre_N(A_X)`, where
  `A_X = {s | (true in vals(b, s) implies s in wp(P, X)) and (false in vals(b, s) implies s in Q)}`.
  It is computed by shrinking from `S` until nothing changes:
  `X0 = S`, `X(i+1) = pre_N(A_Xi)`, stop at the first `i` with `X(i+1) = Xi`.

These are exactly the four cases of the structural induction of Result 1;
each branch of `checker.Checker.wp` names its case in its docstring. The
action rule counts blocked states as fine (D7, section 5.5). There is one
`pre_N` per action and per test evaluation, matching the NIC points of
section 6.1: the loop rule applies `pre_N` once per test, i.e. before every
re-test and before the exit test.

### 8.3 Liberal, strict about errors, hence the greatest fixpoint

`wp(P, Q)` is the **weakest liberal precondition** (Dijkstra's wlp, partial
correctness), made **strict about errors**:

```
s in wp(P, Q)  iff  no run of P from s goes wrong, and every finished run of P from s ends in Q
               iff  no (s, s') in er(P), and s' in Q for every (s, s') in ok(P)
```

Runs that never finish (endless loops) put no constraint on `s`. That is why
the loop rule takes the **greatest** fixpoint. The least fixpoint would be a
total-correctness answer: it would declare every endless loop unsafe. For
example `wp(while True: pass, Q) = S` for every `Q` (the least fixpoint would
be `{}`); this is why `examples/coverage/unreachable_after_loop` is SAFE
while E is UNSAFE. The proposal calls this "the weakest precondition, made
strict about errors"; the report names it the weakest liberal precondition
(section 13, item 4).

Kleene iteration from `S` reaches the greatest fixpoint: `F(X) = pre_N(A_X)` is
monotone in `X` (because `wp(P, .)`, `A_X` and `pre_N` are monotone), so
`S`, `F(S)`, `F(F(S))`, ... is a decreasing chain. The chain is finite because
`S` is finite, and every fixpoint `X` satisfies `X = F^i(X)`, which is a subset
of `F^i(S)` for every `i`.

### 8.4 Worked examples

One token `t` and one buffer `x`, so `S = {idle, fly(x), fin(x)}`.

1. **`wp(x = 1, S) = {idle, fin(x)}`.** `A = {idle, fin(x)}`, because at
   `fly(x)` the write breaks rule 1. Then `N*(idle) = {idle}` and
   `N*(fin(x)) = {fin(x)}` are subsets of `A`, while
   `N*(fly(x)) = {fly(x), fin(x)}` is not. So from `fly(x)` the write may come
   before the NIC finishes.
2. **`wp(B, S) = {}`** for B = `t = send(x)` / `x = 1`. By example 1 the send
   must reach `{idle, fin(x)}`, but it leads only to `fly(x)` (from `idle` and
   from `fin(x)`) or goes wrong (from `fly(x)`). So `A = {}` and
   `wp(B, S) = pre_N({}) = {}`. `s0 = idle` is not in it: B is UNSAFE.
3. **`wp(wait(t); x = 1, S) = S`.** By example 1, `Q1 = {idle, fin(x)}`.
   `wait(t)` maps `idle` to `idle` and `fin(x)` to `idle`, both in `Q1`, and
   blocks at `fly(x)` (fine, D7). So `A = S` and `pre_N(S) = S`.
4. **`wp(D, S) = {idle, fin(x)}`, not `S`**, for D = `t = send(x)` / `wait(t)` /
   `x = 1`. By example 3 the send only has to stay out of trouble: from `idle`
   and `fin(x)` it reaches `fly(x)` (fine); from `fly(x)` it breaks rule 2. So
   `A = {idle, fin(x)}` and `pre_N(A) = {idle, fin(x)}`. `s0 = idle` is in it,
   so D is SAFE; but D is not safe from every state. The proposal's equation
   `wp(wait(t); x = 1, S) = S` is about the last two lines only (section 13,
   item 5).
5. **`wp(while True: pass, Q) = S`** for every `Q` (section 8.3).

### 8.5 Results and bounds

**Result 1 (the weakest preconditions are right).** For every program `P` and
every `Q` (a subset of `S`): `s in wp(P, Q)` if and only if no run of `P` from
`s` goes wrong and every finished run of `P` from `s` ends in `Q`. Runs are
those of the atomic semantics (section 6.3). Proof by structural induction on
`P`; the while case uses Kleene iteration on the finite set `S`. Write-up: CG.

**Result 2 (the tools agree).** The checker answers SAFE
(`s0 in wp(P, S)`) if and only if the explorer finds no error from
`(body, s0)`. Proof by induction on the length of runs, together with Result 1
(section 9.7). Write-up: GG.

**Result 3 (both tools terminate).** Write-up: CG.

- **States.** `|S| = (1 + 2|B|) ** |T|` (section 4).
- **One fixpoint.** The chain `X0 = S`, `X1`, `X2`, ... strictly decreases at
  most `|S|` times (each strict decrease removes at least one state), and one
  more round confirms the fixpoint. So each loop needs **at most `|S|` strict
  decreases and at most `|S| + 1` rounds**. The proposal's "at most that many
  rounds" is off by one (section 13, item 2). The bound is reached: with
  `|S| = 1` and `Q = {}`, `while maybe(): pass` needs 2 rounds.
- **Nested loops.** The inner fixpoint is recomputed in every round of the
  outer one, so a loop nest of depth `d` costs at most about `(|S| + 1) ** d`
  rounds of the innermost loop (without memoization).
- **Program points.** `program points = actions + tests + 1`, where tests
  count every `if`, every `elif` and every `while`, and the `+ 1` is the end of
  the program (`lang.program_points`).
- **Configurations.** Every continuation (section 9.1) that the explorer can
  reach is either empty or determined by the position of its first statement
  in the program: it consists of that statement, the rest of its block, and,
  for every enclosing statement from the inside out, the enclosing `while`
  itself (if it is a loop) followed by the rest of the block that contains
  it. Each position holds one action or one test, so there are at most
  `actions + tests` non-empty continuations plus the empty one, i.e. at most
  `program points` continuations (`explorer.Exploration.n_conts`), and
  **at most `program points * |S|` configurations**; the explorer discovers
  each at most once. (D9 additionally makes every statement node distinct,
  because the line is part of a node's equality.)

---

## 9. Runs, the explorer and the tie-break

### 9.1 Configurations

- A **continuation** `k` is a tuple of statements: the rest of the program. Its
  first element (the head) is an action or a test (`If`, `While`), never
  `pass` (D5). The empty continuation `()` means that the program has
  finished.
- A **configuration** is a pair `(k, s)` of a continuation and a state.
- The **start configuration** is `(body, s)`. The CLI starts from `s = s0`;
  `compare.py` also starts from every other state (checks (b) and (c)).
- A configuration with `k = ()` is **finished**.

### 9.2 Successors

Let `k = (h,) + r` (head `h`, rest `r`; `+` is tuple concatenation). The
successors of `(k, s)` are generated in exactly this order:

1. **The program step** (if any):
   - `h` is an action: `action_step(h, s)` is
     - `Ok(s')`: one step to `(r, s')`;
     - `Err(...)`: one **error edge**; the run goes wrong here and no
       configuration is produced;
     - `Blocked`: no program step (D7).
   - `h = If(l, b, P, Q)`: for `v` in the order `true`, `false`, if `v` is in
     `vals(b, s)`: one step to `(P + r, s)` for `true` and to `(Q + r, s)` for
     `false`.
   - `h = While(l, b, P)`: for `v` in the order `true`, `false`, if `v` is in
     `vals(b, s)`: one step to `(P + (h,) + r, s)` for `true` and to `(r, s)`
     for `false`.
2. **The NIC steps**: for every token `t` in token order (sorted by name)
   with `s(t) = fly(y)`: one step `NIC t` to `(k, s[t := fin(y)])`.
3. A **finished** configuration (`k = ()`) has no successors at all; in
   particular the NIC takes no step after the end (D4). Its state is a
   **final state**.

A test step does not change the state. Every configuration that is not
finished has at least one successor (a blocked `wait(t)` has `NIC t`), so a
run stops only at the end of the program or at an error.

### 9.3 Labels and runs (D1)

- **Labels.** An action step is labelled by the line of the action; a test
  step by the line of its `if`, `elif` or `while` keyword (whatever the
  outcome); a NIC step by `NIC t`. An error edge is labelled by the line of
  the action that goes wrong; it is the last label of an error run.
- A **run** is a sequence of steps from the start configuration. An **error
  run** ends with an error edge. Its printed form is its list of labels
  joined by `", "`.
- **D1: NIC steps are steps.** They are printed, and they count for the
  length. A shortest error run is one with the fewest steps, program steps
  and NIC steps together.
- Example W: `run 1, 2, NIC t, 3, 4`. The `wait(t)` on line 3 is blocked until
  `NIC t`, so the proposal's `run 1, 2, 3, 4` is not a run at all (section 13,
  item 1).

### 9.4 The tie-break (D2)

Several error runs can be shortest. The explorer prints the one whose **step
sequence** is lexicographically least, where steps are compared as follows.

- A step is a tuple (kind, line, token, branch) (`explorer.Step`; kind is
  action, test or NIC, branch is the outcome of a test). Two different runs
  from the same start configuration first differ at some position `i`. Up
  to `i` they took the same steps, and the next configuration is determined
  by the configuration and the step, so at position `i` both runs leave the
  **same** configuration with different steps. Those two steps are compared
  by the successor order of 9.2:
  1. the program step comes before every NIC step;
  2. for one test, the `true` outcome comes before the `false` outcome;
  3. NIC steps are ordered by token name (the Universe sorts tokens by name,
     not by first appearance).

  The line number is deliberately not part of the comparison.
  `explorer.Step.order_key()` encodes exactly this order: `(0, 0, "")` for an
  action and for a `true` outcome, `(0, 1, "")` for a `false` outcome and
  `(1, 0, t)` for `NIC t`.
- This is **not** the order of the printed label lists. Example
  `extra/hidden_branch`:

  ```
  1 t = send(x)
  2 u = send(x)
  3 if maybe():
  4     wait(t)
  5     x = 1
  6 else:
  7     y = 1
  8     y = 2
  9     x = 3
  ```

  Two error runs have the minimal 6 steps: `1, 2, 3, NIC t, 4, 5` (true
  branch; rule 1 because `u=fly(x)`) and `1, 2, 3, 7, 8, 9` (false branch;
  rule 1 because `t=fly(x)`). The printed list `1, 2, 3, 7, 8, 9` has smaller
  line numbers, but the step sequences first differ at the test on line 3,
  where `true` comes before `false`. Output:
  `UNSAFE (rule 1), run 1, 2, 3, NIC t, 4, 5`.
- `extra/nic_order` (`u = send(x)`, `t = send(y)`, `wait(t)`, `wait(u)`,
  `u = send(x)`, `x = 1`): NIC steps are ordered by token name, so `NIC t`
  comes first although `u` is sent first:
  `UNSAFE (rule 1), run 1, 2, NIC t, 3, NIC u, 4, 5, 6`. Ordering tokens by
  first appearance would print `run 1, 2, NIC u, NIC t, 3, 4, 5, 6`.
- `extra/two_nic_steps` (`t = send(x)`, `u = send(y)`, `wait(u)`, `wait(t)`,
  `t = send(x)`, `x = 1`): the rule is "least step sequence", not "NIC steps
  as late as possible":
  `UNSAFE (rule 1), run 1, 2, NIC t, NIC u, 3, 4, 5, 6`.

**Realisation by breadth-first search.** `explorer.explore` must

1. keep a FIFO queue that starts with the start configuration;
2. dequeue a configuration and generate its successors in the order of 9.2;
3. set the parent (and the step) of a configuration when it is discovered for
   the first time, never change it afterwards, and never enqueue a
   discovered configuration again;
4. stop at the first error edge it generates: the printed run is the parent
   chain of the current configuration followed by the error edge.

Why this prints the least shortest error run: by induction on the depth, the
parent chain of every discovered configuration is its lexicographically least
shortest path, and the queue holds the configurations of each depth in the
order of these paths. The least shortest error run must reach its last
configuration by that configuration's least shortest path (otherwise the run
could be made shorter or smaller), so it is found from the first dequeued
configuration of minimal depth that has an error edge; that configuration
has at most one error edge, because its program step comes first and an
action has at most one outcome.

No output may depend on the iteration order of a set or a dict keyed by
strings, because Python randomizes string hashing per process: successor
lists and the token order are tuples, and `test_explorer.py` runs the
explorer under different `PYTHONHASHSEED` values.

### 9.5 The reported rule (D3)

The rule printed in `UNSAFE (rule N)` is the rule broken by the printed run,
i.e. the rule of its error edge. A program may break both rules:

- `extra/shortest_rule_wins` (`t = send(x)` / `while not done(t):` /
  `    u = send(y)` / `y = 1`): the rule-2 run `1, 2, 3, 2, 3` (5 steps) is
  shorter than the rule-1 run `1, 2, 3, NIC t, 2, 4` (6 steps), so the output
  is `UNSAFE (rule 2), run 1, 2, 3, 2, 3`.
- `extra/tie_rule` (`t = send(x)` / `if maybe():` / `    x = 1` / `else:` /
  `    t = send(y)`): both branches go wrong after 3 steps; the true branch
  comes first, so the output is `UNSAFE (rule 1), run 1, 2, 3` (false first
  would report rule 2).

### 9.6 Finished configurations and final states

A finished configuration has no successors (D4). The final states of `P` from
`s` are the states of the finished configurations reachable from `(body, s)`;
they are exactly `{s' | (s, s') in ok(P)}`. `explorer.explore` returns them as
`Exploration.finals`. They are complete when no error was found, or when the
search ran with `full=True` (it then keeps the first error but does not stop
there and visits the whole reachable graph); otherwise they may miss states.
`compare.py` check (c) uses `full=True`.

### 9.7 How the explorer meets the relations (Result 2)

For every program `P` and every state `s`:

- `(s, s')` is in `ok(P)` if and only if some run from `(body, s)` reaches the
  finished configuration `((), s')`;
- `(s, s')` is in `er(P)` if and only if some run from `(body, s)` ends with an
  error edge taken in a configuration with state `s'`.

This holds because the explorer puts NIC steps at exactly the NIC points of
section 6.1, unfolds `if` and `while` exactly as the encoding of section 7.4,
and uses the same `model.py` functions as the checker. Together with Result 1
(for `Q = S`) it gives Result 2: `s0 in wp(P, S)` if and only if the explorer
finds no error from `(body, s0)`. It also justifies the stronger checks of
`compare.py`: (b) the same equivalence for every start state, and (c)
`s in wp(P, Q)` if and only if there is no error from `(body, s)` and every
final state is in `Q`.

---

## 10. Output format and exit codes

Usage: `python -m cereal.cli PATH ... [--trace] [--check] [--wp] [--stats]`
(on Windows `py -m cereal.cli ...`; also `python -m cereal ...` and, after
`pip install -e .`, the console script `cereal ...`), run from the
repository root. A `PATH` is a program file, a directory (standing for
every `*.py` file below it, recursively, sorted by POSIX path), or a wildcard
pattern that the CLI expands itself (PowerShell does not expand wildcards).
`--wp` and `--stats` are optional reports (P2) printed after the verdict
line like `--trace`. The details of path expansion, of the optional reports
and of the `--check` table are specified by the docstrings of
`cereal/cli.py`; this section fixes the parts that goldens and tests depend
on.

### 10.1 Standard output in default mode (D12)

In default mode (none of `--trace`, `--check`, `--wp`, `--stats`), for every
program file it can read, the CLI writes **exactly one line** to stdout, of
one of these four forms:

| Form | When |
|---|---|
| `SAFE` | the checker finds `s0 in wp(P, S)` and the explorer finds no error |
| `UNSAFE (rule N), run L1, L2, ..., Lk` | the checker finds `s0` not in `wp(P, S)` and the explorer finds an error; `N` and the labels come from the explorer's printed run (sections 9.3 to 9.5) |
| `REJECTED line N: <category>` | `lang.parse` raised `LangError` (section 11) |
| `INTERNAL ERROR: <text>` | the checker and the explorer disagree (every run of the CLI checks Result 2), or any other unexpected exception |

Exact strings:

- `SAFE` and `UNSAFE` are upper case. The proposal typesets Safe and Unsafe
  in small caps; the tool prints them in capitals.
- `UNSAFE (rule N), run L1, L2, ..., Lk`: `N` is `1` or `2`; each label is a
  decimal line number or `NIC t`; labels are separated by a comma and one
  space; nothing follows the last label. Example:
  `UNSAFE (rule 1), run 1, 2, NIC t, 3, 4`.
- `REJECTED line N: <category>`: `<category>` is one of the nine categories of
  section 11. The human-readable detail of the error is not on stdout (it
  goes to stderr).
- `INTERNAL ERROR: <text>`: `<text>` is free ASCII text, e.g. which tool said
  what.
- Each line ends with a single newline. Nothing else is written to stdout in
  default mode.
- **Several files.** When the arguments expand to more than one file, every
  line written for a file (on stdout and on stderr, including `--trace`
  lines) is prefixed with `<path>: `, where `<path>` is the POSIX form of the
  path, e.g. `examples/table/B.py: UNSAFE (rule 1), run 1, 2`. With one file
  there is no prefix; that one-line form is exactly the content of a
  `.expected` file. (`--check` prints a table instead of verdict lines,
  section 10.4.)

The verdict comes from the checker; the rule and the run come from the
explorer (proposal Section 3: "The printed run always comes from the
explorer").

### 10.2 Standard error

Everything that is not a verdict line or a requested report goes to stderr:

- notes, one per condition read as `maybe()` (D10), e.g.
  `note: line 2: 'i < n' is read as maybe()`;
- the detail of a rejection, e.g.
  `error: line 2: token-buffer-clash: <detail>`;
- the messages of usage and I/O errors, e.g.
  `error: cannot read <path>: <reason>`. A file that cannot be read or decoded
  gets no verdict line on stdout.

stderr is not part of the golden outputs, and its exact wording is specified
by `cereal/cli.py`, not here.

### 10.3 --trace

With `--trace`, the verdict line of an UNSAFE program is followed by the
printed run, one line per step, so that a reader can follow it by hand
(proposal Section 1: "one concrete run to follow by hand"). Example W:

```
UNSAFE (rule 1), run 1, 2, NIC t, 3, 4
0. start -> t=idle u=idle
1. line 1: t = send(x) -> t=fly(x) u=idle
2. line 2: u = send(x) -> t=fly(x) u=fly(x)
3. NIC t -> t=fin(x) u=fly(x)
4. line 3: wait(t) -> t=idle u=fly(x)
5. line 4: x = 1 -> ERROR (rule 1): x is written while u=fly(x)
```

- Line `0.` shows the start state: `0. start -> <state>`.
- A program step `i` shows the line number, the source text of that line
  (without indentation) and the state after the step:
  `i. line N: <text> -> <state>`. For a test step the source text is the
  `if`, `elif` or `while` line followed by the outcome the run takes,
  `[true]` or `[false]`; the state does not change. Example (G):
  `2. line 2: if done(t): [false] -> t=fly(x)`.
- A NIC step `i` shows `i. NIC t -> <state>`.
- The last step is the error edge: `... -> ERROR (rule N): <reason>` with the
  reason of section 5.6. The last step number equals the length of the run
  (D1).
- States are formatted as in section 4.
- For a SAFE program `--trace` adds the single line
  `no error is reachable; configurations explored: N`, where `N` is the number
  of configurations the explorer visited. For a rejected program, an
  unreadable file or an internal error it adds nothing.

The trace is not part of the `.expected` files; `tests/test_cli.py` checks its
shape on W.

### 10.4 --check

`--check` compares the default-mode line of every file with the file of the
same name and suffix `.expected` and prints a comparison table instead of
the verdict lines (one row per file, `ok` or `MISMATCH` with the expected and
the actual text, and a summary line). The golden file is read with encoding
`utf-8-sig` (a byte-order mark is tolerated), split into lines (so `\r\n`
and `\n` compare equal), trailing whitespace is removed from every line and
trailing empty lines are dropped; the result must be exactly one line, equal
to the verdict line with trailing whitespace removed. A missing or unreadable
(for example UTF-16) `.expected` file counts as a mismatch. Notes are not
printed in this mode. `--check` cannot be combined with `--trace`, `--wp` or
`--stats` (usage error). `cli.check_examples` is the same comparison, and
`tests/test_examples.py` uses it, so the golden comparison exists exactly
once. There is deliberately no option that writes `.expected` files: goldens
are computed by hand.

### 10.5 ASCII only

Every character the CLI writes, on stdout and on stderr, is ASCII: `s0`, `{}`,
`->`, never Greek letters, arrows or set symbols. On Windows, stdout that is
piped or redirected uses the ANSI code page, and non-ASCII output can crash
the process with `UnicodeEncodeError`. If the user's source contains
non-ASCII characters that would be echoed (in a note, a rejection detail or a
trace), they are written as backslash escapes.

### 10.6 Exit codes (D13)

| Code | Meaning |
|---|---|
| 0 | SAFE (with `--check`: every output equals its `.expected`) |
| 1 | UNSAFE |
| 2 | rejected input (`REJECTED ...`), a usage error (unknown option, `--check` combined with a report option, no program file found), or an I/O error (a file that does not exist, cannot be read, or is not UTF-8) |
| 3 | internal error: the checker and the explorer disagree, or any unexpected exception (`INTERNAL ERROR: ...`) |
| 4 | `--check` found an output that differs from its `.expected` file |

With several files the exit code is the maximum over the files. With
`--check`, a file contributes 0 when its output matches and 4 otherwise, so
`python -m cereal.cli examples --check` exits with 0 exactly when every
golden matches. Exit code 1 always means UNSAFE and nothing else.

---

## 11. Rejected programs

`lang.parse` raises `LangError(line, category, detail)` for every input
outside the language, and the CLI prints `REJECTED line N: <category>` with
exit code 2. Tests compare only the line and the category, never the detail.
The categories are the fixed set `lang.ERROR_CATEGORIES`, in this order (each
program below is complete; `/` separates lines):

| # | Category | Minimal program | Expected stdout | Reason |
|---|---|---|---|---|
| 1 | `syntax` | `t = send(x)` / `x = = 1` | `REJECTED line 2: syntax` | Python's parser cannot read the text; the line is the one Python reports. |
| 2 | `unsupported-statement` | `t = send(x)` / `x += 1` | `REJECTED line 2: unsupported-statement` | Augmented assignment is not in the grammar; the same holds for every construct listed in section 2.5 (`for`, `break`, `def`, `while ... else`, `x[i] = e`, `a = b = e`, a docstring, ...). |
| 3 | `token-buffer-clash` | `t = send(x)` / `t = 1` | `REJECTED line 2: token-buffer-clash` | `t` is a token (line 1) and a buffer (line 2); every name has exactly one role (D11, section 3). |
| 4 | `token-twice-in-condition` | `t = send(x)` / `if done(t) or not done(t):` / `    x = 1` | `REJECTED line 2: token-twice-in-condition` | Proposal Section 3: in a real run the NIC may finish `t` between the two reads, so `not done(t) and done(t)` could be true although it is false in every state (section 6.2). |
| 5 | `send-wait-in-expression` | `t = send(x)` / `y = wait(t)` | `REJECTED line 2: send-wait-in-expression` | A send or wait hidden inside an expression or a condition (`y = wait(t)`, `if send(x):`, `y = f(send(x))`) would be lost if the statement were read as a write or the condition as `maybe()`: unsound for a send, almost surely a mistake for a wait (D10). |
| 6 | `bare-send` | `send(x)` | `REJECTED line 1: bare-send` | A send without a token could never be waited for; the grammar only has `t = send(x)`. |
| 7 | `malformed-call` | `t = send(x, y)` | `REJECTED line 1: malformed-call` | `send`, `wait` and `done` take exactly one positional plain name and `maybe` takes none; keywords are not allowed (also `wait()`, `done(1)`, `maybe(t)`). |
| 8 | `two-points-on-one-line` | `t = send(x); x = 1` | `REJECTED line 1: two-points-on-one-line` | A run is a list of line numbers, so each action and each test needs its own line (D9); `if maybe(): x = 1` is rejected for the same reason. |
| 9 | `reserved-name` | `done = 1` | `REJECTED line 1: reserved-name` | `send`, `wait`, `done` and `maybe` are reserved (D11); also `t = send(maybe)`, `wait(done)`. |

**Which line.** The line of the offending statement (for a statement that
spans several lines, its first line); for a condition, the line of its `if`,
`elif` or `while`; for `syntax`, the line Python's parser reports (`1` if it
reports none); for `token-buffer-clash`, the line given in section 3. For
some syntax errors (an unclosed bracket, say) different Python versions
report different lines, so tests and examples use syntax errors whose line
is unambiguous, such as row 1 below.

**Several errors.** The checks run in stages, and the first stage that finds
an error decides:

1. `syntax` (Python's parser reads the whole text first);
2. the errors found while lowering, in one walk over the statements in source
   order: `unsupported-statement`, `bare-send`, `malformed-call`,
   `send-wait-in-expression`, `reserved-name`; the first statement that fails
   decides (within one statement, the order of the checks in `lang.py`);
3. `token-buffer-clash` (smallest line as in section 3);
4. `token-twice-in-condition` (the first offending `if`, `elif` or `while`);
5. `two-points-on-one-line` (the smallest line holding two program points).

For example, `t = send(x)` / `t = 1` / `for i in r:` / `    pass` is rejected
with `REJECTED line 3: unsupported-statement`, because lowering (stage 2)
fails before the names are classified (stage 3), although the clash is on
an earlier line. Likewise a syntax error on any line wins over every other
error, because without a syntax tree no other check can run. So the rule is
"first failing stage", not "smallest line"; within stage 2 the walk is in
source order, so there the smallest line wins. Programs with a single error,
such as every row above, are not affected by this rule. This staged rule is
the one the implementation steps of `lang.parse` follow; its docstring must
state the same rule.

**Not rejected.** A condition outside the grammar is read as `maybe()` and
produces a note on stderr (D10); names that are only read are ignored
(D11); `while True: pass`, `if done(t): pass`, comments, blank lines and the
empty file are accepted (the empty program is SAFE, `|S| = 1`).

`tests/test_lang.py` contains at least one parametrized case per row of the
table above.

---

## 12. Decision log D1-D13

"Relation to the proposal" says whether the decision only makes the proposal
precise (refinement), extends it, or deviates from its text.

| # | Decision | Rationale | Relation to the proposal |
|---|---|---|---|
| D1 | Runs print NIC steps (`NIC t`); "shortest" counts program steps and NIC steps. | The proposal says "NIC t is a step". Without NIC steps the run of W would not be a run: `wait(t)` on line 3 is blocked until `NIC t`. | Follows the proposal's text; corrects its W row (`run 1, 2, 3, 4` becomes `run 1, 2, NIC t, 3, 4`, section 13 item 1). |
| D2 | Among the shortest error runs print the lexicographically least step sequence, comparing successors of the same configuration only: program step before NIC step; for one test, true before false; NIC steps by token name (the Universe sorts tokens by name). Realised by BFS: FIFO queue, successors generated in that order, parent fixed at first discovery, error reported as soon as the error edge is generated. | Hand-computed goldens need a unique output. In the prototype other orders changed 23 to 89 of 3000 outputs, and 3 to 39 of them even in the reported rule. Pinned by `hidden_branch`, `nic_order`, `two_nic_steps` (section 9.4). | Refinement: the proposal only says "a shortest run". |
| D3 | The reported rule is the rule broken by the printed run. | A program can break both rules (`shortest_rule_wins`, `tie_rule`). | Refinement. |
| D4 | NIC points: before every action and every test evaluation (if, elif, while, including every loop re-test and the exit test); never after the program has finished; never inside a condition (a condition is evaluated atomically in one state). | Result 2 requires both tools to use the same points. NIC steps after the end leave the verdicts unchanged but broke check (c) of Result 1 in 231 of 3000 prototype programs. Atomic evaluation is exact for errors and verdicts, not for final states (section 6). | Refinement of "before each statement and before each test"; Result 1 is stated for the atomic semantics. |
| D5 | `pass` is skip (KAT 1): no step, no NIC point, never in a run; `lang.py` drops it. | The formal definition (every action and every test is preceded by N*) has no pass action; dropping it in the parser makes a disagreement impossible. Same verdicts under both readings (23000 programs), different runs (128 of 3000). | **Resolves a conflict in the proposal** between "before each statement" and "every action and every test is preceded by N*" (section 6.4, section 13 item 7). |
| D6 | A missing else is the empty block; `elif` is an `If` nested in `orelse`, with its own line and its own NIC point. | Python programmers write both. | Extension: the proposal's grammar only has `if b: s else: s`. |
| D7 | `wait(t)` on a flying token is Blocked: no program successor, but NIC successors exist; the checker treats Blocked as vacuously fine. | The NIC can always finish `t`, so nothing is ever stuck; `pre_N` covers the state after `NIC t`. | Follows "runs that block or never end are not errors". |
| D8 | Generalized Table 3: writing `x` errs iff some token is `fly(x)`; sending with `t` errs iff `t` is `fly` of any buffer; a send from `fin(y)` gives `fly(x)`; wait and done act per token. | Table 3 covers one token and one buffer; R, W and C need more. | Generalization, consistent with the proposal's wording of rule 1 ("a buffer that some token is still flying with") and rule 2. |
| D9 | At most one program point (action or test) per source line. | A run is a list of line numbers; the prototype printed `run 1, 1`. | Deviation (a restriction): rejects one-line forms such as `if c: x = 1` that Python and the proposal's grammar allow. |
| D10 | Conditions outside the grammar (`i < n`, `while 1`, `done(t) == True`) are read as `maybe()` with a note on stderr; only the literals True/False are constants; send/wait calls inside any expression or condition, and a bare `send(x)` statement, are rejected. | Reading as `maybe()` is sound. Reading a hidden send as `maybe()` or as a write would drop the send (unsound); a hidden wait is almost surely a mistake. | Follows "any other condition ... is read as maybe()", except a **deliberate deviation**: the proposal would read `if send(x):` as `maybe()` and `x = wait(t)` as a write; we reject both. |
| D11 | Tokens = send targets + wait/done arguments; buffers = write targets + send arguments; names only read on a right-hand side are not classified; a name in both roles is rejected; `send`/`wait`/`done`/`maybe` are reserved; `B` holds every buffer name. | One role per name; `\|S\| = (1 + 2\|B\|) ** \|T\|`. | Refinement of "a name cannot be both a token and a buffer"; reserved names are an addition. |
| D12 | In default mode stdout is exactly one line: `SAFE`, `UNSAFE (rule N), run L1, L2, ...`, `REJECTED line N: <category>` or `INTERNAL ERROR: <text>`. Notes go to stderr. `--trace` output follows the verdict line. ASCII only. With several files each line is prefixed with `<path>: `. | Goldens compare one line; Windows consoles crash on non-ASCII output when stdout is piped. | Deviation in form: upper-case SAFE/UNSAFE instead of the proposal's small caps; the REJECTED and INTERNAL ERROR lines are additions. |
| D13 | Exit codes: 0 SAFE, 1 UNSAFE, 2 rejected input or usage/IO error, 3 internal error (checker/explorer disagreement or any unexpected exception), 4 `--check` mismatch; with several files the maximum. | Exit code 1 always means UNSAFE. | Addition: the proposal defines no exit codes. |

---

## 13. Corrections to the proposal

These changes are made in the final report (`report/`), which numbers them
C1 to C9 (C`n` is item `n` below) and collects them in its own corrections
section. Each has an owner, who writes the corrected text in the section of
the report that contains the original statement.

| # | Correction | Owner |
|---|---|---|
| 1 | **The W run.** In the example table, row W, `run 1, 2, 3, 4` becomes `run 1, 2, NIC t, 3, 4` (the wait on line 3 is blocked until `NIC t`). State the tie-break rule (D2) and the reported rule (D3) next to the table. | GG |
| 2 | **Result 3.** "Each loop needs at most that many rounds" is off by one: at most `\|S\|` strict decreases plus one confirming round, i.e. at most `\|S\| + 1` rounds; nested loops cost about `(\|S\| + 1) ** d` for nesting depth `d`. Define "program points" as actions + tests + 1. | CG |
| 3 | **KAT encoding.** Write `N*` into it: an action is `N*;a`. `maybe()` (and every data condition) is not a predicate on the state, so it cannot be a KAT test; use `b+` and `b-` (section 7.3): `if b: P else: Q = N*;(b+;P + b-;Q)` and `while b: P = (N*;b+;P)*;N*;b-`. Write the ok/er equations of item 6 with `b+` and `b-`. | CG |
| 4 | **Liberal wp.** Say that "wp" is the weakest liberal precondition (partial correctness), strict about errors, and that this is why the loop rule takes the greatest fixpoint (so that no grader expects the least fixpoint). | CG |
| 5 | **wp(D, S).** `wp(wait(t); x = 1, S) = S`, but `wp(D, S) = {idle, fin(x)}`; do not let readers think that `wp(D, S) = S`. | CG |
| 6 | **ok/er for every construct.** The proposal defines them only for sequences. Add `er(P + Q) = er(P) U er(Q)`, `er(P*) = ok(P)*;er(P)`, `er(test) = er(N) = {}` and the rows of section 7.2. | CG |
| 7 | **NIC wording.** "before each statement" becomes "before each action (send, wait, write) and each test", consistent with `pass` = skip (D5). | BK |
| 8 | **Other decisions.** Add to the Syntax/Semantics section: missing else and elif (D6); no NIC step after the end and atomic conditions, with the scope of atomic evaluation (D4, section 6.3); one program point per line (D9); reserved names (D11); the rejection of send/wait inside expressions, a deliberate deviation (D10). | BK |
| 9 | **Output and team.** Print `SAFE`/`UNSAFE` in upper case (D12), and document the changed work allocation (docs/architecture.md section 4: cli.py, test_cli and Result 3 move to CG, test_model to YX, and compare.py gets a reviewer). | YX |
