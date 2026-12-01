"""test_model.py -- unit tests of model.py against Table 3, written independently of its author.

Role:
    The main guard of blind spot 1 of compare.py (docs/architecture.md
    section 3.4): a wrong cell of Table 3 in model.py fools the checker and the
    explorer at once, so the two tools still agree and compare.py sees nothing.
    This file checks the shared one-step relation directly. Every expected
    value below was written from the proposal's Table 3 and from
    docs/semantics.md sections 4 and 5, NOT from model.py's code or docstrings:
      - TABLE3: the 15 cells (rows send, wait, write, done, NIC step x columns
        idle, fly(x), fin(x)) for one token t and one buffer x;
      - CROSS_CASES: the generalized Table 3 of decision D8 (several tokens and
        buffers), including the cells that the mutants M5 and M6 of
        docs/evaluation.md section 6.3 break;
      - an exhaustive check of every action in every state of the universe
        with two tokens and two buffers, against an oracle that the test
        writes from docs/semantics.md section 5.2;
      - condition values (test_values), NIC steps and their order (D2), the
        NIC closure (2 ** k states), the state space (formula, order,
        determinism), s0, Universe helpers and the ASCII formatting of states.
    It does NOT test the tools built on model.py: wp is tests/test_checker.py,
    runs are tests/test_explorer.py, their agreement is tests/test_compare.py.

Depends on:
    pytest; cereal.lang (node classes, Program); cereal.model; Python standard
    library (typing).

Must not import:
    cereal.checker, cereal.explorer, cereal.cli, cereal.compare: Table 3 is
    checked against the specification, never against a tool that is built on
    top of model.py.

Public API:
    - Statuses and states spelled as in docs/semantics.md section 4: IDLE_ST,
      FLY_X, FIN_X, FLY_Y, FIN_Y; S_IDLE, S_FLY, S_FIN; ONLY_TRUE, ONLY_FALSE,
      BOTH.
    - Specification data: TABLE3, TABLE3_STATEMENTS, CROSS_CASES, ACTIONS_2T2B,
      NON_ACTIONS, TEST_VALUES_1T1B, TEST_VALUES_2T2B, NON_CONDITIONS,
      NIC_STEPS_CASES, NIC_CLOSURE_1T1B, NIC_CLOSURE_2T2B, STATE_COUNTS,
      ALL_STATES_ORDER, SIGMA0_CASES, UNIVERSE_OF_CASES, INDEX_CASES,
      NOT_TOKENS, FMT_STATUS_CASES, FMT_STATE_CASES.
    - Tests: test_status_representation, test_table3_cells_are_complete,
      test_table3_cell, test_generalized_table3_case,
      test_generalized_table3_exhaustive, test_action_step_rejects_non_actions,
      test_test_values_1t1b, test_test_values_2t2b,
      test_test_values_never_empty, test_test_values_rejects_non_conditions,
      test_nic_steps_order, test_nic_steps_change_one_token,
      test_nic_closure_1t1b, test_nic_closure_2t2b,
      test_nic_closure_size_is_two_to_the_k, test_state_count_matches_all_states,
      test_all_states_order, test_sigma0, test_universe_of_keeps_program_names,
      test_universe_index, test_fmt_status, test_fmt_state,
      test_universe_is_a_frozen_value, test_outcomes_are_values.

Spec:
    proposal Table 3 and Section 3 ("Semantics"); docs/semantics.md sections 4
    (states) and 5 (generalized Table 3, values of conditions, NIC steps,
    blocked waits, reported token and reason); decisions D2 (token order), D4
    (atomic conditions), D7 (blocked wait), D8 (generalized Table 3), D11 (B
    holds every buffer); docs/evaluation.md section 6.3 (mutants M1-M6).
"""

from __future__ import annotations

from typing import FrozenSet, Tuple

import pytest

from cereal import model  # noqa: F401  (functions under test: model.action_step, ...)
from cereal.lang import And, Const, Done, If, Maybe, Not, Or, Program, Send, Wait, Write
from cereal.model import Blocked, Err, Ok, Outcome, State, Status, Universe

# ---------------------------------------------------------------------------
# Statuses and states, spelled exactly as docs/semantics.md section 4 writes
# them ("In code a status is a pair"), NOT taken from the constants of
# model.py; test_status_representation checks that the two agree.
# ---------------------------------------------------------------------------

IDLE_ST: Status = ("idle", None)
FLY_X: Status = ("fly", "x")
FIN_X: Status = ("fin", "x")
FLY_Y: Status = ("fly", "y")
FIN_Y: Status = ("fin", "y")

#: The three states of the universe with one token t and one buffer x.
S_IDLE: State = (IDLE_ST,)
S_FLY: State = (FLY_X,)
S_FIN: State = (FIN_X,)

#: The three possible results of model.test_values.
ONLY_TRUE: FrozenSet[bool] = frozenset({True})
ONLY_FALSE: FrozenSet[bool] = frozenset({False})
BOTH: FrozenSet[bool] = frozenset({True, False})

# ---------------------------------------------------------------------------
# Table 3 of the proposal (docs/semantics.md section 5.1), cell by cell
# ---------------------------------------------------------------------------

#: The statement (or test) of each row of Table 3. The row "nic" has none.
#: Line numbers play no role in model.py.
TABLE3_STATEMENTS = {
    "send": Send(1, "t", "x"),
    "wait": Wait(1, "t"),
    "write": Write(1, "x"),
    "done": Done("t"),
}

#: One entry per cell: (cell id "row@column", row, state before, expected).
#: Universe: one token t, one buffer x. Expected values:
#:   rows send, wait, write: the Outcome of model.action_step; an Err carries
#:     the rule, the reported token and the reason text of docs/semantics.md
#:     section 5.6;
#:   row done: the frozenset returned by model.test_values for done(t);
#:   row nic: the tuple returned by model.nic_steps, pairs (token, state after);
#:     the table's "-" is ().
TABLE3: Tuple[Tuple[str, str, State, object], ...] = (
    ("send@idle", "send", S_IDLE, Ok(S_FLY)),
    ("send@fly", "send", S_FLY, Err(2, "t", "t is reused while t=fly(x)")),
    ("send@fin", "send", S_FIN, Ok(S_FLY)),
    ("wait@idle", "wait", S_IDLE, Ok(S_IDLE)),
    ("wait@fly", "wait", S_FLY, Blocked()),
    ("wait@fin", "wait", S_FIN, Ok(S_IDLE)),
    ("write@idle", "write", S_IDLE, Ok(S_IDLE)),
    ("write@fly", "write", S_FLY, Err(1, "t", "x is written while t=fly(x)")),
    ("write@fin", "write", S_FIN, Ok(S_FIN)),
    ("done@idle", "done", S_IDLE, ONLY_TRUE),
    ("done@fly", "done", S_FLY, ONLY_FALSE),
    ("done@fin", "done", S_FIN, ONLY_TRUE),
    ("nic@idle", "nic", S_IDLE, ()),
    ("nic@fly", "nic", S_FLY, (("t", S_FIN),)),
    ("nic@fin", "nic", S_FIN, ()),
)

