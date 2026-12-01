"""test_checker.py -- tests of the backwards checker: worked wp examples, fixpoints, bounds.

Role:
    Checks cereal/checker.py on its own, without the explorer:
      - the proposal's worked examples with one token t and one buffer x:
        wp(x = 1, S) = {idle, fin(x)}, wp(B, S) = {}, wp(wait(t); x = 1, S) = S,
        and wp(D, S) = {idle, fin(x)} (not S: correction 5), plus more
        hand-computed cases: a blocked wait is vacuously fine (D7), no NIC
        step after the end and a NIC point before every test (D4), E, G, L1;
      - the greatest fixpoint: wp(while True: pass, Q) = S for every Q;
      - pre_N: exact values, properties, and a closure that needs two NIC
        steps (the golden double_nic's bug, in miniature);
      - the fixpoint statistics of Result 3 (exact rounds of small loops,
        rounds <= |S| + 1 everywhere) and both InvariantViolation paths;
      - properties on random programs from compare's generator: monotone and
        conjunctive in Q, below wp(P, S), and the sequence rule;
      - the verdict of every example program and of small inline programs;
        is_safe and wp use the Universe they are given;
      - the P2 helpers annotate (the wp before each program point) and wp_seq.
    Most cases use hand-built ASTs, so they can run before lang.py is done
    (docs/architecture.md section 5, milestone D1-D3). Agreement with the explorer is
    NOT tested here: tests/test_compare.py and cli.analyze do that.

Depends on:
    pytest; cereal.checker; cereal.lang (node classes; parse and parse_file
    for the example tests); cereal.model (Universe, State); cereal.compare
    (only its random program generator: gen_source, program_rng,
    DEFAULT_CONFIG); Python standard library (ast, pathlib, random, typing).
    conftest fixtures u_1t1b, u_2t2b, parse_src, rng.

Must not import:
    cereal.explorer, cereal.cli (directly): the checker is tested on its own;
    its agreement with the explorer is the job of tests/test_compare.py.
    (cereal.compare imports the explorer, but this file uses only compare's
    program generator.)

Public API:
    - States and sets with one token t and one buffer x: S_IDLE, S_FLY, S_FIN,
      ALL_1T1B, EMPTY, IDLE_OR_FIN, FLY_OR_FIN; two-token statuses IDLE_ST,
      FLY_X, FIN_X, FLY_Y, FIN_Y.
    - Hand-built bodies and programs of the examples: BODY_B, BODY_D, BODY_E,
      BODY_G, BODY_G_SAFE, BODY_L1, BODY_L1_SAFE, BODY_UNREACHABLE, BODY_POLL;
      PROGRAM_B, PROGRAM_D, PROGRAM_E, PROGRAM_G, PROGRAM_G_SAFE, PROGRAM_L1,
      PROGRAM_L1_SAFE, PROGRAM_UNREACHABLE, PROGRAM_EMPTY, P_WRITE.
    - Specification data: WP_CASES, SUBSETS_1T1B, PRE_N_1T1B, CLOSURE_BOTH_FLY,
      PRE_N_2T2B, TEST_SPLIT_CASES, ROUNDS_CASES, VIOLATION_LOOP,
      NON_STATEMENTS, HAND_BUILT_VERDICTS,
      EXAMPLE_BODIES, EXAMPLE_VERDICTS, SMALL_PROGRAMS, ATOMIC_BODY, ATOMIC_Q,
      INTERLEAVED_FINAL, ANNOTATE_CASES, WP_SEQ_CASES, PROPERTY_SEED,
      N_PROPERTY_PROGRAMS; collected at import: EXAMPLE_FILES, EXAMPLE_KEYS.
    - Tests: see the test_* functions below, grouped by section.

Spec:
    proposal "Checker", Results 1 and 3; docs/semantics.md sections 5.5
    (blocked), 6 (NIC points, atomic conditions), 7 (b+ and b-), 8 (wp, pre_N,
    greatest fixpoint, worked examples, bounds) and 13 (corrections 2, 4, 5);
    decisions D4, D5, D6, D7, D10; docs/evaluation.md section 6.3 (mutants
    V1-V8 and S2).
"""

from __future__ import annotations

import ast  # noqa: F401  (test_checker_has_no_assert_statements parses cereal/checker.py)
import random
from pathlib import Path
from typing import Callable, Tuple

import pytest

from cereal import checker, compare, lang  # noqa: F401  (functions under test; random programs)
from cereal.checker import StateSet
from cereal.lang import Block, Const, Done, If, Maybe, Not, Or, Program, Send, Wait, While, Write
from cereal.model import State, Universe

# ---------------------------------------------------------------------------
# States and sets of states, spelled as docs/semantics.md section 4 writes them
# ---------------------------------------------------------------------------

IDLE_ST = ("idle", None)
FLY_X = ("fly", "x")
FIN_X = ("fin", "x")
FLY_Y = ("fly", "y")
FIN_Y = ("fin", "y")

#: The three states with one token t and one buffer x.
S_IDLE: State = (IDLE_ST,)
S_FLY: State = (FLY_X,)
S_FIN: State = (FIN_X,)

#: S for one token t and one buffer x.
ALL_1T1B: StateSet = frozenset({S_IDLE, S_FLY, S_FIN})
#: The empty set of states (written {} in the documents).
EMPTY: StateSet = frozenset()
#: {idle, fin(x)}: the proposal's wp(x = 1, S).
IDLE_OR_FIN: StateSet = frozenset({S_IDLE, S_FIN})
#: {fly(x), fin(x)}: N*(fly(x)).
FLY_OR_FIN: StateSet = frozenset({S_FLY, S_FIN})

# ---------------------------------------------------------------------------
# Hand-built ASTs of example programs (equal to lang.parse of the files;
# test_hand_built_bodies_match_examples keeps them in sync)
# ---------------------------------------------------------------------------

#: examples/table/B.py: t = send(x) / x = 1.
BODY_B: Block = (Send(1, "t", "x"), Write(2, "x"))
#: examples/table/D.py: t = send(x) / wait(t) / x = 1.
BODY_D: Block = (Send(1, "t", "x"), Wait(2, "t"), Write(3, "x"))
#: examples/table/E.py: t = send(x) / x = 1 / while True: / pass.
BODY_E: Block = (Send(1, "t", "x"), Write(2, "x"), While(3, Const(True), ()))
#: examples/table/G.py: t = send(x) / if done(t): / pass / else: / x = 1.
BODY_G: Block = (Send(1, "t", "x"), If(2, Done("t"), (), (Write(5, "x"),)))
#: examples/table/G_safe.py: t = send(x) / if done(t): / x = 1 / else: / pass.
BODY_G_SAFE: Block = (Send(1, "t", "x"), If(2, Done("t"), (Write(3, "x"),), ()))
#: examples/table/L1.py: while maybe(): / x = 1 / t = send(x).
BODY_L1: Block = (While(1, Maybe(), (Write(2, "x"), Send(3, "t", "x"))),)
#: examples/table/L1_safe.py: L1 with wait(t) at the end of the loop body.
BODY_L1_SAFE: Block = (While(1, Maybe(), (Write(2, "x"), Send(3, "t", "x"), Wait(4, "t"))),)
#: examples/coverage/unreachable_after_loop.py: t = send(x) / while True: / pass / x = 1.
BODY_UNREACHABLE: Block = (Send(1, "t", "x"), While(2, Const(True), ()), Write(4, "x"))
#: A polling loop alone (not an example file): while not done(t): / pass.
BODY_POLL: Block = (While(1, Not(Done("t")), ()),)

#: The examples whose hand-built body is used above, by "<directory>/<name>".
EXAMPLE_BODIES = {
    "table/B": BODY_B,
    "table/D": BODY_D,
    "table/E": BODY_E,
    "table/G": BODY_G,
    "table/G_safe": BODY_G_SAFE,
    "table/L1": BODY_L1,
    "table/L1_safe": BODY_L1_SAFE,
    "coverage/unreachable_after_loop": BODY_UNREACHABLE,
}

PROGRAM_B = Program(BODY_B, ("t",), ("x",), ("t = send(x)", "x = 1"))
PROGRAM_D = Program(BODY_D, ("t",), ("x",), ("t = send(x)", "wait(t)", "x = 1"))
PROGRAM_E = Program(BODY_E, ("t",), ("x",), ("t = send(x)", "x = 1", "while True:", "    pass"))
PROGRAM_G = Program(
    BODY_G, ("t",), ("x",), ("t = send(x)", "if done(t):", "    pass", "else:", "    x = 1")
)
PROGRAM_G_SAFE = Program(
    BODY_G_SAFE, ("t",), ("x",), ("t = send(x)", "if done(t):", "    x = 1", "else:", "    pass")
)
PROGRAM_L1 = Program(BODY_L1, ("t",), ("x",), ("while maybe():", "    x = 1", "    t = send(x)"))
PROGRAM_L1_SAFE = Program(
    BODY_L1_SAFE,
    ("t",),
    ("x",),
    ("while maybe():", "    x = 1", "    t = send(x)", "    wait(t)"),
)
PROGRAM_UNREACHABLE = Program(
    BODY_UNREACHABLE, ("t",), ("x",), ("t = send(x)", "while True:", "    pass", "x = 1")
)
#: The empty program: no tokens, no buffers, S = {()}.
PROGRAM_EMPTY = Program((), (), (), ())
#: "x = 1" alone: no tokens, so Universe.of(P_WRITE) has the single state ().
P_WRITE = Program((Write(1, "x"),), (), ("x",), ("x = 1",))

