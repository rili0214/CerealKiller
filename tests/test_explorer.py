"""test_explorer.py -- tests of explorer.py: runs, successor order, bounds, determinism, D2.

Role:
    Tests of the forwards tool of Figure 1 (cereal/explorer.py). Above all
    they pin what compare.py cannot see (docs/architecture.md section 3.4,
    class 3): WHICH shortest error run is printed. A wrong successor order, a
    parent link overwritten after its first discovery, or tokens not in name
    order changes neither verdicts nor final states nor run lengths; only the
    goldens and the exhaustive D2 check of this file catch it. The file also
    checks the other contracts of the explorer: the run, rule and culprit of
    every UNSAFE example of examples/table and examples/extra (copied from
    the .expected files), the order of successors on hand-built
    configurations (decision D2), blocked waits (D7), searches that start in
    a state other than s0, final states without NIC steps after the end
    (D4), termination on endless loops, the Result 3 bounds on
    configurations and continuations, and identical output under different
    PYTHONHASHSEED values.
    It does NOT test the checker (tests/test_checker.py), the golden lines
    as printed by the CLI (tests/test_examples.py) or the agreement of the
    two tools (tests/test_compare.py).

Depends on:
    cereal.lang, cereal.model, cereal.explorer; cereal.compare (its random
    program generator feeds the exhaustive D2 check on random programs);
    pytest; Python standard library (collections, os, subprocess, sys,
    pathlib, typing). The CLI is run only as a subprocess
    ("python -m cereal.cli").

Must not import:
    Nothing is forbidden to tests (docs/architecture.md section 3.1). This
    file needs neither cereal.checker nor cereal.cli as Python modules.

Public API:
    Specification data (module-level constants):
    - EXPECTED_RUNS: (example, rule, culprit, run) for every UNSAFE example
      of examples/table and examples/extra; SAFE_EXAMPLES.
    - FULL_RUN_CASES: complete ErrorRun values (steps and states) W_RUN,
      HIDDEN_BRANCH_RUN and SHORTEST_RULE_WINS_RUN.
    - LABEL_CASES, ORDER_KEY_CASES, FORMAT_RUN_CASES: Step and run text.
    - SUCCESSOR_CASES: hand-built configurations and their successor lists;
      BAD_CONFIG; REBUILD_PARENT (a parent map for _rebuild).
    - START_STATE_CASES, FINALS_CASES, LOOP_CASES, COUNT_CASES: searches.
    - D2_CASES, MAX_EXHAUSTIVE_STEPS, D2_RANDOM_*: the exhaustive D2 check.
    - DETERMINISM_SEEDS, DETERMINISM_COMMANDS, SUBPROCESS_TIMEOUT: the
      hash-seed check.
    - Shorthands: IDLE, FLY_X, FIN_X, FLY_Y, FIN_Y; U_T_X, U_T_XY, U_TU_X,
      U_TU_XY; NIC_T, NIC_U; the type alias Successor.
    Helper (also used by tests/test_mutants.py):
    - shortest_error_runs(p, u, start, max_steps) -> list[(steps, Err)]:
      every shortest error run, found without explorer.explore.
    Tests (in file order): golden data in sync; runs of UNSAFE examples;
    SAFE examples; complete error runs; labels; order keys; format_run;
    successor lists; successor order on every reachable configuration;
    TypeError for non-statements; _rebuild; start states; final states;
    endless loops; exact counts; full=True; replay through successors;
    configuration bounds; hash seeds; exhaustive D2 on the examples and on
    random programs.

Spec:
    docs/semantics.md sections 5 (one-step relation), 6 (NIC points), 8.5
    (bounds), 9 (runs, the explorer and the tie-break) and 10 (output
    format); decisions D1, D2, D3, D4, D5, D6, D7, D8, D12; docs/architecture.md
    sections 3.4, 7.2 and 9; docs/evaluation.md section 2 (rows 3, 13, 14
    and 21).
"""

from __future__ import annotations

import os  # noqa: F401  (environment of the subprocesses of the hash-seed test)
import subprocess  # noqa: F401  (the hash-seed test runs the CLI in subprocesses)
import sys  # noqa: F401  (sys.executable starts the subprocesses)
from collections import deque  # noqa: F401  (queue of the reachable-configuration test)
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Tuple, Union

import pytest

from cereal import compare, explorer, lang, model  # noqa: F401  (called by the tests once written)
from cereal.explorer import STEP_ACT, STEP_NIC, STEP_TEST, Config, ErrorRun, Step
from cereal.lang import Const, Done, If, Maybe, Program, Send, Wait, While, Write
from cereal.model import FIN, FLY, IDLE_STATUS, Err, State, Status, Universe

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

#: The repository root (this file is tests/test_explorer.py).
REPO_ROOT: Path = Path(__file__).resolve().parent.parent

#: The example programs and their hand-computed .expected goldens.
EXAMPLES_DIR: Path = REPO_ROOT / "examples"

#: Every example as "<group>/<name>" (e.g. "table/W"), sorted. The program is
#: EXAMPLES_DIR / f"{name}.py" and its golden EXAMPLES_DIR / f"{name}.expected".
ALL_EXAMPLES: Tuple[str, ...] = tuple(
    sorted(
        path.relative_to(EXAMPLES_DIR).with_suffix("").as_posix()
        for path in EXAMPLES_DIR.glob("*/*.py")
    )
)

# ---------------------------------------------------------------------------
# Shorthands for statuses, universes and steps (plain values; model.fly and
# model.fin are not called here because the module must import cleanly while
# model.py is unimplemented)
# ---------------------------------------------------------------------------

IDLE: Status = IDLE_STATUS
FLY_X: Status = (FLY, "x")
FIN_X: Status = (FIN, "x")
FLY_Y: Status = (FLY, "y")
FIN_Y: Status = (FIN, "y")

#: Universe of B, D, E, G, H, L1, wait_idle, ... (token t, buffer x).
U_T_X: Universe = Universe(("t",), ("x",))
#: Universe of R and tie_rule (token t, buffers x and y).
U_T_XY: Universe = Universe(("t",), ("x", "y"))
#: Universe of C and W (tokens t and u, buffer x).
U_TU_X: Universe = Universe(("t", "u"), ("x",))
#: Universe of hidden_branch, nic_order, two_nic_steps, ... (t, u; x, y).
U_TU_XY: Universe = Universe(("t", "u"), ("x", "y"))

NIC_T: Step = Step(STEP_NIC, None, "t", None)
NIC_U: Step = Step(STEP_NIC, None, "u", None)

#: One expected successor: the step and the next configuration, or the Err
#: of an error edge.
Successor = Tuple[Step, Union[Config, Err]]

# ---------------------------------------------------------------------------
# Specification data: the runs of the examples
# ---------------------------------------------------------------------------

#: Every UNSAFE example of examples/table and examples/extra as
#: (example, rule, culprit, run). Rule and run are copied exactly from the
#: .expected files (test_expected_runs_match_golden_files keeps them in
#: sync); the culprit is ErrorRun.culprit (docs/semantics.md section 5.6:
#: for rule 1 the first token in token order that is fly(x) of the written
#: buffer, for rule 2 the sending token).
EXPECTED_RUNS: Tuple[Tuple[str, int, str, str], ...] = (
    ("table/B", 1, "t", "1, 2"),
    ("table/E", 1, "t", "1, 2"),
    ("table/G", 1, "t", "1, 2, 5"),
    ("table/H", 1, "t", "1, 2"),
    ("table/L1", 1, "t", "1, 2, 3, 1, 2"),
    ("table/R", 2, "t", "1, 2"),
    ("table/W", 1, "u", "1, 2, NIC t, 3, 4"),
    ("extra/double_buffer_bug", 1, "t", "1, 2, 3, 4, NIC u, 5, 6"),
    ("extra/double_nic", 1, "t", "1, 2, 3, NIC t, NIC u, 4, 5, 6"),
    ("extra/hidden_branch", 1, "u", "1, 2, 3, NIC t, 4, 5"),
    ("extra/nic_before_test", 2, "u", "1, NIC t, 2, 3, 4"),
    ("extra/nic_order", 1, "u", "1, 2, NIC t, 3, NIC u, 4, 5, 6"),
    ("extra/shortest_rule_wins", 2, "u", "1, 2, 3, 2, 3"),
    ("extra/tie_rule", 1, "t", "1, 2, 3"),
    ("extra/two_nic_steps", 1, "t", "1, 2, NIC t, NIC u, 3, 4, 5, 6"),
    ("extra/wait_idle", 1, "t", "1, 2, 3"),
)

