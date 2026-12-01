"""test_mutants.py -- the mutation study: which guard catches which injected bug (P2).

Role:
    Injects known bugs ("mutants") into checker.py, explorer.py and model.py
    with pytest's monkeypatch, one at a time, and asserts that each is
    caught by the guard that should catch it (docs/architecture.md section
    7.5, docs/evaluation.md section 6):
      - a bug in ONE tool that changes a verdict or the final states (class
        V) is caught by compare.py;
      - the three classes that compare.py cannot see (docs/architecture.md
        section 3.4) are NOT caught by compare.py, but by the guards built
        for them: a bug in the shared model.py (class M) by the Table 3
        cells of tests/test_model.py and the goldens; a convention both
        tools get wrong together (class C) by the goldens and
        tests/test_explorer.py; a bug in WHICH shortest run the explorer
        prints (class R) by the goldens and the exhaustive D2 check of
        tests/test_explorer.py.
    MUTANTS is the table of docs/evaluation.md section 6.3 as data (same
    IDs V1-V10, M1-M6, S1-S3, R1-R4); this file is the source of that
    table and of question Q4 of the report. Without this file, leave the
    table out of the report.
    It does NOT measure the hit rates for the report (that is a long run
    with CEREAL_MUTANT_N=2000 and the seeds of docs/evaluation.md section
    4), and it does not test the tools themselves.

Depends on:
    cereal.lang, cereal.model, cereal.checker, cereal.explorer, cereal.cli,
    cereal.compare; tests/test_explorer.py (its SUCCESSOR_CASES,
    FINALS_CASES, D2_CASES and shortest_error_runs, imported as the sibling
    module "test_explorer": pytest's default "prepend" import mode puts
    tests/ on sys.path); pytest; Python standard library (dataclasses,
    importlib, inspect, os, pathlib, typing).

Must not import:
    Nothing is forbidden to tests (docs/architecture.md section 3.1).
    Mutants are applied only through the apply_mutant fixture, so that
    monkeypatch undoes them after every test.

Public API:
    Specification data (module-level constants):
    - CLASS_V, CLASS_M, CLASS_S, CLASS_R; COMPARE_CHECKS; EXPLORER_*:
      the bug classes and the guard names.
    - Mutant (dataclass) and MUTANTS: every mutant with how to apply it
      (Patch = (module, attribute path, factory name)) and the guards
      expected to catch it; MODEL_CELLS: the Table 3 cells the M mutants
      break.
    - MUTANT_SEED, MUTANT_N, MUTANT_CATCH_LIMIT: the random programs.
    - COMPARE_CATCHES, COMPARE_SILENT, MODEL_CATCHES, EXPLORER_CATCHES (and
      MUTANT_IDS and the matching *_IDS lists): the parametrizations.
    Mutant factories: one function per replacement (factory(original) ->
    replacement), registered in FACTORIES.
    Helpers: changed_goldens(), model_cell_holds(cell),
    explorer_guard_failures(guard).
    Fixture: apply_mutant.
    Tests: test_mutant_table_is_consistent; test_compare_catches_mutant;
    test_compare_misses_mutant; test_golden_catches_mutant;
    test_model_catches_mutant; test_explorer_tests_catch_mutant.

Spec:
    docs/architecture.md sections 3.4 and 7.5; docs/evaluation.md section
    6 (6.3 is the table); docs/semantics.md sections 5, 6, 8 and 9;
    decisions D2, D4, D7, D8.
"""

from __future__ import annotations

import importlib  # noqa: F401  (apply_mutant resolves the patched modules)
import inspect  # noqa: F401  (apply_mutant reads the original attribute statically)
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

import pytest

from cereal import checker, cli, compare, explorer, lang, model  # noqa: F401  (patched and called)
from cereal.lang import Action, Cond, Done, Send, Wait, Write
from cereal.model import FIN, FLY, IDLE_STATUS, Err, Ok, Outcome, State, Status, Universe

# The explorer guards reuse the data and the helper of tests/test_explorer.py.
# pytest's default "prepend" import mode puts tests/ on sys.path; if tests/
# ever becomes a package (tests/__init__.py), the module is tests.test_explorer.
try:
    import test_explorer as explorer_tests  # noqa: F401  (used by explorer_guard_failures)
except ImportError:  # pragma: no cover  (only when tests/ is a package)
    from tests import test_explorer as explorer_tests  # noqa: F401

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

#: The repository root (this file is tests/test_mutants.py).
REPO_ROOT: Path = Path(__file__).resolve().parent.parent

#: The example programs and their hand-computed .expected goldens.
EXAMPLES_DIR: Path = REPO_ROOT / "examples"

#: Every example as "<group>/<name>" (e.g. "table/W"), sorted.
ALL_EXAMPLES: Tuple[str, ...] = tuple(
    sorted(
        path.relative_to(EXAMPLES_DIR).with_suffix("").as_posix()
        for path in EXAMPLES_DIR.glob("*/*.py")
    )
)

# ---------------------------------------------------------------------------
# Classes, guards and the random programs
# ---------------------------------------------------------------------------

#: A bug in one tool that changes a verdict or the final states: compare.py
#: catches it (and the CLI's own agreement check prints INTERNAL ERROR).
CLASS_V = "V"
#: A bug in the shared model.py (docs/architecture.md section 3.4, class 1).
CLASS_M = "M"
#: A convention both tools get wrong together (class 2).
CLASS_S = "S"
#: A bug in WHICH shortest run the explorer prints (class 3).
CLASS_R = "R"

#: The compare checks of the default run, as stored in Mismatch.check
#: ("a", "b", "c", "bounds"); --extra checks are not used here.
COMPARE_CHECKS: Tuple[str, ...] = (
    compare.CHECK_VERDICT,
    compare.CHECK_ALL_STARTS,
    compare.CHECK_POST,
    compare.CHECK_BOUNDS,
)

#: Explorer guard: some case of test_explorer.SUCCESSOR_CASES fails.
EXPLORER_SUCCESSORS = "successors"
#: Explorer guard: some case of test_explorer.FINALS_CASES fails.
EXPLORER_FINALS = "finals"
#: Explorer guard: the exhaustive D2 check fails on some test_explorer.D2_CASES.
EXPLORER_D2 = "d2"

#: Every explorer guard, in report order.
EXPLORER_GUARDS: Tuple[str, ...] = (EXPLORER_SUCCESSORS, EXPLORER_FINALS, EXPLORER_D2)

#: Seed of the random programs given to compare under a mutant.
MUTANT_SEED: int = 0

#: Number of random programs of the "compare misses it" test, and the minimum
#: number of the "compare catches it" test. Small by default to keep the one
#: command fast; set the environment variable CEREAL_MUTANT_N (e.g. 2000) for
#: the long run whose counts go into the report.
MUTANT_N: int = int(os.environ.get("CEREAL_MUTANT_N", "50"))

#: The "compare catches it" test gives up after this many programs.
MUTANT_CATCH_LIMIT: int = 2000

#: Prefix of the line the CLI prints when the checker and the explorer
#: disagree (cli.Disagreement, D12); every golden changed by a V mutant
#: shows it.
INTERNAL_PREFIX: str = "INTERNAL ERROR: "

#: How to apply one part of a mutant: (module name, attribute path inside the
#: module, name of the factory in FACTORIES). The factory receives the
#: original attribute and returns its replacement, e.g.
#: ("cereal.checker", "Checker._wp_while", "least_fixpoint_wp_while").
#: Patch a name WHERE IT IS LOOKED UP: checker.py and explorer.py import
#: action_step, test_values, nic_steps and nic_closure by name, so a model.py
#: mutant patches cereal.model AND every module that imported the name.
Patch = Tuple[str, str, str]

#: A mutant factory: factory(original attribute) -> replacement.
Factory = Callable[[Any], Any]


@dataclass(frozen=True)
class Mutant:
    """One injected bug and the guards expected to catch it (one row of evaluation.md 6.3).

    Description:
        A small, deliberate bug in checker.py, explorer.py, model.py (or the
        Universe), described as data: how to apply it with monkeypatch, and
        what each guard must report under it.

    Attributes:
        mid (str): the ID of docs/evaluation.md section 6.3 and of the report
            (V1..V10, M1..M6, S1..S3, R1..R4).
        name (str): a short kebab-case name; the pytest id is f"{mid}-{name}".
        klass (str): CLASS_V, CLASS_M, CLASS_S or CLASS_R.
        bug (str): what the mutant changes, in one sentence.
        patches (tuple[Patch, ...]): how to apply it (see Patch).
        compare_catches (tuple[str, ...]): compare checks that must each
            report at least one mismatch on the random programs.
        compare_silent (tuple[str, ...]): compare checks that must report
            nothing on MUTANT_N random programs.
        goldens (tuple[str, ...]): EXACTLY the examples whose CLI line
            changes under the mutant (sorted as in ALL_EXAMPLES).
        changed_lines (tuple[tuple[str, str], ...]): for M, S and R mutants,
            (example, the line the CLI prints under the mutant); V mutants
            print INTERNAL ERROR lines instead.
        model_cells (tuple[str, ...]): keys of MODEL_CELLS that fail under
            the mutant (the guard of tests/test_model.py).
        explorer_guards (tuple[str, ...]): members of EXPLORER_GUARDS that
            fail under the mutant (the guards of tests/test_explorer.py).
        other_guards (str): guards outside this file (tests/test_checker.py,
            tests/test_lang.py, compare --extra), for the report only.

    Representation invariant:
        mid is unique in MUTANTS and starts with klass; patches is non-empty
        and every factory name is a key of FACTORIES; compare_catches and
        compare_silent are disjoint subsets of COMPARE_CHECKS; for klass in
        {M, C, R}: compare_catches == () and compare_silent ==
        COMPARE_CHECKS; every golden is in ALL_EXAMPLES; every example of
        changed_lines is in goldens; changed_lines == () for klass V;
        every model cell is a key of MODEL_CELLS.

    Abstraction function:
        Mutant(mid, ...) represents row mid of the mutation table: the bug,
        its class, and the expected verdict of every guard.

    Mutability:
        Immutable (frozen dataclass).
    """

    mid: str
    name: str
    klass: str
    bug: str
    patches: Tuple[Patch, ...]
    compare_catches: Tuple[str, ...] = ()
    compare_silent: Tuple[str, ...] = ()
    goldens: Tuple[str, ...] = ()
    changed_lines: Tuple[Tuple[str, str], ...] = ()
    model_cells: Tuple[str, ...] = ()
    explorer_guards: Tuple[str, ...] = ()
    other_guards: str = ""