# ---------------------------------------------------------------------------
# Worked examples (docs/semantics.md section 8.4) and more hand-computed wp
# values; universe: one token t, one buffer x
# ---------------------------------------------------------------------------

#: (case id, block, postcondition q, expected Checker(u_1t1b).wp(block, q)).
WP_CASES: Tuple[Tuple[str, Block, StateSet, StateSet], ...] = (
    # The proposal's three worked examples, and wp(D, S) (correction 5).
    ("write_S", (Write(1, "x"),), ALL_1T1B, IDLE_OR_FIN),
    ("B_S", BODY_B, ALL_1T1B, EMPTY),
    ("D_suffix_wait_write_S", BODY_D[1:], ALL_1T1B, ALL_1T1B),
    ("D_S", BODY_D, ALL_1T1B, IDLE_OR_FIN),
    # From fly(x) a send breaks rule 2.
    ("send_S", (Send(1, "t", "x"),), ALL_1T1B, IDLE_OR_FIN),
    # No NIC step after the end: the send ends in fly(x), which is in q.
    ("send_to_fly_no_nic_after_end", (Send(1, "t", "x"),), frozenset({S_FLY}), IDLE_OR_FIN),
    # A blocked wait is vacuously fine (D7): wp(wait(t), {idle}) = S.
    ("wait_to_idle_blocked_is_fine", (Wait(1, "t"),), frozenset({S_IDLE}), ALL_1T1B),
    ("wait_to_fly_or_fin", (Wait(1, "t"),), FLY_OR_FIN, EMPTY),
    ("write_to_idle", (Write(1, "x"),), frozenset({S_IDLE}), frozenset({S_IDLE})),
    # The empty block is skip, without any NIC step: wp((), q) = q.
    ("skip_keeps_fly", (), frozenset({S_FLY}), frozenset({S_FLY})),
    # E is UNSAFE: the bad write comes before the endless loop.
    ("E_S", BODY_E, ALL_1T1B, EMPTY),
    # The write after an endless loop is unreachable (greatest fixpoint).
    ("unreachable_after_loop_S", BODY_UNREACHABLE, ALL_1T1B, IDLE_OR_FIN),
    ("polling_loop_to_fin", BODY_POLL, frozenset({S_FIN}), FLY_OR_FIN),
    ("G_S", BODY_G, ALL_1T1B, EMPTY),
    ("G_safe_S", BODY_G_SAFE, ALL_1T1B, IDLE_OR_FIN),
    ("L1_S", BODY_L1, ALL_1T1B, EMPTY),
    ("L1_safe_S", BODY_L1_SAFE, ALL_1T1B, IDLE_OR_FIN),
    ("if_done_write_S", (If(1, Done("t"), (Write(2, "x"),), ()),), ALL_1T1B, ALL_1T1B),
    # maybe() can take both branches: A = wp(then, q) & wp(else, q).
    ("if_maybe_write_S", (If(1, Maybe(), (Write(2, "x"),), ()),), ALL_1T1B, IDLE_OR_FIN),
    # The NIC may finish t right before the test (D4): from fly(x) the run can
    # take the true branch and end in fin(x), outside q.
    (
        "nic_point_before_test",
        (If(1, Done("t"), (Write(2, "x"),), ()),),
        frozenset({S_FLY}),
        EMPTY,
    ),
)

#: Every subset of S with one token t and one buffer x: (case id, subset).
SUBSETS_1T1B: Tuple[Tuple[str, StateSet], ...] = (
    ("empty", EMPTY),
    ("idle", frozenset({S_IDLE})),
    ("fly", frozenset({S_FLY})),
    ("fin", frozenset({S_FIN})),
    ("idle_fly", frozenset({S_IDLE, S_FLY})),
    ("idle_fin", IDLE_OR_FIN),
    ("fly_fin", FLY_OR_FIN),
    ("all", ALL_1T1B),
)

#: (case id, a, expected pre_n(a)) with one token t and one buffer x, for all 8
#: subsets: N*(idle) = {idle}, N*(fly(x)) = {fly(x), fin(x)}, N*(fin(x)) = {fin(x)}.
PRE_N_1T1B: Tuple[Tuple[str, StateSet, StateSet], ...] = (
    ("empty", EMPTY, EMPTY),
    ("idle", frozenset({S_IDLE}), frozenset({S_IDLE})),
    ("fly", frozenset({S_FLY}), EMPTY),
    ("fin", frozenset({S_FIN}), frozenset({S_FIN})),
    ("idle_fly", frozenset({S_IDLE, S_FLY}), frozenset({S_IDLE})),
    ("idle_fin", IDLE_OR_FIN, IDLE_OR_FIN),
    ("fly_fin", FLY_OR_FIN, FLY_OR_FIN),
    ("all", ALL_1T1B, ALL_1T1B),
)

#: N*((fly(x), fly(y))) with tokens (t, u) and buffers (x, y): four states.
CLOSURE_BOTH_FLY: StateSet = frozenset(
    {(FLY_X, FLY_Y), (FIN_X, FLY_Y), (FLY_X, FIN_Y), (FIN_X, FIN_Y)}
)

#: (case id, a, expected pre_n(a)) with tokens (t, u) and buffers (x, y).
#: "two_steps_needed" is {} only because (fin(x), fin(y)) is two NIC steps away
#: from (fly(x), fly(y)): a one-step pre_N would keep (fly(x), fly(y)).
PRE_N_2T2B: Tuple[Tuple[str, StateSet, StateSet], ...] = (
    ("whole_closure_kept", CLOSURE_BOTH_FLY, CLOSURE_BOTH_FLY),
    ("two_steps_needed", CLOSURE_BOTH_FLY - {(FIN_X, FIN_Y)}, EMPTY),
    (
        "idle_kept_flying_dropped",
        frozenset({(IDLE_ST, IDLE_ST), (IDLE_ST, FLY_X)}),
        frozenset({(IDLE_ST, IDLE_ST)}),
    ),
)

#: (case id, condition, w_true, w_false, expected Checker._test_split result),
#: one token t and one buffer x. A = {s | (True in vals -> s in w_true) and
#: (False in vals -> s in w_false)}; for maybe() both hold, so A = w_true & w_false.
TEST_SPLIT_CASES: Tuple[Tuple[str, object, StateSet, StateSet, StateSet], ...] = (
    ("maybe_is_intersection", Maybe(), IDLE_OR_FIN, FLY_OR_FIN, frozenset({S_FIN})),
    ("data_condition_is_intersection", Maybe("i < n"), IDLE_OR_FIN, FLY_OR_FIN, frozenset({S_FIN})),
    (
        "done_splits_states",
        Done("t"),
        frozenset({S_IDLE}),
        frozenset({S_FLY}),
        frozenset({S_IDLE, S_FLY}),
    ),
    ("true_ignores_false_side", Const(True), ALL_1T1B, EMPTY, ALL_1T1B),
    ("false_ignores_true_side", Const(False), EMPTY, frozenset({S_FLY}), frozenset({S_FLY})),
    ("not_done", Not(Done("t")), frozenset({S_FLY}), IDLE_OR_FIN, ALL_1T1B),
)

# ---------------------------------------------------------------------------
# Fixpoint statistics (Result 3, corrected: at most |S| + 1 rounds)
# ---------------------------------------------------------------------------

#: (case id, tokens, buffers, block, q, expected wp, expected
#: tuple(stats.loop_rounds)); each entry is (while line, rounds, strict
#: decreases, |S|). Inner loops come first, once per round of the outer loop.
ROUNDS_CASES: Tuple[
    Tuple[str, Tuple[str, ...], Tuple[str, ...], Block, StateSet, StateSet, Tuple[object, ...]],
    ...,
] = (
    # S, {idle, fin(x)}, {}, {}: 3 rounds, 2 strict decreases (checker docstring).
    ("L1", ("t",), ("x",), BODY_L1, ALL_1T1B, EMPTY, ((1, 3, 2, 3),)),
    ("L1_safe", ("t",), ("x",), BODY_L1_SAFE, ALL_1T1B, IDLE_OR_FIN, ((1, 2, 1, 3),)),
    ("E", ("t",), ("x",), BODY_E, ALL_1T1B, EMPTY, ((3, 1, 0, 3),)),
    ("polling_loop", ("t",), ("x",), BODY_POLL, frozenset({S_FIN}), FLY_OR_FIN, ((1, 2, 1, 3),)),
    # |S| = 1 and Q = {}: the bound |S| + 1 = 2 rounds is reached
    # (docs/semantics.md section 8.5).
    ("bound_reached", (), (), (While(1, Maybe(), ()),), EMPTY, EMPTY, ((1, 2, 1, 1),)),
    (
        "bound_not_needed",
        (),
        (),
        (While(1, Maybe(), ()),),
        frozenset({()}),
        frozenset({()}),
        ((1, 1, 0, 1),),
    ),
    (
        "nested_loops",
        (),
        (),
        (While(1, Maybe(), (While(2, Maybe(), ()),)),),
        EMPTY,
        EMPTY,
        ((2, 1, 0, 1), (2, 2, 1, 1), (1, 2, 1, 1)),
    ),
)