#: Every SAFE example of examples/table and examples/extra: no run from s0
#: goes wrong.
SAFE_EXAMPLES: Tuple[str, ...] = (
    "table/C",
    "table/D",
    "table/G_safe",
    "table/L1_safe",
    "extra/done_idle",
    "extra/double_buffer_safe",
    "extra/poll_then_reuse",
)

#: The complete printed run of table/W: the corrected run of correction 1
#: (docs/semantics.md section 13). states[i] is the state BEFORE steps[i];
#: the wait on line 3 can only run after "NIC t" (D7), and the write on line 4
#: breaks rule 1 because of u, not t (D8).
W_RUN: ErrorRun = ErrorRun(
    rule=1,
    culprit="u",
    reason="x is written while u=fly(x)",
    steps=(
        Step(STEP_ACT, 1, None, None),
        Step(STEP_ACT, 2, None, None),
        NIC_T,
        Step(STEP_ACT, 3, None, None),
        Step(STEP_ACT, 4, None, None),
    ),
    states=((IDLE, IDLE), (FLY_X, IDLE), (FLY_X, FLY_X), (FIN_X, FLY_X), (IDLE, FLY_X)),
)

#: The complete printed run of extra/hidden_branch: the TRUE outcome of the
#: test on line 3 is taken (D2), and a test step leaves the state unchanged.
HIDDEN_BRANCH_RUN: ErrorRun = ErrorRun(
    rule=1,
    culprit="u",
    reason="x is written while u=fly(x)",
    steps=(
        Step(STEP_ACT, 1, None, None),
        Step(STEP_ACT, 2, None, None),
        Step(STEP_TEST, 3, None, True),
        NIC_T,
        Step(STEP_ACT, 4, None, None),
        Step(STEP_ACT, 5, None, None),
    ),
    states=(
        (IDLE, IDLE),
        (FLY_X, IDLE),
        (FLY_X, FLY_X),
        (FLY_X, FLY_X),
        (FIN_X, FLY_X),
        (IDLE, FLY_X),
    ),
)

#: The complete printed run of extra/shortest_rule_wins: two rounds of the
#: loop on line 2 (the loop test is re-evaluated, D4) and rule 2 (D3).
SHORTEST_RULE_WINS_RUN: ErrorRun = ErrorRun(
    rule=2,
    culprit="u",
    reason="u is reused while u=fly(y)",
    steps=(
        Step(STEP_ACT, 1, None, None),
        Step(STEP_TEST, 2, None, True),
        Step(STEP_ACT, 3, None, None),
        Step(STEP_TEST, 2, None, True),
        Step(STEP_ACT, 3, None, None),
    ),
    states=((IDLE, IDLE), (FLY_X, IDLE), (FLY_X, IDLE), (FLY_X, FLY_Y), (FLY_X, FLY_Y)),
)

#: (example, the complete ErrorRun that explore() must return from s0).
FULL_RUN_CASES: Tuple[Tuple[str, ErrorRun], ...] = (
    ("table/W", W_RUN),
    ("extra/hidden_branch", HIDDEN_BRANCH_RUN),
    ("extra/shortest_rule_wins", SHORTEST_RULE_WINS_RUN),
)

# ---------------------------------------------------------------------------
# Specification data: steps and run text
# ---------------------------------------------------------------------------

#: (id, step, Step.label()). The outcome of a test is not printed (D1).
LABEL_CASES: Tuple[Tuple[str, Step, str], ...] = (
    ("action", Step(STEP_ACT, 3, None, None), "3"),
    ("test-true", Step(STEP_TEST, 12, None, True), "12"),
    ("test-false", Step(STEP_TEST, 2, None, False), "2"),
    ("nic-t", NIC_T, "NIC t"),
    ("nic-long-name", Step(STEP_NIC, None, "token2", None), "NIC token2"),
)

#: (id, step, Step.order_key()). The line is NOT part of the key (D2).
ORDER_KEY_CASES: Tuple[Tuple[str, Step, Tuple[int, int, str]], ...] = (
    ("action", Step(STEP_ACT, 7, None, None), (0, 0, "")),
    ("action-other-line", Step(STEP_ACT, 99, None, None), (0, 0, "")),
    ("test-true", Step(STEP_TEST, 7, None, True), (0, 0, "")),
    ("test-false", Step(STEP_TEST, 7, None, False), (0, 1, "")),
    ("nic-t", NIC_T, (1, 0, "t")),
    ("nic-u", NIC_U, (1, 0, "u")),
)

#: (id, run, format_run(run)).
FORMAT_RUN_CASES: Tuple[Tuple[str, ErrorRun, str], ...] = (
    ("W", W_RUN, "1, 2, NIC t, 3, 4"),
    ("hidden_branch", HIDDEN_BRANCH_RUN, "1, 2, 3, NIC t, 4, 5"),
    ("shortest_rule_wins", SHORTEST_RULE_WINS_RUN, "1, 2, 3, 2, 3"),
    (
        "one-step",
        ErrorRun(
            2, "t", "t is reused while t=fly(x)", (Step(STEP_ACT, 1, None, None),), ((FLY_X,),)
        ),
        "1",
    ),
)

# ---------------------------------------------------------------------------
# Specification data: successor lists of hand-built configurations
# ---------------------------------------------------------------------------

# Statement nodes of the configurations below; lines as in the named example.
_TIE_IF: If = If(2, Maybe(), (Write(3, "x"),), (Send(5, "t", "y"),))  # extra/tie_rule
_L1_WHILE: While = While(1, Maybe(), (Write(2, "x"), Send(3, "t", "x")))  # table/L1
_SPIN: While = While(2, Const(True), ())  # coverage/unreachable_after_loop
_ELIF: If = If(4, Maybe(), (Wait(5, "t"), Write(6, "x")), (Write(8, "x"),))  # coverage/elif_chain
_IF_DONE: If = If(2, Done("t"), (Write(3, "x"),), (_ELIF,))  # coverage/elif_chain
_W_REST: Tuple[Union[Wait, Write], ...] = (Wait(3, "t"), Write(4, "x"))  # table/W after line 2
_NIC_ORDER_REST: Tuple[Union[Wait, Send, Write], ...] = (  # extra/nic_order after line 2
    Wait(3, "t"),
    Wait(4, "u"),
    Send(5, "u", "x"),
    Write(6, "x"),
)