# ---------------------------------------------------------------------------
# The generalized Table 3 (decision D8; docs/semantics.md section 5.2).
# Universe: tokens ("t", "u"), buffers ("x", "y"); a state is (t's status,
# u's status).
# ---------------------------------------------------------------------------

#: (case id, action, state before, expected Outcome).
CROSS_CASES: Tuple[Tuple[str, object, State, Outcome], ...] = (
    # Rule 1 is about ANY token that flies with the written buffer (example W;
    # mutant M5 "rule 1 looks only at the first token").
    (
        "write_x_while_u_fly_x",
        Write(1, "x"),
        (IDLE_ST, FLY_X),
        Err(1, "u", "x is written while u=fly(x)"),
    ),
    # A token that flies with ANOTHER buffer does not matter for a write.
    ("write_x_while_t_fly_y", Write(1, "x"), (FLY_Y, IDLE_ST), Ok((FLY_Y, IDLE_ST))),
    # Several tokens fly with x: the reported token is the first in token order.
    (
        "write_x_while_t_and_u_fly_x",
        Write(1, "x"),
        (FLY_X, FLY_X),
        Err(1, "t", "x is written while t=fly(x)"),
    ),
    # ... the first token that flies WITH x, not the first token that flies.
    (
        "write_x_while_t_fly_y_u_fly_x",
        Write(1, "x"),
        (FLY_Y, FLY_X),
        Err(1, "u", "x is written while u=fly(x)"),
    ),
    # fin(x) and fly(y) never block a write of x.
    ("write_x_while_t_fin_x_u_fly_y", Write(1, "x"), (FIN_X, FLY_Y), Ok((FIN_X, FLY_Y))),
    ("write_y_while_t_fly_x_u_fin_y", Write(1, "y"), (FLY_X, FIN_Y), Ok((FLY_X, FIN_Y))),
    # Rule 2 fires when t is fly of ANY buffer (example R; mutant M6 "rule 2
    # only when t is fly of the same buffer").
    (
        "send_y_while_t_fly_x",
        Send(1, "t", "y"),
        (FLY_X, IDLE_ST),
        Err(2, "t", "t is reused while t=fly(x)"),
    ),
    (
        "send_x_while_t_fly_y",
        Send(1, "t", "x"),
        (FLY_Y, IDLE_ST),
        Err(2, "t", "t is reused while t=fly(y)"),
    ),
    # A send from fin(y) is allowed and gives fly(x): the completion that
    # nobody waited for is dropped (examples poll_then_reuse, double_nic).
    ("send_x_from_fin_y", Send(1, "t", "x"), (FIN_Y, IDLE_ST), Ok((FLY_X, IDLE_ST))),
    ("send_y_from_fin_x_u", Send(1, "u", "y"), (IDLE_ST, FIN_X), Ok((IDLE_ST, FLY_Y))),
    # Rule 2 is about the sending token only: two tokens may fly with one
    # buffer (example C).
    ("send_u_x_while_t_fly_x", Send(1, "u", "x"), (FLY_X, IDLE_ST), Ok((FLY_X, FLY_X))),
    ("send_t_x_while_u_fly_x", Send(1, "t", "x"), (IDLE_ST, FLY_X), Ok((FLY_X, FLY_X))),
    # wait acts on its own token only.
    ("wait_t_while_u_fly_x", Wait(1, "t"), (IDLE_ST, FLY_X), Ok((IDLE_ST, FLY_X))),
    ("wait_u_fin_y_while_t_fly_x", Wait(1, "u"), (FLY_X, FIN_Y), Ok((FLY_X, IDLE_ST))),
    ("wait_t_fly_y_is_blocked", Wait(1, "t"), (FLY_Y, FIN_X), Blocked()),
    ("wait_t_fin_y_while_u_fly_x", Wait(1, "t"), (FIN_Y, FLY_X), Ok((IDLE_ST, FLY_X))),
)

#: Every action over tokens (t, u) and buffers (x, y): 8 actions, checked in
#: every one of the 25 states by test_generalized_table3_exhaustive.
ACTIONS_2T2B: Tuple[object, ...] = (
    Send(1, "t", "x"),
    Send(2, "t", "y"),
    Send(3, "u", "x"),
    Send(4, "u", "y"),
    Wait(5, "t"),
    Wait(6, "u"),
    Write(7, "x"),
    Write(8, "y"),
)

#: Values that are not actions; model.action_step must raise TypeError.
NON_ACTIONS: Tuple[Tuple[str, object], ...] = (
    ("if_node", If(1, Const(True), (), ())),
    ("condition", Done("t")),
    ("source_text", "x = 1"),
    ("none", None),
)

# ---------------------------------------------------------------------------
# Values of conditions (docs/semantics.md section 5.3; decision D4)
# ---------------------------------------------------------------------------

#: (case id, condition, state, expected frozenset) with one token t, one buffer x.
TEST_VALUES_1T1B: Tuple[Tuple[str, object, State, FrozenSet[bool]], ...] = (
    ("true@fly", Const(True), S_FLY, ONLY_TRUE),
    ("false@idle", Const(False), S_IDLE, ONLY_FALSE),
    ("maybe@idle", Maybe(), S_IDLE, BOTH),
    ("data_condition@fin", Maybe("i < n"), S_FIN, BOTH),
    ("not_done@fly", Not(Done("t")), S_FLY, ONLY_TRUE),
    ("not_done@fin", Not(Done("t")), S_FIN, ONLY_FALSE),
    ("not_maybe@idle", Not(Maybe()), S_IDLE, BOTH),
    ("not_false@fin", Not(Const(False)), S_FIN, ONLY_TRUE),
    ("maybe_and_done@fly", And(Maybe(), Done("t")), S_FLY, ONLY_FALSE),
    ("maybe_and_done@fin", And(Maybe(), Done("t")), S_FIN, BOTH),
    ("done_and_maybe@idle", And(Done("t"), Maybe()), S_IDLE, BOTH),
    ("done_or_maybe@fly", Or(Done("t"), Maybe()), S_FLY, BOTH),
    ("done_or_maybe@fin", Or(Done("t"), Maybe()), S_FIN, ONLY_TRUE),
    ("true_and_false@idle", And(Const(True), Const(False)), S_IDLE, ONLY_FALSE),
    ("false_or_true@fly", Or(Const(False), Const(True)), S_FLY, ONLY_TRUE),
    # Every Maybe occurrence chooses independently: with ONE shared choice
    # "m and not m" would always be false and "m or not m" always true.
    ("maybe_and_not_maybe@idle", And(Maybe(), Not(Maybe())), S_IDLE, BOTH),
    ("maybe_or_not_maybe@idle", Or(Maybe(), Not(Maybe())), S_IDLE, BOTH),
)

