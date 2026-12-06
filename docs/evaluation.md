# Evaluation guide

Contents:

1. Reproducing everything
2. The 32 examples
3. Random-testing protocol

---

## 1. Reproducing everything

All commands run from the repository root. On Windows write `py` (or `python`); on
macOS/Linux `python3` may be needed instead of `python`. Installation: README, "Quick start".

### 1.1 The one command

```text
python -m pytest
```

| Part | Test file (owner) | What it checks |
|---|---|---|
| Table 3 | tests/test_model.py | the 15 cells of Table 3; the generalized cases of D8; the state-count formula; the size of the NIC closure |
| Parser | tests/test_lang.py | AST and line numbers of every construct; notes for conditions read as maybe(); one case per rejection category; BOM-safe reading |
| Checker | tests/test_checker.py | the worked wp examples; greatest fixpoint; monotonicity in Q; round bound |
| Explorer | tests/test_explorer.py | the runs of the table examples; blocked is not an error; no NIC step after the end; determinism across hash seeds; configuration bound; the BFS run is the least shortest step sequence (exhaustive check on small programs) |
| CLI | tests/test_cli.py | the four output forms; exit codes 0-4; `--check`; directory and pattern expansion; notes on stderr; simulated disagreement; ASCII output; the `--trace` shape on W |
| Goldens | tests/test_examples.py | every `examples/**/*.py` against its `.expected` (32 files), through `cli.check_examples` |
| Agreement | tests/test_compare.py | 2000 random programs with a fixed seed: checks (a), (b), (c) and the Result 3 bounds; only legal programs generated; SAFE share between 30% and 70% |
| Style | tests/test_style.py | docstring sections of docs/spec-style.md; import graph; standard library only in `cereal/`; ASCII |
| Mutants (P2) | tests/test_mutants.py | section 6 |

Target: under one minute; every test passes and none is skipped.

### 1.2 Golden table and lint

```text
python -m cereal.cli examples --check    one row per example; exit 0 = all 32 match, 4 = a mismatch
python -m ruff check .                   lint, exactly as in CI
```

### 1.3 Long runs (not part of the one command)

The 10 x 2000 random programs for the report (section 4):

```bash
# macOS / Linux / Git Bash
for s in 0 1 2 3 4 5 6 7 8 9; do python3 -m cereal.compare --n 2000 --seed "$s"; done
```

```powershell
# PowerShell
foreach ($s in 0..9) { py -m cereal.compare --n 2000 --seed $s }
```

Other runs:

```text
python -m cereal.compare --replay SEED:INDEX         replay one program alone (printed with every failure)
python -m cereal.compare --n 2000 --seed 0 --extra   (P2) also checks (d) and (e) of section 4.2
python -m cereal.compare --n 20000 --seed 2026       optional long run (section 4.3)
python -m cereal.compare --n 2000 --seed 0 --save failures --shrink
                                                     (P2) write and shrink failing programs
python -m pytest tests/test_mutants.py -v            the mutation study (P2, section 6)
```

Keep the raw output of every run and copy its summary into section 4.5. The logs are not read
by any test, so their encoding does not matter (unlike `.expected` files). compare.py exits
with 0 when every check passed, 1 when some check failed and 2 for a bad command line.

### 1.4 Determinism

Outputs must not depend on Python's per-process string hashing or on set iteration order (the
goldens are hand-computed, so the printed run must be unique, D2):

```bash
for h in 0 1 2; do PYTHONHASHSEED=$h python3 -m cereal.cli examples > "hash_$h.txt"; done
cmp hash_0.txt hash_1.txt && cmp hash_0.txt hash_2.txt && echo identical
rm hash_0.txt hash_1.txt hash_2.txt
```