#: (id, universe, configuration, the exact list successors(u, cfg) must
#: return). The list order IS the tie-break of D2: the program step first,
#: then the NIC steps in token-name order; for a test, True before False.
SUCCESSOR_CASES: Tuple[Tuple[str, Universe, Config, List[Successor]], ...] = (
    (
        # table/C after line 1: an action that succeeds, then NIC t.
        "action-then-nic",
        U_TU_X,
        ((Send(2, "u", "x"),), (FLY_X, IDLE)),
        [
            (Step(STEP_ACT, 2, None, None), ((), (FLY_X, FLY_X))),
            (NIC_T, ((Send(2, "u", "x"),), (FIN_X, IDLE))),
        ],
    ),
    (
        # table/B after line 1: the error edge (rule 1) comes before NIC t.
        "error-edge-then-nic",
        U_T_X,
        ((Write(2, "x"),), (FLY_X,)),
        [
            (Step(STEP_ACT, 2, None, None), Err(1, "t", "x is written while t=fly(x)")),
            (NIC_T, ((Write(2, "x"),), (FIN_X,))),
        ],
    ),
    (
        # table/R after line 1: rule 2 although the buffer differs (D8).
        "rule-2-edge-other-buffer",
        U_T_XY,
        ((Send(2, "t", "y"),), (FLY_X,)),
        [
            (Step(STEP_ACT, 2, None, None), Err(2, "t", "t is reused while t=fly(x)")),
            (NIC_T, ((Send(2, "t", "y"),), (FIN_X,))),
        ],
    ),
    (
        # extra/tie_rule after line 1: True before False, then NIC t (D2).
        "true-before-false",
        U_T_XY,
        ((_TIE_IF,), (FLY_X,)),
        [
            (Step(STEP_TEST, 2, None, True), ((Write(3, "x"),), (FLY_X,))),
            (Step(STEP_TEST, 2, None, False), ((Send(5, "t", "y"),), (FLY_X,))),
            (NIC_T, ((_TIE_IF,), (FIN_X,))),
        ],
    ),
    (
        # coverage/elif_chain at line 2 with t in flight: done(t) can only be
        # false, and the elif If heads the new continuation (D6).
        "one-test-value-and-elif",
        U_T_X,
        ((_IF_DONE,), (FLY_X,)),
        [
            (Step(STEP_TEST, 2, None, False), ((_ELIF,), (FLY_X,))),
            (NIC_T, ((_IF_DONE,), (FIN_X,))),
        ],
    ),
    (
        # table/L1 at the start: True gives body + (the loop,) + rest, False
        # gives rest; no NIC step because no token is in flight.
        "while-true-and-false",
        U_T_X,
        ((_L1_WHILE,), (IDLE,)),
        [
            (
                Step(STEP_TEST, 1, None, True),
                ((Write(2, "x"), Send(3, "t", "x"), _L1_WHILE), (IDLE,)),
            ),
            (Step(STEP_TEST, 1, None, False), ((), (IDLE,))),
        ],
    ),
    (
        # coverage/unreachable_after_loop after line 1: "while True: pass"
        # leads back to the same configuration.
        "empty-loop-body-self-loop",
        U_T_X,
        ((_SPIN, Write(4, "x")), (FLY_X,)),
        [
            (Step(STEP_TEST, 2, None, True), ((_SPIN, Write(4, "x")), (FLY_X,))),
            (NIC_T, ((_SPIN, Write(4, "x")), (FIN_X,))),
        ],
    ),
    (
        # table/W after line 2: wait(t) is blocked, so only NIC steps (D7).
        "blocked-wait-nic-only",
        U_TU_X,
        (_W_REST, (FLY_X, FLY_X)),
        [
            (NIC_T, (_W_REST, (FIN_X, FLY_X))),
            (NIC_U, (_W_REST, (FLY_X, FIN_X))),
        ],
    ),
    (
        # extra/nic_order after line 2: u was sent first, but NIC steps are
        # ordered by token name, so NIC t comes first (D2).
        "nic-by-token-name",
        U_TU_XY,
        (_NIC_ORDER_REST, (FLY_Y, FLY_X)),
        [
            (NIC_T, (_NIC_ORDER_REST, (FIN_Y, FLY_X))),
            (NIC_U, (_NIC_ORDER_REST, (FLY_Y, FIN_X))),
        ],
    ),
    (
        # A finished configuration: no successors, not even NIC t (D4).
        "finished-no-successors",
        U_T_X,
        ((), (FLY_X,)),
        [],
    ),
)

#: A configuration whose continuation holds something that is not a
#: statement node; successors() must raise TypeError.
BAD_CONFIG: Tuple[Tuple[str, ...], State] = (("not a statement",), (IDLE,))

# Configurations of example B and a parent map as explore() builds it.
_B_C0: Config = ((Send(1, "t", "x"), Write(2, "x")), (IDLE,))
_B_C1: Config = ((Write(2, "x"),), (FLY_X,))
_B_C2: Config = ((Write(2, "x"),), (FIN_X,))

#: A BFS parent map for table/B: start -> line 1 -> NIC t.
REBUILD_PARENT: Dict[Config, Optional[Tuple[Config, Step]]] = {
    _B_C0: None,
    _B_C1: (_B_C0, Step(STEP_ACT, 1, None, None)),
    _B_C2: (_B_C1, NIC_T),
}

# ---------------------------------------------------------------------------
# Specification data: searches
# ---------------------------------------------------------------------------

#: (id, example, start state, rule or None, run or None, finals or None):
#: explore(p, u, start). With an error, rule and run are those of the printed
#: run; without one, finals is the set of final states (full search).
START_STATE_CASES: Tuple[
    Tuple[str, str, State, Optional[int], Optional[str], Optional[FrozenSet[State]]], ...
] = (
    # D is SAFE from s0, but from fly(x) its send on line 1 breaks rule 2
    # (wp(D, S) = {idle, fin(x)}, correction 5).
    ("D-from-fly", "table/D", (FLY_X,), 2, "1", None),
    ("D-from-fin", "table/D", (FIN_X,), None, None, frozenset({(IDLE,)})),
    # A send from fin(x) is allowed (send@fin), so B goes wrong as from s0.
    ("B-from-fin", "table/B", (FIN_X,), 1, "1, 2", None),
    # wait(t) is blocked at the start: the run begins with a NIC step.
    ("wait_idle-from-fly", "extra/wait_idle", (FLY_X,), 1, "NIC t, 1, 2, 3", None),
)

#: (id, source, the final states from s0). A final state is the state of a
#: finished configuration; the NIC takes no step after the end (D4), and a
#: condition is evaluated atomically in one state (docs/semantics.md 6.3).
FINALS_CASES: Tuple[Tuple[str, str, FrozenSet[State]], ...] = (
    # Not {fly(x), fin(x)}: fin(x) is reachable only by a NIC step after the end.
    ("send-only", "t = send(x)\n", frozenset({(FLY_X,)})),
    ("send-then-wait", "t = send(x)\nwait(t)\n", frozenset({(IDLE,)})),
    # The loop exits only when done(t) holds, i.e. t is fin(x).
    ("polling-loop", "t = send(x)\nwhile not done(t):\n    pass\n", frozenset({(FIN_X,)})),
    # The counterexample of docs/semantics.md section 6.3: t=fin(x) u=fly(y)
    # is a final state of a real run, but NOT of the atomic semantics.
    (
        "atomic-or-condition",
        "t = send(x)\nu = send(y)\nif done(t) or done(u):\n    wait(t)\n",
        frozenset({(FLY_X, FLY_Y), (IDLE, FLY_Y), (IDLE, FIN_Y)}),
    ),
    ("no-tokens", "x = 1\n", frozenset({()})),
    ("empty-program", "", frozenset({()})),
    ("endless-loop", "t = send(x)\nwhile True:\n    pass\n", frozenset()),
)

#: (id, source, n_configs, n_conts, finals) of explore() from s0 on programs
#: with endless loops: the search terminates because a configuration is
#: never enqueued twice.
LOOP_CASES: Tuple[Tuple[str, str, int, int, FrozenSet[State]], ...] = (
    ("while-true-pass", "while True:\n    pass\n", 1, 1, frozenset()),
    ("while-maybe-pass", "while maybe():\n    pass\n", 2, 2, frozenset({()})),
    ("send-then-spin", "t = send(x)\nwhile True:\n    pass\n", 3, 2, frozenset()),
)

