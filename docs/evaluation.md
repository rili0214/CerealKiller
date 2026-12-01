# Evaluation guide

Owner: YX. Reviewer: GG (author of compare.py and tests/test_mutants.py). Status:
**skeleton**. The structure, the protocols and the expected outputs are final; every measured
number is TBD until the team's own code produces it.

This is the evaluation guide promised in proposal Section 4 ("README and evaluation guide").
For every claim of the proposal it names the evidence, the command that reproduces it and the
status. It also lists the 32 examples, the protocols for random testing, for the Result 3
measurements and for the optional mutation study, and it records how the expected outputs were
produced and how the team must re-derive them. The report's evaluation section
(`report/sections/11-evaluation.tex`) is written from this guide: its question Q1 (the
examples) uses sections 3 and 7, Q2 (agreement) section 4, Q3 (bounds) section 5, and the
optional Q4 (guards) section 6.

> **Spoiler warning.** Section 3, appendix A and docs/demo.md show the expected outputs of the
> examples. Whoever does the blind re-derivation of section 7 must finish it before reading
> them.

**Rule for numbers.** Every number in this guide must come from the team's code. Next to each
number record the command, the seed and n (if any), the Python version, the OS and the commit
(section 1.5). Until then a number is marked

- **TBD (regenerate with the team compare.py; record command, seed, Python version)** when it
  comes from `python -m cereal.compare`, and
- **TBD (regenerate with the team code; record command, Python version, commit)** when it
  comes from pytest, the CLI or a timing.

In large tables a bare "TBD" cell stands for the phrase named just above the table. Numbers
from the throwaway prototype appear only in boxes labelled **Prototype reference** (sections
4.7, 5.4 and 6.4): they are targets to compare against, not evidence, and they must never be
copied into the report or the slides. The prototype is not part of this repository and differs
in details (it keeps Pass nodes, orders tokens by first appearance and uses another random
generator).

Contents:

1. Reproducing everything
2. Claims, evidence and status
3. The 32 examples
4. Random-testing protocol
5. Result 3 measurements
6. Mutation study (optional, P2)
7. Provenance of the expected outputs and blind re-derivation
8. Known limitations of the evaluation
9. Appendix A: program listings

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
| Table 3 | tests/test_model.py (YX) | the 15 cells of Table 3; the generalized cases of D8; the state-count formula; the size of the NIC closure |
| Parser | tests/test_lang.py (BK) | AST and line numbers of every construct; notes for conditions read as maybe(); one case per rejection category; BOM-safe reading |
| Checker | tests/test_checker.py (CG) | the worked wp examples; greatest fixpoint; monotonicity in Q; round bound |
| Explorer | tests/test_explorer.py (GG) | the runs of the table examples; blocked is not an error; no NIC step after the end; determinism across hash seeds; configuration bound; the BFS run is the least shortest step sequence (exhaustive check on small programs) |
| CLI | tests/test_cli.py (CG) | the four output forms; exit codes 0-4; `--check`; directory and pattern expansion; notes on stderr; simulated disagreement; ASCII output; the `--trace` shape on W |
| Goldens | tests/test_examples.py (YX) | every `examples/**/*.py` against its `.expected` (32 files), through `cli.check_examples` |
| Agreement | tests/test_compare.py (GG) | 2000 random programs with a fixed seed: checks (a), (b), (c) and the Result 3 bounds; only legal programs generated; SAFE share between 30% and 70% |
| Style | tests/test_style.py (YX) | docstring sections of docs/spec-style.md; import graph; standard library only in `cereal/`; ASCII |
| Mutants (P2) | tests/test_mutants.py (GG) | section 6 |

Target: under one minute; every test passes and none is skipped. Status: TBD (regenerate with
the team code; record command, Python version, commit): the pytest summary line and the time.
While the skeleton is unimplemented every test is skipped, and `python -m pytest -rs` lists
them with their owners.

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

### 1.6 Code size (for the report's table of modules)

Total lines and code lines (not blank, not a comment, not inside a docstring) of every module
and test file; the same one-liner works in PowerShell and in bash:

```text
python -c "import ast, pathlib; F = sorted(pathlib.Path('cereal').glob('*.py')) + sorted(pathlib.Path('tests').glob('*.py')); D = lambda t: {i for n in ast.walk(t) if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef)) and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant) and isinstance(n.body[0].value.value, str) for i in range(n.body[0].lineno, n.body[0].end_lineno + 1)}; [print('%6d lines %6d code  %s' % (len(L), sum(1 for i, s in enumerate(L, 1) if s.strip() and not s.lstrip().startswith('#') and i not in d), p.as_posix())) for p in F for L, d in [(p.read_text(encoding='utf-8').splitlines(), D(ast.parse(p.read_text(encoding='utf-8'))))]]"
```

Status: TBD (regenerate with the team code; record command, Python version, commit), at the
final commit.

### 1.7 Where the numbers go

| Numbers | Section of this guide | Report |
|---|---|---|
| goldens matching and re-derived blind | 2 (rows 1-2), 7.4 | Q1, table of goldens |
| agreement on 10 x 2000 programs, coverage | 4.5 | Q2, table of random programs |
| Result 3 on the examples and on random programs | 5.3, 5.4 | Q3, table of bounds |
| mutation study (only if tests/test_mutants.py exists and passes) | 6 | Q4 (switched off by default) |
| pytest summary, timings, CI link, code size | 1.1, 1.5, 1.6 | setup paragraph; implementation section |

---

## 2. Claims, evidence and status

Every promise of the proposal, with its evidence. "Status / number" is filled in at D9-D11
(docs/architecture.md section 5). Decisions D1-D13 are in docs/semantics.md section 12; the
corrections to the proposal are items 1-9 of docs/semantics.md section 13 (C1-C9 in the
report).