#: (case id, condition, state, expected frozenset) with tokens (t, u), buffers (x, y).
TEST_VALUES_2T2B: Tuple[Tuple[str, object, State, FrozenSet[bool]], ...] = (
    ("done_u_ignores_t", Done("u"), (FLY_X, IDLE_ST), ONLY_TRUE),
    ("done_t_fly_other_buffer", Done("t"), (FLY_Y, FIN_X), ONLY_FALSE),
    ("done_t_fin_other_buffer", Done("t"), (FIN_Y, FLY_X), ONLY_TRUE),
    ("or_one_done_is_enough", Or(Done("t"), Done("u")), (FLY_X, FIN_Y), ONLY_TRUE),
    ("or_both_fly", Or(Done("t"), Done("u")), (FLY_X, FLY_Y), ONLY_FALSE),
    ("and_needs_both", And(Done("t"), Done("u")), (FLY_X, FIN_Y), ONLY_FALSE),
    ("and_both_fin", And(Done("t"), Done("u")), (FIN_X, FIN_Y), ONLY_TRUE),
    ("and_not", And(Done("t"), Not(Done("u"))), (FIN_X, FLY_Y), ONLY_TRUE),
    ("not_or_both_fly", Not(Or(Done("t"), Done("u"))), (FLY_X, FLY_Y), ONLY_TRUE),
)

#: Values that are not conditions; model.test_values must raise TypeError.
NON_CONDITIONS: Tuple[Tuple[str, object], ...] = (
    ("statement", Write(1, "x")),
    ("source_text", "done(t)"),
    ("python_bool", True),
    ("none", None),
)

# ---------------------------------------------------------------------------
# NIC steps and the NIC closure (docs/semantics.md section 5.4; decision D2)
# ---------------------------------------------------------------------------

#: (case id, state, expected model.nic_steps result) with tokens (t, u),
#: buffers (x, y): one pair (token, state after) per token in flight, in
#: token order.
NIC_STEPS_CASES: Tuple[Tuple[str, State, Tuple[Tuple[str, State], ...]], ...] = (
    ("none_in_flight", (IDLE_ST, FIN_X), ()),
    ("only_t", (FLY_Y, IDLE_ST), (("t", (FIN_Y, IDLE_ST)),)),
    ("only_u", (FIN_X, FLY_Y), (("u", (FIN_X, FIN_Y)),)),
    ("both_in_token_order", (FLY_X, FLY_Y), (("t", (FIN_X, FLY_Y)), ("u", (FLY_X, FIN_Y)))),
    ("both_same_buffer", (FLY_X, FLY_X), (("t", (FIN_X, FLY_X)), ("u", (FLY_X, FIN_X)))),
)

#: (case id, state, expected model.nic_closure result) with one token t, one buffer x.
NIC_CLOSURE_1T1B: Tuple[Tuple[str, State, FrozenSet[State]], ...] = (
    ("idle", S_IDLE, frozenset({S_IDLE})),
    ("fly", S_FLY, frozenset({S_FLY, S_FIN})),
    ("fin", S_FIN, frozenset({S_FIN})),
)

#: (case id, state, expected model.nic_closure result) with tokens (t, u),
#: buffers (x, y). "both_fly" needs two NIC steps to reach (fin(x), fin(y)).
NIC_CLOSURE_2T2B: Tuple[Tuple[str, State, FrozenSet[State]], ...] = (
    ("none_in_flight", (FIN_X, IDLE_ST), frozenset({(FIN_X, IDLE_ST)})),
    ("t_in_flight", (FLY_X, IDLE_ST), frozenset({(FLY_X, IDLE_ST), (FIN_X, IDLE_ST)})),
    (
        "both_fly",
        (FLY_X, FLY_Y),
        frozenset({(FLY_X, FLY_Y), (FIN_X, FLY_Y), (FLY_X, FIN_Y), (FIN_X, FIN_Y)}),
    ),
)

# ---------------------------------------------------------------------------
# The universe and its state space (docs/semantics.md section 4; Result 3)
# ---------------------------------------------------------------------------

#: (case id, tokens, buffers, |S|) with |S| = (1 + 2|B|) ** |T|.
STATE_COUNTS: Tuple[Tuple[str, Tuple[str, ...], Tuple[str, ...], int], ...] = (
    ("0t0b", (), (), 1),
    ("1t1b", ("t",), ("x",), 3),
    ("2t2b", ("t", "u"), ("x", "y"), 25),
    ("2t1b", ("t", "u"), ("x",), 9),
    ("1t0b", ("t",), (), 1),
    ("1t2b", ("t",), ("x", "y"), 5),
    ("0t2b", (), ("x", "y"), 1),
)

#: (case id, tokens, buffers, the exact result of all_states()): itertools.product
#: order over the per-token list [idle, fly(b1), ..., fly(bk), fin(b1), ..., fin(bk)].
ALL_STATES_ORDER: Tuple[Tuple[str, Tuple[str, ...], Tuple[str, ...], Tuple[State, ...]], ...] = (
    ("0t0b", (), (), ((),)),
    ("1t1b", ("t",), ("x",), (S_IDLE, S_FLY, S_FIN)),
    ("1t2b", ("t",), ("x", "y"), ((IDLE_ST,), (FLY_X,), (FLY_Y,), (FIN_X,), (FIN_Y,))),
    (
        "2t1b",
        ("t", "u"),
        ("x",),
        (
            (IDLE_ST, IDLE_ST),
            (IDLE_ST, FLY_X),
            (IDLE_ST, FIN_X),
            (FLY_X, IDLE_ST),
            (FLY_X, FLY_X),
            (FLY_X, FIN_X),
            (FIN_X, IDLE_ST),
            (FIN_X, FLY_X),
            (FIN_X, FIN_X),
        ),
    ),
)

#: (case id, tokens, buffers, expected sigma0()).
SIGMA0_CASES: Tuple[Tuple[str, Tuple[str, ...], Tuple[str, ...], State], ...] = (
    ("no_tokens", (), ("x",), ()),
    ("one_token", ("t",), ("x",), (IDLE_ST,)),
    ("two_tokens", ("t", "u"), ("x", "y"), (IDLE_ST, IDLE_ST)),
    ("token_without_buffer", ("t",), (), (IDLE_ST,)),
)