#: (id, example, full, n_configs, n_conts) of explore() from s0. The numbers
#: follow from the semantics: C has the start, the state after line 1, its
#: NIC t successor and two finished configurations (cli.render's example);
#: L1's full search and its search stopped at the first error are
#: cli.render_stats's example.
COUNT_CASES: Tuple[Tuple[str, str, bool, int, int], ...] = (
    ("C", "table/C", False, 5, 3),
    ("L1-full", "table/L1", True, 11, 4),
    ("L1-stopped", "table/L1", False, 8, 4),
    ("empty", "coverage/empty", False, 1, 1),
)

# ---------------------------------------------------------------------------
# Specification data: the exhaustive D2 check and determinism
# ---------------------------------------------------------------------------

#: The examples whose printed run is checked exhaustively against every
#: shortest error run (each has a shortest error run of at most 9 steps).
D2_CASES: Tuple[str, ...] = (
    "extra/hidden_branch",
    "extra/nic_order",
    "extra/two_nic_steps",
    "extra/tie_rule",
    "table/W",
)

#: The longest run length that the exhaustive search enumerates.
MAX_EXHAUSTIVE_STEPS: int = 9

#: Random programs for the exhaustive D2 check: program i of seed
#: D2_RANDOM_SEED from compare's generator, for i < D2_RANDOM_N; at least
#: D2_RANDOM_MIN_CHECKED of them must be UNSAFE with a run of at most
#: MAX_EXHAUSTIVE_STEPS steps, so that the check is not vacuous.
D2_RANDOM_SEED: int = 7
D2_RANDOM_N: int = 300
D2_RANDOM_MIN_CHECKED: int = 50

#: PYTHONHASHSEED values of the subprocesses; string hashing (and with it
#: the iteration order of sets and of dicts keyed by strings) differs.
DETERMINISM_SEEDS: Tuple[str, ...] = ("0", "1", "12345")

#: (id, arguments of "python -m cereal.cli") whose output must not depend on
#: PYTHONHASHSEED. With several files every line carries "<path>: " (D12).
DETERMINISM_COMMANDS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("default", ("examples",)),
    ("trace", ("examples", "--trace")),
)

#: Seconds before a subprocess of the hash-seed test is considered hung.
SUBPROCESS_TIMEOUT: float = 120.0


# ---------------------------------------------------------------------------
# Helper (shared with tests/test_mutants.py)
# ---------------------------------------------------------------------------


def shortest_error_runs(
    p: Program, u: Universe, start: State, max_steps: int
) -> List[Tuple[Tuple[Step, ...], Err]]:
    """Return every shortest error run from a start state, found without explore().

    Description:
        An independent enumeration for the exhaustive check of decision D2.
        It finds the smallest length d <= max_steps of an error run from the
        configuration (p.body, start) over explorer.successors(), and returns
        EVERY error run of exactly d steps (program steps and NIC steps, D1),
        each with the Err of its last edge. The result does not depend on the
        ORDER in which successors() lists the successors, only on the set of
        successors; so it also exposes a mutated successor order (mutants R1
        and R2 of docs/evaluation.md section 6.3). A correct explore() prints
        the one run whose tuple of Step.order_key() values is the least.

    Input:
        p (Program): a parsed program.
        u (Universe): its universe (Universe.of(p)).
        start (State): the start state, e.g. u.sigma0().
        max_steps (int): the largest run length that is searched, >= 1.

    Output:
        list[tuple[tuple[Step, ...], Err]]: all error runs of the minimal
        length d as (steps, error), in the order found; [] when no error run
        has at most max_steps steps.

    Requires:
        start belongs to u; max_steps is small (MAX_EXHAUSTIVE_STEPS): the
        number of shortest runs can grow exponentially with d.

    Modifies:
        Nothing.

    Effects:
        None (pure). Every returned run starts at (p.body, start), follows
        successor edges only, and ends with an error edge; no two returned
        runs are equal.

    Raises:
        TypeError: propagated from explorer.successors for a non-statement.

    Example:
        For extra/hidden_branch from s0 the result holds four 6-step runs:
        "1, 2, 3, NIC t, 4, 5" and "1, 2, NIC t, 3, 4, 5" and
        "1, NIC t, 2, 3, 4, 5" (true branch, culprit u) and
        "1, 2, 3, 7, 8, 9" (false branch, culprit t). The least by order
        keys is "1, 2, 3, NIC t, 4, 5": program steps before NIC steps, and
        True before False at line 3. For table/W there are two:
        "1, 2, NIC t, 3, 4" (the least) and "1, NIC t, 2, 3, 4".

    Notes:
        A shortest error run never visits a configuration twice, and it
        reaches every configuration on it at that configuration's BFS
        distance from the start (otherwise a shorter error run exists). So
        the shortest runs are exactly the paths of the "shortest-path DAG"
        (edges from distance i to distance i + 1) that end with an error edge
        leaving distance d - 1; enumerating that DAG is fast.

    Spec:
        docs/semantics.md section 9.4; decisions D1, D2;
        docs/architecture.md section 9 ("Tie-break").
    """
    # How to implement:
    #   1. c0 = (p.body, start). Layered BFS over explorer.successors(u, c) for
    #      at most max_steps - 1 layers: dist = {c0: 0}; layer = [c0]; d = None.
    #      For each layer i (configurations at distance i), look at every
    #      successor: an error edge (isinstance(nxt, model.Err)) means
    #      d = i + 1 (stop after finishing layer i); a configuration not in
    #      dist gets dist[nxt] = i + 1 and goes into the next layer.
    #   2. If no layer of distance < max_steps has an error edge: return [].
    #   3. Enumerate the DAG by DFS: walk(c, path):
    #        for step, nxt in explorer.successors(u, c):
    #            if isinstance(nxt, model.Err):
    #                if len(path) + 1 == d: runs.append((path + (step,), nxt))
    #            elif dist.get(nxt) == len(path) + 1 and len(path) + 1 < d:
    #                walk(nxt, path + (step,))
    #      walk(c0, ()).
    #   4. return runs.
    # Pitfalls:
    #   - Do not stop at the first run of length d: the point is to see ALL of
    #     them, including those explore() must NOT print.
    #   - Never call explorer.explore here: this helper is the independent
    #     reference (it shares only successors() with the explorer).
    #   - Error edges end a run; never continue a path after one.
    #   - A simpler but slower alternative is iterative deepening: for
    #     d = 1, 2, ..., max_steps enumerate all paths of length d that do not
    #     revisit a configuration and end with an error edge; stop at the
    #     first d with a run.
    raise NotImplementedError("TODO(GG): test_explorer.shortest_error_runs")