#: The loop of the InvariantViolation tests; line 7 must appear in the message.
VIOLATION_LOOP: Block = (While(7, Maybe(), ()),)

#: (case id, value): values that are neither a statement node nor a tuple;
#: Checker.wp raises TypeError.
NON_STATEMENTS: Tuple[Tuple[str, object], ...] = (
    ("source_text", "x = 1"),
    ("condition", Const(True)),
    ("list_instead_of_tuple", [Write(1, "x")]),
    ("none", None),
)

# ---------------------------------------------------------------------------
# Verdicts
# ---------------------------------------------------------------------------

#: (case id, hand-built program, expected is_safe) with one token t, one buffer x.
HAND_BUILT_VERDICTS: Tuple[Tuple[str, Program, bool], ...] = (
    ("B", PROGRAM_B, False),
    ("D", PROGRAM_D, True),
    ("E", PROGRAM_E, False),
    ("G", PROGRAM_G, False),
    ("G_safe", PROGRAM_G_SAFE, True),
    ("L1", PROGRAM_L1, False),
    ("L1_safe", PROGRAM_L1_SAFE, True),
    ("unreachable_after_loop", PROGRAM_UNREACHABLE, True),
    ("empty", PROGRAM_EMPTY, True),
)

#: The verdict of every example (True = SAFE), copied from its hand-computed
#: .expected file; test_example_verdicts_match_goldens keeps the copy honest.
EXAMPLE_VERDICTS = {
    "coverage/data_false_alarm": False,
    "coverage/elif_chain": False,
    "coverage/empty": True,
    "coverage/if_without_else": False,
    "coverage/or_condition": False,
    "coverage/poll_then_write": True,
    "coverage/rule2_loop": False,
    "coverage/server_loop_safe": True,
    "coverage/unreachable_after_loop": True,
    "extra/done_idle": True,
    "extra/double_buffer_bug": False,
    "extra/double_buffer_safe": True,
    "extra/double_nic": False,
    "extra/hidden_branch": False,
    "extra/nic_before_test": False,
    "extra/nic_order": False,
    "extra/poll_then_reuse": True,
    "extra/shortest_rule_wins": False,
    "extra/tie_rule": False,
    "extra/two_nic_steps": False,
    "extra/wait_idle": False,
    "table/B": False,
    "table/C": True,
    "table/D": True,
    "table/E": False,
    "table/G": False,
    "table/G_safe": True,
    "table/H": False,
    "table/L1": False,
    "table/L1_safe": True,
    "table/R": False,
    "table/W": False,
}

#: (case id, inline source, expected is_safe) for small programs that are not
#: example files.
SMALL_PROGRAMS: Tuple[Tuple[str, str, bool], ...] = (
    ("empty", "", True),
    ("write_only", "x = 1\n", True),
    ("send_only", "t = send(x)\n", True),
    ("wait_on_idle_token", "wait(t)\n", True),
    ("same_token_twice", "t = send(x)\nt = send(x)\n", False),
    ("send_wait_send", "t = send(x)\nwait(t)\nt = send(x)\n", True),
    ("guarded_write", "t = send(x)\nif not done(t):\n    wait(t)\nx = 1\n", True),
    ("wait_both_then_write", "t = send(x)\nu = send(x)\nwait(t)\nwait(u)\nx = 1\n", True),
    ("loop_send_wait", "while maybe():\n    t = send(x)\n    wait(t)\n", True),
    ("write_other_buffer", "t = send(x)\ny = 1\n", True),
)

# ---------------------------------------------------------------------------
# Atomic conditions (docs/semantics.md section 6.3); tokens (t, u), buffers (x, y)
# ---------------------------------------------------------------------------

#: t = send(x) / u = send(y) / if done(t) or done(u): / wait(t).
ATOMIC_BODY: Block = (
    Send(1, "t", "x"),
    Send(2, "u", "y"),
    If(3, Or(Done("t"), Done("u")), (Wait(4, "t"),), ()),
)
#: Exactly the final states of ATOMIC_BODY from s0 in the atomic semantics.
ATOMIC_Q: StateSet = frozenset({(FLY_X, FLY_Y), (IDLE_ST, FLY_Y), (IDLE_ST, FIN_Y)})
#: The final state of the real, interleaved run of section 6.3 (done(t) reads
#: false, NIC t, done(u) reads false): NOT in ATOMIC_Q.
INTERLEAVED_FINAL: State = (FIN_X, FLY_Y)

# ---------------------------------------------------------------------------
# P2: annotate and wp_seq
# ---------------------------------------------------------------------------

#: (case id, program, expected checker.annotate(program)): (line, wp before
#: that program point for the postcondition S), sorted by line.
ANNOTATE_CASES: Tuple[Tuple[str, Program, Tuple[Tuple[int, StateSet], ...]], ...] = (
    ("B", PROGRAM_B, ((1, EMPTY), (2, IDLE_OR_FIN))),
    ("D", PROGRAM_D, ((1, IDLE_OR_FIN), (2, ALL_1T1B), (3, IDLE_OR_FIN))),
    ("E", PROGRAM_E, ((1, EMPTY), (2, IDLE_OR_FIN), (3, ALL_1T1B))),
    ("G", PROGRAM_G, ((1, EMPTY), (2, IDLE_OR_FIN), (5, IDLE_OR_FIN))),
    ("L1", PROGRAM_L1, ((1, EMPTY), (2, EMPTY), (3, EMPTY))),
    (
        "L1_safe",
        PROGRAM_L1_SAFE,
        ((1, IDLE_OR_FIN), (2, IDLE_OR_FIN), (3, IDLE_OR_FIN), (4, ALL_1T1B)),
    ),
    (
        "unreachable_after_loop",
        PROGRAM_UNREACHABLE,
        ((1, IDLE_OR_FIN), (2, ALL_1T1B), (4, IDLE_OR_FIN)),
    ),
    ("empty", PROGRAM_EMPTY, ()),
)

#: (case id, continuation, q, expected Checker(u_1t1b).wp_seq(k, q)).
WP_SEQ_CASES: Tuple[Tuple[str, Block, StateSet, StateSet], ...] = (
    # A finished program has no NIC point (D4): wp_seq((), q) is q itself.
    ("finished", (), frozenset({S_FLY}), frozenset({S_FLY})),
    ("D_whole", BODY_D, ALL_1T1B, IDLE_OR_FIN),
    ("D_after_line_1", BODY_D[1:], ALL_1T1B, ALL_1T1B),
    # After a true loop test: body + (the While,) + rest.
    ("L1_safe_after_true_test", BODY_L1_SAFE[0].body + BODY_L1_SAFE, ALL_1T1B, IDLE_OR_FIN),
)

# ---------------------------------------------------------------------------
# Random programs and example files
# ---------------------------------------------------------------------------

#: Seed of the random programs of the property tests: program i is
#: compare.gen_source(compare.program_rng(PROPERTY_SEED, i), compare.DEFAULT_CONFIG),
#: so a failure is replayed with "python -m cereal.compare --replay 7:i".
PROPERTY_SEED = 7
#: Number of random programs per property test (keeps the one command fast).
N_PROPERTY_PROGRAMS = 200

#: The repository root (this file is <repo>/tests/test_checker.py).
REPO_ROOT = Path(__file__).resolve().parent.parent
#: Every example program, sorted by POSIX path (collected at import time).
EXAMPLE_FILES: Tuple[Path, ...] = tuple(
    sorted((REPO_ROOT / "examples").glob("*/*.py"), key=lambda p: p.as_posix())
)
#: "<directory>/<name>" of every example: the parametrize ids and dict keys.
EXAMPLE_KEYS: Tuple[str, ...] = tuple(f"{p.parent.name}/{p.stem}" for p in EXAMPLE_FILES)


# ---------------------------------------------------------------------------
# The Checker object
# ---------------------------------------------------------------------------


def test_checker_init(u_1t1b: Universe) -> None:
    """Check the state of a new Checker.

    Description:
        A Checker fixes its universe, enumerates S once and starts with empty
        statistics.

    Checks:
        ck = checker.Checker(u_1t1b): ck.u is u_1t1b; ck.S ==
        frozenset(u_1t1b.all_states()) == ALL_1T1B and is a frozenset;
        ck.stats == checker.CheckerStats().

    Setup:
        u_1t1b.

    Expected:
        As listed under Checks.

    Spec:
        checker.Checker.__init__ docstring; docs/semantics.md section 4.
    """
    # How to write:
    #   1. ck = checker.Checker(u_1t1b)
    #   2. assert ck.u is u_1t1b
    #   3. assert isinstance(ck.S, frozenset) and ck.S == ALL_1T1B
    #   4. assert ck.stats == checker.CheckerStats()
    pytest.skip("TODO(CG): test_checker.test_checker_init")