#: (case id, program, expected tokens, expected buffers) for Universe.of.
UNIVERSE_OF_CASES: Tuple[Tuple[str, Program, Tuple[str, ...], Tuple[str, ...]], ...] = (
    ("two_tokens_one_buffer", Program((), ("t", "u"), ("x",), ()), ("t", "u"), ("x",)),
    ("token_without_buffer", Program((Wait(1, "t"),), ("t",), (), ("wait(t)",)), ("t",), ()),
    ("buffer_without_token", Program((Write(1, "x"),), (), ("x",), ("x = 1",)), (), ("x",)),
    ("empty_program", Program((), (), (), ()), (), ()),
)

#: (token, expected index) in Universe(("t", "u"), ("x", "y")).
INDEX_CASES: Tuple[Tuple[str, int], ...] = (("t", 0), ("u", 1))

#: Names that are not tokens of Universe(("t", "u"), ("x", "y")); index raises KeyError.
NOT_TOKENS: Tuple[str, ...] = ("x", "v", "")

#: (case id, status, expected fmt_status text).
FMT_STATUS_CASES: Tuple[Tuple[str, Status, str], ...] = (
    ("idle", IDLE_ST, "idle"),
    ("fly_x", FLY_X, "fly(x)"),
    ("fin_y", FIN_Y, "fin(y)"),
)

#: (case id, tokens, buffers, state, expected fmt_state text).
FMT_STATE_CASES: Tuple[Tuple[str, Tuple[str, ...], Tuple[str, ...], State, str], ...] = (
    ("one_token_idle", ("t",), ("x",), S_IDLE, "t=idle"),
    ("one_token_fly", ("t",), ("x",), S_FLY, "t=fly(x)"),
    ("two_tokens", ("t", "u"), ("x", "y"), (FLY_X, IDLE_ST), "t=fly(x) u=idle"),
    ("two_tokens_fin_fly", ("t", "u"), ("x", "y"), (FIN_Y, FLY_X), "t=fin(y) u=fly(x)"),
    ("no_tokens", (), ("x",), (), "(no tokens)"),
)


# ---------------------------------------------------------------------------
# Representation
# ---------------------------------------------------------------------------


def test_status_representation() -> None:
    """Check that model.py spells statuses and rules as docs/semantics.md does.

    Description:
        The expected data of this file spells statuses as plain pairs, from
        docs/semantics.md section 4. This test ties that spelling to the
        constants and constructors of model.py, so that every other test can
        compare states with ==.

    Checks:
        model.IDLE == "idle", model.FLY == "fly", model.FIN == "fin",
        model.IDLE_STATUS == ("idle", None), model.fly(b) == ("fly", b),
        model.fin(b) == ("fin", b), RULE_WRITE_IN_FLIGHT == 1 and
        RULE_TOKEN_IN_FLIGHT == 2.

    Setup:
        The buffers "x" and "y".

    Expected:
        All equalities hold; model.fly("x") == FLY_X and model.fin("y") == FIN_Y.

    Spec:
        docs/semantics.md sections 4 (states) and 5.6 (rule numbers); proposal
        Section 1 (rules 1 and 2).
    """
    # How to write:
    #   1. assert (model.IDLE, model.FLY, model.FIN) == ("idle", "fly", "fin")
    #   2. assert model.IDLE_STATUS == IDLE_ST
    #   3. assert model.fly("x") == FLY_X and model.fin("x") == FIN_X
    #      assert model.fly("y") == FLY_Y and model.fin("y") == FIN_Y
    #   4. assert model.RULE_WRITE_IN_FLIGHT == 1 and model.RULE_TOKEN_IN_FLIGHT == 2
    # Pitfalls:
    #   - If this test fails, fix model.py or the semantics document first;
    #     every other test of this file assumes these spellings.
    pytest.skip("TODO(YX): test_model.test_status_representation")


# ---------------------------------------------------------------------------
# Table 3, cell by cell
# ---------------------------------------------------------------------------


def test_table3_cells_are_complete() -> None:
    """Check that TABLE3 has exactly one entry per cell of the proposal's Table 3.

    Description:
        A guard on the data of this file: every row (send, wait, write, done,
        nic) times every column (idle, fly, fin) appears once, so no cell can
        silently go untested.

    Checks:
        The set of TABLE3 ids is exactly {row@column} for the 5 rows and the 3
        columns, without duplicates, and each entry's row and start state agree
        with its id.

    Setup:
        TABLE3; the column states idle -> S_IDLE, fly -> S_FLY, fin -> S_FIN.

    Expected:
        15 distinct ids such as "send@fly"; for each entry, row == the part of
        the id before "@" and the state matches the part after it.

    Spec:
        proposal Table 3; docs/semantics.md section 5.1; docs/architecture.md
        section 7.2 (test_model: 5 rows x 3 columns).
    """
    # How to write:
    #   1. rows = ("send", "wait", "write", "done", "nic");
    #      columns = {"idle": S_IDLE, "fly": S_FLY, "fin": S_FIN}.
    #   2. ids = [case[0] for case in TABLE3]; assert len(ids) == len(set(ids)) == 15
    #   3. assert set(ids) == {f"{r}@{c}" for r in rows for c in columns}
    #   4. For each (cell, row, start, _) in TABLE3: r, c = cell.split("@");
    #      assert r == row and columns[c] == start.
    pytest.skip("TODO(YX): test_model.test_table3_cells_are_complete")


@pytest.mark.parametrize(
    "row, start, expected", [c[1:] for c in TABLE3], ids=[c[0] for c in TABLE3]
)
def test_table3_cell(row: str, start: State, expected: object, u_1t1b: Universe) -> None:
    """Check one cell of Table 3 (one token t, one buffer x).

    Description:
        The proposal's Table 3, cell by cell: the statement of the row (or the
        test done(t), or one NIC step) in the state of the column must give
        exactly the entry of the table. These cells are the ones that the
        mutants M1-M4 of docs/evaluation.md section 6.3 break (write@fly,
        done@idle, wait@idle, send@fin).

    Checks:
        rows send, wait, write: model.action_step(u, TABLE3_STATEMENTS[row],
        start) == expected (the whole Outcome, including Err's token and
        reason); row done: model.test_values(u, Done("t"), start) == expected;
        row nic: model.nic_steps(u, start) == expected.

    Setup:
        u_1t1b; one TABLE3 entry per case, ids "row@column" (e.g. send@fly).

    Expected:
        The entry of TABLE3: Ok(new state), Blocked() or Err(rule, token,
        reason) for an action; {True} or {False} for done(t); () or
        (("t", (fin(x),)),) for the NIC step.

    Spec:
        proposal Table 3; docs/semantics.md sections 5.1, 5.3, 5.4, 5.5 and
        5.6; decisions D7 (blocked wait), D8.
    """
    # How to write:
    #   1. If row in ("send", "wait", "write"):
    #          assert model.action_step(u_1t1b, TABLE3_STATEMENTS[row], start) == expected
    #      Ok, Blocked and Err are frozen dataclasses, so == compares every
    #      field: the rule, the reported token AND the reason text.
    #   2. If row == "done":
    #          vals = model.test_values(u_1t1b, TABLE3_STATEMENTS["done"], start)
    #          assert isinstance(vals, frozenset) and vals == expected
    #   3. If row == "nic":
    #          assert model.nic_steps(u_1t1b, start) == expected
    #      (a tuple, not a list: compare with == against the tuple in TABLE3).
    # Pitfalls:
    #   - Never derive an expected value by running model.py: the point of this
    #     file is to be an independent reading of the PDF.
    #   - wait@fly is Blocked, which is not an error (D7).
    #   - done@idle is TRUE: a send that never started counts as done.
    pytest.skip("TODO(YX): test_model.test_table3_cell")