# ---------------------------------------------------------------------------
# Tests: the runs of the examples
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name, rule, culprit, run", EXPECTED_RUNS, ids=[case[0] for case in EXPECTED_RUNS]
)
def test_expected_runs_match_golden_files(name: str, rule: int, culprit: str, run: str) -> None:
    """The data of EXPECTED_RUNS agrees with the hand-written .expected files.

    Description:
        EXPECTED_RUNS is a copy of the goldens; this test keeps the copy
        honest, so that the explorer tests and the goldens can never drift
        apart. It needs no implemented module.

    Checks:
        The .expected file of the example, read as cli.read_expected does
        (encoding "utf-8-sig", lines stripped of trailing whitespace,
        trailing empty lines dropped), is exactly one line, equal to
        f"UNSAFE (rule {rule}), run {run}".

    Setup:
        EXAMPLES_DIR / f"{name}.expected".

    Expected:
        For table/W the line "UNSAFE (rule 1), run 1, 2, NIC t, 3, 4".

    Spec:
        docs/semantics.md section 10.1 (output format); decision D12;
        docs/architecture.md section 7.3 (goldens are computed by hand).
    """
    # How to write:
    #   1. text = (EXAMPLES_DIR / f"{name}.expected").read_text(encoding="utf-8-sig")
    #   2. lines = [line.rstrip() for line in text.splitlines()]; drop trailing "" lines.
    #   3. assert lines == [f"UNSAFE (rule {rule}), run {run}"].
    #   4. Also, outside the parametrization, it is worth asserting once that
    #      every UNSAFE golden of table/ and extra/ appears in EXPECTED_RUNS and
    #      every SAFE one in SAFE_EXAMPLES (add a small extra test if wanted).
    # Pitfalls:
    #   - Do not read the file with encoding="utf-8": a BOM would become part
    #     of the first word.
    pytest.skip("TODO(GG): test_explorer.test_expected_runs_match_golden_files")


@pytest.mark.parametrize(
    "name, rule, culprit, run", EXPECTED_RUNS, ids=[case[0] for case in EXPECTED_RUNS]
)
def test_run_of_unsafe_example(name: str, rule: int, culprit: str, run: str) -> None:
    """explore() finds the golden run, rule and culprit of every UNSAFE example.

    Description:
        Runs the breadth-first search from s0 on the program of an UNSAFE
        example of examples/table or examples/extra and compares the printed
        run with the hand-computed golden. This includes W, whose run
        contains "NIC t" (D1, correction 1), and the tie-break examples.

    Checks:
        explore(p, u).error is not None; format_run(error) == run;
        error.rule == rule; error.culprit == culprit; error.states[0] ==
        u.sigma0(); len(error.steps) == len(error.states).

    Setup:
        p = lang.parse_file(EXAMPLES_DIR / f"{name}.py"); u = Universe.of(p).

    Expected:
        The rule, culprit and run of EXPECTED_RUNS, e.g. table/W: rule 1,
        culprit u, run "1, 2, NIC t, 3, 4".

    Spec:
        docs/semantics.md sections 9.3 to 9.5; decisions D1, D2, D3, D7, D8.
    """
    # How to write:
    #   1. p = lang.parse_file(EXAMPLES_DIR / f"{name}.py"); u = model.Universe.of(p)
    #   2. e = explorer.explore(p, u); assert e.error is not None
    #   3. assert explorer.format_run(e.error) == run
    #      assert (e.error.rule, e.error.culprit) == (rule, culprit)
    #   4. assert e.error.states[0] == u.sigma0() and len(e.error.steps) == len(e.error.states)
    pytest.skip("TODO(GG): test_explorer.test_run_of_unsafe_example")


@pytest.mark.parametrize("name", SAFE_EXAMPLES)
def test_safe_example_has_no_error(name: str) -> None:
    """explore() finds no error from s0 in the SAFE examples (blocked waits included).

    Description:
        D and the other SAFE examples contain waits that are blocked until a
        NIC step (D7); a blocked wait is not an error and not a dead end.

    Checks:
        explore(p, u).error is None, and finals is non-empty or the program
        cannot finish (double_buffer_safe loops forever: finals == {}).

    Setup:
        p = lang.parse_file(EXAMPLES_DIR / f"{name}.py"); u = Universe.of(p).

    Expected:
        error None; for table/D finals == {(idle,)}.

    Spec:
        docs/semantics.md sections 5.5 and 9.2; decision D7.
    """
    # How to write:
    #   1. e = explorer.explore(p, u); assert e.error is None.
    #   2. if name == "table/D": assert e.finals == frozenset({(IDLE,)}).
    #   3. if name == "extra/double_buffer_safe": assert e.finals == frozenset()
    #      (while True never exits); otherwise assert e.finals (non-empty).
    pytest.skip("TODO(GG): test_explorer.test_safe_example_has_no_error")


@pytest.mark.parametrize(
    "name, expected", FULL_RUN_CASES, ids=[case[0] for case in FULL_RUN_CASES]
)
def test_complete_error_run(name: str, expected: ErrorRun) -> None:
    """explore() returns the complete ErrorRun: steps, states, rule, culprit, reason.

    Description:
        Beyond the printed text, the steps carry kinds, test outcomes and NIC
        tokens, and states[i] is the state BEFORE steps[i] (used by --trace).

    Checks:
        explore(p, u).error == expected (dataclass equality of all fields).

    Setup:
        p = lang.parse_file(EXAMPLES_DIR / f"{name}.py"); u = Universe.of(p).

    Expected:
        W_RUN, HIDDEN_BRANCH_RUN and SHORTEST_RULE_WINS_RUN; e.g. for W the
        states (idle, idle), (fly(x), idle), (fly(x), fly(x)),
        (fin(x), fly(x)), (idle, fly(x)) and culprit u.

    Spec:
        docs/semantics.md sections 5.6, 9.3 and 10.3; decisions D1, D2, D3, D7.
    """
    # How to write:
    #   1. e = explorer.explore(p, u)
    #   2. assert e.error == expected; on failure compare field by field
    #      (steps, then states, then rule/culprit/reason) for a readable message.
    # Pitfalls:
    #   - The reason text is fixed by docs/semantics.md section 5.6
    #     ("x is written while u=fly(x)", "u is reused while u=fly(y)").
    pytest.skip("TODO(GG): test_explorer.test_complete_error_run")


# ---------------------------------------------------------------------------
# Tests: Step, format_run, successors
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "step, expected", [c[1:] for c in LABEL_CASES], ids=[c[0] for c in LABEL_CASES]
)
def test_step_label(step: Step, expected: str) -> None:
    """Step.label() prints a line number or "NIC t".

    Description:
        The label of a step in a printed run (D1); test outcomes are not
        printed.

    Checks:
        step.label() == expected.

    Setup:
        The steps of LABEL_CASES.

    Expected:
        "3", "12", "2", "NIC t", "NIC token2".

    Spec:
        docs/semantics.md section 9.3; decision D1.
    """
    # How to write:
    #   1. assert step.label() == expected
    pytest.skip("TODO(GG): test_explorer.test_step_label")


@pytest.mark.parametrize(
    "step, expected", [c[1:] for c in ORDER_KEY_CASES], ids=[c[0] for c in ORDER_KEY_CASES]
)
def test_step_order_key(step: Step, expected: Tuple[int, int, str]) -> None:
    """Step.order_key() encodes the D2 order of the successors of one configuration.

    Description:
        Program step before NIC step; for one test, True before False; NIC
        steps by token name. The line is not part of the key.

    Checks:
        step.order_key() == expected; in addition, the keys of the
        ORDER_KEY_CASES sort as action == true < false < NIC t < NIC u.

    Setup:
        The steps of ORDER_KEY_CASES.

    Expected:
        (0, 0, "") for actions and True outcomes; (0, 1, "") for False;
        (1, 0, token) for NIC steps.

    Spec:
        docs/semantics.md section 9.4; decision D2.
    """
    # How to write:
    #   1. assert step.order_key() == expected
    #   2. (once, e.g. for the "nic-u" case) assert
    #      Step(STEP_TEST, 1, None, True).order_key() < Step(STEP_TEST, 1, None, False).order_key()
    #      < NIC_T.order_key() < NIC_U.order_key().
    # Pitfalls:
    #   - An action has branch None: its key must equal that of a True outcome.
    pytest.skip("TODO(GG): test_explorer.test_step_order_key")