```powershell
$out = foreach ($h in 0, 1, 2) { $env:PYTHONHASHSEED = "$h"; (py -m cereal.cli examples) -join "`n" }
Remove-Item Env:PYTHONHASHSEED
($out[0] -eq $out[1]) -and ($out[0] -eq $out[2])     # must print True
```

tests/test_explorer.py automates this check with subprocesses.

### 1.5 What to record next to every number

| Item | How |
|---|---|
| command line, seed, n | copy them exactly |
| Python version | `python --version` |
| OS | `python -c "import platform; print(platform.platform())"` |
| commit | `git rev-parse --short HEAD` |
| time | wall-clock seconds and the machine (timings only) |
| CI | link to the green CI run of the final commit (Windows and Linux, Python 3.9 and 3.12) |

A program is defined by `(seed, index)` **and** by the generator code: any change to
compare.py's generator changes every program of every seed. Quote seeds together with the
commit.


---

## 2. The 32 examples

Each example is a program `examples/<group>/<name>.py` with its expected output in
`<name>.expected`: one line, exactly as the CLI prints it. The program starts on line 1; the
`# Why:` comment after it does not change the line numbers. The "Expected output" column copies
the `.expected` files exactly; the "Why" column summarises the `# Why:` comment. Appendix A
lists the programs.

The "Pins / catches" column names the decisions (D1-D13) an example pins and the mutants of
section 6.3 whose output it changes. The mutant lists come from a scratch reference run (section
6.3) and must be confirmed by tests/test_mutants.py.

### 3.1 table/ -- the proposal's examples (P0, 11; author BK)

| Example | Expected output | Why | Pins / catches |
|---|---|---|---|
| B | `UNSAFE (rule 1), run 1, 2` | The NIC may not have read x yet when line 2 writes it. | rule 1 in its simplest form (write@fly). Catches M1, V6. |
| H | `UNSAFE (rule 1), run 1, 2` | Writing the same bytes back is still a write; values are ignored (the false alarm accepted in proposal Section 5). | values are abstracted away; `x` on the right-hand side is only read (D11). Catches M1, V6. |
| C | `SAFE` | Two sends may read the same buffer; nothing is written. | two tokens may fly with one buffer; sends alone never break rule 1. |
| D | `SAFE` | wait(t) returns only after the NIC is done with x, so the write is safe. | a blocked wait is not an error (D7); wait@fin; the proposal's worked wp example. Catches V4. |
| E | `UNSAFE (rule 1), run 1, 2` | The bad write comes before the endless loop, so the loop does not hide it. | er versus ok: an error before a run that never ends stays visible. Catches M1, V6. |
| G | `UNSAFE (rule 1), run 1, 2, 5` | When done(t) is false the else branch writes x while the NIC may still read it. | a test with one possible value (done@fly is false); the run follows the else branch. Catches M1, V6. |
| G_safe | `SAFE` | The write happens only when done(t) is true, i.e. when the NIC is done with x. | done@fin and write@fin; the variant promised by the proposal. |
| L1 | `UNSAFE (rule 1), run 1, 2, 3, 1, 2` | The second round writes x while the first send may still be in flight. | the error needs a second loop iteration. Catches V5, M1. |
| L1_safe | `SAFE` | Waiting at the end of each round makes the next write safe. | a SAFE loop: the greatest fixpoint; the variant promised by the proposal. Catches V1, V4, V6. |
| R | `UNSAFE (rule 2), run 1, 2` | Token t is reused while its first send may still be in flight. | rule 2 with another buffer (D8). Catches M6. |
| W | `UNSAFE (rule 1), run 1, 2, NIC t, 3, 4` | Waiting for t does not cover u, which may still read x. The proposal printed `run 1, 2, 3, 4`; wait(t) can only return after `NIC t`. | D1 (NIC steps are printed), D7 (blocked wait), D8 (rule 1 through another token), D2 (a program step before a NIC step); correction 1 of docs/semantics.md section 13. Catches M5, V7, R1, R3, R4. |

### 3.2 extra/ -- examples that pin output rules or catch bugs (P1, 12)

Each extra example catches at least one bug that compare.py cannot see (docs/architecture.md
section 3.4), or pins an output rule that would otherwise be ambiguous.