# ---------------------------------------------------------------------------
# The generalized Table 3 (D8)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "action, start, expected", [c[1:] for c in CROSS_CASES], ids=[c[0] for c in CROSS_CASES]
)
def test_generalized_table3_case(
    action: object, start: State, expected: Outcome, u_2t2b: Universe
) -> None:
    """Check one case of the generalized Table 3 with two tokens and two buffers.

    Description:
        Table 3 covers one token and one buffer only; decision D8 generalizes
        it. These cases pin the readings that matter for the examples: rule 1
        through another token (W), rule 2 with another buffer (R), a send from
        fin(y), two tokens flying with one buffer (C), wait per token, and the
        reported token of rule 1 (the first token in Universe order that flies
        with the written buffer).

    Checks:
        model.action_step(u_2t2b, action, start) == expected.

    Setup:
        u_2t2b (tokens t, u; buffers x, y); one CROSS_CASES entry per case.

    Expected:
        The Outcome in CROSS_CASES, with Err's token and reason text exactly as
        in docs/semantics.md section 5.6.

    Spec:
        docs/semantics.md sections 5.2 and 5.6; decisions D7, D8;
        docs/evaluation.md section 6.3 (mutants M5, M6).
    """
    # How to write:
    #   1. assert model.action_step(u_2t2b, action, start) == expected
    # Pitfalls:
    #   - States list t's status first and u's second (Universe order).
    pytest.skip("TODO(YX): test_model.test_generalized_table3_case")


def test_generalized_table3_exhaustive(u_2t2b: Universe) -> None:
    """Check every action in every state with two tokens and two buffers against an oracle.

    Description:
        An independent re-implementation of docs/semantics.md section 5.2,
        written inside the test from the table (never from model.py), compared
        with model.action_step on all 8 actions of ACTIONS_2T2B in all 25
        states of u_2t2b: 200 pairs.

    Checks:
        For every s in u_2t2b.all_states() and every a in ACTIONS_2T2B:
        model.action_step(u_2t2b, a, s) == oracle(a, s).

    Setup:
        u_2t2b; ACTIONS_2T2B; the oracle described below.

    Expected:
        No difference; exactly 200 pairs checked.

    Spec:
        docs/semantics.md sections 5.2 and 5.6; decisions D7, D8.
    """
    # How to write:
    #   1. Write a local oracle(a, s) from the table of docs/semantics.md
    #      section 5.2, WITHOUT calling model.py:
    #        - Send(_, t, x): i = ("t", "u").index(t); kind, b = s[i]
    #            kind == "fly" -> Err(2, t, f"{t} is reused while {t}=fly({b})")
    #            otherwise    -> Ok(s[:i] + (("fly", x),) + s[i + 1:])
    #        - Wait(_, t): i as above; "fly" -> Blocked();
    #            "fin" -> Ok(s[:i] + (("idle", None),) + s[i + 1:]); "idle" -> Ok(s)
    #        - Write(_, x): the first j in (0, 1) with s[j] == ("fly", x) ->
    #            Err(1, tok, f"{x} is written while {tok}=fly({x})") with
    #            tok = ("t", "u")[j]; no such j -> Ok(s)
    #   2. failures = [(a, s, model.action_step(u_2t2b, a, s), oracle(a, s))
    #                  for s in u_2t2b.all_states() for a in ACTIONS_2T2B
    #                  if model.action_step(u_2t2b, a, s) != oracle(a, s)]
    #   3. assert len(u_2t2b.all_states()) * len(ACTIONS_2T2B) == 200
    #   4. assert failures == [] (the message then lists every difference).
    # Pitfalls:
    #   - Keep the oracle literal and short; its value is that it is a second,
    #     independent reading of the table.
    pytest.skip("TODO(YX): test_model.test_generalized_table3_exhaustive")


@pytest.mark.parametrize(
    "value", [c[1] for c in NON_ACTIONS], ids=[c[0] for c in NON_ACTIONS]
)
def test_action_step_rejects_non_actions(value: object, u_1t1b: Universe) -> None:
    """Check that action_step raises TypeError for anything but Write, Send or Wait.

    Description:
        Tests and conditions are not actions; a caller that passes one has a
        bug, and model.action_step must say so instead of returning a result.

    Checks:
        model.action_step(u_1t1b, value, S_IDLE) raises TypeError.

    Setup:
        u_1t1b; the values of NON_ACTIONS (an If node, a condition, a string,
        None).

    Expected:
        TypeError.

    Spec:
        model.action_step docstring (Raises); docs/semantics.md section 5.
    """
    # How to write:
    #   1. with pytest.raises(TypeError): model.action_step(u_1t1b, value, S_IDLE)
    pytest.skip("TODO(YX): test_model.test_action_step_rejects_non_actions")


# ---------------------------------------------------------------------------
# Values of conditions
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "cond, start, expected", [c[1:] for c in TEST_VALUES_1T1B], ids=[c[0] for c in TEST_VALUES_1T1B]
)
def test_test_values_1t1b(
    cond: object, start: State, expected: FrozenSet[bool], u_1t1b: Universe
) -> None:
    """Check the values of a condition in one state (one token t, one buffer x).

    Description:
        Conditions are evaluated atomically in one state (D4): literals, done,
        maybe() and data conditions read as maybe() (both values), not, and,
        or, with every Maybe occurrence choosing independently.

    Checks:
        model.test_values(u_1t1b, cond, start) == expected, and the result is a
        frozenset.

    Setup:
        u_1t1b; one TEST_VALUES_1T1B entry per case.

    Expected:
        The frozenset in TEST_VALUES_1T1B ({True}, {False} or {True, False}).

    Spec:
        docs/semantics.md section 5.3; decisions D4, D10.
    """
    # How to write:
    #   1. vals = model.test_values(u_1t1b, cond, start)
    #   2. assert isinstance(vals, frozenset) and vals == expected
    # Pitfalls:
    #   - maybe_and_not_maybe expects BOTH values: a model that shares one
    #     choice between the two Maybe occurrences would give {False}.
    #   - Always call it as model.test_values. Never write
    #     "from cereal.model import test_values" in a test module: the name
    #     starts with "test", so pytest would collect the imported function
    #     as a test and fail on its parameters u, c and s.
    pytest.skip("TODO(YX): test_model.test_test_values_1t1b")