@pytest.mark.parametrize(
    "run, expected", [c[1:] for c in FORMAT_RUN_CASES], ids=[c[0] for c in FORMAT_RUN_CASES]
)
def test_format_run(run: ErrorRun, expected: str) -> None:
    """format_run() joins the labels with ", ".

    Description:
        The text printed after "UNSAFE (rule N), run " (D12).

    Checks:
        format_run(run) == expected, and the result is ASCII.

    Setup:
        The hand-built runs of FORMAT_RUN_CASES.

    Expected:
        "1, 2, NIC t, 3, 4" for W_RUN; "1" for a one-step run.

    Spec:
        docs/semantics.md sections 9.3 and 10.1; decisions D1, D12.
    """
    # How to write:
    #   1. text = explorer.format_run(run); assert text == expected and text.isascii()
    pytest.skip("TODO(GG): test_explorer.test_format_run")


@pytest.mark.parametrize(
    "u, cfg, expected", [c[1:] for c in SUCCESSOR_CASES], ids=[c[0] for c in SUCCESSOR_CASES]
)
def test_successors_order(u: Universe, cfg: Config, expected: List[Successor]) -> None:
    """successors() returns exactly the expected list, in the order of decision D2.

    Description:
        Hand-built configurations taken from the examples: the program step
        (or error edge) before NIC steps; True before False; NIC steps by
        token name; a blocked wait has NIC successors only (D7); a finished
        configuration has none (D4); a while True with an empty body leads
        back to the same configuration; an elif If heads the continuation
        (D6).

    Checks:
        successors(u, cfg) == expected (a list, compared element by element:
        steps, next configurations, and Err values with rule, token and
        reason).

    Setup:
        The universes, configurations and lists of SUCCESSOR_CASES.

    Expected:
        For "nic-by-token-name" (extra/nic_order after line 2, u sent first):
        [NIC t, NIC u], not [NIC u, NIC t].

    Spec:
        docs/semantics.md sections 5.2, 5.5, 6.1, 9.2 and 9.4; decisions D2,
        D4, D6, D7, D8.
    """
    # How to write:
    #   1. got = explorer.successors(u, cfg)
    #   2. assert isinstance(got, list) and got == expected
    #   3. assert [s.order_key() for s, _ in got] is strictly increasing.
    # Pitfalls:
    #   - Compare lists, not sets: the order is the point of this test.
    pytest.skip("TODO(GG): test_explorer.test_successors_order")


@pytest.mark.parametrize("name", ALL_EXAMPLES)
def test_successor_order_on_every_reachable_configuration(name: str) -> None:
    """On every reachable configuration of every example, successors() is well formed.

    Description:
        A property check over the whole reachable graph, from every start
        state of S: the list is sorted by order_key, program steps first,
        finished configurations have no successors (D4), every unfinished
        configuration has at least one (no configuration is stuck, D7), and
        NIC steps keep the continuation.

    Checks:
        For every configuration (k, s) reachable from (p.body, s1) for any s1
        in S: keys strictly increase; k == () iff the list is empty; every
        NIC successor is (k, s2) with s2 from model.nic_steps(u, s) in the
        same order; at most one action step and at most two test steps.

    Setup:
        p = lang.parse_file(...); u = Universe.of(p); a BFS over successors()
        from every state of u.all_states().

    Expected:
        No violation on any of the 32 examples.

    Spec:
        docs/semantics.md sections 9.1 and 9.2; decisions D2, D4, D7.
    """
    # How to write:
    #   1. starts = [(p.body, s) for s in u.all_states()]
    #      seen = set(starts); todo = deque(starts)
    #   2. while todo: c = todo.popleft(); succ = explorer.successors(u, c)
    #        keys = [st.order_key() for st, _ in succ]; assert keys == sorted(set(keys))
    #        assert (c[0] == ()) == (succ == [])
    #        nic = [(st.token, nxt) for st, nxt in succ if st.kind == STEP_NIC]
    #        assert nic == [(t, (c[0], s2)) for t, s2 in model.nic_steps(u, c[1])] if c[0] else []
    #        enqueue every non-Err successor not seen yet.
    # Pitfalls:
    #   - Use a deque/list as the queue, never a set: a failure message should
    #     name the same configuration in every process.
    pytest.skip("TODO(GG): test_explorer.test_successor_order_on_every_reachable_configuration")


def test_successors_rejects_a_non_statement() -> None:
    """successors() and explore() raise TypeError for a continuation that is not a statement.

    Description:
        The Raises clause of explorer.successors and explorer.explore.

    Checks:
        explorer.successors(U_T_X, BAD_CONFIG) raises TypeError.

    Setup:
        BAD_CONFIG: a continuation holding the string "not a statement".

    Expected:
        TypeError.

    Spec:
        explorer.successors docstring (Raises).
    """
    # How to write:
    #   1. with pytest.raises(TypeError): explorer.successors(U_T_X, BAD_CONFIG)
    pytest.skip("TODO(GG): test_explorer.test_successors_rejects_a_non_statement")


def test_rebuild_follows_parent_links() -> None:
    """_rebuild() turns a parent map into the steps and the states before them.

    Description:
        Unit test of the private helper used by explore() on a hand-built
        parent map (table/B: start, line 1, NIC t).

    Checks:
        _rebuild(REBUILD_PARENT, _B_C2) == ((Step act 1, NIC t), ((idle,),
        (fly(x),))); _rebuild(REBUILD_PARENT, _B_C0) == ((), ()); a
        configuration missing from the map raises KeyError.

    Setup:
        REBUILD_PARENT, _B_C0, _B_C1, _B_C2.

    Expected:
        As under Checks.

    Spec:
        explorer._rebuild docstring; docs/semantics.md section 9.4.
    """
    # How to write:
    #   1. steps, states = explorer._rebuild(REBUILD_PARENT, _B_C2)
    #      assert steps == (Step(STEP_ACT, 1, None, None), NIC_T)
    #      assert states == ((IDLE,), (FLY_X,))
    #   2. assert explorer._rebuild(REBUILD_PARENT, _B_C0) == ((), ())
    #   3. with pytest.raises(KeyError): explorer._rebuild(REBUILD_PARENT, ((), (IDLE,)))
    pytest.skip("TODO(GG): test_explorer.test_rebuild_follows_parent_links")


# ---------------------------------------------------------------------------
# Tests: searches
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name, start, rule, run, finals",
    [c[1:] for c in START_STATE_CASES],
    ids=[c[0] for c in START_STATE_CASES],
)
def test_explore_from_start_state(
    name: str,
    start: State,
    rule: Optional[int],
    run: Optional[str],
    finals: Optional[FrozenSet[State]],
) -> None:
    """explore(p, u, start) searches from the given state, not from s0.

    Description:
        compare.py checks (b) and (c) start the explorer in every state of S.
        D is SAFE from s0 but breaks rule 2 at once from fly(x); wait_idle's
        run from fly(x) starts with a NIC step.

    Checks:
        With an expected rule: error.rule == rule, format_run(error) == run
        and error.states[0] == start. Without: error is None and
        explore(p, u, start, full=True).finals == finals.

    Setup:
        p = lang.parse_file(EXAMPLES_DIR / f"{name}.py"); u = Universe.of(p).

    Expected:
        See START_STATE_CASES.

    Spec:
        docs/semantics.md sections 8.4 (wp(D, S) = {idle, fin(x)}) and 9.1;
        decision D7; explorer.explore docstring (start).
    """
    # How to write:
    #   1. e = explorer.explore(p, u, start)
    #   2. if rule is None: assert e.error is None
    #          assert explorer.explore(p, u, start, full=True).finals == finals
    #      else: assert e.error is not None and e.error.rule == rule
    #            assert explorer.format_run(e.error) == run and e.error.states[0] == start
    pytest.skip("TODO(GG): test_explorer.test_explore_from_start_state")