# ---------------------------------------------------------------------------
# Specification data: the Table 3 cells broken by the model mutants
# ---------------------------------------------------------------------------

IDLE: Status = IDLE_STATUS
FLY_X: Status = (FLY, "x")
FIN_X: Status = (FIN, "x")
FLY_Y: Status = (FLY, "y")
FIN_Y: Status = (FIN, "y")

#: The universe of the Table 3 cells (tests/test_model.py: u_1t1b).
U_T_X: Universe = Universe(("t",), ("x",))
#: The universe of the generalized cells (tests/test_model.py: u_2t2b).
U_TU_XY: Universe = Universe(("t", "u"), ("x", "y"))

#: The cells of Table 3 and of the generalized Table 3 (D8) that the model
#: mutants break, under the case ids of tests/test_model.py (TABLE3,
#: CROSS_CASES, NIC_CLOSURE_2T2B): cell -> (kind, universe, node, state,
#: expected). kind "action": model.action_step(u, node, state) == expected;
#: "test": model.test_values(u, node, state) == expected; "closure":
#: model.nic_closure(u, state) == expected (node is None).
MODEL_CELLS: Dict[
    str,
    Tuple[str, Universe, Optional[Union[Action, Cond]], State, Union[Outcome, frozenset]],
] = {
    "write@fly": (
        "action",
        U_T_X,
        Write(1, "x"),
        (FLY_X,),
        Err(1, "t", "x is written while t=fly(x)"),
    ),
    "done@idle": ("test", U_T_X, Done("t"), (IDLE,), frozenset({True})),
    "wait@idle": ("action", U_T_X, Wait(1, "t"), (IDLE,), Ok((IDLE,))),
    "send@fin": ("action", U_T_X, Send(1, "t", "x"), (FIN_X,), Ok((FLY_X,))),
    # D8: rule 1 because of ANY token that flies with x (example W).
    "write_x_while_u_fly_x": (
        "action",
        U_TU_XY,
        Write(1, "x"),
        (IDLE, FLY_X),
        Err(1, "u", "x is written while u=fly(x)"),
    ),
    # D8: rule 2 when t flies with ANY buffer (example R).
    "send_y_while_t_fly_x": (
        "action",
        U_TU_XY,
        Send(1, "t", "y"),
        (FLY_X, IDLE),
        Err(2, "t", "t is reused while t=fly(x)"),
    ),
    # The NIC closure of a state with k tokens in flight has 2 ** k states;
    # (fin(x), fin(y)) needs two NIC steps.
    "both_fly": (
        "closure",
        U_TU_XY,
        None,
        (FLY_X, FLY_Y),
        frozenset({(FLY_X, FLY_Y), (FIN_X, FLY_Y), (FLY_X, FIN_Y), (FIN_X, FIN_Y)}),
    ),
}

# ---------------------------------------------------------------------------
# Specification data: the mutants (docs/evaluation.md section 6.3)
# ---------------------------------------------------------------------------

# A model.py mutant must reach both tools: checker.py and explorer.py import
# action_step and test_values by name, so each is patched in three modules.
_M1_PATCHES: Tuple[Patch, ...] = (
    ("cereal.model", "action_step", "write_allowed_action_step"),
    ("cereal.checker", "action_step", "write_allowed_action_step"),
    ("cereal.explorer", "action_step", "write_allowed_action_step"),
)
_M2_PATCHES: Tuple[Patch, ...] = (
    ("cereal.model", "test_values", "done_false_at_idle_test_values"),
    ("cereal.checker", "test_values", "done_false_at_idle_test_values"),
    ("cereal.explorer", "test_values", "done_false_at_idle_test_values"),
)
_M3_PATCHES: Tuple[Patch, ...] = (
    ("cereal.model", "action_step", "wait_blocks_at_idle_action_step"),
    ("cereal.checker", "action_step", "wait_blocks_at_idle_action_step"),
    ("cereal.explorer", "action_step", "wait_blocks_at_idle_action_step"),
)
_M4_PATCHES: Tuple[Patch, ...] = (
    ("cereal.model", "action_step", "send_at_fin_is_error_action_step"),
    ("cereal.checker", "action_step", "send_at_fin_is_error_action_step"),
    ("cereal.explorer", "action_step", "send_at_fin_is_error_action_step"),
)
_M5_PATCHES: Tuple[Patch, ...] = (
    ("cereal.model", "action_step", "rule1_first_token_only_action_step"),
    ("cereal.checker", "action_step", "rule1_first_token_only_action_step"),
    ("cereal.explorer", "action_step", "rule1_first_token_only_action_step"),
)
_M6_PATCHES: Tuple[Patch, ...] = (
    ("cereal.model", "action_step", "rule2_same_buffer_only_action_step"),
    ("cereal.checker", "action_step", "rule2_same_buffer_only_action_step"),
    ("cereal.explorer", "action_step", "rule2_same_buffer_only_action_step"),
)