def test_checker_stats_defaults() -> None:
    """Check the defaults of CheckerStats and that instances do not share their list.

    Description:
        Every Checker logs into its own CheckerStats; a shared default list
        would mix the fixpoint logs of different checkers.

    Checks:
        CheckerStats() has loop_rounds == [] and wp_calls == 0; appending to
        one instance's loop_rounds leaves another instance's list empty.

    Setup:
        Two CheckerStats() instances.

    Expected:
        Independent, empty logs.

    Spec:
        checker.CheckerStats docstring.
    """
    # How to write:
    #   1. a, b = checker.CheckerStats(), checker.CheckerStats()
    #   2. assert a.loop_rounds == [] and a.wp_calls == 0
    #   3. a.loop_rounds.append((1, 1, 0, 3)); assert b.loop_rounds == []
    pytest.skip("TODO(CG): test_checker.test_checker_stats_defaults")


# ---------------------------------------------------------------------------
# pre_N
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "a, expected", [c[1:] for c in PRE_N_1T1B], ids=[c[0] for c in PRE_N_1T1B]
)
def test_pre_n_1t1b(a: StateSet, expected: StateSet, u_1t1b: Universe) -> None:
    """Check pre_N on every subset of S with one token t and one buffer x.

    Description:
        pre_N(a) = {s in S | N*(s) subset of a}: the states from which every
        state the NIC can reach is in a.

    Checks:
        checker.Checker(u_1t1b).pre_n(a) == expected, and the result is a
        frozenset.

    Setup:
        u_1t1b; one PRE_N_1T1B entry per subset.

    Expected:
        The set in PRE_N_1T1B, e.g. pre_n({fly(x)}) == {} and
        pre_n({fin(x)}) == {fin(x)}.

    Spec:
        docs/semantics.md section 8.1; proposal "Checker" (pre_N); decision D4.
    """
    # How to write:
    #   1. result = checker.Checker(u_1t1b).pre_n(a)
    #   2. assert isinstance(result, frozenset) and result == expected
    pytest.skip("TODO(CG): test_checker.test_pre_n_1t1b")


@pytest.mark.parametrize(
    "a, expected", [c[1:] for c in PRE_N_2T2B], ids=[c[0] for c in PRE_N_2T2B]
)
def test_pre_n_2t2b(a: StateSet, expected: StateSet, u_2t2b: Universe) -> None:
    """Check pre_N with two tokens, where the closure needs two NIC steps.

    Description:
        pre_N uses the closure N* (zero or MORE steps). A pre_N that follows
        one NIC step only (mutant V3 of docs/evaluation.md) keeps
        (fly(x), fly(y)) in "two_steps_needed".

    Checks:
        checker.Checker(u_2t2b).pre_n(a) == expected.

    Setup:
        u_2t2b; one PRE_N_2T2B entry per case.

    Expected:
        The set in PRE_N_2T2B.

    Spec:
        docs/semantics.md sections 5.4 and 8.1; golden extra/double_nic.
    """
    # How to write:
    #   1. assert checker.Checker(u_2t2b).pre_n(a) == expected
    pytest.skip("TODO(CG): test_checker.test_pre_n_2t2b")


def test_pre_n_properties_1t1b(u_1t1b: Universe) -> None:
    """Check that pre_N is deflationary, monotone and idempotent on every subset.

    Description:
        Properties of section 8.1 used by the fixpoint argument: pre_n(a) is a
        subset of a (zero NIC steps are allowed), pre_n(S) == S,
        pre_n({}) == {}, a1 subset of a2 implies pre_n(a1) subset of
        pre_n(a2), and pre_n(pre_n(a)) == pre_n(a).

    Checks:
        The five properties for all 8 subsets (and all 64 ordered pairs for
        monotonicity) of SUBSETS_1T1B.

    Setup:
        u_1t1b; SUBSETS_1T1B.

    Expected:
        Every property holds.

    Spec:
        docs/semantics.md sections 8.1 and 8.3; checker.Checker.pre_n
        docstring (Effects).
    """
    # How to write:
    #   1. ck = checker.Checker(u_1t1b); subsets = [a for _, a in SUBSETS_1T1B]
    #   2. assert ck.pre_n(ck.S) == ck.S and ck.pre_n(EMPTY) == EMPTY
    #   3. for a in subsets: assert ck.pre_n(a) <= a and ck.pre_n(ck.pre_n(a)) == ck.pre_n(a)
    #   4. for a1 in subsets: for a2 in subsets:
    #          if a1 <= a2: assert ck.pre_n(a1) <= ck.pre_n(a2)
    pytest.skip("TODO(CG): test_checker.test_pre_n_properties_1t1b")


def test_pre_n_properties_2t2b(u_2t2b: Universe, rng: random.Random) -> None:
    """Check the pre_N properties on random subsets of the 25 states of u_2t2b.

    Description:
        The same properties as test_pre_n_properties_1t1b where closures have
        up to 4 states.

    Checks:
        For 100 random pairs a1 subset of a2 (drawn in u_2t2b.all_states()
        order): pre_n(a1) subset of pre_n(a2), pre_n(a2) subset of a2 and
        pre_n(pre_n(a2)) == pre_n(a2).

    Setup:
        u_2t2b; rng (fixed seed).

    Expected:
        Every property holds.

    Spec:
        docs/semantics.md section 8.1.
    """
    # How to write:
    #   1. ck = checker.Checker(u_2t2b); states = u_2t2b.all_states()
    #   2. Repeat 100 times:
    #          a2 = frozenset(s for s in states if rng.random() < 0.7)
    #          a1 = frozenset(s for s in states if s in a2 and rng.random() < 0.7)
    #          assert ck.pre_n(a1) <= ck.pre_n(a2) <= a2
    #          assert ck.pre_n(ck.pre_n(a2)) == ck.pre_n(a2)
    # Pitfalls:
    #   - Iterate the tuple u_2t2b.all_states(), never a frozenset, so that the
    #     draws do not depend on PYTHONHASHSEED.
    pytest.skip("TODO(CG): test_checker.test_pre_n_properties_2t2b")


# ---------------------------------------------------------------------------
# wp: worked examples and the four rules
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "block, q, expected", [c[1:] for c in WP_CASES], ids=[c[0] for c in WP_CASES]
)
def test_wp_worked_example(block: Block, q: StateSet, expected: StateSet, u_1t1b: Universe) -> None:
    """Check a hand-computed weakest precondition with one token t and one buffer x.

    Description:
        The proposal's worked examples: wp(x = 1, S) = {idle, fin(x)},
        wp(B, S) = {}, wp(wait(t); x = 1, S) = S; and wp(D, S) = {idle, fin(x)}
        (not S: from fly(x) the send on line 1 breaks rule 2; correction 5).
        Further cases pin each rule: a blocked wait is vacuously fine (D7), no
        NIC step after the end and a NIC point before every test (D4), the
        greatest fixpoint (E vs unreachable_after_loop), maybe() taking both
        branches, and the examples G, G_safe, L1, L1_safe.

    Checks:
        checker.Checker(u_1t1b).wp(block, q) == expected, and the result is a
        frozenset.

    Setup:
        u_1t1b; hand-built blocks; one WP_CASES entry per case.

    Expected:
        The set in WP_CASES (computed by hand with docs/semantics.md section
        8.2).

    Spec:
        proposal "Checker" (worked examples); docs/semantics.md sections 8.2
        and 8.4; corrections 4 and 5 of section 13; decisions D4, D5, D6, D7.
    """
    # How to write:
    #   1. result = checker.Checker(u_1t1b).wp(block, q)
    #   2. assert isinstance(result, frozenset) and result == expected
    # Pitfalls:
    #   - Never compute an expected value with the checker itself; each one
    #     was derived by hand (see the comments in WP_CASES).
    pytest.skip("TODO(CG): test_checker.test_wp_worked_example")


@pytest.mark.parametrize("q", [c[1] for c in SUBSETS_1T1B], ids=[c[0] for c in SUBSETS_1T1B])
def test_wp_while_true_is_s_for_every_q(q: StateSet, u_1t1b: Universe) -> None:
    """Check that wp(while True: pass, Q) == S for every Q (the greatest fixpoint).

    Description:
        The wp is liberal (partial correctness) and strict about errors: a run
        that never ends constrains nothing, so the loop rule takes the
        GREATEST fixpoint. The least fixpoint would give {} (mutant V1).

    Checks:
        checker.Checker(u_1t1b).wp((While(1, Const(True), ()),), q) ==
        ALL_1T1B for each of the 8 subsets q, including {}.

    Setup:
        u_1t1b; SUBSETS_1T1B.

    Expected:
        S = {idle, fly(x), fin(x)} every time.

    Spec:
        docs/semantics.md sections 8.3 and 8.4 (example 5); correction 4 of
        section 13; docs/evaluation.md section 6.3 (V1).
    """
    # How to write:
    #   1. ck = checker.Checker(u_1t1b)
    #   2. assert ck.wp((While(1, Const(True), ()),), q) == ALL_1T1B
    pytest.skip("TODO(CG): test_checker.test_wp_while_true_is_s_for_every_q")