| Example | Expected output | Why | Pins / catches | Author |
|---|---|---|---|---|
| nic_before_test | `UNSAFE (rule 2), run 1, NIC t, 2, 3, 4` | The NIC can finish t right before the test on line 2; then u is sent twice. | D4: a NIC point before every test. Catches V2, V9 and S1 (the same mistake in both tools). | CG |
| double_nic | `UNSAFE (rule 1), run 1, 2, 3, NIC t, NIC u, 4, 5, 6` | Both sends must finish between the tests on lines 3 and 4 (two NIC steps in one gap). | the closure in pre_N. Catches V3 (the only golden that does; random testing almost never finds it), M4, V2, V9, S1, R3. | CG |
| done_idle | `SAFE` | done(t) is true when t is idle (never sent), so the else branch cannot run. | Table 3 cell done@idle; t is a token although it is never sent (D11). Catches M2 (the only golden that does), V4. | CG |
| wait_idle | `UNSAFE (rule 1), run 1, 2, 3` | wait(t) on an idle token does nothing, so the bad write is reached. | Table 3 cell wait@idle. Catches M3 (the only golden that does). | CG |
| poll_then_reuse | `SAFE` | After the loop t is fin(x); sending again with t is allowed (send@fin) and x is no longer in flight. | Table 3 cell send@fin; writing x while t is fly(y) is fine (D8). Catches M4, V1. | CG |
| two_nic_steps | `UNSAFE (rule 1), run 1, 2, NIC t, NIC u, 3, 4, 5, 6` | The printed run is the least step sequence, not "NIC steps as late as possible". | D2: "as late as possible" would print `run 1, 2, NIC u, 3, NIC t, 4, 5, 6`. Catches R1 (prints `run 1, NIC t, 2, NIC u, 3, 4, 5, 6`), R3, V7. | GG |
| hidden_branch | `UNSAFE (rule 1), run 1, 2, 3, NIC t, 4, 5` | The true branch of line 3 wins, although the run 1, 2, 3, 7, 8, 9 has smaller printed line numbers. | D2 compares step sequences (true before false), not printed line lists. Catches R2 (prints `run 1, 2, 3, 7, 8, 9`), R1, R3, M5. | GG |
| nic_order | `UNSAFE (rule 1), run 1, 2, NIC t, 3, NIC u, 4, 5, 6` | NIC steps are ordered by token name (t before u), not by first appearance. | D2 token order: by first appearance the run would read `run 1, 2, NIC u, NIC t, 3, 4, 5, 6`. Catches S3 (the only golden that does), R1, R3, M5, V7. | GG |
| tie_rule | `UNSAFE (rule 1), run 1, 2, 3` | Both branches break a rule after 3 steps; the true branch comes first, so rule 1 is reported. | D2 and D3: false-first would report `UNSAFE (rule 2), run 1, 2, 5`. Catches R2. | GG |
| shortest_rule_wins | `UNSAFE (rule 2), run 1, 2, 3, 2, 3` | A rule-1 run exists (1, 2, 3, NIC t, 2, 4), but the rule-2 run is shorter; the reported rule is the rule of the printed run. | D3; D1 (if NIC steps were free, the two runs would have equal length). Catches V5, R4. | GG |
| double_buffer_safe | `SAFE` | Each buffer is written only after waiting for the send that reads it. | realistic double buffering with two tokens in an endless loop (slides); greatest fixpoint. Catches V1, V4. | GG |
| double_buffer_bug | `UNSAFE (rule 1), run 1, 2, 3, 4, NIC u, 5, 6` | The loop waits for the wrong token (u instead of t) before writing x. | a realistic bug for the slides and the demo; the blocked wait needs `NIC u` (D7). Catches V7, M1. | GG |

### 3.3 coverage/ -- syntax coverage (P2, 9)