MUTANTS: Tuple[Mutant, ...] = (
    Mutant(
        "V1",
        "least-fixpoint",
        CLASS_V,
        "while takes the least fixpoint (iterates up from {}) instead of the greatest",
        (("cereal.checker", "Checker._wp_while", "least_fixpoint_wp_while"),),
        compare_catches=("a", "b", "c"),
        goldens=(
            "coverage/poll_then_write",
            "coverage/server_loop_safe",
            "coverage/unreachable_after_loop",
            "extra/double_buffer_safe",
            "extra/poll_then_reuse",
            "table/L1_safe",
        ),
        other_guards="test_checker: wp(while True: pass, Q) == S",
    ),
    Mutant(
        "V2",
        "checker-no-nic-before-tests",
        CLASS_V,
        "the checker applies no pre_N before if and while tests",
        (
            ("cereal.checker", "Checker._wp_if", "no_pre_n_wp_if"),
            ("cereal.checker", "Checker._wp_while", "no_pre_n_wp_while"),
        ),
        compare_catches=("a", "b", "c"),
        goldens=("coverage/or_condition", "extra/double_nic", "extra/nic_before_test"),
        other_guards="compare (a) fires less often than (b) and (c)",
    ),
    Mutant(
        "V3",
        "one-step-closure",
        CLASS_V,
        "pre_N follows at most one NIC step (nic_closure without the closure)",
        (
            ("cereal.checker", "nic_closure", "one_step_nic_closure"),
            ("cereal.model", "nic_closure", "one_step_nic_closure"),
        ),
        goldens=("extra/double_nic",),
        model_cells=("both_fly",),
        other_guards="compare only rarely: a blind spot of the generator (evaluation.md 4.7)",
    ),
    Mutant(
        "V4",
        "blocked-wait-is-error",
        CLASS_V,
        "the checker treats a blocked wait as an error instead of vacuously fine",
        (("cereal.checker", "Checker._wp_action", "blocked_is_error_wp_action"),),
        compare_catches=("a", "b", "c"),
        goldens=(
            "coverage/server_loop_safe",
            "extra/done_idle",
            "extra/double_buffer_safe",
            "table/D",
            "table/L1_safe",
        ),
        other_guards="test_checker: wp(wait(t); x = 1, S) == S",
    ),
    Mutant(
        "V5",
        "one-round-while",
        CLASS_V,
        "the while fixpoint iteration stops after one round",
        (("cereal.checker", "Checker._wp_while", "one_round_wp_while"),),
        compare_catches=("a", "b", "c"),
        goldens=("coverage/rule2_loop", "extra/shortest_rule_wins", "table/L1"),
    ),
    Mutant(
        "V6",
        "sequence-reversed",
        CLASS_V,
        "a sequence is composed in the wrong order (left fold)",
        (("cereal.checker", "Checker._wp_block", "left_fold_wp_block"),),
        compare_catches=("a", "b", "c"),
        goldens=(
            "coverage/data_false_alarm",
            "coverage/elif_chain",
            "coverage/if_without_else",
            "coverage/or_condition",
            "coverage/server_loop_safe",
            "extra/double_buffer_safe",
            "extra/double_nic",
            "extra/hidden_branch",
            "extra/nic_order",
            "extra/shortest_rule_wins",
            "extra/two_nic_steps",
            "extra/wait_idle",
            "table/B",
            "table/E",
            "table/G",
            "table/H",
            "table/L1_safe",
            "table/W",
        ),
        other_guards="test_checker: the worked wp examples",
    ),
    Mutant(
        "V7",
        "checker-no-nic-before-actions",
        CLASS_V,
        "the checker applies no pre_N before actions",
        (("cereal.checker", "Checker._wp_action", "no_pre_n_wp_action"),),
        compare_catches=("a", "b", "c"),
        goldens=(
            "extra/double_buffer_bug",
            "extra/nic_order",
            "extra/two_nic_steps",
            "table/W",
        ),
    ),
    Mutant(
        "V8",
        "checker-maybe-always-true",
        CLASS_V,
        "the checker reads maybe() (and data conditions) as always true",
        (("cereal.checker", "test_values", "maybe_true_test_values"),),
        compare_catches=("a", "b", "c"),
        goldens=(
            "coverage/data_false_alarm",
            "coverage/elif_chain",
            "coverage/if_without_else",
        ),
    ),
    Mutant(
        "V9",
        "explorer-no-nic-before-tests",
        CLASS_V,
        "the explorer generates no NIC step before if and while tests",
        (("cereal.explorer", "_nic_successors", "no_nic_before_tests_nic_successors"),),
        compare_catches=("a", "b", "c"),
        goldens=("coverage/or_condition", "extra/double_nic", "extra/nic_before_test"),
        explorer_guards=(EXPLORER_SUCCESSORS, EXPLORER_FINALS),
        other_guards="compare (a) fires less often than (b) and (c)",
    ),
    Mutant(
        "V10",
        "explorer-nic-after-the-end",
        CLASS_V,
        "the explorer lets the NIC act after the program has finished",
        (("cereal.explorer", "successors", "nic_after_end_successors"),),
        compare_catches=("c",),
        compare_silent=("a", "b", "bounds"),
        explorer_guards=(EXPLORER_SUCCESSORS, EXPLORER_FINALS),
        other_guards="no golden can catch it: no verdict changes (evaluation.md 3.4, D4)",
    ),
    Mutant(
        "M1",
        "write-allowed-while-fly",
        CLASS_M,
        "Table 3: a write of x is allowed while a token is fly(x)",
        _M1_PATCHES,
        compare_silent=COMPARE_CHECKS,
        goldens=(
            "coverage/data_false_alarm",
            "coverage/elif_chain",
            "coverage/if_without_else",
            "coverage/or_condition",
            "extra/double_buffer_bug",
            "extra/double_nic",
            "extra/hidden_branch",
            "extra/nic_order",
            "extra/tie_rule",
            "extra/two_nic_steps",
            "extra/wait_idle",
            "table/B",
            "table/E",
            "table/G",
            "table/H",
            "table/L1",
            "table/W",
        ),
        changed_lines=(
            ("coverage/data_false_alarm", "SAFE"),
            ("coverage/elif_chain", "SAFE"),
            ("coverage/if_without_else", "SAFE"),
            ("coverage/or_condition", "SAFE"),
            ("extra/double_buffer_bug", "UNSAFE (rule 2), run 1, 2, 3, 4, NIC u, 5, 6, 7"),
            ("extra/double_nic", "SAFE"),
            ("extra/hidden_branch", "SAFE"),
            ("extra/nic_order", "SAFE"),
            ("extra/tie_rule", "UNSAFE (rule 2), run 1, 2, 5"),
            ("extra/two_nic_steps", "SAFE"),
            ("extra/wait_idle", "SAFE"),
            ("table/B", "SAFE"),
            ("table/E", "SAFE"),
            ("table/G", "SAFE"),
            ("table/H", "SAFE"),
            ("table/L1", "UNSAFE (rule 2), run 1, 2, 3, 1, 2, 3"),
            ("table/W", "SAFE"),
        ),
        model_cells=("write@fly",),
        # The successor case "error-edge-then-nic" expects the rule-1 error edge.
        explorer_guards=(EXPLORER_SUCCESSORS,),
    ),
    Mutant(
        "M2",
        "done-false-at-idle",
        CLASS_M,
        "Table 3: done(t) is false when t is idle",
        _M2_PATCHES,
        compare_silent=COMPARE_CHECKS,
        goldens=("extra/done_idle",),
        changed_lines=(("extra/done_idle", "UNSAFE (rule 1), run 1, 2, 6"),),
        model_cells=("done@idle",),
    ),
    Mutant(
        "M3",
        "wait-blocks-at-idle",
        CLASS_M,
        "Table 3: wait(t) blocks when t is idle",
        _M3_PATCHES,
        compare_silent=COMPARE_CHECKS,
        goldens=("extra/wait_idle",),
        changed_lines=(("extra/wait_idle", "SAFE"),),
        model_cells=("wait@idle",),
    ),
    Mutant(
        "M4",
        "send-at-fin-is-error",
        CLASS_M,
        "Table 3: a send with t at fin(x) breaks rule 2",
        _M4_PATCHES,
        compare_silent=COMPARE_CHECKS,
        goldens=("extra/double_nic", "extra/poll_then_reuse"),
        changed_lines=(
            ("extra/double_nic", "UNSAFE (rule 2), run 1, 2, 3, NIC t, NIC u, 4, 5"),
            ("extra/poll_then_reuse", "UNSAFE (rule 2), run 1, NIC t, 2, 4"),
        ),
        model_cells=("send@fin",),
    ),
    Mutant(
        "M5",
        "rule1-first-token-only",
        CLASS_M,
        "D8: rule 1 looks only at the first token, not at every token",
        _M5_PATCHES,
        compare_silent=COMPARE_CHECKS,
        goldens=("extra/hidden_branch", "extra/nic_order", "table/W"),
        changed_lines=(
            ("extra/hidden_branch", "UNSAFE (rule 1), run 1, 2, 3, 7, 8, 9"),
            ("extra/nic_order", "SAFE"),
            ("table/W", "SAFE"),
        ),
        model_cells=("write_x_while_u_fly_x",),
    ),
    Mutant(
        "M6",
        "rule2-same-buffer-only",
        CLASS_M,
        "D8: rule 2 only when t flies with the SAME buffer",
        _M6_PATCHES,
        compare_silent=COMPARE_CHECKS,
        goldens=("table/R",),
        changed_lines=(("table/R", "SAFE"),),
        model_cells=("send_y_while_t_fly_x",),
        # The successor case "rule-2-edge-other-buffer" expects the rule-2 edge.
        explorer_guards=(EXPLORER_SUCCESSORS,),
    ),
    Mutant(
        "S1",
        "both-no-nic-before-tests",
        CLASS_S,
        "neither tool lets the NIC act before tests (V2 and V9 together)",
        (
            ("cereal.checker", "Checker._wp_if", "no_pre_n_wp_if"),
            ("cereal.checker", "Checker._wp_while", "no_pre_n_wp_while"),
            ("cereal.explorer", "_nic_successors", "no_nic_before_tests_nic_successors"),
        ),
        compare_silent=COMPARE_CHECKS,
        goldens=("coverage/or_condition", "extra/double_nic", "extra/nic_before_test"),
        changed_lines=(
            ("coverage/or_condition", "SAFE"),
            ("extra/double_nic", "SAFE"),
            ("extra/nic_before_test", "SAFE"),
        ),
        explorer_guards=(EXPLORER_SUCCESSORS, EXPLORER_FINALS),
    ),
    Mutant(
        "S2",
        "both-nic-after-the-end",
        CLASS_S,
        "both tools let the NIC act after the end (V10, and wp(P, pre_N(Q)) at the top)",
        (
            ("cereal.checker", "Checker.wp", "pre_n_of_q_at_top_wp"),
            ("cereal.explorer", "successors", "nic_after_end_successors"),
        ),
        compare_silent=COMPARE_CHECKS,
        explorer_guards=(EXPLORER_SUCCESSORS, EXPLORER_FINALS),
        other_guards="test_checker: wp((), Q) == Q for a Q not closed under NIC steps; "
        "no golden can catch it (no verdict changes)",
    ),
    Mutant(
        "S3",
        "tokens-by-first-appearance",
        CLASS_S,
        "the Universe orders tokens by first appearance instead of by name",
        (("cereal.model", "Universe.of", "first_appearance_universe_of"),),
        compare_silent=COMPARE_CHECKS,
        goldens=("extra/nic_order",),
        changed_lines=(
            ("extra/nic_order", "UNSAFE (rule 1), run 1, 2, NIC u, NIC t, 3, 4, 5, 6"),
        ),
        # Step.order_key compares NIC steps by token NAME, so the exhaustive D2
        # check sees that NIC u is printed before NIC t in extra/nic_order.
        explorer_guards=(EXPLORER_D2,),
        other_guards="test_lang: Program.tokens is sorted",
    ),
    Mutant(
        "R1",
        "nic-steps-first",
        CLASS_R,
        "successors() lists the NIC steps before the program step",
        (("cereal.explorer", "successors", "nic_first_successors"),),
        compare_silent=COMPARE_CHECKS,
        goldens=("extra/hidden_branch", "extra/nic_order", "extra/two_nic_steps", "table/W"),
        changed_lines=(
            ("extra/hidden_branch", "UNSAFE (rule 1), run 1, NIC t, 2, 3, 4, 5"),
            ("extra/nic_order", "UNSAFE (rule 1), run 1, NIC u, 2, NIC t, 3, 4, 5, 6"),
            ("extra/two_nic_steps", "UNSAFE (rule 1), run 1, NIC t, 2, NIC u, 3, 4, 5, 6"),
            ("table/W", "UNSAFE (rule 1), run 1, NIC t, 2, 3, 4"),
        ),
        explorer_guards=(EXPLORER_SUCCESSORS, EXPLORER_D2),
    ),
    Mutant(
        "R2",
        "false-before-true",
        CLASS_R,
        "the False outcome of a test comes before the True outcome",
        (("cereal.explorer", "_program_successors", "false_first_program_successors"),),
        compare_silent=COMPARE_CHECKS,
        goldens=("extra/hidden_branch", "extra/tie_rule"),
        changed_lines=(
            ("extra/hidden_branch", "UNSAFE (rule 1), run 1, 2, 3, 7, 8, 9"),
            ("extra/tie_rule", "UNSAFE (rule 2), run 1, 2, 5"),
        ),
        explorer_guards=(EXPLORER_SUCCESSORS, EXPLORER_D2),
    ),
    Mutant(
        "R3",
        "parent-overwritten",
        CLASS_R,
        "explore() overwrites a parent when a configuration is found again at the same depth",
        (("cereal.explorer", "explore", "parent_overwritten_explore"),),
        compare_silent=COMPARE_CHECKS,
        goldens=(
            "extra/double_nic",
            "extra/hidden_branch",
            "extra/nic_order",
            "extra/two_nic_steps",
            "table/W",
        ),
        changed_lines=(
            ("extra/double_nic", "UNSAFE (rule 1), run 1, 2, 3, NIC u, NIC t, 4, 5, 6"),
            ("extra/hidden_branch", "UNSAFE (rule 1), run 1, NIC t, 2, 3, 4, 5"),
            ("extra/nic_order", "UNSAFE (rule 1), run 1, NIC u, 2, NIC t, 3, 4, 5, 6"),
            ("extra/two_nic_steps", "UNSAFE (rule 1), run 1, 2, NIC u, 3, NIC t, 4, 5, 6"),
            ("table/W", "UNSAFE (rule 1), run 1, NIC t, 2, 3, 4"),
        ),
        explorer_guards=(EXPLORER_D2,),
    ),
    Mutant(
        "R4",
        "depth-first-search",
        CLASS_R,
        "explore() searches depth-first (pop() instead of popleft())",
        (("cereal.explorer", "explore", "depth_first_explore"),),
        compare_silent=COMPARE_CHECKS,
        goldens=(
            "extra/double_nic",
            "extra/hidden_branch",
            "extra/nic_order",
            "extra/shortest_rule_wins",
            "extra/tie_rule",
            "extra/two_nic_steps",
            "table/W",
        ),
        changed_lines=(
            ("extra/double_nic", "UNSAFE (rule 1), run 1, 2, 3, NIC u, NIC t, 4, 5, 6"),
            ("extra/hidden_branch", "UNSAFE (rule 1), run 1, NIC t, 2, 3, 7, 8, 9"),
            ("extra/nic_order", "UNSAFE (rule 1), run 1, NIC u, 2, NIC t, 3, 4, 5, 6"),
            ("extra/shortest_rule_wins", "UNSAFE (rule 1), run 1, 2, NIC t, 3, 2, 4"),
            ("extra/tie_rule", "UNSAFE (rule 2), run 1, 2, 5"),
            ("extra/two_nic_steps", "UNSAFE (rule 1), run 1, NIC t, 2, NIC u, 3, 4, 5, 6"),
            ("table/W", "UNSAFE (rule 1), run 1, NIC t, 2, 3, 4"),
        ),
        explorer_guards=(EXPLORER_D2,),
        other_guards="compare --extra check (d): the printed run is not always shortest",
    ),
)