def test_no_nic_step_after_the_end(u_1t1b: Universe) -> None:
    """Check that the end of a program is not a NIC point, at every entry point.

    Description:
        A finished program takes no NIC step (D4), so the wp of the empty
        program (or continuation) is q itself, even for a q that is not
        closed under NIC steps. A checker that computes wp(P, pre_N(Q)) at
        the top (mutant S2 of docs/evaluation.md section 6.3) fails here.

    Checks:
        With q = {fly(x)}: Checker(u_1t1b).wp((), q) == q;
        Checker(u_1t1b).wp_seq((), q) == q; checker.wp(Program((), ("t",),
        ("x",), ()), q, u_1t1b) == q (an empty program over u_1t1b).

    Setup:
        u_1t1b; q = frozenset({S_FLY}).

    Expected:
        {fly(x)} in all three cases (pre_N({fly(x)}) would be {}).

    Spec:
        docs/semantics.md sections 6.1 (item 3) and 9.6; decision D4;
        docs/evaluation.md section 6.3 (S2).
    """
    # How to write:
    #   1. q = frozenset({S_FLY}); ck = checker.Checker(u_1t1b)
    #   2. assert ck.wp((), q) == q
    #   3. assert ck.wp_seq((), q) == q
    #   4. assert checker.wp(Program((), ("t",), ("x",), ()), q, u_1t1b) == q
    pytest.skip("TODO(CG): test_checker.test_no_nic_step_after_the_end")


@pytest.mark.parametrize(
    "cond, w_true, w_false, expected",
    [c[1:] for c in TEST_SPLIT_CASES],
    ids=[c[0] for c in TEST_SPLIT_CASES],
)
def test_test_split(
    cond: object, w_true: StateSet, w_false: StateSet, expected: StateSet, u_1t1b: Universe
) -> None:
    """Check the set A of the if and while rules, with b+ and b- (white-box test).

    Description:
        Checker._test_split computes A = {s | (True in vals(b, s) implies s in
        w_true) and (False in vals(b, s) implies s in w_false)}, WITHOUT
        pre_N. For maybe() and data conditions b+ and b- overlap, so A is the
        intersection; the false side is never "S minus b+".

    Checks:
        checker.Checker(u_1t1b)._test_split(cond, w_true, w_false) == expected.

    Setup:
        u_1t1b; one TEST_SPLIT_CASES entry per case.

    Expected:
        The set in TEST_SPLIT_CASES.

    Spec:
        docs/semantics.md sections 7.3 (b+ and b-) and 8.2; decisions D4, D10.
    """
    # How to write:
    #   1. ck = checker.Checker(u_1t1b)
    #   2. assert ck._test_split(cond, w_true, w_false) == expected
    pytest.skip("TODO(CG): test_checker.test_test_split")


@pytest.mark.parametrize(
    "value", [c[1] for c in NON_STATEMENTS], ids=[c[0] for c in NON_STATEMENTS]
)
def test_wp_rejects_non_statements(value: object, u_1t1b: Universe) -> None:
    """Check that Checker.wp raises TypeError for a value that is neither a statement nor a tuple.

    Description:
        wp dispatches on tuples (blocks) and on the five statement nodes;
        anything else, a list block included, is a caller bug.

    Checks:
        checker.Checker(u_1t1b).wp(value, ALL_1T1B) raises TypeError.

    Setup:
        u_1t1b; the values of NON_STATEMENTS.

    Expected:
        TypeError.

    Spec:
        checker.Checker.wp docstring (Raises).
    """
    # How to write:
    #   1. with pytest.raises(TypeError): checker.Checker(u_1t1b).wp(value, ALL_1T1B)
    pytest.skip("TODO(CG): test_checker.test_wp_rejects_non_statements")


def test_wp_counts_calls(u_1t1b: Universe) -> None:
    """Check that wp counts its calls in the statistics.

    Description:
        stats.wp_calls is a machine-independent cost measure (--stats): it
        grows by at least 1 per call of wp, recursive calls included, and
        never decreases.

    Checks:
        After ck.wp(BODY_D, ALL_1T1B) on a new Checker, ck.stats.wp_calls >= 4
        (the block and its three statements); a second call increases it
        again.

    Setup:
        u_1t1b; BODY_D.

    Expected:
        wp_calls >= 4 after the first call and strictly larger after the
        second.

    Spec:
        checker.CheckerStats and checker.Checker.wp docstrings (Modifies).
    """
    # How to write:
    #   1. ck = checker.Checker(u_1t1b); ck.wp(BODY_D, ALL_1T1B); first = ck.stats.wp_calls
    #   2. assert first >= 4
    #   3. ck.wp(BODY_D, ALL_1T1B); assert ck.stats.wp_calls > first
    # Pitfalls:
    #   - Do not pin the exact number: it depends on the implementation (and
    #     on the optional P2 memo).
    pytest.skip("TODO(CG): test_checker.test_wp_counts_calls")


def test_checker_reusable_for_several_postconditions(u_1t1b: Universe) -> None:
    """Check that one Checker gives the same answers as fresh ones for many postconditions.

    Description:
        compare.py computes wp(P, Q) for several Q with one Checker; the
        results must not depend on earlier calls (the optional memo must key
        on (node, q)), and the statistics only grow.

    Checks:
        With ck = checker.Checker(u_1t1b), for every q in SUBSETS_1T1B (in
        order): ck.wp(BODY_L1_SAFE, q) == checker.Checker(u_1t1b).wp(
        BODY_L1_SAFE, q); len(ck.stats.loop_rounds) never decreases.

    Setup:
        u_1t1b; BODY_L1_SAFE; SUBSETS_1T1B.

    Expected:
        Equal results; a non-decreasing log.

    Spec:
        checker.Checker docstring (Representation invariant, Mutability).
    """
    # How to write:
    #   1. ck = checker.Checker(u_1t1b); seen = 0
    #   2. for _, q in SUBSETS_1T1B:
    #          assert ck.wp(BODY_L1_SAFE, q) == checker.Checker(u_1t1b).wp(BODY_L1_SAFE, q)
    #          assert len(ck.stats.loop_rounds) >= seen; seen = len(ck.stats.loop_rounds)
    pytest.skip("TODO(CG): test_checker.test_checker_reusable_for_several_postconditions")


# ---------------------------------------------------------------------------
# Fixpoint statistics and InvariantViolation (Result 3)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "tokens, buffers, block, q, expected_wp, expected_rounds",
    [c[1:] for c in ROUNDS_CASES],
    ids=[c[0] for c in ROUNDS_CASES],
)
def test_loop_rounds_recorded(
    tokens: Tuple[str, ...],
    buffers: Tuple[str, ...],
    block: Block,
    q: StateSet,
    expected_wp: StateSet,
    expected_rounds: Tuple[object, ...],
) -> None:
    """Check the exact fixpoint log of small loops, including the reached bound |S| + 1.

    Description:
        Every greatest-fixpoint computation appends (while line, rounds,
        strict decreases, |S|) when it ends: L1 needs 3 rounds (S, {idle,
        fin(x)}, {}, {}); with |S| = 1 and Q = {} the bound |S| + 1 = 2 is
        reached; an inner loop is solved once per round of the outer loop and
        its entries come first.

    Checks:
        ck = checker.Checker(Universe(tokens, buffers)): ck.wp(block, q) ==
        expected_wp and tuple(ck.stats.loop_rounds) == expected_rounds.

    Setup:
        One ROUNDS_CASES entry per case (hand-built blocks; universes built
        directly).

    Expected:
        The wp and the log in ROUNDS_CASES, e.g. L1: {} and ((1, 3, 2, 3),).

    Spec:
        proposal Result 3; docs/semantics.md sections 8.2 and 8.5; correction
        2 of section 13 (|S| + 1 rounds).
    """
    # How to write:
    #   1. ck = checker.Checker(Universe(tokens, buffers))
    #   2. assert ck.wp(block, q) == expected_wp
    #   3. assert tuple(ck.stats.loop_rounds) == expected_rounds
    # Pitfalls:
    #   - With the optional P2 memo of wp the inner loop of "nested_loops" is
    #     still solved twice (once for q = S, once for q = {}), so the
    #     expected log does not change.
    pytest.skip("TODO(CG): test_checker.test_loop_rounds_recorded")


