# Evaluation guide

Run everything from the repository root.

## 1. Tests

Run all tests with `python -m pytest`.

| Test file | What it checks |
|---|---|
| `test_lang.py` | the parser: statements, conditions, names, rejected programs |
| `test_model.py` | every cell of Table 3 of the proposal |
| `test_checker.py` | weakest preconditions of actions, branches and loops |
| `test_explorer.py` | a shortest failing run and the final states of safe programs |
| `test_cli.py` | every example against its `.expected` file, the trace, exit codes |
| `test_compare.py` | 2000 random programs; a broken checker is noticed |

## 2. Examples

Each program in `examples/` has its expected output in the `.expected` file next to it and ends
with a comment that says why.

| Folder | Programs |
|---|---|
| `table/` | the 9 programs of the proposal and the safe variants of G and L1 |
| `extra/` | 12 programs for NIC timing, the choice of the printed run and double buffering |
| `coverage/` | 9 programs for loops and the rest of the syntax |

For W the proposal printed `run 1, 2, 3, 4`. The tool prints `run 1, 2, NIC t, 3, 4`, because
`wait(t)` can only return after the NIC has finished `t`.

## 3. Random programs

```text
$ python -m cereal.compare --n 2000 --seed 0
SAFE: 1352, rule 1: 275, rule 2: 373
2000 programs, 0 mismatches
```

For every program, every start state and two postconditions Q (all states and a random set), a
state must be in wp(P, Q) exactly when the explorer finds no error from it and every finished run
ends in Q. The first line counts the verdicts from the normal start state, where all tokens are
idle.