| # | Claim (source in the proposal) | Evidence | Command | Status / number |
|---|---|---|---|---|
| 1 | "Every example is an executable file with its expected output, worked out by hand, and one command runs them all" (Section 3, Evaluation). | 32 programs with hand-computed `.expected` files (section 3); tests/test_examples.py through `cli.check_examples`; the blind re-derivation record (section 7.4). | `python -m pytest tests/test_examples.py`; `python -m cereal.cli examples --check` | TBD (regenerate with the team code; record command, Python version, commit): outputs matching, of 32; outputs re-derived blind, of 32. |
| 2 | The examples table of Section 1 (B, H, C, D, E, G, L1, R, W) gives the stated outputs, with W corrected to `run 1, 2, NIC t, 3, 4`; the variants promised in its "Why" column (the write in the if branch; `wait(t)` at the end of the loop) are SAFE. | examples/table/ (11 programs, section 3.1); correction 1 of docs/semantics.md section 13. | `python -m cereal.cli examples/table --check` | TBD (regenerate with the team code; record command, Python version, commit): outputs matching, of 11. |
| 3 | The output is SAFE if no run, under any timing of the NIC, breaks rule 1 or rule 2; otherwise UNSAFE with the broken rule and a shortest run that breaks it; a run is a list of line numbers and `NIC t` is a step (Section 1, Problem). | Results 1 and 2 (rows 10 and 11); decisions D1-D3; the goldens; tests/test_explorer.py (exhaustive check that BFS prints the least shortest error run on small programs). | `python -m pytest tests/test_explorer.py tests/test_examples.py` | TBD (regenerate with the team code; record command, Python version, commit): pytest summary line. |
| 4 | "A failure comes with one concrete run to follow by hand" (Section 1, Benefit). | `--trace` prints every step with its line, its statement and the state after it (docs/semantics.md section 10.3); tests/test_cli.py checks the shape on W; the demo (docs/demo.md). | `python -m cereal.cli examples/table/W.py --trace` | TBD (regenerate with the team code; record command, Python version, commit). |
| 5 | A static check that runs before deployment and costs nothing at run time (Section 1, Benefit). | By construction: lang.py only parses the program text with Python's `ast`; no part of the tool runs or changes the checked program. | code review of lang.py | By construction; no number. |
| 6 | "A run that goes wrong must stay visible even if the program never terminates afterwards (example E)"; runs that block or never end are not errors (Sections 1 and 3, Checker). | Goldens E (UNSAFE) and unreachable_after_loop (SAFE); D, W and double_buffer_bug (blocked waits); tests/test_checker.py: `wp(while True: pass, Q) = S`. | `python -m pytest tests/test_examples.py tests/test_checker.py` | TBD (regenerate with the team code; record command, Python version, commit). |
| 7 | The language of Section 3 ("Syntax"), parsed by Python's own parser: every other condition is read as maybe(); a name cannot be both a token and a buffer; a condition uses each token at most once; loops with all the syntax (Section 6). Plus our decisions D5, D6, D9, D10, D11. | tests/test_lang.py: every construct and one parametrized case per rejection category of docs/semantics.md section 11 (9 categories); goldens data_false_alarm (notes), if_without_else, elif_chain and the rest of coverage/; the construct coverage of compare.py (section 4.5). | `python -m pytest tests/test_lang.py` | TBD (regenerate with the team code; record command, Python version, commit). |
| 8 | "The two tools share model.py, so a bug there could fool both. The hand-made outputs and unit tests of model.py against Table 3 guard against that" (Section 3, Semantics and Evaluation). | tests/test_model.py, written by YX and not by model.py's author: the 15 cells, the generalized cases of D8, the state count, the closure size; the goldens that pin Table 3 cells (section 3.4); mutants M1-M6 (section 6). | `python -m pytest tests/test_model.py` | TBD (regenerate with the team code; record command, Python version, commit): test cases, all passing. |
| 9 | The worked examples of Section 3 ("Checker"): `wp(x = 1, S) = {idle, fin(x)}`; `wp(B, S) = {}`; `wp(wait(t); x = 1, S) = S`. Also `wp(D, S) = {idle, fin(x)}`, not S (correction 5). | tests/test_checker.py; optionally `--wp` (P2) on B and D. | `python -m pytest tests/test_checker.py`; `python -m cereal.cli examples/table/D.py --wp` | TBD (regenerate with the team code; record command, Python version, commit). |
| 10 | Result 1 (Section 3): s in wp(P, Q) iff no run of P from s goes wrong and every finished run ends in Q; the checker "decides both rules exactly for this model, loops included" (Section 2). Stated for the atomic-condition semantics (D4, docs/semantics.md section 6.3). | Proof in the report (CG); compare checks (b) and (c) (section 4); tests/test_checker.py (greatest fixpoint, monotonicity). | section 1.3 (10 seeds x 2000) | TBD (regenerate with the team compare.py; record command, seed, Python version): programs checked; mismatches in (b) and (c), target 0. Proof: TBD. |
| 11 | Result 2 (Section 3): the checker answers SAFE iff the explorer finds no error. | Proof in the report (GG); compare checks (a) and (b); the CLI's own agreement check on every run (row 16); optional check (e). | section 1.3 | TBD (regenerate with the team compare.py; record command, seed, Python version): programs checked; mismatches in (a), target 0. Proof: TBD. |
| 12 | "Result 2 holds only if both semantics let the NIC act at exactly the same points" (Section 3). | One decision, D4 (docs/semantics.md section 6), followed by both tools; compare (b) and (c) for a deviation in one tool (mutants V2, V7, V9, V10); goldens nic_before_test, double_nic and or_condition for a deviation shared by both tools (mutant S1). | section 1.3; `python -m pytest tests/test_examples.py` | TBD (regenerate with the team compare.py; record command, seed, Python version). |
| 13 | Result 3 (Section 3): both tools terminate; there are `(1 + 2\|B\|) ** \|T\|` states; each loop needs at most `\|S\| + 1` rounds (corrected from `\|S\|`, correction 2); the explorer visits at most (program points) x `\|S\|` configurations. | Proof in the report (CG); compare's bounds check on every program; tests/test_model.py (state count), tests/test_checker.py (rounds), tests/test_explorer.py (configurations); section 5. | section 1.3; `python -m cereal.cli examples --stats` (P2) | TBD (regenerate with the team compare.py; record command, seed, Python version): max of rounds - (\|S\| + 1); loops that need exactly \|S\| + 1 rounds; max of configurations / bound. Proof: TBD. |
| 14 | The explorer: "breadth-first search can terminate, and the first error it finds gives a run with the fewest steps" (Section 3, Explorer). The printed run is the least step sequence (D2) and the reported rule is its rule (D3). | tests/test_explorer.py (configuration bound; exhaustive least-run check); goldens W, two_nic_steps, hidden_branch, nic_order, tie_rule, shortest_rule_wins; optional compare check (d). | `python -m pytest tests/test_explorer.py` | TBD (regenerate with the team code; record command, Python version, commit). |
| 15 | The checker and the explorer agree on "thousands of random programs" (Sections 1-3). | compare.py check (a) on 10 seeds x 2000 programs (section 4); tests/test_compare.py (2000 programs, fixed seed) inside the one command. | section 1.3 | TBD (regenerate with the team compare.py; record command, seed, Python version): programs checked (20000), mismatches (target 0), SAFE share. |
| 16 | "The printed run always comes from the explorer, since the checker only answers yes or no"; "the two must always agree, and we test that" (Sections 1 and 3). | `cli.analyze` gives one Universe to both tools and raises `Disagreement` (printed as `INTERNAL ERROR`, exit code 3) on every run where they disagree; tests/test_cli.py simulates a disagreement. | `python -m pytest tests/test_cli.py` | TBD (regenerate with the team code; record command, Python version, commit). |
| 17 | The software of Section 3 ("Software") and Figure 1: one module per box; frozen dataclasses with line numbers; one status per token in a tuple; wp over frozensets of states; BFS with parent links; random programs in compare.py; the checker and the explorer share only lang.py and model.py. | Module docstrings; tests/test_style.py (import graph of docs/architecture.md section 3.1, standard library only); code review. | `python -m pytest tests/test_style.py` | TBD (regenerate with the team code; record command, Python version, commit). |
| 18 | "Everyone writes the docstrings for their own code"; style checks (Section 4). | tests/test_style.py (the docstring sections of docs/spec-style.md, ASCII); ruff. | `python -m pytest tests/test_style.py`; `python -m ruff check .` | TBD (regenerate with the team code; record command, Python version, commit). |
| 19 | Everyone "reviews one other module" (Section 4). | Approved pull requests: model.py by CG, checker.py by GG, explorer.py by BK, compare.py and lang.py by YX; docs/semantics.md by CG and GG. | pull request links | TBD: links. |
| 20 | One command runs everything, on Windows and on Linux (Section 3, Evaluation; our CI). | CI matrix: windows-latest and ubuntu-latest, Python 3.9 and 3.12: ruff, pytest and the golden table. | GitHub Actions | TBD: link to the green run of the final commit. |
| 21 | The outputs are deterministic (needed for hand-computed goldens; D2). | tests/test_explorer.py (subprocesses with different `PYTHONHASHSEED`); section 1.4. | section 1.4 | TBD (regenerate with the team code; record command, Python version, commit). |
| 22 | Known false alarms are reported, as Section 5 says: written values are ignored (H), and a data condition tested twice is read as two independent maybe() tests (data_false_alarm). | Goldens H and data_false_alarm. | `python -m cereal.cli examples/table/H.py examples/coverage/data_false_alarm.py` | TBD (regenerate with the team code; record command, Python version, commit). |
| 23 | (Optional, P2.) Each class of bug is caught by the guard designed for it, including the classes compare.py cannot see (docs/architecture.md section 3.4). | tests/test_mutants.py; section 6. | `python -m pytest tests/test_mutants.py -v` | TBD (regenerate with the team code; record command, Python version, commit). Leave this row out of the report if test_mutants.py is not written. |