@pytest.mark.parametrize(
    "cond, start, expected", [c[1:] for c in TEST_VALUES_2T2B], ids=[c[0] for c in TEST_VALUES_2T2B]
)
def test_test_values_2t2b(
    cond: object, start: State, expected: FrozenSet[bool], u_2t2b: Universe
) -> None:
    """Check the values of a condition over two tokens in one state.

    Description:
        done(t) looks at t's status only (any buffer), and and/or combine the
        values of their operands evaluated in the SAME state.

    Checks:
        model.test_values(u_2t2b, cond, start) == expected.

    Setup:
        u_2t2b; one TEST_VALUES_2T2B entry per case.

    Expected:
        The frozenset in TEST_VALUES_2T2B.

    Spec:
        docs/semantics.md sections 5.2 (rows done) and 5.3; decisions D4, D8.
    """
    # How to write:
    #   1. assert model.test_values(u_2t2b, cond, start) == expected
    pytest.skip("TODO(YX): test_model.test_test_values_2t2b")


def test_test_values_never_empty(u_1t1b: Universe) -> None:
    """Check that every condition has at least one value in every state.

    Description:
        vals(b, s) is never empty (docs/semantics.md section 5.3); the KAT
        encoding needs b+ + b- = 1 (section 7.3), and the tools would lose runs
        otherwise.

    Checks:
        For every condition of TEST_VALUES_1T1B and every state of
        u_1t1b.all_states(), the result is a non-empty frozenset whose elements
        are bools.

    Setup:
        u_1t1b; the conditions of TEST_VALUES_1T1B.

    Expected:
        Always a non-empty subset of {True, False}.

    Spec:
        docs/semantics.md sections 5.3 and 7.3.
    """
    # How to write:
    #   1. For cond in {case[1] for case in TEST_VALUES_1T1B} (or the list, with
    #      duplicates) and s in u_1t1b.all_states():
    #          vals = model.test_values(u_1t1b, cond, s)
    #          assert isinstance(vals, frozenset) and vals and vals <= BOTH
    pytest.skip("TODO(YX): test_model.test_test_values_never_empty")


@pytest.mark.parametrize(
    "value", [c[1] for c in NON_CONDITIONS], ids=[c[0] for c in NON_CONDITIONS]
)
def test_test_values_rejects_non_conditions(value: object, u_1t1b: Universe) -> None:
    """Check that test_values raises TypeError for anything that is not a condition node.

    Description:
        Statements, strings and plain Python values are not conditions.

    Checks:
        model.test_values(u_1t1b, value, S_IDLE) raises TypeError.

    Setup:
        u_1t1b; the values of NON_CONDITIONS.

    Expected:
        TypeError.

    Spec:
        model.test_values docstring (Raises); docs/semantics.md section 5.3.
    """
    # How to write:
    #   1. with pytest.raises(TypeError): model.test_values(u_1t1b, value, S_IDLE)
    # Pitfalls:
    #   - The Python value True is not Const(True): it must be rejected too.
    pytest.skip("TODO(YX): test_model.test_test_values_rejects_non_conditions")


# ---------------------------------------------------------------------------
# NIC steps and the NIC closure
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "start, expected", [c[1:] for c in NIC_STEPS_CASES], ids=[c[0] for c in NIC_STEPS_CASES]
)
def test_nic_steps_order(
    start: State, expected: Tuple[Tuple[str, State], ...], u_2t2b: Universe
) -> None:
    """Check the NIC steps of a state and their order.

    Description:
        One NIC step finishes one send in flight (fly(b) -> fin(b)). The steps
        are listed in token order, which the Universe fixes as the order of
        token names (D2); the explorer's tie-break depends on this order.

    Checks:
        model.nic_steps(u_2t2b, start) == expected (a tuple, in this order).

    Setup:
        u_2t2b; one NIC_STEPS_CASES entry per case.

    Expected:
        The tuple in NIC_STEPS_CASES; () when no token is in flight.

    Spec:
        proposal Table 3 (row "NIC step"); docs/semantics.md sections 5.4 and
        9.4; decision D2.
    """
    # How to write:
    #   1. assert model.nic_steps(u_2t2b, start) == expected
    # Pitfalls:
    #   - Compare with the tuple itself, never with a set: the order is part of
    #     the specification.
    pytest.skip("TODO(YX): test_model.test_nic_steps_order")


def test_nic_steps_change_one_token(u_2t2b: Universe) -> None:
    """Check that every NIC step changes exactly one flying token to fin.

    Description:
        Property of section 5.4 on all 25 states: one step per token in flight,
        each changing only that token from fly(b) to fin(b) (same buffer), in
        token order.

    Checks:
        For every s in u_2t2b.all_states(): the tokens of nic_steps(u, s) are
        exactly the tokens i with s[i][0] == "fly", in increasing i; each
        successor s2 equals s except s2[i] == ("fin", s[i][1]).

    Setup:
        u_2t2b.

    Expected:
        The property holds for all 25 states.

    Spec:
        docs/semantics.md section 5.4 (properties 1 and 3); decision D2.
    """
    # How to write:
    #   1. For s in u_2t2b.all_states():
    #          flying = [i for i, st in enumerate(s) if st[0] == "fly"]
    #          steps = model.nic_steps(u_2t2b, s)
    #          assert [tok for tok, _ in steps] == [u_2t2b.tokens[i] for i in flying]
    #          for (tok, s2), i in zip(steps, flying):
    #              assert s2 == s[:i] + (("fin", s[i][1]),) + s[i + 1:]
    pytest.skip("TODO(YX): test_model.test_nic_steps_change_one_token")