def test_invariant_violation_when_iterate_grows(
    u_1t1b: Universe, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check that an iterate that is not a subset of the previous one raises InvariantViolation.

    Description:
        F(X) = pre_N(A_X) is monotone, so the iterates from S shrink. If they
        do not (a bug in the body's wp or in model.py), _wp_while raises
        InvariantViolation instead of looping or answering wrongly; it never
        uses assert (python -O removes asserts).

    Checks:
        With Checker.pre_n patched to return {} on its first call and S on
        every later call, Checker(u_1t1b).wp(VIOLATION_LOOP, ALL_1T1B) raises
        checker.InvariantViolation whose message is ASCII and starts with
        "line 7: "; no loop_rounds entry is recorded for the failed loop.

    Setup:
        u_1t1b; VIOLATION_LOOP (while maybe(): pass on line 7, whose empty body
        makes exactly one pre_n call per round); monkeypatch.

    Expected:
        InvariantViolation (a RuntimeError) in round 2.

    Spec:
        checker.InvariantViolation and Checker._wp_while docstrings;
        docs/semantics.md section 8.3 (monotone F); proposal Result 3.
    """
    # How to write:
    #   1. calls = []
    #      def fake_pre_n(self, a):
    #          calls.append(a)
    #          return frozenset() if len(calls) == 1 else self.S
    #      monkeypatch.setattr(checker.Checker, "pre_n", fake_pre_n)
    #   2. ck = checker.Checker(u_1t1b)
    #      with pytest.raises(checker.InvariantViolation) as info:
    #          ck.wp(VIOLATION_LOOP, ALL_1T1B)
    #   3. message = str(info.value)
    #      assert message.startswith("line 7: ") and message.isascii()
    #   4. assert isinstance(info.value, RuntimeError) and ck.stats.loop_rounds == []
    pytest.skip("TODO(CG): test_checker.test_invariant_violation_when_iterate_grows")


def test_invariant_violation_when_rounds_exceed_bound(
    u_1t1b: Universe, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Check that a loop needing more than |S| + 1 rounds raises InvariantViolation.

    Description:
        With genuine frozensets the round bound cannot be exceeded once the
        subset check passes (at most |S| strict decreases); the check guards
        against a broken stop test. The test fakes one: every iterate compares
        unequal to everything, although it has the same elements, so every
        round looks like a strict decrease to the documented stop test
        "x2 == x".

    Checks:
        With Checker.pre_n patched to wrap its real result in a frozenset
        subclass whose __eq__ always returns False (and __ne__ True, hash
        unchanged), Checker(u_1t1b).wp(VIOLATION_LOOP, ALL_1T1B) raises
        checker.InvariantViolation whose message starts with "line 7: " and
        mentions "|S| + 1".

    Setup:
        u_1t1b; VIOLATION_LOOP; monkeypatch; a local frozenset subclass.

    Expected:
        InvariantViolation after |S| + 1 = 4 rounds.

    Spec:
        checker.Checker._wp_while docstring (Raises; How to implement step 2a);
        proposal Result 3; correction 2 of docs/semantics.md section 13.
    """
    # How to write:
    #   1. class NeverEqual(frozenset):
    #          def __eq__(self, other): return False
    #          def __ne__(self, other): return True
    #          __hash__ = frozenset.__hash__
    #   2. real = checker.Checker.pre_n
    #      monkeypatch.setattr(checker.Checker, "pre_n",
    #                          lambda self, a: NeverEqual(real(self, a)))
    #   3. with pytest.raises(checker.InvariantViolation) as info:
    #          checker.Checker(u_1t1b).wp(VIOLATION_LOOP, ALL_1T1B)
    #   4. assert str(info.value).startswith("line 7: ") and "|S| + 1" in str(info.value)
    # Pitfalls:
    #   - This relies on the stop test "x2 == x" of the documented algorithm;
    #     if the implementation tests the fixpoint differently (for example
    #     with "not x2 < x"), adapt the fake so that every round still looks
    #     like a strict decrease to it.
    pytest.skip("TODO(CG): test_checker.test_invariant_violation_when_rounds_exceed_bound")


def test_checker_has_no_assert_statements() -> None:
    """Check that checker.py uses no assert statement.

    Description:
        The bounds of Result 3 are checked with InvariantViolation, never with
        assert, because "python -O" removes asserts.

    Checks:
        No node of ast.parse(<source of cereal/checker.py>) is an ast.Assert.

    Setup:
        The file checker.__file__, read as UTF-8.

    Expected:
        No assert statement.

    Spec:
        checker.InvariantViolation docstring; docs/architecture.md section 6.1
        (checker.py).
    """
    # How to write:
    #   1. tree = ast.parse(Path(checker.__file__).read_text(encoding="utf-8"))
    #   2. assert not any(isinstance(node, ast.Assert) for node in ast.walk(tree))
    pytest.skip("TODO(CG): test_checker.test_checker_has_no_assert_statements")


# ---------------------------------------------------------------------------
# The public functions wp and is_safe
# ---------------------------------------------------------------------------


def test_wp_function_defaults_and_validation(u_1t1b: Universe) -> None:
    """Check checker.wp: q None means S, {} is a real postcondition, foreign states fail.

    Description:
        checker.wp(p, q, u) builds a fresh Checker; q is None means S, while
        q == frozenset() is the empty postcondition (never treated as None);
        a q with a state that is not a state of u is a caller error.

    Checks:
        checker.wp(PROGRAM_D) == IDLE_OR_FIN; checker.wp(PROGRAM_D, None,
        u_1t1b) == IDLE_OR_FIN; checker.wp(P_WRITE, EMPTY, u_1t1b) == EMPTY;
        checker.wp(Program((While(1, Const(True), ()),), (), (), ()),
        frozenset()) == frozenset({()}); checker.wp(PROGRAM_D,
        frozenset({(("fly", "z"),)}), u_1t1b) raises ValueError.

    Setup:
        u_1t1b; PROGRAM_D; P_WRITE.

    Expected:
        As listed under Checks.

    Spec:
        checker.wp docstring (Input, Raises, Example); docs/semantics.md
        section 8.
    """
    # How to write:
    #   1. assert checker.wp(PROGRAM_D) == IDLE_OR_FIN
    #   2. assert checker.wp(PROGRAM_D, None, u_1t1b) == IDLE_OR_FIN
    #   3. assert checker.wp(P_WRITE, EMPTY, u_1t1b) == EMPTY
    #   4. endless = Program((While(1, Const(True), ()),), (), (), ("while True: pass",))
    #      assert checker.wp(endless, frozenset()) == frozenset({()})
    #   5. with pytest.raises(ValueError):
    #          checker.wp(PROGRAM_D, frozenset({(("fly", "z"),)}), u_1t1b)
    pytest.skip("TODO(CG): test_checker.test_wp_function_defaults_and_validation")


def test_is_safe_uses_given_universe(monkeypatch: pytest.MonkeyPatch) -> None:
    """Check that is_safe and wp use the Universe they are given, not Universe.of(p).

    Description:
        The CLI and compare.py give the SAME Universe to both tools. With a
        universe that has one token more than the program uses, the state
        space changes: the token may start in flight, so "x = 1" is not safe
        from fly(x), but s0 (every token idle) is still safe.

    Checks:
        With Universe.of patched to fail: checker.is_safe(P_WRITE,
        Universe(("t",), ("x",))) is True and checker.wp(P_WRITE, None,
        Universe(("t",), ("x",))) == IDLE_OR_FIN. Without the patch:
        checker.wp(P_WRITE) == frozenset({()}) and checker.is_safe(P_WRITE) is
        True.

    Setup:
        P_WRITE (tokens (), buffers ("x",)); monkeypatch.

    Expected:
        As listed under Checks; Universe.of is never called when u is given.

    Spec:
        checker.wp and checker.is_safe docstrings (Input u); docs/architecture.md
        section 3.3 (one Universe for both tools).
    """
    # How to write:
    #   1. u = Universe(("t",), ("x",))
    #   2. def forbidden(cls, p):
    #          raise AssertionError("Universe.of must not be called when u is given")
    #      monkeypatch.setattr(Universe, "of", classmethod(forbidden))
    #   3. assert checker.is_safe(P_WRITE, u) is True
    #   4. assert checker.wp(P_WRITE, None, u) == IDLE_OR_FIN
    #   5. monkeypatch.undo()
    #   6. assert checker.wp(P_WRITE) == frozenset({()}) and checker.is_safe(P_WRITE) is True
    pytest.skip("TODO(CG): test_checker.test_is_safe_uses_given_universe")


@pytest.mark.parametrize(
    "program, expected",
    [c[1:] for c in HAND_BUILT_VERDICTS],
    ids=[c[0] for c in HAND_BUILT_VERDICTS],
)
def test_is_safe_hand_built(program: Program, expected: bool) -> None:
    """Check the verdict of hand-built example programs (no parser involved).

    Description:
        SAFE iff s0 in wp(P, S): B, E, G and L1 are UNSAFE; D, G_safe, L1_safe,
        unreachable_after_loop and the empty program are SAFE. E is UNSAFE
        although it ends in an endless loop; unreachable_after_loop is SAFE
        because its bad write comes after one.

    Checks:
        checker.is_safe(program) == expected.

    Setup:
        One HAND_BUILT_VERDICTS entry per case.

    Expected:
        The verdict in HAND_BUILT_VERDICTS.

    Spec:
        docs/semantics.md sections 7.5 and 8; proposal "Checker".
    """
    # How to write:
    #   1. assert checker.is_safe(program) is expected
    pytest.skip("TODO(CG): test_checker.test_is_safe_hand_built")


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=EXAMPLE_KEYS)
def test_is_safe_on_examples(path: Path) -> None:
    """Check the checker's verdict on every example program.

    Description:
        The checker alone must reproduce the SAFE/UNSAFE word of every
        hand-computed golden (the rule and the run come from the explorer and
        are not checked here).

    Checks:
        checker.is_safe(lang.parse_file(path)) == EXAMPLE_VERDICTS[key], with
        key = "<directory>/<name>".

    Setup:
        One example file per case (ids like "table/E").

    Expected:
        The verdict in EXAMPLE_VERDICTS (11 SAFE, 21 UNSAFE).

    Spec:
        docs/semantics.md sections 7.5 and 8; docs/architecture.md section 7.3.
    """
    # How to write:
    #   1. key = f"{path.parent.name}/{path.stem}"
    #   2. assert checker.is_safe(lang.parse_file(path)) is EXAMPLE_VERDICTS[key]
    pytest.skip("TODO(CG): test_checker.test_is_safe_on_examples")


def test_example_verdicts_match_goldens() -> None:
    """Check that EXAMPLE_VERDICTS agrees with the .expected files.

    Description:
        A guard on the data of this file: EXAMPLE_VERDICTS copies the first
        word of each golden; this test makes sure the copy stays exact and
        complete.

    Checks:
        set(EXAMPLE_VERDICTS) == set(EXAMPLE_KEYS); for every example, the
        first word of its .expected file (read as "utf-8-sig") is "SAFE" iff
        EXAMPLE_VERDICTS[key] is True.

    Setup:
        EXAMPLE_FILES; the sibling .expected files.

    Expected:
        Complete and consistent.

    Spec:
        docs/semantics.md section 10.1; docs/architecture.md section 7.3.
    """
    # How to write:
    #   1. assert set(EXAMPLE_VERDICTS) == set(EXAMPLE_KEYS)
    #   2. for path, key in zip(EXAMPLE_FILES, EXAMPLE_KEYS):
    #          words = path.with_suffix(".expected").read_text(encoding="utf-8-sig").split()
    #          assert (words[0] == "SAFE") is EXAMPLE_VERDICTS[key]
    pytest.skip("TODO(CG): test_checker.test_example_verdicts_match_goldens")


def test_hand_built_bodies_match_examples() -> None:
    """Check that the hand-built ASTs of this file equal the parsed example files.

    Description:
        Most tests here use hand-built bodies so that they can run before
        lang.py is done; this test keeps those bodies identical to what the
        parser produces for the example files.

    Checks:
        For every key of EXAMPLE_BODIES: lang.parse_file(REPO_ROOT /
        "examples" / f"{key}.py").body == EXAMPLE_BODIES[key].

    Setup:
        EXAMPLE_BODIES; the example files.

    Expected:
        Equal bodies (same nodes, same lines).

    Spec:
        docs/semantics.md section 2.2; docs/architecture.md section 5
        (milestone D1-D3: hand-built ASTs).
    """
    # How to write:
    #   1. for key, body in EXAMPLE_BODIES.items():
    #          assert lang.parse_file(REPO_ROOT / "examples" / f"{key}.py").body == body, key
    pytest.skip("TODO(CG): test_checker.test_hand_built_bodies_match_examples")


@pytest.mark.parametrize(
    "source, expected", [c[1:] for c in SMALL_PROGRAMS], ids=[c[0] for c in SMALL_PROGRAMS]
)
def test_is_safe_small_programs(
    source: str, expected: bool, parse_src: Callable[[str], Program]
) -> None:
    """Check the verdict of small inline programs that are not example files.

    Description:
        Corner cases of the verdict: no tokens, a wait on an idle token, a
        token reused after a wait, a write guarded by "if not done(t):
        wait(t)", two tokens on one buffer, a write of another buffer.

    Checks:
        checker.is_safe(parse_src(source)) == expected.

    Setup:
        parse_src; one SMALL_PROGRAMS entry per case.

    Expected:
        The verdict in SMALL_PROGRAMS.

    Spec:
        docs/semantics.md sections 5.2, 7.5 and 8.
    """
    # How to write:
    #   1. assert checker.is_safe(parse_src(source)) is expected
    pytest.skip("TODO(CG): test_checker.test_is_safe_small_programs")


def test_atomic_conditions_final_states(u_2t2b: Universe) -> None:
    """Check that the checker uses atomic conditions, as Result 1 is stated.

    Description:
        docs/semantics.md section 6.3: with atomic evaluation of
        "done(t) or done(u)", the final states of ATOMIC_BODY from s0 are
        exactly ATOMIC_Q, so s0 is in wp(P, ATOMIC_Q), although a real,
        interleaved run can end in (fin(x), fly(y)). Atomic evaluation is
        exact for errors, not for final states.

    Checks:
        u_2t2b.sigma0() in checker.Checker(u_2t2b).wp(ATOMIC_BODY, ATOMIC_Q),
        INTERLEAVED_FINAL not in ATOMIC_Q, and s0 in wp(ATOMIC_BODY, S) (no
        error).

    Setup:
        u_2t2b; ATOMIC_BODY; ATOMIC_Q.

    Expected:
        s0 is in both preconditions.

    Spec:
        docs/semantics.md sections 6.2 and 6.3; decision D4; proposal
        Result 1.
    """
    # How to write:
    #   1. ck = checker.Checker(u_2t2b); s0 = u_2t2b.sigma0()
    #   2. assert s0 in ck.wp(ATOMIC_BODY, ATOMIC_Q)
    #   3. assert INTERLEAVED_FINAL not in ATOMIC_Q
    #   4. assert s0 in ck.wp(ATOMIC_BODY, ck.S)
    pytest.skip("TODO(CG): test_checker.test_atomic_conditions_final_states")


# ---------------------------------------------------------------------------
# Properties on random programs (compare.py's generator)
# ---------------------------------------------------------------------------


def test_wp_monotone_on_random_programs(rng: random.Random) -> None:
    """Check that wp is monotone in Q on random programs.

    Description:
        Q1 subset of Q2 implies wp(P, Q1) subset of wp(P, Q2): the property
        that makes the Kleene iteration of the loop rule a decreasing chain
        (docs/semantics.md section 8.3).

    Checks:
        For each of N_PROPERTY_PROGRAMS random programs and random Q1 subset
        of Q2 subset of S: ck.wp(p.body, q1) <= ck.wp(p.body, q2).

    Setup:
        Program i = lang.parse(compare.gen_source(compare.program_rng(
        PROPERTY_SEED, i), compare.DEFAULT_CONFIG)); u = Universe.of(p);
        rng (fixed seed) for the subsets.

    Expected:
        No counterexample.

    Spec:
        docs/semantics.md section 8.3; checker.Checker.wp docstring (Effects);
        docs/architecture.md section 7.2.
    """
    # How to write:
    #   1. for i in range(N_PROPERTY_PROGRAMS):
    #          source = compare.gen_source(compare.program_rng(PROPERTY_SEED, i),
    #                                      compare.DEFAULT_CONFIG)
    #          p = lang.parse(source); u = Universe.of(p); ck = checker.Checker(u)
    #          states = u.all_states()
    #          q2 = frozenset(s for s in states if rng.random() < 0.6)
    #          q1 = frozenset(s for s in states if s in q2 and rng.random() < 0.6)
    #          assert ck.wp(p.body, q1) <= ck.wp(p.body, q2), f"{PROPERTY_SEED}:{i}\n{source}"
    # Pitfalls:
    #   - Draw subsets by iterating u.all_states() (a tuple), never a frozenset,
    #     so that the draws do not depend on PYTHONHASHSEED.
    #   - Put "seed:index" and the source in the assertion message: the
    #     program can be replayed with python -m cereal.compare --replay.
    pytest.skip("TODO(CG): test_checker.test_wp_monotone_on_random_programs")


def test_wp_conjunctive_on_random_programs(rng: random.Random) -> None:
    """Check that wp distributes over intersection on random programs.

    Description:
        wp(P, Q1 & Q2) == wp(P, Q1) & wp(P, Q2) (conjunctivity); wp is NOT
        disjunctive in general, so no union property is checked.

    Checks:
        For each of N_PROPERTY_PROGRAMS random programs and two random
        independent subsets q1, q2 of S: ck.wp(p.body, q1 & q2) ==
        ck.wp(p.body, q1) & ck.wp(p.body, q2).

    Setup:
        The random programs of test_wp_monotone_on_random_programs; rng.

    Expected:
        No counterexample.

    Spec:
        checker.Checker.wp docstring (Effects); docs/semantics.md section 8.3.
    """
    # How to write:
    #   1. Generate programs as in test_wp_monotone_on_random_programs.
    #   2. q1 = frozenset(s for s in states if rng.random() < 0.6)
    #      q2 = frozenset(s for s in states if rng.random() < 0.6)
    #   3. assert ck.wp(p.body, q1 & q2) == ck.wp(p.body, q1) & ck.wp(p.body, q2)
    pytest.skip("TODO(CG): test_checker.test_wp_conjunctive_on_random_programs")


def test_wp_within_wp_of_s_on_random_programs(rng: random.Random) -> None:
    """Check that wp(P, Q) is a subset of wp(P, S) on random programs.

    Description:
        A state from which P cannot go wrong and every finished run ends in Q
        is, in particular, a state from which P cannot go wrong.

    Checks:
        For each of N_PROPERTY_PROGRAMS random programs and a random q subset
        of S: ck.wp(p.body, q) <= ck.wp(p.body, ck.S) <= ck.S.

    Setup:
        The random programs of test_wp_monotone_on_random_programs; rng.

    Expected:
        No counterexample.

    Spec:
        checker.Checker.wp docstring (Effects); docs/semantics.md section 8.3.
    """
    # How to write:
    #   1. Generate programs and q as in test_wp_monotone_on_random_programs.
    #   2. assert ck.wp(p.body, q) <= ck.wp(p.body, ck.S) <= ck.S
    pytest.skip("TODO(CG): test_checker.test_wp_within_wp_of_s_on_random_programs")


def test_wp_sequence_rule_on_random_programs(rng: random.Random) -> None:
    """Check the sequence rule wp(P1; P2, Q) == wp(P1, wp(P2, Q)) at every split point.

    Description:
        A block's wp is the right fold of its statements (Result 1, case
        "sequence"); folding from the left (mutant V6) breaks this property.

    Checks:
        For each of N_PROPERTY_PROGRAMS random programs, a random q, and every
        k in 0..len(p.body): ck.wp(p.body, q) == ck.wp(p.body[:k],
        ck.wp(p.body[k:], q)).

    Setup:
        The random programs of test_wp_monotone_on_random_programs; rng.

    Expected:
        No counterexample.

    Spec:
        proposal "Checker" (Sequence rule); docs/semantics.md section 8.2;
        docs/evaluation.md section 6.3 (V6).
    """
    # How to write:
    #   1. Generate programs and q as in test_wp_monotone_on_random_programs.
    #   2. whole = ck.wp(p.body, q)
    #      for k in range(len(p.body) + 1):
    #          assert ck.wp(p.body[:k], ck.wp(p.body[k:], q)) == whole
    pytest.skip("TODO(CG): test_checker.test_wp_sequence_rule_on_random_programs")


def test_rounds_bound_on_random_programs() -> None:
    """Check rounds == decreases + 1 <= |S| + 1 for every loop of random programs.

    Description:
        Result 3 (corrected): each greatest fixpoint takes at most |S| strict
        decreases and at most |S| + 1 rounds; every log entry records |S|.

    Checks:
        For each of N_PROPERTY_PROGRAMS random programs, after
        ck.wp(p.body, ck.S): every entry (line, rounds, decreases, n) of
        ck.stats.loop_rounds has n == len(ck.S), rounds == decreases + 1 and
        1 <= rounds <= n + 1, and line is the line of a While of p.

    Setup:
        The random programs of test_wp_monotone_on_random_programs.

    Expected:
        No entry breaks the bound.

    Spec:
        proposal Result 3; docs/semantics.md sections 8.5 and 13 (item 2).
    """
    # How to write:
    #   1. Generate programs as in test_wp_monotone_on_random_programs.
    #   2. ck = checker.Checker(Universe.of(p)); ck.wp(p.body, ck.S)
    #      loops = {s.line for s in lang.iter_stmts(p.body) if isinstance(s, While)}
    #   3. for line, rounds, decreases, n in ck.stats.loop_rounds:
    #          assert line in loops and n == len(ck.S)
    #          assert rounds == decreases + 1 and 1 <= rounds <= n + 1
    pytest.skip("TODO(CG): test_checker.test_rounds_bound_on_random_programs")


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=EXAMPLE_KEYS)
def test_rounds_bound_on_examples(path: Path) -> None:
    """Check the Result 3 round bound on every example program.

    Description:
        The same bound as test_rounds_bound_on_random_programs, on the
        examples (their loops include polling loops, endless loops and the
        double-buffering loops with two tokens).

    Checks:
        After ck.wp(p.body, ck.S) with p = lang.parse_file(path): every entry
        of ck.stats.loop_rounds satisfies rounds == decreases + 1 <= |S| + 1
        and n == |S|; a program without loops has an empty log.

    Setup:
        One example file per case.

    Expected:
        The bound holds.

    Spec:
        proposal Result 3; docs/semantics.md section 8.5.
    """
    # How to write:
    #   1. p = lang.parse_file(path); ck = checker.Checker(Universe.of(p)); ck.wp(p.body, ck.S)
    #   2. has_loop = any(isinstance(s, While) for s in lang.iter_stmts(p.body))
    #      assert bool(ck.stats.loop_rounds) == has_loop
    #   3. for line, rounds, decreases, n in ck.stats.loop_rounds:
    #          assert n == len(ck.S) and rounds == decreases + 1 and 1 <= rounds <= n + 1
    pytest.skip("TODO(CG): test_checker.test_rounds_bound_on_examples")