#: The mutants of each parametrized test, and their pytest ids
#: (f"{mid}-{name}", e.g. "V1-least-fixpoint").
COMPARE_CATCHES: Tuple[Mutant, ...] = tuple(m for m in MUTANTS if m.compare_catches)
COMPARE_SILENT: Tuple[Mutant, ...] = tuple(m for m in MUTANTS if m.compare_silent)
MODEL_CATCHES: Tuple[Mutant, ...] = tuple(m for m in MUTANTS if m.model_cells)
EXPLORER_CATCHES: Tuple[Mutant, ...] = tuple(m for m in MUTANTS if m.explorer_guards)
MUTANT_IDS: List[str] = [f"{m.mid}-{m.name}" for m in MUTANTS]
COMPARE_CATCHES_IDS: List[str] = [f"{m.mid}-{m.name}" for m in COMPARE_CATCHES]
COMPARE_SILENT_IDS: List[str] = [f"{m.mid}-{m.name}" for m in COMPARE_SILENT]
MODEL_CATCHES_IDS: List[str] = [f"{m.mid}-{m.name}" for m in MODEL_CATCHES]
EXPLORER_CATCHES_IDS: List[str] = [f"{m.mid}-{m.name}" for m in EXPLORER_CATCHES]


# ---------------------------------------------------------------------------
# Mutant factories: factory(original) -> replacement (installed by apply_mutant)
# ---------------------------------------------------------------------------


def least_fixpoint_wp_while(original: Any) -> Any:
    """Return a Checker._wp_while that computes the LEAST fixpoint (mutant V1).

    Description:
        The replacement iterates upwards from the empty set: X(0) = {} and
        X(i + 1) = pre_n(_test_split(cond, wp(body, X(i)), q)) until
        X(i + 1) == X(i). Runs that never leave a loop then count as errors
        in the checker only; SAFE loops (L1_safe, server_loop_safe, ...)
        disagree with the explorer.

    Input:
        original (Any): checker.Checker._wp_while (unused).

    Output:
        Any: a function (self, node, q) -> StateSet, set as Checker._wp_while.

    Requires:
        None.

    Modifies:
        Nothing (apply_mutant installs the result with monkeypatch).

    Effects:
        The replacement terminates (F is monotone, the chain grows, |S| is
        finite) and appends nothing to self.stats.loop_rounds.

    Raises:
        None.

    Spec:
        docs/evaluation.md section 6.3 (V1); checker.Checker._wp_while
        (Pitfalls: start from S).
    """
    # How to implement:
    #   1. def replacement(self, node, q):
    #          x = frozenset()
    #          while True:
    #              x2 = self.pre_n(self._test_split(node.cond, self.wp(node.body, x), q))
    #              if x2 == x: return x
    #              x = x2
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.least_fixpoint_wp_while")


def no_pre_n_wp_if(original: Any) -> Any:
    """Return a Checker._wp_if without the pre_N before the test (mutants V2, S1).

    Description:
        The replacement returns _test_split(cond, wp(then, q), wp(orelse, q))
        without the N* of decision D4 before the test.

    Input:
        original (Any): checker.Checker._wp_if (unused).

    Output:
        Any: a function (self, node, q) -> StateSet, set as Checker._wp_if.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Only the NIC point before if/elif tests disappears; actions keep
        theirs.

    Raises:
        None.

    Spec:
        docs/evaluation.md section 6.3 (V2, S1); decision D4.
    """
    # How to implement:
    #   1. def replacement(self, node, q):
    #          return self._test_split(node.cond, self.wp(node.then, q), self.wp(node.orelse, q))
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.no_pre_n_wp_if")


def no_pre_n_wp_while(original: Any) -> Any:
    """Return a Checker._wp_while without the pre_N before the loop tests (mutants V2, S1).

    Description:
        The greatest fixpoint from S of F(X) = _test_split(cond, wp(body, X),
        q), i.e. the correct loop rule without the N* before every re-test
        and the exit test.

    Input:
        original (Any): checker.Checker._wp_while (unused).

    Output:
        Any: a function (self, node, q) -> StateSet, set as Checker._wp_while.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Terminates (decreasing chain from S); appends nothing to the stats.

    Raises:
        None.

    Spec:
        docs/evaluation.md section 6.3 (V2, S1); decision D4.
    """
    # How to implement:
    #   1. def replacement(self, node, q):
    #          x = self.S
    #          while True:
    #              x2 = self._test_split(node.cond, self.wp(node.body, x), q)
    #              if x2 == x: return x
    #              x = x2
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.no_pre_n_wp_while")


def one_step_nic_closure(original: Any) -> Any:
    """Return a nic_closure that follows at most ONE NIC step (mutant V3).

    Description:
        The replacement returns {s} plus the successors of s by one NIC step
        (model.nic_steps), not the reflexive-transitive closure. Installed in
        cereal.checker (pre_n uses it) and in cereal.model (the closure-size
        cell of tests/test_model.py sees it).

    Input:
        original (Any): model.nic_closure (unused).

    Output:
        Any: a function (u, s) -> frozenset[State].

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        For a state with two tokens in flight the result has 3 states
        instead of 4.

    Raises:
        None.

    Spec:
        docs/evaluation.md sections 4.7 and 6.3 (V3); model.nic_closure
        (Pitfalls); checker.Checker.pre_n (Pitfalls).
    """
    # How to implement:
    #   1. def replacement(u, s):
    #          return frozenset({s} | {s2 for _t, s2 in model.nic_steps(u, s)})
    #   2. return replacement
    # Pitfalls:
    #   - Call model.nic_steps (the unpatched one); never call the patched
    #     nic_closure from inside the replacement.
    raise NotImplementedError("TODO(GG): test_mutants.one_step_nic_closure")


def blocked_is_error_wp_action(original: Any) -> Any:
    """Return a Checker._wp_action that treats a blocked wait as an error (mutant V4).

    Description:
        A state counts as fine only if action_step gives Ok(s2) with s2 in q;
        Blocked is no longer vacuously fine (contradicts decision D7).

    Input:
        original (Any): checker.Checker._wp_action (unused).

    Output:
        Any: a function (self, node, q) -> StateSet.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Example D becomes UNSAFE for the checker only.

    Raises:
        None.

    Spec:
        docs/evaluation.md section 6.3 (V4); decision D7.
    """
    # How to implement:
    #   1. def replacement(self, node, q):
    #          good = []
    #          for s in self.S:
    #              out = checker.action_step(self.u, node, s)
    #              if isinstance(out, model.Ok) and out.state in q: good.append(s)
    #          return self.pre_n(frozenset(good))
    #   2. return replacement
    # Pitfalls:
    #   - Call checker.action_step (looked up at call time), so that the
    #     mutant also composes with a patched action_step.
    raise NotImplementedError("TODO(GG): test_mutants.blocked_is_error_wp_action")


def one_round_wp_while(original: Any) -> Any:
    """Return a Checker._wp_while that stops after one round (mutant V5).

    Description:
        The replacement returns F(S) = pre_n(_test_split(cond, wp(body, S),
        q)), the first iterate, instead of the fixpoint. Errors that need a
        second loop iteration (L1, rule2_loop) are missed by the checker.

    Input:
        original (Any): checker.Checker._wp_while (unused).

    Output:
        Any: a function (self, node, q) -> StateSet.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Appends nothing to the stats.

    Raises:
        None.

    Spec:
        docs/evaluation.md section 6.3 (V5).
    """
    # How to implement:
    #   1. def replacement(self, node, q):
    #          return self.pre_n(self._test_split(node.cond, self.wp(node.body, self.S), q))
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.one_round_wp_while")