@pytest.mark.parametrize(
    "start, expected", [c[1:] for c in NIC_CLOSURE_1T1B], ids=[c[0] for c in NIC_CLOSURE_1T1B]
)
def test_nic_closure_1t1b(start: State, expected: FrozenSet[State], u_1t1b: Universe) -> None:
    """Check the NIC closure of each state with one token t and one buffer x.

    Description:
        N*(s): every state the NIC can reach from s in zero or more steps,
        including s itself.

    Checks:
        model.nic_closure(u_1t1b, start) == expected, and it is a frozenset.

    Setup:
        u_1t1b; one NIC_CLOSURE_1T1B entry per case.

    Expected:
        {idle} for idle, {fly(x), fin(x)} for fly(x), {fin(x)} for fin(x).

    Spec:
        docs/semantics.md sections 5.4 and 8.1 (pre_N).
    """
    # How to write:
    #   1. closure = model.nic_closure(u_1t1b, start)
    #   2. assert isinstance(closure, frozenset) and closure == expected
    pytest.skip("TODO(YX): test_model.test_nic_closure_1t1b")


@pytest.mark.parametrize(
    "start, expected", [c[1:] for c in NIC_CLOSURE_2T2B], ids=[c[0] for c in NIC_CLOSURE_2T2B]
)
def test_nic_closure_2t2b(start: State, expected: FrozenSet[State], u_2t2b: Universe) -> None:
    """Check the NIC closure with two tokens, including a two-step closure.

    Description:
        With both tokens in flight the closure has 4 states, one of which,
        (fin(x), fin(y)), needs TWO NIC steps. A closure that takes only one
        step (mutant V3 of docs/evaluation.md section 6.3) misses it.

    Checks:
        model.nic_closure(u_2t2b, start) == expected.

    Setup:
        u_2t2b; one NIC_CLOSURE_2T2B entry per case.

    Expected:
        The frozenset in NIC_CLOSURE_2T2B.

    Spec:
        docs/semantics.md section 5.4; docs/evaluation.md section 6.3 (V3).
    """
    # How to write:
    #   1. assert model.nic_closure(u_2t2b, start) == expected
    pytest.skip("TODO(YX): test_model.test_nic_closure_2t2b")


def test_nic_closure_size_is_two_to_the_k(u_2t2b: Universe) -> None:
    """Check that the NIC closure of a state with k tokens in flight has 2 ** k states.

    Description:
        Each flying token is either still flying or finished, independently,
        so N*(s) has exactly 2 ** k states; it contains s and is closed under
        NIC steps.

    Checks:
        For every s in u_2t2b.all_states(), with k the number of statuses of
        kind "fly": len(nic_closure(u, s)) == 2 ** k; s is in the closure; for
        every c in the closure, every successor in nic_steps(u, c) is in the
        closure; every c differs from s only by fly(b) -> fin(b) changes.

    Setup:
        u_2t2b (k ranges over 0, 1, 2).

    Expected:
        The properties hold for all 25 states.

    Spec:
        docs/semantics.md section 5.4; docs/architecture.md section 7.2
        ("the NIC closure has 2 ** (number of flying tokens) states").
    """
    # How to write:
    #   1. For s in u_2t2b.all_states():
    #          k = sum(1 for st in s if st[0] == "fly")
    #          closure = model.nic_closure(u_2t2b, s)
    #          assert len(closure) == 2 ** k and s in closure
    #          for c in closure:
    #              assert all(s2 in closure for _, s2 in model.nic_steps(u_2t2b, c))
    #              assert all(a == b or (a[0] == "fly" and b == ("fin", a[1]))
    #                         for a, b in zip(s, c))
    pytest.skip("TODO(YX): test_model.test_nic_closure_size_is_two_to_the_k")


# ---------------------------------------------------------------------------
# The universe and its state space
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "tokens, buffers, expected", [c[1:] for c in STATE_COUNTS], ids=[c[0] for c in STATE_COUNTS]
)
def test_state_count_matches_all_states(
    tokens: Tuple[str, ...], buffers: Tuple[str, ...], expected: int
) -> None:
    """Check the state-count formula of Result 3 against the enumeration.

    Description:
        |S| = (1 + 2|B|) ** |T|: state_count() computes the formula and
        all_states() enumerates S; both must give the hand-computed number.

    Checks:
        Universe(tokens, buffers).state_count() == expected ==
        len(all_states()) == len(set(all_states())).

    Setup:
        One STATE_COUNTS entry per case, including (|T|, |B|) = (0, 0), (1, 1),
        (2, 2) and (2, 1).

    Expected:
        The count in STATE_COUNTS (1, 3, 25, 9, ...).

    Spec:
        proposal Result 3; docs/semantics.md sections 4 and 8.5.
    """
    # How to write:
    #   1. u = Universe(tokens, buffers); states = u.all_states()
    #   2. assert u.state_count() == expected
    #   3. assert len(states) == expected and len(set(states)) == expected
    pytest.skip("TODO(YX): test_model.test_state_count_matches_all_states")


@pytest.mark.parametrize(
    "tokens, buffers, expected",
    [c[1:] for c in ALL_STATES_ORDER],
    ids=[c[0] for c in ALL_STATES_ORDER],
)
def test_all_states_order(
    tokens: Tuple[str, ...], buffers: Tuple[str, ...], expected: Tuple[State, ...]
) -> None:
    """Check that all_states() is a tuple in the documented, deterministic order.

    Description:
        S is enumerated in itertools.product order over the per-token list
        [idle, fly(b1), ..., fly(bk), fin(b1), ..., fin(bk)]. The order must
        never come from a set, whose iteration order changes between processes
        (string hashing is randomized).

    Checks:
        Universe(tokens, buffers).all_states() == expected exactly (same
        elements, same order), it is a tuple, and two calls give equal
        results.

    Setup:
        One ALL_STATES_ORDER entry per case; with no tokens the result is
        ((),).

    Expected:
        The tuple in ALL_STATES_ORDER.

    Spec:
        docs/semantics.md section 4; model.Universe.all_states docstring.
    """
    # How to write:
    #   1. u = Universe(tokens, buffers); first = u.all_states()
    #   2. assert isinstance(first, tuple) and first == expected
    #   3. assert u.all_states() == first
    pytest.skip("TODO(YX): test_model.test_all_states_order")


@pytest.mark.parametrize(
    "tokens, buffers, expected", [c[1:] for c in SIGMA0_CASES], ids=[c[0] for c in SIGMA0_CASES]
)
def test_sigma0(tokens: Tuple[str, ...], buffers: Tuple[str, ...], expected: State) -> None:
    """Check the initial state s0: every token idle.

    Description:
        Every run checked by the CLI starts in s0.

    Checks:
        Universe(tokens, buffers).sigma0() == expected, and s0 is a state of
        the universe (an element of all_states()).

    Setup:
        One SIGMA0_CASES entry per case.

    Expected:
        One ("idle", None) per token; () without tokens.

    Spec:
        docs/semantics.md section 4; proposal Section 3 ("sigma0").
    """
    # How to write:
    #   1. u = Universe(tokens, buffers)
    #   2. assert u.sigma0() == expected and u.sigma0() in u.all_states()
    pytest.skip("TODO(YX): test_model.test_sigma0")


