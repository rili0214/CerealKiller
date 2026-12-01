# Cereal Killer

A static checker for writes to in-flight buffers in zero-copy sends (CS521 final project).

With a zero-copy send (`MSG_ZEROCOPY`, io_uring, Cornflakes), `t = send(x)` hands buffer `x`
to the NIC and returns at once; the NIC reads `x` later. Cereal Killer reads a program in a
small subset of Python and checks, for every possible NIC timing, two rules:

- **Rule 1**: never write a buffer while a send of it may still be in flight.
- **Rule 2**: never start a send with a token whose previous send may still be in flight.

It answers `SAFE`, or `UNSAFE` with the broken rule and a shortest failing run. The semantics
is implemented twice and cross-checked: `checker.py` (backwards, weakest preconditions) and
`explorer.py` (forwards, BFS) must agree on every CLI call, and `compare.py` makes them agree
on thousands of random programs.

## Status: skeleton

The design is complete; the code is not. Every function has its full docstring and a
`# How to implement:` comment, then `raise NotImplementedError("TODO(XX): ...")`; every test
calls `pytest.skip("TODO(XX): ...")`. `python -m pytest -rs` lists the remaining work. The 32
examples, configuration and `docs/` are done; the expected outputs still
need a blind re-derivation ([docs/evaluation.md](docs/evaluation.md) section 7).

## Quick start

Python 3.9+. No runtime dependencies; development needs pytest and ruff. Run everything from
the repository root.

```bash
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
python -m pytest                          # the one command: unit tests, goldens, agreement, style
python -m cereal.cli examples/table/B.py
```

On Windows use `py` instead of `python`. CI runs the same on Windows and Linux (Python 3.9 and
3.12), plus `ruff check .` and `python -m cereal.cli examples --check`.

## Usage

```text
python -m cereal.cli PATH [PATH ...] [--trace] [--check] [--wp] [--stats]
```

| Option | Meaning |
|---|---|
| `PATH` | a file, a directory (all `*.py` below it) or a quoted glob such as `"examples/*/*.py"` |
| `--trace` | print the failing run step by step, with the state after each step |
| `--check` | compare each output with its `.expected` file; cannot be combined with other options |
| `--wp` | (P2) print the safe start states wp(P, S) |
| `--stats` | (P2) print state count, fixpoint rounds and explored configurations |

stdout holds exactly one line per file; notes and error details go to stderr.

| Output | Exit code |
|---|---|
| `SAFE` | 0 |
| `UNSAFE (rule N), run L1, L2, ...` | 1 |
| `REJECTED line N: <category>` / usage or read error | 2 |
| `INTERNAL ERROR: <text>` (the two tools disagree, or a crash) | 3 |
| `--check` found a mismatch | 4 |

A run lists line numbers and `NIC t` steps (the NIC finishes send `t`). With several files,
each line is prefixed with its path and the exit code is the maximum.

```text
$ python -m cereal.cli examples/table/W.py --trace    # t = send(x) / u = send(x) / wait(t) / x = 1
UNSAFE (rule 1), run 1, 2, NIC t, 3, 4
0. start -> t=idle u=idle
1. line 1: t = send(x) -> t=fly(x) u=idle
2. line 2: u = send(x) -> t=fly(x) u=fly(x)
3. NIC t -> t=fin(x) u=fly(x)
4. line 3: wait(t) -> t=idle u=fly(x)
5. line 4: x = 1 -> ERROR (rule 1): x is written while u=fly(x)
```

## The language

The normative definition is [docs/semantics.md](docs/semantics.md).

```text
s ::= x = e | t = send(x) | wait(t) | pass | s; s | if b: s else: s | while b: s
b ::= True | False | done(t) | maybe() | not b | b and b | b or b
```

- One program point per line; a name is either a token or a buffer, never both.
- Any other condition (`i < n`) is read as `maybe()` with a note on stderr.
- `send`/`wait` only as their own statements; everything else (`for`, `def`, `+=`, ...) is
  rejected.

Each token is `idle`, `fly(x)` (send of `x` in flight) or `fin(x)` (NIC done, not yet waited).
The NIC may finish any in-flight send before every action and test. Data is abstracted away,
so a program that is safe only because of its data may be reported UNSAFE.

## Repository layout

```text
cereal/       lang (parser) -> model (states, Table 3) -> checker / explorer -> cli / compare
tests/        unit tests, goldens, random agreement, style checks, mutation study
examples/     table/ (proposal examples), extra/, coverage/: programs + hand-written .expected
docs/         semantics.md, evaluation.md, demo.md
```