def left_fold_wp_block(original: Any) -> Any:
    """Return a Checker._wp_block that folds from the left (mutant V6).

    Description:
        The replacement computes wp(P2, wp(P1, Q)) for P1; P2: the sequence
        rule applied in the wrong order.

    Input:
        original (Any): checker.Checker._wp_block (unused).

    Output:
        Any: a function (self, block, q) -> StateSet.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Changes most verdicts (18 goldens in the scratch run).

    Raises:
        None.

    Spec:
        docs/evaluation.md section 6.3 (V6); checker.Checker._wp_block
        (Pitfalls).
    """
    # How to implement:
    #   1. def replacement(self, block, q):
    #          for stmt in block: q = self.wp(stmt, q)
    #          return q
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.left_fold_wp_block")


def no_pre_n_wp_action(original: Any) -> Any:
    """Return a Checker._wp_action without the pre_N before the action (mutant V7).

    Description:
        The correct action rule without the N* of decision D4: Blocked is
        still vacuously fine, but the states the NIC reaches before the
        action are not constrained.

    Input:
        original (Any): checker.Checker._wp_action (unused).

    Output:
        Any: a function (self, node, q) -> StateSet.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Example W becomes SAFE for the checker only.

    Raises:
        None.

    Spec:
        docs/evaluation.md section 6.3 (V7); decisions D4, D7.
    """
    # How to implement:
    #   1. def replacement(self, node, q):
    #          good = []
    #          for s in self.S:
    #              out = checker.action_step(self.u, node, s)
    #              if isinstance(out, model.Err): continue
    #              if isinstance(out, model.Blocked) or out.state in q: good.append(s)
    #          return frozenset(good)
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.no_pre_n_wp_action")


def maybe_true_test_values(original: Any) -> Any:
    """Return a test_values for the checker in which maybe() is always true (mutant V8).

    Description:
        The replacement rewrites the condition, replacing every Maybe node
        (maybe() and every data condition, D10) by Const(True), and calls the
        original test_values on the result. Installed in cereal.checker only,
        so only the checker is wrong.

    Input:
        original (Any): model.test_values as imported by checker.py.

    Output:
        Any: a function (u, c, s) -> frozenset[bool].

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        An if without else and data conditions lose their false branch in
        the checker.

    Raises:
        TypeError: as the original, for a non-condition.

    Spec:
        docs/evaluation.md section 6.3 (V8); decision D10.
    """
    # How to implement:
    #   1. def rewrite(c): isinstance dispatch:
    #          lang.Maybe -> lang.Const(True); lang.Not -> lang.Not(rewrite(c.arg));
    #          lang.And / lang.Or -> same class with rewrite(c.left), rewrite(c.right);
    #          anything else -> c.
    #   2. def replacement(u, c, s): return original(u, rewrite(c), s)
    #   3. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.maybe_true_test_values")


def no_nic_before_tests_nic_successors(original: Any) -> Any:
    """Return an explorer._nic_successors without NIC steps before tests (mutants V9, S1).

    Description:
        When the head of the continuation is an If or a While, the
        replacement returns []; otherwise it delegates to the original.

    Input:
        original (Any): explorer._nic_successors.

    Output:
        Any: a function (u, cfg) -> list[tuple[Step, Config]].

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        The NIC points before actions are kept (D4 broken only for tests).

    Raises:
        None.

    Spec:
        docs/evaluation.md section 6.3 (V9, S1); decision D4.
    """
    # How to implement:
    #   1. def replacement(u, cfg):
    #          k, _s = cfg
    #          if k and isinstance(k[0], (lang.If, lang.While)): return []
    #          return original(u, cfg)
    #   2. return replacement
    # Pitfalls:
    #   - explorer.successors must look _nic_successors up at call time (a
    #     module global), or patching it has no effect; the same holds for
    #     _program_successors (mutant R2).
    raise NotImplementedError("TODO(GG): test_mutants.no_nic_before_tests_nic_successors")


def nic_after_end_successors(original: Any) -> Any:
    """Return an explorer.successors that lets the NIC act after the end (mutants V10, S2).

    Description:
        For a finished configuration ((), s) the replacement returns one NIC
        step per token in flight (model.nic_steps, token order) leading to
        ((), s2); for every other configuration it delegates to the original.

    Input:
        original (Any): explorer.successors.

    Output:
        Any: a function (u, cfg) -> list[tuple[Step, Config | Err]].

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        No verdict changes; the final states gain the NIC closure of the
        correct final states (e.g. fin(x) for "t = send(x)").

    Raises:
        None.

    Spec:
        docs/evaluation.md section 6.3 (V10, S2); decision D4;
        docs/semantics.md section 9.6.
    """
    # How to implement:
    #   1. def replacement(u, cfg):
    #          k, s = cfg
    #          if k: return original(u, cfg)
    #          return [(explorer.Step(explorer.STEP_NIC, None, t, None), (k, s2))
    #                  for t, s2 in model.nic_steps(u, s)]
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.nic_after_end_successors")


def write_allowed_action_step(original: Any) -> Any:
    """Return an action_step in which a write never breaks rule 1 (mutant M1).

    Description:
        For a Write the replacement returns Ok(s) whatever the state (Table 3
        cell write@fly broken); other actions delegate to the original.
        Installed in cereal.model, cereal.checker and cereal.explorer, so
        BOTH tools share the bug and agree.

    Input:
        original (Any): model.action_step.

    Output:
        Any: a function (u, a, s) -> Outcome.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Every rule-1 example changes its line; compare sees nothing.

    Raises:
        TypeError: as the original, for a non-action.

    Spec:
        docs/evaluation.md section 6.3 (M1); proposal Table 3 (row x = e).
    """
    # How to implement:
    #   1. def replacement(u, a, s):
    #          if isinstance(a, lang.Write): return model.Ok(s)
    #          return original(u, a, s)
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.write_allowed_action_step")


def done_false_at_idle_test_values(original: Any) -> Any:
    """Return a test_values in which done(t) is false when t is idle (mutant M2).

    Description:
        The replacement rewrites the condition for the given state, replacing
        every Done(t) whose token is idle in s by Const(False), and calls the
        original (Table 3 cell done@idle broken). Installed in all three
        modules.

    Input:
        original (Any): model.test_values.

    Output:
        Any: a function (u, c, s) -> frozenset[bool].

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Only extra/done_idle changes (it becomes UNSAFE).

    Raises:
        TypeError: as the original, for a non-condition.

    Spec:
        docs/evaluation.md section 6.3 (M2); proposal Table 3 (row done(t)).
    """
    # How to implement:
    #   1. def rewrite(c, u, s): isinstance dispatch:
    #          lang.Done with s[u.index(c.token)] == model.IDLE_STATUS -> lang.Const(False);
    #          lang.Not / lang.And / lang.Or -> rebuilt from the rewritten operands;
    #          anything else -> c.
    #   2. def replacement(u, c, s): return original(u, rewrite(c, u, s), s)
    #   3. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.done_false_at_idle_test_values")


def wait_blocks_at_idle_action_step(original: Any) -> Any:
    """Return an action_step in which wait(t) blocks when t is idle (mutant M3).

    Description:
        For a Wait whose token is idle the replacement returns Blocked()
        (Table 3 cell wait@idle broken); otherwise it delegates. Installed in
        all three modules.

    Input:
        original (Any): model.action_step.

    Output:
        Any: a function (u, a, s) -> Outcome.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Only extra/wait_idle changes (it becomes SAFE: the program is stuck
        before the bad write).

    Raises:
        TypeError: as the original.

    Spec:
        docs/evaluation.md section 6.3 (M3); proposal Table 3 (row wait(t)).
    """
    # How to implement:
    #   1. def replacement(u, a, s):
    #          if isinstance(a, lang.Wait) and s[u.index(a.token)] == model.IDLE_STATUS:
    #              return model.Blocked()
    #          return original(u, a, s)
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.wait_blocks_at_idle_action_step")


def send_at_fin_is_error_action_step(original: Any) -> Any:
    """Return an action_step in which a send from fin(_) breaks rule 2 (mutant M4).

    Description:
        For a Send whose token is fin(y) the replacement returns
        Err(RULE_TOKEN_IN_FLIGHT, t, f"{t} is reused while {t}=fin(y)")
        (Table 3 cell send@fin broken); otherwise it delegates. Installed in
        all three modules.

    Input:
        original (Any): model.action_step.

    Output:
        Any: a function (u, a, s) -> Outcome.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        poll_then_reuse and double_nic change.

    Raises:
        TypeError: as the original.

    Spec:
        docs/evaluation.md section 6.3 (M4); docs/semantics.md section 5.2;
        decision D8.
    """
    # How to implement:
    #   1. def replacement(u, a, s):
    #          if isinstance(a, lang.Send):
    #              i = u.index(a.token)
    #              if s[i][0] == model.FIN:
    #                  return model.Err(model.RULE_TOKEN_IN_FLIGHT, a.token,
    #                                   f"{a.token} is reused while {a.token}={u.fmt_status(s[i])}")
    #          return original(u, a, s)
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.send_at_fin_is_error_action_step")