@pytest.mark.parametrize(
    "source, expected", [c[1:] for c in FINALS_CASES], ids=[c[0] for c in FINALS_CASES]
)
def test_finals_without_nic_steps_after_the_end(source: str, expected: FrozenSet[State]) -> None:
    """The final states contain no state that only a NIC step after the end reaches.

    Description:
        The end of the program is not a NIC point (D4): "t = send(x)" finishes
        in fly(x) only, never in fin(x). The finals also follow the atomic
        evaluation of conditions (docs/semantics.md section 6.3). An explorer
        that lets the NIC act after the end keeps every verdict, so only this
        test and compare check (c) catch it (mutants V10 and S2).

    Checks:
        explore(p, u, full=True).finals == expected, and the same set comes
        from explore(p, u) (these programs have no error, so the search
        visits everything).

    Setup:
        p = lang.parse(source); u = Universe.of(p).

    Expected:
        See FINALS_CASES; e.g. {fly(x)} for "t = send(x)".

    Spec:
        docs/semantics.md sections 6.1, 6.3 and 9.6; decision D4.
    """
    # How to write:
    #   1. p = lang.parse(source); u = model.Universe.of(p)
    #   2. full = explorer.explore(p, u, full=True); assert full.error is None
    #   3. assert full.finals == expected and explorer.explore(p, u).finals == expected
    pytest.skip("TODO(GG): test_explorer.test_finals_without_nic_steps_after_the_end")


@pytest.mark.parametrize(
    "source, n_configs, n_conts, finals",
    [c[1:] for c in LOOP_CASES],
    ids=[c[0] for c in LOOP_CASES],
)
def test_explore_terminates_on_endless_loops(
    source: str, n_configs: int, n_conts: int, finals: FrozenSet[State]
) -> None:
    """explore() terminates on "while True: pass" and similar loops.

    Description:
        The true outcome of "while True:" with an empty body leads back to the
        same configuration, which is never enqueued twice (proposal "Explorer":
        "breadth-first search can terminate"; Result 3).

    Checks:
        explore(p, u) returns; error is None; (n_configs, n_conts, finals)
        are as expected; the same holds with full=True.

    Setup:
        p = lang.parse(source); u = Universe.of(p).

    Expected:
        See LOOP_CASES; "while True: pass" has exactly one configuration and
        no final state.

    Spec:
        docs/semantics.md sections 8.5 and 9.2; proposal Result 3.
    """
    # How to write:
    #   1. p = lang.parse(source); u = model.Universe.of(p)
    #   2. for full in (False, True):
    #          e = explorer.explore(p, u, full=full)
    #          assert e.error is None
    #          assert (e.n_configs, e.n_conts, e.finals) == (n_configs, n_conts, finals)
    # Pitfalls:
    #   - There is no timeout plugin: a BFS that re-enqueues a discovered
    #     configuration hangs here instead of failing. Run this file alone
    #     first when changing explore().
    pytest.skip("TODO(GG): test_explorer.test_explore_terminates_on_endless_loops")


@pytest.mark.parametrize(
    "name, full, n_configs, n_conts", [c[1:] for c in COUNT_CASES], ids=[c[0] for c in COUNT_CASES]
)
def test_exact_counts(name: str, full: bool, n_configs: int, n_conts: int) -> None:
    """n_configs and n_conts count the discovered configurations and continuations.

    Description:
        Exact counts on small examples; they follow from the semantics and
        from stopping at the first error edge (full=False).

    Checks:
        (explore(p, u, full=full).n_configs, .n_conts) == (n_configs, n_conts).

    Setup:
        p = lang.parse_file(EXAMPLES_DIR / f"{name}.py"); u = Universe.of(p).

    Expected:
        C: 5 and 3; L1 full: 11 and 4; L1 stopped: 8 and 4; empty: 1 and 1.

    Spec:
        explorer.Exploration docstring; cli.render and cli.render_stats
        docstrings (the same numbers); docs/semantics.md section 8.5.
    """
    # How to write:
    #   1. e = explorer.explore(p, u, full=full)
    #   2. assert (e.n_configs, e.n_conts) == (n_configs, n_conts)
    # Pitfalls:
    #   - The stopped count (8 for L1) depends on stopping AT the error edge:
    #     the NIC successors of the configuration in which the error happens
    #     are generated after it and must not be discovered.
    pytest.skip("TODO(GG): test_explorer.test_exact_counts")


@pytest.mark.parametrize(
    "name, rule, culprit, run", EXPECTED_RUNS, ids=[case[0] for case in EXPECTED_RUNS]
)
def test_full_search_keeps_the_first_error(name: str, rule: int, culprit: str, run: str) -> None:
    """full=True visits everything but returns the same (first) error.

    Description:
        compare.py uses full=True for complete final states and Result 3
        counts; the printed run must not depend on it.

    Checks:
        explore(p, u, full=True).error == explore(p, u).error and
        full.n_configs >= stopped.n_configs and full.n_conts >= stopped.n_conts.

    Setup:
        The UNSAFE examples of EXPECTED_RUNS.

    Expected:
        Equal errors.

    Spec:
        explorer.explore docstring (Effects: the error does not depend on
        full); docs/semantics.md section 9.6.
    """
    # How to write:
    #   1. stopped = explorer.explore(p, u); full = explorer.explore(p, u, full=True)
    #   2. assert full.error == stopped.error
    #   3. assert full.n_configs >= stopped.n_configs and full.n_conts >= stopped.n_conts
    # Pitfalls:
    #   - With full=True explore() must keep the FIRST error, never a later one.
    pytest.skip("TODO(GG): test_explorer.test_full_search_keeps_the_first_error")


@pytest.mark.parametrize(
    "name, rule, culprit, run", EXPECTED_RUNS, ids=[case[0] for case in EXPECTED_RUNS]
)
def test_error_run_replays_through_successors(name: str, rule: int, culprit: str, run: str) -> None:
    """The printed run satisfies the representation invariant of ErrorRun.

    Description:
        Following the steps of the run with successors() from
        (p.body, states[0]) reproduces states[i + 1] after every step, and the
        last step is the error edge Err(rule, culprit, reason).

    Checks:
        For i < len(steps) - 1: the successor of the current configuration
        labelled steps[i] exists and its state is states[i + 1]; the last
        step's successor is an Err equal to Err(error.rule, error.culprit,
        error.reason).

    Setup:
        The UNSAFE examples of EXPECTED_RUNS.

    Expected:
        Every run replays.

    Spec:
        explorer.ErrorRun docstring (Representation invariant);
        docs/semantics.md section 9.3.
    """
    # How to write:
    #   1. e = explorer.explore(p, u).error; c = (p.body, e.states[0])
    #   2. for i, step in enumerate(e.steps):
    #          matches = [nxt for st, nxt in explorer.successors(u, c) if st == step]
    #          assert len(matches) == 1; nxt = matches[0]
    #          if i < len(e.steps) - 1: assert nxt[1] == e.states[i + 1]; c = nxt
    #          else: assert nxt == model.Err(e.rule, e.culprit, e.reason)
    pytest.skip("TODO(GG): test_explorer.test_error_run_replays_through_successors")


@pytest.mark.parametrize("name", ALL_EXAMPLES)
def test_configuration_bounds(name: str) -> None:
    """A full search visits at most program_points * |S| configurations (Result 3).

    Description:
        Every continuation starts at its own program point (or is the end),
        so a full search from any start state discovers at most
        program_points(p) continuations and at most program_points(p) * |S|
        configurations.

    Checks:
        For every start state s in u.all_states(), e = explore(p, u, s,
        full=True): 1 <= e.n_conts <= program_points(p) and e.n_conts <=
        e.n_configs <= min(program_points(p) * |S|, e.n_conts * |S|).

    Setup:
        p = lang.parse_file(...); u = Universe.of(p); |S| = u.state_count().

    Expected:
        No violation on any example.

    Spec:
        proposal Result 3; docs/semantics.md sections 8.5 and 13 (item 2);
        explorer.Exploration docstring (Representation invariant).
    """
    # How to write:
    #   1. pp = lang.program_points(p); n = u.state_count()
    #   2. for s in u.all_states():
    #          e = explorer.explore(p, u, s, full=True)
    #          assert 1 <= e.n_conts <= pp
    #          assert e.n_conts <= e.n_configs <= min(pp * n, e.n_conts * n)
    # Pitfalls:
    #   - Use full=True: a search stopped at the first error says nothing
    #     about the bound.
    pytest.skip("TODO(GG): test_explorer.test_configuration_bounds")