# ---------------------------------------------------------------------------
# P2: annotate and wp_seq
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "program, expected", [c[1:] for c in ANNOTATE_CASES], ids=[c[0] for c in ANNOTATE_CASES]
)
def test_annotate(program: Program, expected: Tuple[Tuple[int, StateSet], ...]) -> None:
    """Check the wp before each program point, for the postcondition S (P2).

    Description:
        annotate lists (line, W) for every action and test, sorted by line;
        for a statement of a loop body the postcondition is the loop's
        fixpoint, for a branch statement the postcondition of the whole if.
        For D it reproduces the proposal's three hand computations: line 3 is
        wp(x = 1, S), line 2 is wp(wait(t); x = 1, S) = S, line 1 is wp(D, S).

    Checks:
        checker.annotate(program) == list(expected).

    Setup:
        One ANNOTATE_CASES entry per case (hand-built programs, one token t,
        one buffer x).

    Expected:
        The list in ANNOTATE_CASES; [] for the empty program.

    Spec:
        checker.annotate and Checker._annotate_block docstrings;
        docs/semantics.md section 8.4; cli.render_wp docstring (--wp).
    """
    # How to write:
    #   1. assert checker.annotate(program) == list(expected)
    pytest.skip("TODO(CG): test_checker.test_annotate")


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=EXAMPLE_KEYS)
def test_annotate_invariants_on_examples(path: Path) -> None:
    """Check the documented properties of annotate on every example (P2).

    Description:
        One entry per program point except the end, sorted by line, the first
        statement's entry equal to wp(P, S).

    Checks:
        For p = lang.parse_file(path) and notes = checker.annotate(p):
        len(notes) == lang.program_points(p) - 1; the lines are strictly
        increasing; notes == [] if p.body is empty, else notes[0][1] ==
        checker.wp(p); every set is a subset of frozenset(Universe.of(p).
        all_states()).

    Setup:
        One example file per case.

    Expected:
        Every property holds.

    Spec:
        checker.annotate docstring (Effects); docs/semantics.md section 8.5
        (program points).
    """
    # How to write:
    #   1. p = lang.parse_file(path); notes = checker.annotate(p)
    #   2. assert len(notes) == lang.program_points(p) - 1
    #   3. lines = [line for line, _ in notes]; assert lines == sorted(set(lines))
    #   4. if p.body: assert notes[0][1] == checker.wp(p)   else: assert notes == []
    #   5. space = frozenset(Universe.of(p).all_states())
    #      assert all(w <= space for _, w in notes)
    pytest.skip("TODO(CG): test_checker.test_annotate_invariants_on_examples")