def rule1_first_token_only_action_step(original: Any) -> Any:
    """Return an action_step whose rule 1 looks only at the first token (mutant M5).

    Description:
        For a Write of x the replacement returns Err(1, tokens[0], ...) if
        the FIRST token is fly(x), and Ok(s) otherwise, ignoring every other
        token (D8 broken: W's u is not seen). Other actions delegate.
        Installed in all three modules.

    Input:
        original (Any): model.action_step.

    Output:
        Any: a function (u, a, s) -> Outcome.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        W, hidden_branch and nic_order change.

    Raises:
        TypeError: as the original.

    Spec:
        docs/evaluation.md section 6.3 (M5); docs/semantics.md section 5.2;
        decision D8.
    """
    # How to implement:
    #   1. def replacement(u, a, s):
    #          if isinstance(a, lang.Write):
    #              if s and s[0] == (model.FLY, a.buf):
    #                  t = u.tokens[0]
    #                  return model.Err(model.RULE_WRITE_IN_FLIGHT, t,
    #                                   f"{a.buf} is written while {t}={u.fmt_status(s[0])}")
    #              return model.Ok(s)
    #          return original(u, a, s)
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.rule1_first_token_only_action_step")


def rule2_same_buffer_only_action_step(original: Any) -> Any:
    """Return an action_step whose rule 2 fires only for the same buffer (mutant M6).

    Description:
        For t = send(x) with t at fly(y), y != x, the replacement returns
        Ok(s with t = fly(x)) instead of Err(rule 2) (D8 broken: R is SAFE);
        everything else delegates. Installed in all three modules.

    Input:
        original (Any): model.action_step.

    Output:
        Any: a function (u, a, s) -> Outcome.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Only table/R changes.

    Raises:
        TypeError: as the original.

    Spec:
        docs/evaluation.md section 6.3 (M6); docs/semantics.md section 5.2;
        decision D8.
    """
    # How to implement:
    #   1. def replacement(u, a, s):
    #          if isinstance(a, lang.Send):
    #              i = u.index(a.token)
    #              if s[i][0] == model.FLY and s[i][1] != a.buf:
    #                  return model.Ok(s[:i] + ((model.FLY, a.buf),) + s[i + 1:])
    #          return original(u, a, s)
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.rule2_same_buffer_only_action_step")


def pre_n_of_q_at_top_wp(original: Any) -> Any:
    """Return a Checker.wp that uses pre_N(Q) for the outermost call (checker half of S2).

    Description:
        The checker's counterpart of "the NIC acts after the end": the
        top-level call wp(node, q) computes the original wp(node,
        pre_n(q)); nested (recursive) calls are unchanged. Together with
        nic_after_end_successors both tools agree again, so compare is
        blind to S2.

    Input:
        original (Any): checker.Checker.wp (the plain function).

    Output:
        Any: a function (self, node, q) -> StateSet.

    Requires:
        None.

    Modifies:
        Nothing (the replacement keeps a recursion depth in the private
        attribute self._mutant_depth of the Checker it runs on).

    Effects:
        wp(P, S) is unchanged (pre_N(S) == S), so no verdict changes;
        wp((), Q) becomes pre_N(Q).

    Raises:
        Whatever the original raises.

    Spec:
        docs/evaluation.md section 6.3 (S2); decision D4.
    """
    # How to implement:
    #   1. def replacement(self, node, q):
    #          depth = getattr(self, "_mutant_depth", 0)
    #          self._mutant_depth = depth + 1
    #          try: return original(self, node, self.pre_n(q) if depth == 0 else q)
    #          finally: self._mutant_depth = depth
    #   2. return replacement
    # Pitfalls:
    #   - Recursive calls go through self.wp, i.e. through this replacement;
    #     only depth 0 may apply pre_n.
    raise NotImplementedError("TODO(GG): test_mutants.pre_n_of_q_at_top_wp")


def first_appearance_universe_of(original: Any) -> Any:
    """Return a Universe.of that orders tokens by first appearance (mutant S3).

    Description:
        The replacement classmethod builds Universe(tokens, p.buffers) with
        the tokens in order of their first appearance in the program
        (preorder over lang.iter_stmts: Send.token, Wait.token, and the
        tokens of conditions in lang.cond_tokens order), instead of
        p.tokens (sorted by name, D2). Both tools use the same Universe, so
        they agree; only the order of NIC steps changes.

    Input:
        original (Any): the classmethod object Universe.of (unused).

    Output:
        Any: a classmethod object, set as Universe.of.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Only extra/nic_order changes (NIC u before NIC t).

    Raises:
        None.

    Spec:
        docs/evaluation.md section 6.3 (S3); decision D2; model.Universe
        docstring.
    """
    # How to implement:
    #   1. def of(cls, p):
    #          order = []
    #          for st in lang.iter_stmts(p.body):
    #              names = ((st.token,) if isinstance(st, (lang.Send, lang.Wait))
    #                       else lang.cond_tokens(st.cond) if isinstance(st, (lang.If, lang.While))
    #                       else ())
    #              order += [t for t in names if t not in order]
    #          return cls(tuple(order), p.buffers)
    #   2. return classmethod(of)
    # Pitfalls:
    #   - Universe is a frozen dataclass: setting a CLASS attribute is fine,
    #     instance attributes are not.
    raise NotImplementedError("TODO(GG): test_mutants.first_appearance_universe_of")


def nic_first_successors(original: Any) -> Any:
    """Return an explorer.successors that lists NIC steps before the program step (mutant R1).

    Description:
        For an unfinished configuration the replacement returns
        _nic_successors(u, cfg) + _program_successors(u, cfg), the D2 order
        reversed between the two kinds; [] for a finished one.

    Input:
        original (Any): explorer.successors (unused).

    Output:
        Any: a function (u, cfg) -> list[tuple[Step, Config | Err]].

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Same successor sets, hence the same verdicts, final states and run
        lengths; only the printed runs change (W: "1, NIC t, 2, 3, 4").

    Raises:
        TypeError: as the original.

    Spec:
        docs/evaluation.md section 6.3 (R1); decision D2.
    """
    # How to implement:
    #   1. def replacement(u, cfg):
    #          if not cfg[0]: return []
    #          return explorer._nic_successors(u, cfg) + explorer._program_successors(u, cfg)
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.nic_first_successors")


def false_first_program_successors(original: Any) -> Any:
    """Return an explorer._program_successors with False before True (mutant R2).

    Description:
        For a test (If or While head) the replacement returns the original
        list reversed (False outcome first); for actions it returns the
        original list.

    Input:
        original (Any): explorer._program_successors.

    Output:
        Any: a function (u, cfg) -> list[tuple[Step, Config | Err]].

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        tie_rule reports rule 2 ("run 1, 2, 5"); hidden_branch prints
        "1, 2, 3, 7, 8, 9".

    Raises:
        TypeError: as the original.

    Spec:
        docs/evaluation.md section 6.3 (R2); decisions D2, D3.
    """
    # How to implement:
    #   1. def replacement(u, cfg):
    #          out = original(u, cfg); k = cfg[0]
    #          if k and isinstance(k[0], (lang.If, lang.While)): return list(reversed(out))
    #          return out
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.false_first_program_successors")


def parent_overwritten_explore(original: Any) -> Any:
    """Return an explorer.explore that overwrites parents found again at the same depth (R3).

    Description:
        The replacement is explorer.explore with one change: it records the
        BFS depth of every discovered configuration, and when a successor
        nxt is already known with depth[nxt] == depth[c] + 1, it sets
        parent[nxt] = (c, step) again (the LAST parent wins instead of the
        first). It does not enqueue nxt again.

    Input:
        original (Any): explorer.explore (unused).

    Output:
        Any: a function (p, u=None, start=None, *, full=False) ->
        Exploration with the signature of explorer.explore.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Same configurations, verdicts, final states and run lengths; the
        printed run is a shortest run but not the least one (W:
        "1, NIC t, 2, 3, 4").

    Raises:
        TypeError: as the original.

    Spec:
        docs/evaluation.md section 6.3 (R3); docs/semantics.md section 9.4
        (parent fixed at first discovery).
    """
    # How to implement:
    #   1. Copy the implementation of explorer.explore (written by GG) into an
    #      inner function replacement(p, u=None, start=None, *, full=False),
    #      calling explorer.successors, explorer._rebuild, explorer.ErrorRun
    #      and explorer.Exploration through the module.
    #   2. Add depth = {c0: 0}; on first discovery depth[nxt] = depth[c] + 1;
    #      add the branch "elif depth[nxt] == depth[c] + 1: parent[nxt] = (c, step)".
    #   3. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.parent_overwritten_explore")


def depth_first_explore(original: Any) -> Any:
    """Return an explorer.explore that searches depth-first (mutant R4).

    Description:
        The replacement is explorer.explore with queue.pop() instead of
        queue.popleft() (LIFO instead of FIFO); everything else, including
        stopping at the first error edge, is unchanged.

    Input:
        original (Any): explorer.explore (unused).

    Output:
        Any: a function with the signature of explorer.explore.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Same verdicts; printed runs may be neither least nor shortest
        (shortest_rule_wins reports rule 1 with 6 steps).

    Raises:
        TypeError: as the original.

    Spec:
        docs/evaluation.md section 6.3 (R4); explorer.explore (Pitfalls:
        FIFO).
    """
    # How to implement:
    #   1. Copy the implementation of explorer.explore into an inner function
    #      replacement(p, u=None, start=None, *, full=False) and change
    #      queue.popleft() into queue.pop().
    #   2. return replacement
    raise NotImplementedError("TODO(GG): test_mutants.depth_first_explore")