---

## 3. The 32 examples

> **Spoiler warning.** This section lists the expected outputs. Do the blind re-derivation of
> section 7 first.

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

## 4. Random-testing protocol

compare.py (GG, reviewer YX) generates random programs and checks the two tools against each
other. The design is in docs/architecture.md sections 6.1 and 7.4; the contract is the module
docstring of `cereal/compare.py`.

### 4.1 The generator

- `compare.gen_source(rng, cfg)` writes program **text**, which `lang.parse` then parses: the
  line numbers are real and the parser is exercised too. Every generated program must be
  accepted (a rejection is reported as a `parse` mismatch).
- Program i of a run with seed s uses its own `random.Random(s * 1000003 + i)`
  (`compare.program_rng`). Every program can be replayed alone (`--replay s:i`), and the
  programs of a run do not depend on each other.
- `GenConfig` (the defaults of the skeleton; record the final values with the commit):

  | Field | Default | Meaning |
  |---|---|---|
  | `tokens`, `buffers` | `("t", "u")`, `("x", "y")` | name pools; a program uses the first k tokens and the first m buffers, k and m uniform in 1..2 |
  | `max_depth` | 3 | maximum nesting of if/while |
  | `max_block` | 4 | maximum statements in a nested block |
  | `max_top` | 5 | maximum top-level statements |
  | `p_guard` | 0.5 | probability that a send is followed by a guard for its token: `wait(t)` or `while not done(t): pass` (one half each) |
  | `p_if`, `p_while` | 0.25, 0.2 | probability that a statement (below `max_depth`) is an if or a while |
  | `p_data_cond` | 0.1 | probability that a condition or sub-condition is a data condition (`i < n`, `flag`, `len(q) > 0`), read as maybe() with a note (D10) |
  | `n_random_q` | 4 | random postconditions Q per program for check (c), with densities 0.25, 0.5, 0.75, 0.9 |

- The token and buffer pools are disjoint, so names never clash. Each condition tests each
  token at most once (the generator passes down the tokens still available; an elif is a new
  condition). Every line holds at most one program point (D9), and send and wait never occur
  inside an expression (D10).
- Simple statements are weighted write 3, send 4, wait 1, pass 0.5 (`compare.ACTION_WEIGHTS`;
  a send is often followed by its guard as well); an if gets one or two elif branches with
  probability 0.25 and an else with probability 0.5; loop conditions are `not done(t)`,
  `maybe()`, `True`, `done(t)` or any condition.
- The guards exist so that roughly half of the programs are SAFE. Without them almost every
  program would be UNSAFE, and agreement would say little. If the SAFE share leaves the range
  30% to 70%, GG tunes the weights of `compare.ACTION_WEIGHTS` (not the `GenConfig` defaults,
  see the hints of `compare.gen_source`); any change changes every program of every seed
  (section 1.5).

### 4.2 The checks for each program

Both tools receive the same Universe u.

| Check | Name in compare.py | Property | Proves |
|---|---|---|---|
| (a) | `a` | s0 in wp(P, S) iff the explorer finds no error from s0 | Result 2 |
| (b) | `b` | for every state s in S: s in wp(P, S) iff the explorer finds no error from s | Result 1 with Q = S |
| (c) | `c` | for `n_random_q` random Q subset of S and every s in S: s in wp(P, Q) iff the explorer finds no error from s and every final state of `explore(..., start=s, full=True)` is in Q | Result 1 in full (atomic conditions, D4) |
| bounds | `bounds` | `state_count() == len(all_states()) == (1 + 2\|B\|) ** \|T\|`; every loop fixpoint takes at most \|S\| strict decreases and at most \|S\| + 1 rounds; a full exploration from s0 visits at most `program_points(P) * \|S\|` configurations and at most `program_points(P)` continuations | Result 3 |
| parse | `parse` | the generated program is accepted by `lang.parse` | the generator follows docs/semantics.md sections 2 and 3 |
| crash | `crash` | no tool raises an unexpected exception | robustness |
| (d), P2 | `replay` | the printed run replays through model.py to the reported error, and its length equals an independently computed shortest error distance | the printed run is real and shortest (D1) |
| (e), P2 | `invariant` | for every reachable configuration (k, s): s in wp_seq(k, S) iff no error is reachable from (k, s) | the invariant of the proof of Result 2 |