@pytest.mark.parametrize(
    "k, q, expected", [c[1:] for c in WP_SEQ_CASES], ids=[c[0] for c in WP_SEQ_CASES]
)
def test_wp_seq(k: Block, q: StateSet, expected: StateSet, u_1t1b: Universe) -> None:
    """Check the wp of explorer continuations (P2, the Result-2 invariant check).

    Description:
        A continuation is a tuple of statements, e.g. body + (the While,) +
        rest after a true loop test; its wp is the sequence rule folded over
        it, and the finished continuation () has no NIC point.

    Checks:
        checker.Checker(u_1t1b).wp_seq(k, q) == expected.

    Setup:
        u_1t1b; one WP_SEQ_CASES entry per case.

    Expected:
        The set in WP_SEQ_CASES.

    Spec:
        checker.Checker.wp_seq docstring; docs/semantics.md sections 8 and 9;
        decision D4.
    """
    # How to write:
    #   1. assert checker.Checker(u_1t1b).wp_seq(k, q) == expected
    pytest.skip("TODO(CG): test_checker.test_wp_seq")


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=EXAMPLE_KEYS)
def test_wp_seq_equals_wp_on_examples(path: Path) -> None:
    """Check that wp_seq(p.body, q) == wp(p.body, q) on every example (P2).

    Description:
        A program body is a continuation; both entry points must agree.

    Checks:
        For p = lang.parse_file(path) and ck = checker.Checker(Universe.of(p)):
        ck.wp_seq(p.body, ck.S) == ck.wp(p.body, ck.S) and
        ck.wp_seq((), ck.S) == ck.S.

    Setup:
        One example file per case.

    Expected:
        Equal sets.

    Spec:
        checker.Checker.wp_seq docstring (Effects).
    """
    # How to write:
    #   1. p = lang.parse_file(path); ck = checker.Checker(Universe.of(p))
    #   2. assert ck.wp_seq(p.body, ck.S) == ck.wp(p.body, ck.S)
    #   3. assert ck.wp_seq((), ck.S) == ck.S
    pytest.skip("TODO(CG): test_checker.test_wp_seq_equals_wp_on_examples")


def test_wp_seq_rejects_non_tuple(u_1t1b: Universe) -> None:
    """Check that wp_seq raises TypeError for a continuation that is not a tuple.

    Description:
        Continuations are tuples (hashable, like the explorer's); a list is a
        caller bug.

    Checks:
        checker.Checker(u_1t1b).wp_seq([Write(1, "x")], ALL_1T1B) raises
        TypeError.

    Setup:
        u_1t1b.

    Expected:
        TypeError.

    Spec:
        checker.Checker.wp_seq docstring (Raises).
    """
    # How to write:
    #   1. with pytest.raises(TypeError):
    #          checker.Checker(u_1t1b).wp_seq([Write(1, "x")], ALL_1T1B)
    pytest.skip("TODO(CG): test_checker.test_wp_seq_rejects_non_tuple")
