# Cereal Killer

A static checker for writes to in-flight buffers in zero-copy sends (CS521 final project).

With a zero-copy send (`MSG_ZEROCOPY`, io_uring, Cornflakes), `t = send(x)` hands buffer `x`
to the NIC and returns at once; the NIC reads `x` later. Cereal Killer reads a program in a
small subset of Python and checks, for every possible NIC timing, two rules:

- **Rule 1**: never write a buffer while a send of it may still be in flight.
- **Rule 2**: never start a send with a token whose previous send may still be in flight.

It prints `SAFE`, or `UNSAFE` with the broken rule and a shortest failing run.

## Quick start

Python 3.9+, no runtime dependencies. Run everything from the repository root.

```bash
python -m pip install -e ".[dev]"
python -m pytest                                    # all tests and examples
python -m cereal.cli examples                       # the answer for every example
python -m cereal.cli examples/table/W.py --trace    # one program, step by step
python -m cereal.compare --n 2000 --seed 0          # checker against explorer
```

```text
$ python -m cereal.cli examples/table/W.py --trace
UNSAFE (rule 1), run 1, 2, NIC t, 3, 4
0. start -> t=idle u=idle
1. line 1: t = send(x) -> t=fly(x) u=idle
2. line 2: u = send(x) -> t=fly(x) u=fly(x)
3. NIC t -> t=fin(x) u=fly(x)
4. line 3: wait(t) -> t=idle u=fly(x)
5. line 4: x = 1 -> ERROR (rule 1): x is written while u=fly(x)
```

A run lists line numbers and `NIC t` steps, in which the NIC finishes send `t`. A `pass` is not a
step. The exit code is 0 for `SAFE`, 1 for `UNSAFE` and 2 for a program that is rejected.

## The language

```text
s ::= x = e | t = send(x) | wait(t) | pass | if b: s else: s | while b: s
b ::= True | False | done(t) | maybe() | not b | b and b | b or b
```

Any other condition (`i < n`) is read as `maybe()`. `else` is optional and `elif` works. A name is
either a token or a buffer, and a condition can test each token once. Everything else (`for`,
`def`, `+=`, a `send`, `wait` or `done` inside another expression, ...) is rejected.

Each token is `idle`, `fly(x)` (a send of `x` is in flight) or `fin(x)` (the NIC is done with `x`,
but the program has not waited yet). The NIC may finish any send in flight before every action and
every test. Data is ignored, so a program that is safe only because of its data may be reported
`UNSAFE`.

## Files

| File | What it does |
|---|---|
| `cereal/lang.py` | parses a program into an AST with line numbers |
| `cereal/model.py` | states, actions, tests and NIC steps, shared by both tools |
| `cereal/checker.py` | weakest preconditions, backwards: answers yes or no |
| `cereal/explorer.py` | breadth-first search, forwards: finds a shortest failing run |
| `cereal/cli.py` | runs both tools on a program and prints the answer |
| `cereal/compare.py` | runs both tools on random programs; they must agree |
| `docs/evaluation.md` | what the tests, the examples and the random programs check |