Why (a) alone is not enough: some single-tool bugs change the answer only for start states
other than s0 (found by (b)), or only the set of final states (found by (c)). Section 6.4 gives
the prototype numbers. Three classes of bugs are invisible to every check (docs/architecture.md
section 3.4); sections 3 and 6 show which guards catch them instead.

### 4.3 The runs

| Run | Programs | Seeds | Where | Purpose |
|---|---|---|---|---|
| One command | 2000 | the fixed seed of tests/test_compare.py (0 recommended: the compare.py default, so that the one command, the demo and seed 0 of the report check the same programs) | tests/test_compare.py | regression check on every commit and in CI |
| Report | 10 x 2000 = 20000 | 0, 1, ..., 9 | section 1.3 | the numbers of the report (section 4.5) |
| Demo | 2000 | 0 | docs/demo.md | the live demo |
| Optional long run | 20000 | one new seed, for example 2026 | `--n 20000 --seed 2026` | extra confidence; comparison with the prototype reference (section 4.7) |
| Optional P2 run | 2000 | 0 | `--extra` | checks (d) and (e) |

### 4.4 Acceptance

- 0 mismatches in (a), (b) and (c), for every seed. Any mismatch is a bug: in one of the tools,
  in the generator, or in the specification.
- 0 violations of the Result 3 bounds (`bounds`), 0 generated programs rejected by `lang.parse`
  (`parse`) and 0 crashes (`crash`).
- A SAFE share between 30% and 70% for every seed (tests/test_compare.py asserts it), so that
  agreement is not trivial.
- The one command stays under about one minute.
- With `--extra` (P2): also 0 mismatches in (d) and (e).

### 4.5 What to report

In the tables of this section, TBD means: TBD (regenerate with the team compare.py; record
command, seed, Python version). The numbers come from the summary that compare.py prints
(`compare.format_summary`: programs and time; verdicts with shares; coverage; the Result 3
maxima; mismatches per check).

| Seed | n | SAFE | UNSAFE rule 1 | UNSAFE rule 2 | (a) | (b) | (c) | bounds | parse | crash | max \|S\| | max configs | max rounds | seconds |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 2000 | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| 1 | 2000 | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| 2 | 2000 | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| 3 | 2000 | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| 4 | 2000 | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| 5 | 2000 | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| 6 | 2000 | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| 7 | 2000 | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| 8 | 2000 | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| 9 | 2000 | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |
| all | 20000 | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD | TBD |

Coverage and context, over all 20000 programs:

| Item | Value |
|---|---|
| programs containing each construct of `compare.CONSTRUCTS`: write, send, wait, pass, if, else, elif, if-no-else, while, while-true, True, False, done, maybe(), data, not, and, or (a 0 is a coverage hole) | TBD |
| distribution of (\|T\|, \|B\|) after parsing; programs with \|T\| = 0 (only writes and pass) are trivially SAFE | TBD |
| SAFE share without the trivial programs (report it next to the overall share, so that the share is not inflated) | TBD |
| maximum nesting depth of loops | TBD |
| shortest error run length: minimum, median, maximum | TBD |
| start states checked by (b); (Q, state) pairs checked by (c) | TBD |
| fraction of start states that are in wp(P, S) | TBD |

Record the Python version, the OS and the commit once for the whole table (section 1.5).

### 4.6 When a check fails

1. Note the `seed:index` and the source that compare.py prints, and replay the program alone
   with `python -m cereal.compare --replay seed:index`.
2. Shrink it by hand (or with `--shrink`, P2) to a minimal program that still fails; `--save
   failures` writes it to `failures/` (ignored by git) as UTF-8 with LF line endings.
3. Decide which side is wrong, using docs/semantics.md and the proofs. A wrong decision in the
   specification goes back through the semantics review (README, "Development workflow").
4. Add the minimal program as a regression test: a unit test, or a new example whose
   `.expected` is derived by hand and reviewed.
5. Fix the bug and re-run all seeds.
6. Describe the incident in the report: it is evidence that the method works.

### 4.7 Prototype reference (not evidence)

> **Prototype reference** (docs/architecture.md section 9; regenerate everything with the team
> compare.py). 23000 random programs (seed 521 x 3000 and seed 2026 x 20000): 0 disagreements
> in (a), (b) and (c), and also in the replay of the printed run and its shortest length. 63%
> of the programs were SAFE. 3000 programs took about 3 seconds. The prototype's generator had
> different parameters, so none of these numbers carries over.

Known blind spot of the generator: the checker bug "pre_N follows only one NIC step" (mutant V3)
is almost never visible on random programs (section 6.4), because it needs two tests in a row
on two flying tokens. The golden double_nic is its real guard. GG may make the generator
produce nested tests on two flying tokens more often.

---

## 5. Result 3 measurements

### 5.1 What Result 3 claims (corrected)

- |S| = (1 + 2|B|) ** |T| for |T| tokens and |B| buffers.
- The fixpoint iteration of a while loop shrinks X strictly at most |S| times, so a loop needs
  at most **|S| + 1 rounds**: the last round only confirms the fixpoint. The proposal said "at
  most that many rounds" (|S|); the correction is item 2 of docs/semantics.md section 13. The
  bound is reached: with |S| = 1 and Q = {}, `while maybe(): pass` needs 2 rounds.
- The explorer visits at most program_points(P) x |S| configurations, where program_points(P)
  = number of actions + number of tests + 1 (the end of the program); a full exploration has at
  most program_points(P) continuations.
- Nested loops recompute the inner fixpoint in every round of the outer loop, so without
  memoization the inner rounds are bounded by about (|S| + 1) ** depth.
- The checker raises `InvariantViolation` if an iterate grows or a loop needs more than
  |S| + 1 rounds (not an `assert`, which `python -O` removes).

### 5.2 What to measure

| Quantity | Source | Must satisfy |
|---|---|---|
| \|S\| | `Universe.state_count()` and `len(Universe.all_states())` | both equal (1 + 2\|B\|) ** \|T\| |
| rounds and strict decreases of each loop fixpoint (Q = S) | `CheckerStats.loop_rounds` (entries: while line, rounds, strict decreases, \|S\|) | rounds <= \|S\| + 1; strict decreases <= \|S\| |
| configurations and continuations | `Exploration.n_configs` and `Exploration.n_conts` of a full exploration from s0 (`full=True`) | n_configs <= program_points(P) x \|S\|; n_conts <= program_points(P) |
| time | wall clock | (no bound; report it) |

### 5.3 The examples

The columns T, B, \|S\|, Points and Bound follow from the formulas and the name rules (D11);
they were computed from the program text and must be confirmed with the tool (`--stats`, P2, or
a short script). Configs and rounds are measurements: TBD means TBD (regenerate with the team
code; record command, Python version, commit). The configurations of an UNSAFE program are
counted in a full exploration (`full=True`), not in the search that stops at the first error.
"-" means the program has no loop.