#: Every factory named in a Patch, by name.
FACTORIES: Dict[str, Factory] = {
    "least_fixpoint_wp_while": least_fixpoint_wp_while,
    "no_pre_n_wp_if": no_pre_n_wp_if,
    "no_pre_n_wp_while": no_pre_n_wp_while,
    "one_step_nic_closure": one_step_nic_closure,
    "blocked_is_error_wp_action": blocked_is_error_wp_action,
    "one_round_wp_while": one_round_wp_while,
    "left_fold_wp_block": left_fold_wp_block,
    "no_pre_n_wp_action": no_pre_n_wp_action,
    "maybe_true_test_values": maybe_true_test_values,
    "no_nic_before_tests_nic_successors": no_nic_before_tests_nic_successors,
    "nic_after_end_successors": nic_after_end_successors,
    "write_allowed_action_step": write_allowed_action_step,
    "done_false_at_idle_test_values": done_false_at_idle_test_values,
    "wait_blocks_at_idle_action_step": wait_blocks_at_idle_action_step,
    "send_at_fin_is_error_action_step": send_at_fin_is_error_action_step,
    "rule1_first_token_only_action_step": rule1_first_token_only_action_step,
    "rule2_same_buffer_only_action_step": rule2_same_buffer_only_action_step,
    "pre_n_of_q_at_top_wp": pre_n_of_q_at_top_wp,
    "first_appearance_universe_of": first_appearance_universe_of,
    "nic_first_successors": nic_first_successors,
    "false_first_program_successors": false_first_program_successors,
    "parent_overwritten_explore": parent_overwritten_explore,
    "depth_first_explore": depth_first_explore,
}


# ---------------------------------------------------------------------------
# Helpers: running the guards
# ---------------------------------------------------------------------------


def changed_goldens() -> Dict[str, str]:
    """Return every example whose CLI line differs from its golden, with that line.

    Description:
        Runs the golden comparison of the CLI (cli.golden_rows, the single
        implementation that tests/test_examples.py uses too) on every
        example, under whatever mutant is currently applied.

    Input:
        None.

    Output:
        dict[str, str]: example ("table/W") -> the actual first stdout line,
        for every row that is not ok; {} when every golden matches.

    Requires:
        None.

    Modifies:
        Nothing (reads the example files).

    Effects:
        None observable.

    Raises:
        None (cli.golden_rows encodes every failure as a row).

    Spec:
        cli.golden_rows docstring; docs/semantics.md section 10.4.
    """
    # How to implement:
    #   1. paths = [EXAMPLES_DIR / f"{name}.py" for name in ALL_EXAMPLES]
    #   2. return {name: actual for name, (_p, _expected, actual, ok)
    #              in zip(ALL_EXAMPLES, cli.golden_rows(paths)) if not ok}
    raise NotImplementedError("TODO(GG): test_mutants.changed_goldens")


def model_cell_holds(cell: str) -> bool:
    """Return whether one Table 3 cell of MODEL_CELLS holds for the current model.py.

    Description:
        Evaluates the cell through the attributes of cereal.model (so a
        patched function is seen) and compares with the expected value,
        exactly as tests/test_model.py asserts the cell.

    Input:
        cell (str): a key of MODEL_CELLS.

    Output:
        bool: True iff the cell's assertion would pass.

    Requires:
        cell in MODEL_CELLS.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        KeyError: for an unknown cell.

    Spec:
        proposal Table 3; docs/semantics.md section 5.2; decision D8.
    """
    # How to implement:
    #   1. kind, u, node, state, expected = MODEL_CELLS[cell]
    #   2. "action":  return model.action_step(u, node, state) == expected
    #      "test":    return model.test_values(u, node, state) == expected
    #      "closure": return model.nic_closure(u, state) == expected
    # Pitfalls:
    #   - Call through the module (model.action_step), never a name imported
    #     into this file: the mutant patches the module attribute.
    raise NotImplementedError("TODO(GG): test_mutants.model_cell_holds")


def explorer_guard_failures(guard: str) -> List[str]:
    """Return the ids of the tests/test_explorer.py cases that fail for one guard.

    Description:
        Re-runs the checks of tests/test_explorer.py that guard the explorer
        against bugs compare.py cannot see, under the current mutant:
          EXPLORER_SUCCESSORS: every case of explorer_tests.SUCCESSOR_CASES
            (successors(u, cfg) must equal the expected list);
          EXPLORER_FINALS: every case of explorer_tests.FINALS_CASES
            (explore(p, u, full=True).finals must equal the expected set);
          EXPLORER_D2: every example of explorer_tests.D2_CASES (the BFS run
            must be the least of explorer_tests.shortest_error_runs).

    Input:
        guard (str): a member of EXPLORER_GUARDS.

    Output:
        list[str]: the ids (case ids or example names) that fail, in data
        order; [] when every case passes.

    Requires:
        guard in EXPLORER_GUARDS.

    Modifies:
        Nothing.

    Effects:
        None observable.

    Raises:
        ValueError: for an unknown guard.

    Spec:
        docs/architecture.md section 3.4 (class 3); docs/semantics.md
        sections 9.2, 9.4 and 9.6.
    """
    # How to implement:
    #   1. EXPLORER_SUCCESSORS: [cid for cid, u, cfg, want in explorer_tests.SUCCESSOR_CASES
    #                            if explorer.successors(u, cfg) != want]
    #   2. EXPLORER_FINALS: for cid, source, want in explorer_tests.FINALS_CASES:
    #          p = lang.parse(source); u = model.Universe.of(p)
    #          fail if explorer.explore(p, u, full=True).finals != want
    #   3. EXPLORER_D2: for name in explorer_tests.D2_CASES:
    #          p = lang.parse_file(EXAMPLES_DIR / f"{name}.py"); u = model.Universe.of(p)
    #          runs = explorer_tests.shortest_error_runs(p, u, u.sigma0(),
    #                                                    explorer_tests.MAX_EXHAUSTIVE_STEPS)
    #          e = explorer.explore(p, u).error
    #          if not runs: fail iff e is not None (a model mutant can make it SAFE)
    #          else: best = min(runs, key=lambda r: tuple(st.order_key() for st in r[0]))
    #                fail if e is None or e.steps != best[0] or e.rule != best[1].rule
    #   4. otherwise raise ValueError(guard).
    # Pitfalls:
    #   - Catch exceptions per case and count them as failures (a mutant may
    #     make a case crash); never let one case hide the others.
    raise NotImplementedError("TODO(GG): test_mutants.explorer_guard_failures")


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------


@pytest.fixture
def apply_mutant(monkeypatch: pytest.MonkeyPatch) -> Callable[[Mutant], None]:
    """Return a function that applies a mutant until the end of the current test.

    Description:
        apply(m) installs every Patch of m with monkeypatch.setattr, so that
        pytest undoes it after the test even if the test fails.

    Input:
        monkeypatch (pytest.MonkeyPatch): pytest's fixture.

    Output:
        Callable[[Mutant], None]: apply(m).

    Requires:
        Every factory name of every Patch is a key of FACTORIES.

    Modifies:
        The patched module and class attributes (until teardown).

    Effects:
        After apply(m), every call that looks a patched name up at call time
        (module attributes, class attributes, module globals) reaches the
        mutant.

    Raises:
        AttributeError: if a patch names an attribute that does not exist
            (monkeypatch.setattr raising=True), e.g. after a rename.

    Spec:
        docs/evaluation.md section 6.2 (patch a name where it is looked up).
    """
    # How to implement:
    #   1. def apply(m):
    #          for module_name, path, factory_name in m.patches:
    #              owner = importlib.import_module(module_name)
    #              *outer, attr = path.split(".")
    #              for part in outer: owner = getattr(owner, part)   (e.g. the class Checker)
    #              original = inspect.getattr_static(owner, attr)   (keeps a classmethod wrapped)
    #              monkeypatch.setattr(owner, attr, FACTORIES[factory_name](original))
    #   2. return apply
    # Pitfalls:
    #   - Use inspect.getattr_static: getattr would return a bound method for
    #     Universe.of and a function bound to nothing useful for methods.
    #   - If model.py memoizes (e.g. functools.lru_cache on nic_closure),
    #     clear the caches before and after a mutant, or results computed
    #     under a mutant leak into later tests.
    pytest.skip("TODO(GG): test_mutants.apply_mutant")


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_mutant_table_is_consistent() -> None:
    """MUTANTS satisfies the representation invariant of Mutant.

    Description:
        A sanity check of the specification data itself; it needs no
        implemented module and keeps the table honest when it is edited.

    Checks:
        IDs unique and starting with their class; every factory name in
        FACTORIES; compare_catches and compare_silent disjoint subsets of
        COMPARE_CHECKS; M, S and R mutants silent on every check and caught
        by none; goldens sorted, unique and in ALL_EXAMPLES; every example of
        changed_lines in goldens and V mutants without changed_lines; every
        model cell in MODEL_CELLS; every explorer guard in EXPLORER_GUARDS;
        every mutant has at least one guard (a compare check, a golden, a
        model cell or an explorer guard).

    Setup:
        MUTANTS, FACTORIES, MODEL_CELLS, ALL_EXAMPLES.

    Expected:
        All hold; the IDs are V1..V10, M1..M6, S1..S3, R1..R4.

    Spec:
        Mutant docstring (Representation invariant); docs/evaluation.md
        section 6.3.
    """
    # How to write:
    #   1. ids = [m.mid for m in MUTANTS]; assert len(set(ids)) == len(ids) == 23
    #      and all(m.mid.startswith(m.klass) for m in MUTANTS)
    #   2. for m in MUTANTS: assert all(f in FACTORIES for _, _, f in m.patches) and m.patches
    #   3. assert set(m.compare_catches) <= set(COMPARE_CHECKS) and set(m.compare_silent) <=
    #      set(COMPARE_CHECKS) and not set(m.compare_catches) & set(m.compare_silent)
    #   4. if m.klass != CLASS_V: assert m.compare_catches == () and m.compare_silent ==
    #      COMPARE_CHECKS; else: assert m.changed_lines == ()
    #   5. assert list(m.goldens) == sorted(set(m.goldens)) and set(m.goldens) <= set(ALL_EXAMPLES)
    #      and {g for g, _ in m.changed_lines} <= set(m.goldens)
    #   6. assert set(m.model_cells) <= set(MODEL_CELLS)
    #      and set(m.explorer_guards) <= set(EXPLORER_GUARDS)
    #   7. assert m.compare_catches or m.goldens or m.model_cells or m.explorer_guards
    pytest.skip("TODO(GG): test_mutants.test_mutant_table_is_consistent")