# ---------------------------------------------------------------------------
# Tests: determinism and the exhaustive D2 check
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "args", [c[1] for c in DETERMINISM_COMMANDS], ids=[c[0] for c in DETERMINISM_COMMANDS]
)
def test_output_is_independent_of_hash_seed(args: Tuple[str, ...]) -> None:
    """The CLI prints the same bytes under PYTHONHASHSEED 0, 1 and 12345.

    Description:
        Python randomises string hashing per process, so any output that
        depends on the iteration order of a set (or of a dict filled in such
        an order) changes between runs. The goldens are hand-computed, so the
        printed run must be unique (D2). The test runs the CLI on the whole
        examples directory in subprocesses with different hash seeds.

    Checks:
        For every seed of DETERMINISM_SEEDS, "python -m cereal.cli <args>"
        exits with the same code and writes byte-for-byte the same stdout;
        that stdout is non-empty ASCII and the exit code is 1 (some examples
        are UNSAFE and nothing worse happens, D13).

    Setup:
        subprocess.run([sys.executable, "-m", "cereal.cli", *args],
        cwd=REPO_ROOT, env=dict(os.environ, PYTHONHASHSEED=seed),
        capture_output=True, timeout=SUBPROCESS_TIMEOUT).

    Expected:
        Identical (returncode, stdout) pairs for the three seeds.

    Spec:
        docs/semantics.md sections 9.4 (last paragraph) and 10; decisions D2,
        D12, D13; docs/evaluation.md section 1.4.
    """
    # How to write:
    #   1. results = []
    #      for seed in DETERMINISM_SEEDS:
    #          env = dict(os.environ, PYTHONHASHSEED=seed)
    #          done = subprocess.run([sys.executable, "-m", "cereal.cli", *args],
    #                                cwd=REPO_ROOT, env=env, capture_output=True,
    #                                timeout=SUBPROCESS_TIMEOUT)
    #          results.append((done.returncode, done.stdout))
    #   2. assert all(r == results[0] for r in results)
    #   3. code, out = results[0]; assert out and out.decode("ascii"); assert code == 1
    # Pitfalls:
    #   - Compare bytes: on Windows text mode would hide "\r\n" differences.
    #   - Use sys.executable (the interpreter running pytest), not "python":
    #     Windows may only have "py", macOS/Linux "python3".
    #   - Set the environment explicitly; PYTHONHASHSEED must reach the child.
    pytest.skip("TODO(GG): test_explorer.test_output_is_independent_of_hash_seed")


@pytest.mark.parametrize("name", D2_CASES)
def test_bfs_run_is_least_shortest_run(name: str) -> None:
    """The printed run is the least shortest error run in the order of D2 (exhaustive).

    Description:
        Enumerates EVERY shortest error run from s0 with shortest_error_runs
        (independent of explore()), sorts them by their tuples of
        Step.order_key(), and requires the BFS run to be the least. The keys
        compare step sequences, not printed line numbers: hidden_branch's
        "1, 2, 3, 7, 8, 9" has smaller lines but a larger key.

    Checks:
        runs = shortest_error_runs(p, u, u.sigma0(), MAX_EXHAUSTIVE_STEPS) is
        non-empty; exactly one run has the least key; explore(p, u).error has
        the same steps, the same length, and the rule and culprit of that
        run's Err (D3).

    Setup:
        The examples of D2_CASES (hidden_branch, nic_order, two_nic_steps,
        tie_rule, W).

    Expected:
        The least run is the golden run of EXPECTED_RUNS for each example.

    Spec:
        docs/semantics.md section 9.4; decisions D1, D2, D3;
        docs/architecture.md sections 3.4 (class 3) and 9.
    """
    # How to write:
    #   1. p = lang.parse_file(EXAMPLES_DIR / f"{name}.py"); u = model.Universe.of(p)
    #   2. runs = shortest_error_runs(p, u, u.sigma0(), MAX_EXHAUSTIVE_STEPS); assert runs
    #   3. The key of a run (steps, err) is tuple(step.order_key() for step in steps):
    #      ordered = sorted(runs, key=lambda r: tuple(st.order_key() for st in r[0]))
    #      best_steps, best_err = ordered[0]
    #      assert len(ordered) == 1 or the key of ordered[0] < the key of ordered[1]
    #      (two different runs from one start differ at two successors of one
    #      configuration, whose keys differ, so the least run is unique).
    #   4. e = explorer.explore(p, u).error
    #      assert e.steps == best_steps and (e.rule, e.culprit) == (best_err.rule, best_err.token)
    #   5. assert explorer.format_run(e) == the run of EXPECTED_RUNS for name.
    pytest.skip("TODO(GG): test_explorer.test_bfs_run_is_least_shortest_run")


def test_bfs_run_is_least_on_random_programs() -> None:
    """The exhaustive D2 check also holds on random programs of compare's generator.

    Description:
        The same check as test_bfs_run_is_least_shortest_run on the first
        D2_RANDOM_N programs of seed D2_RANDOM_SEED, for every UNSAFE program
        whose printed run has at most MAX_EXHAUSTIVE_STEPS steps. (The
        prototype checked 945 such programs of 3000 with seed 7; this check
        validates the BFS mechanism, the goldens pin the successor order.)

    Checks:
        For every such program: the BFS run is the least shortest error run
        (as in test_bfs_run_is_least_shortest_run); at least
        D2_RANDOM_MIN_CHECKED programs were checked.

    Setup:
        source = compare.gen_source(compare.program_rng(D2_RANDOM_SEED, i),
        compare.DEFAULT_CONFIG); p = lang.parse(source); u = Universe.of(p).

    Expected:
        No counterexample; a failure prints the source and "seed:index".

    Spec:
        docs/semantics.md section 9.4; decision D2; docs/architecture.md
        section 9 ("Tie-break").
    """
    # How to write:
    #   1. checked = 0
    #      for i in range(D2_RANDOM_N):
    #          source = compare.gen_source(compare.program_rng(D2_RANDOM_SEED, i),
    #                                      compare.DEFAULT_CONFIG)
    #          p = lang.parse(source); u = model.Universe.of(p)
    #          e = explorer.explore(p, u).error
    #          if e is None or len(e.steps) > MAX_EXHAUSTIVE_STEPS: continue
    #          checked += 1
    #          runs = shortest_error_runs(p, u, u.sigma0(), MAX_EXHAUSTIVE_STEPS)
    #          best = min(runs, key=lambda r: tuple(st.order_key() for st in r[0]))
    #          assert e.steps == best[0] and e.rule == best[1].rule, (
    #              f"program {D2_RANDOM_SEED}:{i}\n{source}")
    #   2. assert checked >= D2_RANDOM_MIN_CHECKED
    # Pitfalls:
    #   - Time it: with the shortest-path DAG of shortest_error_runs this took
    #     0.1 s in a throwaway implementation (95 of the 300 programs checked);
    #     plain path enumeration up to 9 steps can be much slower.
    pytest.skip("TODO(GG): test_explorer.test_bfs_run_is_least_on_random_programs")