@pytest.mark.parametrize(
    "program, tokens, buffers",
    [c[1:] for c in UNIVERSE_OF_CASES],
    ids=[c[0] for c in UNIVERSE_OF_CASES],
)
def test_universe_of_keeps_program_names(
    program: Program, tokens: Tuple[str, ...], buffers: Tuple[str, ...]
) -> None:
    """Check that Universe.of takes the token and buffer names of a program unchanged.

    Description:
        Universe.of copies Program.tokens and Program.buffers (already sorted by
        lang.parse) without re-ordering; a buffer that is never sent and a token
        that is never sent still count (D11).

    Checks:
        Universe.of(program) == Universe(tokens, buffers).

    Setup:
        Hand-built Program values of UNIVERSE_OF_CASES (no parser involved).

    Expected:
        The universe with exactly the names of the program.

    Spec:
        docs/semantics.md sections 3 and 4; decision D11.
    """
    # How to write:
    #   1. assert Universe.of(program) == Universe(tokens, buffers)
    pytest.skip("TODO(YX): test_model.test_universe_of_keeps_program_names")


def test_universe_index(u_2t2b: Universe) -> None:
    """Check the position of each token inside a state, and KeyError for other names.

    Description:
        Universe.index maps a token name to its position in Universe.tokens
        (the position of its status inside a State).

    Checks:
        u_2t2b.index(token) == position for every INDEX_CASES entry, and
        u_2t2b.index(name) raises KeyError for every name in NOT_TOKENS
        (a buffer name, an unknown name, the empty string).

    Setup:
        u_2t2b; INDEX_CASES; NOT_TOKENS.

    Expected:
        t -> 0, u -> 1; KeyError otherwise.

    Spec:
        docs/semantics.md section 4; model.Universe.index docstring.
    """
    # How to write:
    #   1. for token, position in INDEX_CASES: assert u_2t2b.index(token) == position
    #   2. for name in NOT_TOKENS:
    #          with pytest.raises(KeyError): u_2t2b.index(name)
    pytest.skip("TODO(YX): test_model.test_universe_index")


@pytest.mark.parametrize(
    "status, expected", [c[1:] for c in FMT_STATUS_CASES], ids=[c[0] for c in FMT_STATUS_CASES]
)
def test_fmt_status(status: Status, expected: str, u_2t2b: Universe) -> None:
    """Check the ASCII text of one status.

    Description:
        A status prints as idle, fly(x) or fin(x) (--trace, --wp, messages).

    Checks:
        u_2t2b.fmt_status(status) == expected, and the text is ASCII.

    Setup:
        u_2t2b; one FMT_STATUS_CASES entry per case.

    Expected:
        "idle", "fly(x)", "fin(y)".

    Spec:
        docs/semantics.md sections 4 (formatting) and 10.5 (ASCII only);
        decision D12.
    """
    # How to write:
    #   1. text = u_2t2b.fmt_status(status)
    #   2. assert text == expected and text.isascii()
    pytest.skip("TODO(YX): test_model.test_fmt_status")


@pytest.mark.parametrize(
    "tokens, buffers, state, expected",
    [c[1:] for c in FMT_STATE_CASES],
    ids=[c[0] for c in FMT_STATE_CASES],
)
def test_fmt_state(
    tokens: Tuple[str, ...], buffers: Tuple[str, ...], state: State, expected: str
) -> None:
    """Check the ASCII text of a state, including the state with no tokens.

    Description:
        A state prints as "t=fly(x) u=idle" (tokens in token order, one space
        between them) and as "(no tokens)" when the universe has no tokens.

    Checks:
        Universe(tokens, buffers).fmt_state(state) == expected, and the text is
        ASCII.

    Setup:
        One FMT_STATE_CASES entry per case.

    Expected:
        The text in FMT_STATE_CASES.

    Spec:
        docs/semantics.md sections 4 and 10.3 (trace format); decision D12.
    """
    # How to write:
    #   1. text = Universe(tokens, buffers).fmt_state(state)
    #   2. assert text == expected and text.isascii()
    pytest.skip("TODO(YX): test_model.test_fmt_state")


def test_universe_is_a_frozen_value(u_1t1b: Universe) -> None:
    """Check that a Universe is immutable, hashable and compared by value.

    Description:
        Both tools receive the same Universe and may key caches with it
        (nic_closure memo, Checker), so it must be a frozen value.

    Checks:
        Universe(("t",), ("x",)) == u_1t1b with equal hashes; assigning
        u_1t1b.tokens raises dataclasses.FrozenInstanceError; using the
        universe as a dict key works.

    Setup:
        u_1t1b and a second, equal Universe built directly.

    Expected:
        Equal, same hash, assignment rejected.

    Spec:
        model.Universe docstring (Mutability); docs/semantics.md section 4.
    """
    # How to write:
    #   1. other = Universe(("t",), ("x",))
    #   2. assert other == u_1t1b and hash(other) == hash(u_1t1b)
    #   3. assert {u_1t1b: 1}[other] == 1
    #   4. import dataclasses; with pytest.raises(dataclasses.FrozenInstanceError):
    #          u_1t1b.tokens = ("u",)   (add "# type: ignore" for the checker)
    pytest.skip("TODO(YX): test_model.test_universe_is_a_frozen_value")


def test_outcomes_are_values() -> None:
    """Check that Ok, Blocked and Err compare by value and are immutable.

    Description:
        The tests of this file compare outcomes with ==, and the explorer
        stores Err values in its runs; both need value semantics.

    Checks:
        Ok(S_FLY) == Ok((("fly", "x"),)); Ok(S_FLY) != Ok(S_FIN);
        Blocked() == Blocked(); Err(1, "t", "r") == Err(1, "t", "r") and
        != Err(2, "t", "r"); an Ok is never equal to a Blocked or an Err;
        assigning a field raises dataclasses.FrozenInstanceError.

    Setup:
        Outcome values built directly.

    Expected:
        As listed under Checks.

    Spec:
        model.Ok, model.Blocked, model.Err docstrings (Mutability).
    """
    # How to write:
    #   1. assert Ok(S_FLY) == Ok((("fly", "x"),)) and Ok(S_FLY) != Ok(S_FIN)
    #   2. assert Blocked() == Blocked()
    #   3. assert Err(1, "t", "r") == Err(1, "t", "r") and Err(1, "t", "r") != Err(2, "t", "r")
    #   4. assert Ok(S_IDLE) != Blocked() and Ok(S_IDLE) != Err(1, "t", "r")
    #   5. with pytest.raises(dataclasses.FrozenInstanceError): Ok(S_IDLE).state = S_FIN
    pytest.skip("TODO(YX): test_model.test_outcomes_are_values")