@pytest.mark.parametrize("m", COMPARE_CATCHES, ids=COMPARE_CATCHES_IDS)
def test_compare_catches_mutant(
    m: Mutant,
    apply_mutant: Callable[[Mutant], None],
    record_property: Callable[[str, object], None],
) -> None:
    """compare.py catches a bug in one tool (class V) with the expected checks.

    Description:
        Under the mutant, the random programs of seed MUTANT_SEED are checked
        one by one with compare.check_source until every check of
        m.compare_catches has reported at least one mismatch (and at least
        MUTANT_N programs were checked), or MUTANT_CATCH_LIMIT programs were
        tried.

    Checks:
        Every check of m.compare_catches reported a mismatch on some program
        i < MUTANT_CATCH_LIMIT.

    Setup:
        apply_mutant(m); source = compare.gen_source(compare.program_rng(
        MUTANT_SEED, i), compare.DEFAULT_CONFIG); compare.check_source(
        source, MUTANT_SEED, i, compare.DEFAULT_CONFIG).

    Expected:
        E.g. V1 in (a), (b) and (c); V2 and V9 also in all three, (a) less
        often (it needs a start state other than s0 in most programs); V10
        in (c) only. The first program index of each check and the hit
        counts are recorded with record_property (for the report).

    Spec:
        docs/architecture.md sections 7.4 ("Why (a) alone is not enough") and
        7.5; docs/evaluation.md sections 6.2 and 6.3.
    """
    # How to write:
    #   1. apply_mutant(m); hits = {c: 0 for c in m.compare_catches}; first = {}
    #   2. cfg = compare.DEFAULT_CONFIG
    #      for i in range(MUTANT_CATCH_LIMIT):
    #          source = compare.gen_source(compare.program_rng(MUTANT_SEED, i), cfg)
    #          for mm in compare.check_source(source, MUTANT_SEED, i, cfg):
    #              if mm.check in hits: hits[mm.check] += 1; first.setdefault(mm.check, i)
    #          if i + 1 >= MUTANT_N and all(hits.values()): break
    #   3. record_property("first_hit", first); record_property("hits", hits)
    #   4. assert all(hits.values()), f"{m.mid}: {hits}"
    # Pitfalls:
    #   - This proves the mutant is caught, not how often: for the report's
    #     hit rates run with CEREAL_MUTANT_N=2000 (the loop then checks at
    #     least 2000 programs) and read the recorded counts (e.g. with
    #     --junitxml), seeds of docs/evaluation.md section 4.
    #   - The unpatched agreement run (tests/test_compare.py) must pass first;
    #     otherwise a "catch" here may be a bug of the tools, not the mutant.
    pytest.skip("TODO(GG): test_mutants.test_compare_catches_mutant")


@pytest.mark.parametrize("m", COMPARE_SILENT, ids=COMPARE_SILENT_IDS)
def test_compare_misses_mutant(m: Mutant, apply_mutant: Callable[[Mutant], None]) -> None:
    """compare.py cannot see the bug: its listed checks report nothing (classes M, C, R; V10).

    Description:
        The point of the mutation study: a bug in model.py, a convention
        both tools share, or a run-selection bug leaves the two tools in
        agreement, so every check of compare stays silent; for V10 (NIC
        after the end, explorer only) checks (a), (b) and the bounds stay
        silent because no verdict changes.

    Checks:
        compare.run(MUTANT_N, MUTANT_SEED, compare.DEFAULT_CONFIG) under the
        mutant reports no mismatch whose check is in m.compare_silent.

    Setup:
        apply_mutant(m); MUTANT_N programs (default 50, CEREAL_MUTANT_N).

    Expected:
        No such mismatch.

    Spec:
        docs/architecture.md section 3.4; docs/evaluation.md sections 6.1
        and 6.2.
    """
    # How to write:
    #   1. apply_mutant(m)
    #   2. s = compare.run(MUTANT_N, MUTANT_SEED, compare.DEFAULT_CONFIG)
    #   3. seen = [x for x in s.mismatches if x.check in m.compare_silent]
    #      assert seen == [], compare.format_mismatch(seen[0]) if seen else ""
    # Pitfalls:
    #   - Run without extra=True: check (d) DOES see R4 (depth-first search).
    pytest.skip("TODO(GG): test_mutants.test_compare_misses_mutant")


@pytest.mark.parametrize("m", MUTANTS, ids=MUTANT_IDS)
def test_golden_catches_mutant(m: Mutant, apply_mutant: Callable[[Mutant], None]) -> None:
    """Exactly the goldens of m.goldens change under the mutant, with the recorded lines.

    Description:
        Confirms the last column of the table of docs/evaluation.md section
        6.3: a golden catches the mutant iff m.goldens is non-empty. For a V
        mutant the CLI's own agreement check turns every changed verdict
        into an INTERNAL ERROR line; M, S and R mutants print a wrong but
        consistent line (m.changed_lines). V10 and S2 change no verdict, so
        no golden can catch them.

    Checks:
        changed = changed_goldens() under the mutant: set(changed) ==
        set(m.goldens); for every (example, line) of m.changed_lines,
        changed[example] == line; for a V mutant every changed line starts
        with INTERNAL_PREFIX.

    Setup:
        apply_mutant(m); the 32 examples.

    Expected:
        See MUTANTS; e.g. R2 changes extra/hidden_branch to
        "UNSAFE (rule 1), run 1, 2, 3, 7, 8, 9" and extra/tie_rule to
        "UNSAFE (rule 2), run 1, 2, 5".

    Spec:
        docs/evaluation.md sections 3 ("Pins / catches") and 6.3;
        docs/semantics.md section 10.1 (INTERNAL ERROR line); decisions D2,
        D3, D12.
    """
    # How to write:
    #   1. apply_mutant(m); changed = changed_goldens()
    #   2. assert set(changed) == set(m.goldens), sorted(set(changed) ^ set(m.goldens))
    #   3. for example, line in m.changed_lines: assert changed[example] == line
    #   4. if m.klass == CLASS_V:
    #          assert all(a.startswith(INTERNAL_PREFIX) for a in changed.values())
    # Pitfalls:
    #   - tests/test_examples.py guarantees that no golden changes WITHOUT a
    #     mutant; if it fails, fix that first.
    #   - If the set differs, re-derive the row of docs/evaluation.md section
    #     6.3 (and the "Pins / catches" column of section 3) instead of
    #     editing the data to make the test pass.
    pytest.skip("TODO(GG): test_mutants.test_golden_catches_mutant")


@pytest.mark.parametrize("m", MODEL_CATCHES, ids=MODEL_CATCHES_IDS)
def test_model_catches_mutant(m: Mutant, apply_mutant: Callable[[Mutant], None]) -> None:
    """The Table 3 cells of tests/test_model.py catch a model.py mutant.

    Description:
        compare.py cannot see a wrong cell of Table 3 (both tools share it);
        the cell-by-cell tests of tests/test_model.py can. This test
        evaluates the cells of MODEL_CELLS that the mutant breaks.

    Checks:
        Without the mutant every cell of m.model_cells holds
        (model_cell_holds); with it, none of them holds.

    Setup:
        MODEL_CELLS; apply_mutant(m) between the two evaluations.

    Expected:
        M1 breaks write@fly, M2 done@idle, M3 wait@idle, M4 send@fin, M5
        write_x_while_u_fly_x, M6 send_y_while_t_fly_x, V3 (its nic_closure
        variant) both_fly (the same ids as in tests/test_model.py).

    Spec:
        proposal Table 3 and Section 3 ("unit tests of model.py against
        Table 3"); docs/semantics.md section 5.2; decision D8.
    """
    # How to write:
    #   1. assert all(model_cell_holds(c) for c in m.model_cells)      (baseline)
    #   2. apply_mutant(m)
    #   3. assert not any(model_cell_holds(c) for c in m.model_cells)
    pytest.skip("TODO(GG): test_mutants.test_model_catches_mutant")


@pytest.mark.parametrize("m", EXPLORER_CATCHES, ids=EXPLORER_CATCHES_IDS)
def test_explorer_tests_catch_mutant(m: Mutant, apply_mutant: Callable[[Mutant], None]) -> None:
    """The guards of tests/test_explorer.py catch the explorer mutants compare cannot see.

    Description:
        The successor-order cases, the final-state cases and the exhaustive
        D2 check of tests/test_explorer.py catch run-selection bugs (R1-R4),
        NIC-point bugs of the explorer (V9, V10, S1, S2) and tokens out of
        name order (S3: order_key compares NIC steps by token name). The
        successor cases contain Table 3 edges too, so they also see M1 and
        M6.

    Checks:
        Without the mutant explorer_guard_failures(g) == [] for every guard
        g of m.explorer_guards; with it, explorer_guard_failures(g) != [] for
        each of them.

    Setup:
        explorer_tests.SUCCESSOR_CASES, FINALS_CASES, D2_CASES and
        shortest_error_runs; apply_mutant(m) between the two evaluations.

    Expected:
        E.g. R1 fails the successor cases and the D2 check (W prints
        "1, NIC t, 2, 3, 4"); V10 and S2 fail the "finished-no-successors"
        case and the final states of "t = send(x)".

    Spec:
        docs/architecture.md sections 3.4 (class 3) and 7.5;
        docs/semantics.md sections 9.2, 9.4 and 9.6; decisions D2, D4.
    """
    # How to write:
    #   1. assert all(explorer_guard_failures(g) == [] for g in m.explorer_guards)   (baseline)
    #   2. apply_mutant(m)
    #   3. for g in m.explorer_guards: assert explorer_guard_failures(g), f"{m.mid}: {g}"
    pytest.skip("TODO(GG): test_mutants.test_explorer_tests_catch_mutant")