| Example | T | B | \|S\| | Points | Bound (Points x \|S\|) | Configs from s0 | Max rounds (bound \|S\| + 1) |
|---|---|---|---|---|---|---|---|
| B | t | x | 3 | 3 | 9 | TBD | - |
| H | t | x | 3 | 4 | 12 | TBD | - |
| C | t, u | x | 9 | 3 | 27 | TBD | - |
| D | t | x | 3 | 4 | 12 | TBD | - |
| E | t | x | 3 | 4 | 12 | TBD | TBD (<= 4) |
| G | t | x | 3 | 4 | 12 | TBD | - |
| G_safe | t | x | 3 | 4 | 12 | TBD | - |
| L1 | t | x | 3 | 4 | 12 | TBD | TBD (<= 4) |
| L1_safe | t | x | 3 | 5 | 15 | TBD | TBD (<= 4) |
| R | t | x, y | 5 | 3 | 15 | TBD | - |
| W | t, u | x | 9 | 5 | 45 | TBD | - |
| nic_before_test | t, u | x, y | 25 | 5 | 125 | TBD | - |
| double_nic | t, u | x, y | 25 | 7 | 175 | TBD | - |
| done_idle | t, u | x | 9 | 5 | 45 | TBD | - |
| wait_idle | t | x | 3 | 4 | 12 | TBD | - |
| poll_then_reuse | t | x, y | 5 | 5 | 25 | TBD | TBD (<= 6) |
| two_nic_steps | t, u | x, y | 25 | 7 | 175 | TBD | - |
| hidden_branch | t, u | x, y | 25 | 9 | 225 | TBD | - |
| nic_order | t, u | x, y | 25 | 7 | 175 | TBD | - |
| tie_rule | t | x, y | 5 | 5 | 25 | TBD | - |
| shortest_rule_wins | t, u | x, y | 25 | 5 | 125 | TBD | TBD (<= 26) |
| double_buffer_safe | t, u | x, y | 25 | 9 | 225 | TBD | TBD (<= 26) |
| double_buffer_bug | t, u | x, y | 25 | 8 | 200 | TBD | TBD (<= 26) |
| poll_then_write | t | x | 3 | 4 | 12 | TBD | TBD (<= 4) |
| unreachable_after_loop | t | x | 3 | 4 | 12 | TBD | TBD (<= 4) |
| rule2_loop | t | x | 3 | 3 | 9 | TBD | TBD (<= 4) |
| if_without_else | t | x | 3 | 5 | 15 | TBD | - |
| elif_chain | t | x | 3 | 8 | 24 | TBD | - |
| or_condition | t, u | x, y | 25 | 5 | 125 | TBD | - |
| data_false_alarm | t | x | 3 | 6 | 18 | TBD | - |
| server_loop_safe | t | x | 3 | 5 | 15 | TBD | TBD (<= 4) |
| empty | - | - | 1 | 1 | 1 | TBD | - |

### 5.4 Random programs

From the report runs of section 4. TBD means: TBD (regenerate with the team compare.py; record
command, seed, Python version).

| Item | Value |
|---|---|
| programs where state_count() != len(all_states()) (must be 0) | TBD |
| max over all loops of rounds - (\|S\| + 1) (must be <= 0) | TBD |
| loops that need exactly \|S\| + 1 rounds (shows that the corrected bound is reached) | TBD |
| max over all programs of n_configs / (program_points x \|S\|) (must be <= 1) | TBD |
| max \|S\|; max nesting depth of loops | TBD |
| seconds per 2000 programs (machine, Python version) | TBD |

> **Prototype reference** (docs/architecture.md section 9): the state-count formula held on
> every program; the number of strict decreases never exceeded |S|, but the number of rounds
> did reach |S| + 1; the number of configurations never exceeded program points x |S|.

---

## 6. Mutation study (optional, P2)

### 6.1 Why

compare.py checks the two tools against each other, so three classes of bugs are invisible to
it (docs/architecture.md section 3.4): (1) bugs in model.py, which both tools share; (2)
conventions that both tools implement in the same wrong way (where the NIC may act, how tokens
are ordered); (3) bugs in which shortest run the explorer prints. The study injects one bug at
a time and records which guard catches it. It shows that every guard of the evaluation earns
its place, and it answers question Q4 of the report.

### 6.2 How (tests/test_mutants.py, GG)

- A mutant is one small patch applied with pytest's `monkeypatch` fixture; no copy of the
  source tree is needed.
- Patch a name **where it is looked up**: if checker.py does
  `from cereal.model import nic_closure`, patching `cereal.model.nic_closure` does not change
  the checker; patch `cereal.checker.nic_closure` (or the method that calls it) instead. A
  model.py mutant must reach both tools, so patch it in every module that imported the name.
- For each mutant run the guards: compare checks (a), (b), (c) with a small n (to keep the one
  command fast), the goldens through `cli.check_examples`, the Table 3 cases of
  tests/test_model.py, and the exhaustive least-run check of tests/test_explorer.py.
- Assert that the expected guard catches the mutant, and, for the three blind classes, that
  compare reports 0 mismatches: that is the point being demonstrated.
- The numbers for the report come from a long run with the seeds of section 4, not from the
  small n inside the one command.

### 6.3 Mutants and the guards expected to catch them

Classes: **V** = a bug in one tool that changes a verdict or the final states (compare should
catch it); **M** = a bug in the shared model.py (class 1 of docs/architecture.md section 3.4);
**S** = a shared misreading, i.e. a convention both tools get wrong together (class 2); **R** =
a run-selection bug in the explorer (class 3). M, S and R are invisible to compare.py. The IDs
are local to this table and are the ones the report uses; they do not clash with the
corrections C1-C9 of the report.

"Goldens that change" lists the examples whose output line changes. For a single-tool bug (V)
the CLI's own agreement check turns the changed verdict into `INTERNAL ERROR`; for M, S and R
the tool prints a wrong but consistent line. These lists were obtained by injecting each mutant
into a scratch reference implementation written from the skeleton's docstrings (not part of
this repository, not evidence); tests/test_mutants.py must confirm them.