| Example | Expected output | Why | Covers / catches |
|---|---|---|---|
| poll_then_write | `SAFE` | The loop exits only when done(t) is true, so x is no longer in flight. | the polling loop `while not done(t): pass`; the exit test; write@fin. Catches V1. |
| unreachable_after_loop | `SAFE` | The loop never ends, so the write on line 4 is unreachable (greatest fixpoint); compare with E. | non-termination is not an error; the greatest fixpoint. Catches V1. |
| rule2_loop | `UNSAFE (rule 2), run 1, 2, 1, 2` | The second iteration sends with t while the first send may be in flight. | rule 2 inside a loop. Catches V5. |
| if_without_else | `UNSAFE (rule 1), run 1, 2, 4` | A missing else is an empty block; when maybe() is false nothing waits before the write. | D6: a missing else. Catches V8. |
| elif_chain | `UNSAFE (rule 1), run 1, 2, 4, 8` | The elif test has its own line (4); when both tests are false the else branch writes x. | D6: an elif is a nested If with its own line and its own NIC point. Catches V8. |
| or_condition | `UNSAFE (rule 1), run 1, 2, NIC u, 3, 4` | The or is true as soon as u is done, while t may still read x. | `or`; a condition evaluated atomically after a NIC step (D4). Catches V2, V9, S1. |
| data_false_alarm | `UNSAFE (rule 1), run 1, 2, 6, 7` | The same data condition is read as two independent maybe() tests (the proposal Section 5 false alarm); notes for lines 2 and 6 go to stderr. | D10: conditions read as maybe() with notes, each occurrence independent; D5: the `else: pass` on line 5 is on the printed path and is not a step (with pass as a step the run would read `1, 2, 5, 6, 7`). Catches V8. |
| server_loop_safe | `SAFE` | Each reply buffer is written only after the previous send was waited for. | a `while True` server loop with send, wait and write. Catches V1, V4. |
| empty | `SAFE` | (An empty file; it has no comment.) | zero tokens, so \|S\| = 1; the empty program. |

### 3.4 Cross-index

Which examples pin each decision (docs/semantics.md section 12):

| Decision | Examples |
|---|---|
| D1 NIC steps are printed and counted | W, two_nic_steps, nic_order, shortest_rule_wins |
| D2 tie-break on step sequences | W and two_nic_steps (a program step before a NIC step), hidden_branch and tie_rule (true before false), nic_order (token names), two_nic_steps (the least sequence, not "NIC steps as late as possible") |
| D3 rule of the printed run | tie_rule, shortest_rule_wins |
| D4 NIC points | before tests: nic_before_test, double_nic, or_condition; before actions: W, two_nic_steps, nic_order, double_buffer_bug (a NIC step right before a blocked wait). "Never after the end" changes no verdict, so no golden can pin it; compare check (c) and tests/test_explorer.py do |
| D5 pass is skip | data_false_alarm (an `else: pass` on the printed path); pass is also parsed in E, G, G_safe, done_idle, poll_then_reuse, poll_then_write, unreachable_after_loop |
| D6 missing else, elif | if_without_else, elif_chain |
| D7 blocked wait | D, W, two_nic_steps, nic_order, hidden_branch, double_buffer_bug |
| D8 generalized Table 3 | W, hidden_branch and nic_order (rule 1 through another token), R (rule 2 with another buffer), poll_then_reuse and double_nic (a send from fin), C (two tokens fly with one buffer) |
| D9 one program point per line | no golden (every example is legal); tests/test_lang.py |
| D10 other conditions | data_false_alarm |
| D11 names | done_idle (t is a token although it is never sent), H (x read on the right-hand side) |
| D12 output format | all 32 |
| D13 exit codes | no golden; tests/test_cli.py |

Which examples exercise each cell of Table 3 (cross-check for tests/test_model.py):

| Cell | Examples |
|---|---|
| send@idle | every example with a send |
| send@fly (rule 2) | R, rule2_loop, nic_before_test, shortest_rule_wins |
| send@fin | poll_then_reuse, double_nic |
| wait@idle | wait_idle |
| wait@fly (blocked) | D, W, two_nic_steps, nic_order, hidden_branch, double_buffer_bug |
| wait@fin | D, W, two_nic_steps, nic_order, hidden_branch, double_buffer_bug |
| write@idle | D, L1 (first round), server_loop_safe |
| write@fly (rule 1) | B, H, E, G, L1, W and every other rule-1 example |
| write@fin | G_safe, poll_then_write |
| write x while a token is fly(y) (no error, D8) | poll_then_reuse, double_buffer_safe, double_buffer_bug |
| done@idle | done_idle |
| done@fly | G, poll_then_write, nic_before_test, double_nic |
| done@fin | G_safe, poll_then_write, poll_then_reuse, or_condition |
| NIC step | W, two_nic_steps, nic_order, hidden_branch, nic_before_test, double_nic, or_condition, double_buffer_bug |

---

## 3. Random-testing protocol

compare.py generates random programs and checks the two tools against each
other.