| ID | Where | Bug | Class | Guard expected to catch it | Goldens that change |
|---|---|---|---|---|---|
| V1 | checker | least instead of greatest fixpoint for while | V | compare (a); test_checker: `wp(while True: pass, Q) = S`; goldens | L1_safe, poll_then_reuse, double_buffer_safe, poll_then_write, unreachable_after_loop, server_loop_safe |
| V2 | checker | no pre_N before if/while tests | V | compare (a), (b) and (c) (with compare.py's own generator (a) also hits it; tests/test_mutants.py requires all three); goldens | nic_before_test, double_nic, or_condition |
| V3 | checker.Checker.pre_n, or model.nic_closure (only the checker uses it) | pre_N follows one NIC step only (no closure) | V, generator blind spot | golden double_nic (every time); test_model (the closure has 2 ** k states) for the nic_closure variant; compare only rarely | double_nic |
| V4 | checker | a blocked wait counts as an error | V | compare (a); test_checker: `wp(wait(t); x = 1, S) = S`; goldens | D, L1_safe, done_idle, double_buffer_safe, server_loop_safe |
| V5 | checker | the while iteration stops after one round | V | compare (a); goldens | L1, rule2_loop, shortest_rule_wins |
| V6 | checker | sequence composed in the wrong order | V | compare (a); test_checker (worked examples); goldens | 18 goldens, among them B, E, G, H, W, L1_safe |
| V7 | checker | no pre_N before actions | V | compare (a), (b), (c); goldens | W, two_nic_steps, nic_order, double_buffer_bug |
| V8 | checker | maybe() (and data conditions) always true | V | compare (a); goldens | if_without_else, elif_chain, data_false_alarm |
| V9 | explorer | no NIC step before tests | V | compare (a), (b) and (c) (as for V2); goldens | nic_before_test, double_nic, or_condition |
| V10 | explorer | NIC steps also after the program has finished | V (final states only) | compare (c) only; test_explorer (no final state after a NIC step) | none (no verdict changes) |
| M1 | model.action_step | a write of x is allowed while a token is fly(x) | M | test_model (write@fly); test_explorer (successor cases with Table 3 error edges); goldens | every rule-1 example (17 goldens) |
| M2 | model.test_values | done(t) is false at idle | M | test_model (done@idle); golden done_idle (the only one) | done_idle |
| M3 | model.action_step | wait(t) blocks at idle | M | test_model (wait@idle); golden wait_idle (the only one) | wait_idle |
| M4 | model.action_step | a send at fin(x) is an error | M | test_model (send@fin); goldens | poll_then_reuse, double_nic |
| M5 | model.action_step | rule 1 looks only at the first token | M | test_model (write x while u is fly(x)); goldens | W, hidden_branch, nic_order |
| M6 | model.action_step | rule 2 only when t is fly of the same buffer | M | test_model (send of y while t is fly(x)); test_explorer (successor cases); golden R | R |
| S1 | checker and explorer | neither tool lets the NIC act before tests | S | goldens | nic_before_test, double_nic, or_condition |
| S2 | checker and explorer | both let the NIC act after the end (the checker computes wp(P, pre_N(Q)) at the top) | S | test_explorer (no final state after a NIC step); test_checker: `wp((), Q) = Q` for a Q that is not closed under NIC steps | none (no verdict changes) |
| S3 | lang (or Universe) | tokens in order of first appearance instead of by name | S | golden nic_order (the only one); test_lang (Program.tokens is sorted); test_explorer (exhaustive D2 check: order_key compares NIC steps by token name) | nic_order |
| R1 | explorer.successors | NIC steps generated before program steps | R | goldens; test_explorer (exhaustive D2 check) | W (`run 1, NIC t, 2, 3, 4`), two_nic_steps, hidden_branch, nic_order |
| R2 | explorer.successors | false outcome before true | R | goldens; test_explorer | hidden_branch, tie_rule (reports rule 2) |
| R3 | explorer.explore | parent overwritten when a configuration is found again at the same depth | R | goldens; test_explorer | W, two_nic_steps, double_nic, hidden_branch, nic_order |
| R4 | explorer.explore | depth-first instead of breadth-first search | R | goldens; compare check (d) if implemented (the run is no longer shortest) | depends on the implementation; 7 in the scratch run: W, two_nic_steps, double_nic, hidden_branch, nic_order, tie_rule, shortest_rule_wins |

Not a mutant here: "pass is a program point" cannot be injected, because lang.py has no Pass
node (D5). tests/test_lang.py (pass produces no node) and the golden data_false_alarm (with
pass as a step its run would read `1, 2, 5, 6, 7`) guard that decision.

### 6.4 Prototype numbers (to be regenerated)

> **Prototype reference** (docs/architecture.md sections 7.4 and 9, the English version of the
> design document's sections 3.6 and 7). These numbers come from the throwaway prototype and
> its own generator; regenerate them with tests/test_mutants.py and the team compare.py before
> using them anywhere.
>
> | Mutant | What caught it on the prototype |
> |---|---|
> | V1 least fixpoint | (a) caught it in 557 of 3000 programs |
> | V2 no pre_N before tests (checker only) | (a) 13, (b) 107, (c) 159 of 3000 |
> | V3 pre_N one step (checker only) | (a) 0, (b) 4, (c) 13 of 20000; with 2000 programs often 0 (0-2 hits, depending on the seed); double_nic caught it every time |
> | V10 NIC after the end (explorer only) | only (c): 231 of 3000; no verdict from s0 changed |
> | M2 done@idle false | only done_idle; compare 0 |
> | M3 wait@idle blocks | only wait_idle; compare 0 |
> | M4 send@fin error | poll_then_reuse and double_nic; compare 0 |
> | S1 no NIC before tests in both tools | nic_before_test, double_nic, or_condition; compare 0 |
> | three run-selection mutants of the kinds of class R (successor order, parent links, token order) | every compare check 0; the printed output changed in 23, 89 and 33 of 3000 programs, and other successor orders changed the reported rule itself in 3 to 39 of them |
> | R4 depth-first search | 5 goldens changed, W among them (the count depends on the search order of the DFS) |
>
> Related readings of the decisions: with "pass is a step" instead of D5, no verdict changed
> on 23000 programs, but 128 of 3000 printed runs changed. The exhaustive tie-break check (945
> UNSAFE programs of seed 7 with a shortest error run of at most 9 steps) found that BFS always
> printed the least shortest error run; it used the same successor function, so it validates
> the BFS mechanism, not the successor order (the goldens pin that).

### 6.5 Rule for the report

Put the mutation table (question Q4) in the report only if tests/test_mutants.py exists and
passes, and copy its numbers from the team's long run, never from section 6.4. Otherwise leave
Q4 out (it is switched off by default in `report/main.tex`).

---

## 7. Provenance of the expected outputs and blind re-derivation

### 7.1 Where the programs come from

- **table/**: the nine programs of the proposal's examples table (B, H, C, D, E, G, L1, R, W),
  plus G_safe and L1_safe, which the table's "Why" column promises ("With the write in the if
  branch the program is Safe"; "With wait(t) at the end of the loop it is Safe").
- **extra/**: designed during the architecture phase. Each one pins an output rule or catches a
  bug that compare.py cannot see (section 3.2).
- **coverage/**: designed during the architecture phase to cover the syntax (section 3.3).

### 7.2 How the expected outputs were produced

- They were derived by hand, step by step from Table 3 and decisions D1-D13, with AI
  assistance.
- They were then cross-checked on a throwaway prototype implementation, which is not in this
  repository. The prototype keeps Pass nodes and orders tokens by first appearance, so for this
  check it was run with tokens sorted by name (D2). All 32 hand-derived outputs agreed with it.
- A second scratch implementation, written by following the skeleton's docstrings literally
  (also AI-assisted, also not in the repository), printed all 32 expected outputs as well.
- For B, H, C, D, E, G, L1 and R the output equals the proposal's table (with SAFE and UNSAFE
  in capitals). W deliberately differs (section 3.1).
- **Caveat.** The prototype, the scratch implementation and the hand derivations come from the
  same understanding of the semantics, so their agreement shows consistency, not independent
  correctness. The team's blind re-derivation (7.3) is what turns the goldens into independent
  evidence. Until the record in 7.4 is complete, describe the goldens in the report as
  "AI-assisted and checked on a prototype, not yet independently re-derived".
- A `.expected` file is never regenerated from tool output; the CLI has no `--update` option
  on purpose.

### 7.3 Blind re-derivation checklist (YX, with a second person)

Before you start:

- [ ] Do not open any `.expected` file, section 3 or appendix A of this document,
      docs/demo.md, the examples in the README, docs/architecture.md section 7.3, or any other
      list of expected outputs.
- [ ] Find a second deriver who is not the example's author (authors are listed in 7.4). The
      two of you derive independently and compare only at the end.
- [ ] Print the programs **without** the `# Why:` lines, which hint at the answers (the file
      names hint only at the topic of an example, not at its output). This works in
      PowerShell and in bash; write `py` instead of `python` if needed:

      python -c "import pathlib; [print('==', p.as_posix()) or [print('%3d  %s' % (i, s)) for i, s in enumerate(p.read_text(encoding='utf-8-sig').splitlines(), 1) if not s.startswith('# Why:')] for p in sorted(pathlib.Path('examples').glob('*/*.py'), key=lambda p: p.as_posix())]"

- [ ] Keep docs/semantics.md sections 4-6 and 9 open (states, the generalized Table 3, NIC
      points, runs and the tie-break), and nothing else.

For each example:

1. Classify the names (D11): tokens are send targets and the arguments of wait and done;
   buffers are write targets and send arguments. Sort the tokens by name (D2).
2. Start in s0 (every token idle) at the first program point.
3. Search breadth-first: level k holds the configurations (rest of the program, state) reached
   in exactly k steps, in the order in which they were first reached (first in, first out).
   Expand each configuration in this order: first its program step (for an if, elif or while
   test, the true successor and then the false successor, each only if the test can take that
   value in the current state; for a blocked wait, none); then its NIC steps, one for each
   flying token, in token-name order. A configuration already seen is skipped; it keeps the
   predecessor through which it was first reached.
   There is a NIC point before every action and every test and none after the end (D4); pass is
   not a step (D5); a missing else is empty, and an elif is a nested if with its own line (D6).
4. The first error step generated gives the answer: `UNSAFE (rule N), run ...`, with the line
   number for each program step (a test step carries the line of its if, elif or while) and
   `NIC t` for each NIC step. N is the rule broken by that last step (D3).
5. In practice: find a shortest failing run by reasoning, check that no shorter run exists, and
   choose among the runs of that length by comparing them at the first step where they differ:
   a program step before a NIC step, true before false, NIC steps by token name (D2). Compare
   steps, not printed line numbers.
6. If no error is reachable, the answer is `SAFE`. Justify it in one sentence with an invariant
   (for example "whenever line 6 runs, t is idle"), or compute wp(P, S) by hand with the
   greatest fixpoint for loops (docs/semantics.md section 8).
7. Write the answer down **before** you look at the `.expected` file.

After all 32:

8. Compare the two derivations with each other, then with the `.expected` files
   (`python -m cereal.cli examples --check` once the tool works, or by eye).
9. For every disagreement, re-derive together, step by step, and decide who is wrong. If a
   `.expected` file is wrong, fix it in a pull request reviewed by the example's author and BK
   (the owner of the semantics) and log it in 7.5. If docs/semantics.md is ambiguous, fix it
   first; it is frozen, so the change needs the review of BK, CG and GG.
10. Fill in 7.4 and state the result in the report (Q1: how many agreed at once; every
    corrected file).

### 7.4 Record

Authors follow docs/architecture.md sections 2 and 4. The coverage examples have no individual
author (they were written together with the skeleton), so any teammate can be their second
deriver.

| Group | Example | Author | YX derived (date) | Second deriver (who, date) | Agrees with .expected | Notes |
|---|---|---|---|---|---|---|
| table | B | BK | | | | |
| table | H | BK | | | | |
| table | C | BK | | | | |
| table | D | BK | | | | |
| table | E | BK | | | | |
| table | G | BK | | | | |
| table | G_safe | BK | | | | |
| table | L1 | BK | | | | |
| table | L1_safe | BK | | | | |
| table | R | BK | | | | |
| table | W | BK | | | | |
| extra | nic_before_test | CG | | | | |
| extra | double_nic | CG | | | | |
| extra | done_idle | CG | | | | |
| extra | wait_idle | CG | | | | |
| extra | poll_then_reuse | CG | | | | |
| extra | two_nic_steps | GG | | | | |
| extra | hidden_branch | GG | | | | |
| extra | nic_order | GG | | | | |
| extra | tie_rule | GG | | | | |
| extra | shortest_rule_wins | GG | | | | |
| extra | double_buffer_safe | GG | | | | |
| extra | double_buffer_bug | GG | | | | |
| coverage | poll_then_write | - | | | | |
| coverage | unreachable_after_loop | - | | | | |
| coverage | rule2_loop | - | | | | |
| coverage | if_without_else | - | | | | |
| coverage | elif_chain | - | | | | |
| coverage | or_condition | - | | | | |
| coverage | data_false_alarm | - | | | | |
| coverage | server_loop_safe | - | | | | |
| coverage | empty | - | | | | |

### 7.5 Corrections log

| Date | Example | Old output | New output | Reason | Reviewed by |
|---|---|---|---|---|---|
| | | | | | |

---

## 8. Known limitations of the evaluation

1. **compare.py checks the tools against each other, not against the truth.** Bugs in
   model.py, conventions shared by both tools, and run selection are invisible to it
   (docs/architecture.md section 3.4). They rest on tests/test_model.py, the goldens and
   tests/test_explorer.py, all written by people.
2. **The goldens and the decisions have one origin.** They were prepared with AI assistance and
   cross-checked on a prototype and a scratch implementation built from the same understanding,
   so correlated mistakes are possible until the blind re-derivation is done. Even then, the
   re-derivation follows docs/semantics.md; a wrong decision there would be reproduced
   faithfully. Only a review of the decisions against the proposal can catch that.
3. **Random programs are small and biased.** They have one or two tokens, one or two buffers,
   bounded depth and bounded blocks. Some bugs are rarely exercised (V3 in section 6). Fixed
   seeds make every run reproducible, but each seed is a finite sample, and any change to the
   generator changes the sample.
4. **Result 1 for an arbitrary Q holds for the atomic-condition semantics (D4).** Errors and
   verdicts are the same when the NIC may act between the atoms of a condition, but final
   states are not: in `if done(t) or done(u): wait(t)` at the end of a program, a real
   execution can finish with t = fin and u = fly (docs/semantics.md section 6.3). Check (c)
   tests the atomic semantics.
5. **Tests are not proofs.** Results 1-3 are proved on paper in the report; the tests check the
   implementation against them on finitely many programs only, and the proofs assume
   docs/semantics.md.
6. **The model is coarse** (proposal Section 5): one completion step per send, no receives,
   data abstracted away (false alarms such as H and data_false_alarm), no pointers or aliasing,
   no counter-based notifications as in Linux. The evaluation checks the tool against this
   model, not against a real NIC or kernel.
7. **Scale.** |S| grows exponentially with the number of tokens. The evaluation uses at most
   two tokens and small programs, so it says nothing about large programs; timings depend on
   the machine.
8. **Platforms.** CI covers Windows and Linux with Python 3.9 and 3.12; macOS and other Python
   versions are not tested automatically.
9. **The CLI's own agreement check covers s0 only** (check (a)) for the program being checked;
   the deeper checks (b) and (c) run only in compare.py.
10. **Some decisions have no golden.** D9 and D13 are covered by unit tests only, and "no NIC
    step after the end" (D4) only by compare check (c) and tests/test_explorer.py.
11. **The mutation study (if done) uses hand-picked mutants.** It shows that each guard catches
    the bugs it was designed for; it is not a mutation score. The "Goldens that change" column
    of section 6.3 is a prediction from a scratch implementation until test_mutants.py confirms
    it.

---

## 9. Appendix A: program listings

The 32 programs exactly as in `examples/`, without their `# Why:` comments (which follow the
program and do not change the line numbers). The `.expected` outputs are in section 3.

```text
== examples/table/B.py
  1  t = send(x)
  2  x = 1

== examples/table/H.py
  1  t = send(x)
  2  x = x
  3  wait(t)

== examples/table/C.py
  1  t = send(x)
  2  u = send(x)

== examples/table/D.py
  1  t = send(x)
  2  wait(t)
  3  x = 1

== examples/table/E.py
  1  t = send(x)
  2  x = 1
  3  while True:
  4      pass

== examples/table/G.py
  1  t = send(x)
  2  if done(t):
  3      pass
  4  else:
  5      x = 1

== examples/table/G_safe.py
  1  t = send(x)
  2  if done(t):
  3      x = 1
  4  else:
  5      pass

== examples/table/L1.py
  1  while maybe():
  2      x = 1
  3      t = send(x)

== examples/table/L1_safe.py
  1  while maybe():
  2      x = 1
  3      t = send(x)
  4      wait(t)

== examples/table/R.py
  1  t = send(x)
  2  t = send(y)

== examples/table/W.py
  1  t = send(x)
  2  u = send(x)
  3  wait(t)
  4  x = 1
```

```text
== examples/extra/nic_before_test.py
  1  t = send(x)
  2  if done(t):
  3      u = send(y)
  4  u = send(y)

== examples/extra/double_nic.py
  1  t = send(x)
  2  u = send(y)
  3  if not (done(t) or done(u)):
  4      if done(t) and done(u):
  5          t = send(y)
  6          y = 1

== examples/extra/done_idle.py
  1  u = send(x)
  2  if done(t):
  3      wait(u)
  4  else:
  5      pass
  6  x = 1

== examples/extra/wait_idle.py
  1  wait(t)
  2  t = send(x)
  3  x = 1

== examples/extra/poll_then_reuse.py
  1  t = send(x)
  2  while not done(t):
  3      pass
  4  t = send(y)
  5  x = 1

== examples/extra/two_nic_steps.py
  1  t = send(x)
  2  u = send(y)
  3  wait(u)
  4  wait(t)
  5  t = send(x)
  6  x = 1

== examples/extra/hidden_branch.py
  1  t = send(x)
  2  u = send(x)
  3  if maybe():
  4      wait(t)
  5      x = 1
  6  else:
  7      y = 1
  8      y = 2
  9      x = 3

== examples/extra/nic_order.py
  1  u = send(x)
  2  t = send(y)
  3  wait(t)
  4  wait(u)
  5  u = send(x)
  6  x = 1

== examples/extra/tie_rule.py
  1  t = send(x)
  2  if maybe():
  3      x = 1
  4  else:
  5      t = send(y)

== examples/extra/shortest_rule_wins.py
  1  t = send(x)
  2  while not done(t):
  3      u = send(y)
  4  y = 1

== examples/extra/double_buffer_safe.py
  1  t = send(x)
  2  while True:
  3      y = 1
  4      u = send(y)
  5      wait(t)
  6      x = 1
  7      t = send(x)
  8      wait(u)

== examples/extra/double_buffer_bug.py
  1  t = send(x)
  2  while True:
  3      y = 1
  4      u = send(y)
  5      wait(u)
  6      x = 1
  7      t = send(x)
```

```text
== examples/coverage/poll_then_write.py
  1  t = send(x)
  2  while not done(t):
  3      pass
  4  x = 1

== examples/coverage/unreachable_after_loop.py
  1  t = send(x)
  2  while True:
  3      pass
  4  x = 1

== examples/coverage/rule2_loop.py
  1  while maybe():
  2      t = send(x)

== examples/coverage/if_without_else.py
  1  t = send(x)
  2  if maybe():
  3      wait(t)
  4  x = 1

== examples/coverage/elif_chain.py
  1  t = send(x)
  2  if done(t):
  3      x = 1
  4  elif maybe():
  5      wait(t)
  6      x = 2
  7  else:
  8      x = 3

== examples/coverage/or_condition.py
  1  t = send(x)
  2  u = send(y)
  3  if done(t) or done(u):
  4      x = 1

== examples/coverage/data_false_alarm.py
  1  t = send(x)
  2  if i < n:
  3      wait(t)
  4  else:
  5      pass
  6  if i < n:
  7      x = 1

== examples/coverage/server_loop_safe.py
  1  while True:
  2      t = send(x)
  3      wait(t)
  4      x = 1

== examples/coverage/empty.py
     (an empty file: zero bytes)
```
