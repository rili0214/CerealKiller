"""test_compare.py -- tests of compare.py: agreement run, generator, checks, formats, P2 extras.

Role:
    Runs the "compare.py: the two must agree" box of Figure 1 inside the one
    command: 2000 random programs with a fixed seed, on which the checker and
    the explorer must agree in checks (a), (b), (c) and the Result 3 bounds,
    within the time budget of the one command. It also checks the generator
    (every program parses, each token occurs at most once per condition, the
    SAFE share lies between 30% and 70%, every construct occurs), that every
    program can be regenerated alone (program_rng, --replay, in any process),
    the text formats of Mismatch and Summary, each check on hand-made input
    (including a simulated disagreement), the command line, and the P2 extras
    (check_replay with _replay_run and _shortest_error_distance,
    check_invariant, shrink, save_failures).
    It does NOT test the two tools on their own (tests/test_checker.py,
    tests/test_explorer.py), the goldens (tests/test_examples.py) or which
    bug classes compare.py can see (tests/test_mutants.py).

Depends on:
    cereal.lang, cereal.model, cereal.checker, cereal.explorer,
    cereal.compare; pytest; Python standard library (argparse, os, random,
    subprocess, sys, pathlib, typing). "python -m cereal.compare" is run as
    a subprocess.

Must not import:
    Nothing is forbidden to tests (docs/architecture.md section 3.1). This
    file does not need cereal.cli.

Public API:
    Specification data (module-level constants):
    - AGREEMENT_N, AGREEMENT_SEED, AGREEMENT_MAX_SECONDS, SAFE_SHARE_MIN,
      SAFE_SHARE_MAX, MAX_STATES_DEFAULT: the agreement run of the one
      command.
    - GEN_SEEDS, GEN_N, DATA_NAMES: the generator tests.
    - REPLAY_CASES, REPLAY_HASH_SEEDS, SUBPROCESS_TIMEOUT, PARSE_REPLAY_OK,
      PARSE_REPLAY_BAD.
    - FORMAT_MISMATCH_CASES, COVERAGE_COUNTS, COVERAGE_LINE,
      FORMAT_SUMMARY_CASES: exact report texts.
    - COVERAGE_CASES, BOUNDS_CASES, RUN_CHECK_CASES, CHECK_SOURCE_PARSE_CASES,
      DISAGREEMENT_EXAMPLE, DISAGREEMENT_DETAIL.
    - MAIN_USAGE_ERRORS, MAIN_SMALL_ARGS: the command line.
    - P2: EXTRA_N, REPLAY_BAD_RUNS, SHRINK_CANDIDATES_SOURCE,
      SHRINK_CANDIDATES_EXPECTED, SHRINK_CASES, SAVE_MISMATCHES,
      SAVE_EXPECTED.
    Fixture: agreement_summary (module scope): compare.run(2000, 0), once.
    Tests (in file order): no mismatch; time; SAFE share; coverage; Result 3
    maxima; generated programs parse; generated text format; tokens per
    condition; _gen_cond; program_rng; --replay in two processes;
    parse_replay; format_mismatch; format_summary; coverage_of;
    check_bounds; _run_check; check_source on rejected text; a simulated
    disagreement; every example passes every check; GenConfig invariant;
    main; P2: shortest distance; _replay_run on wrong runs; the --extra run;
    _shrink_candidates; shrink; save_failures.

Spec:
    proposal Results 1, 2 and 3, Section 3 ("Evaluation"); docs/semantics.md
    sections 2, 3 and 11 (the generated language), 6 and 9 (final states,
    runs), 8.5 (bounds); decisions D4, D9, D10, D11, D12; docs/architecture.md
    sections 6.1, 7.1 and 7.4; docs/evaluation.md section 4.
"""

from __future__ import annotations

import argparse  # noqa: F401  (parse_replay raises argparse.ArgumentTypeError)
import os  # noqa: F401  (environment of the --replay subprocesses)
import random  # noqa: F401  (random.Random in the reproducibility tests)
import subprocess  # noqa: F401  (the --replay test runs "python -m cereal.compare")
import sys  # noqa: F401  (sys.executable starts the subprocesses)
from pathlib import Path
from typing import Callable, Dict, FrozenSet, Tuple

import pytest

from cereal import checker, compare, explorer, lang, model  # noqa: F401  (called by the tests)
from cereal.checker import InvariantViolation
from cereal.compare import (
    CHECK_ALL_STARTS,
    CHECK_BOUNDS,
    CHECK_CRASH,
    CHECK_POST,
    CHECK_VERDICT,
    CONSTRUCTS,
    Mismatch,
    Summary,
)
from cereal.explorer import STEP_ACT, STEP_NIC, ErrorRun, Step
from cereal.model import FLY, IDLE_STATUS, State

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

#: The repository root (this file is tests/test_compare.py).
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
# Specification data: the agreement run and the generator
# ---------------------------------------------------------------------------

#: The agreement run of the one command: the defaults of
#: "python -m cereal.compare" (2000 programs, seed 0), so that the one
#: command, the demo and seed 0 of the report check the same programs
#: (docs/evaluation.md section 4.3).
AGREEMENT_N: int = 2000
AGREEMENT_SEED: int = 0

#: Upper limit for Summary.seconds of the agreement run. The whole one
#: command must stay under about one minute (docs/architecture.md section
#: 7.1); a throwaway implementation of compare.py's hints needed 17 s to 28 s,
#: depending on the machine.
AGREEMENT_MAX_SECONDS: float = 60.0

#: The share of SAFE programs must lie in [SAFE_SHARE_MIN, SAFE_SHARE_MAX]:
#: agreement on programs that are nearly all UNSAFE (or all SAFE) proves
#: little (docs/evaluation.md section 4.4).
SAFE_SHARE_MIN: float = 0.30
SAFE_SHARE_MAX: float = 0.70

#: Largest |S| the default generator can produce: 2 tokens, 2 buffers,
#: (1 + 2 * 2) ** 2.
MAX_STATES_DEFAULT: int = 25

#: Seeds and programs per seed for the generator tests (parsing only, fast).
GEN_SEEDS: Tuple[int, ...] = (0, 1, 2)
GEN_N: int = 500

#: Names read by compare.DATA_CONDITIONS ("i < n", "flag", "len(q) > 0");
#: the token and buffer pools must avoid them (GenConfig invariant).
DATA_NAMES: FrozenSet[str] = frozenset({"i", "n", "flag", "len", "q"})

#: (seed, index) pairs that are regenerated alone.
REPLAY_CASES: Tuple[Tuple[int, int], ...] = ((0, 17), (3, 0), (12, 1999))

#: PYTHONHASHSEED values of the two --replay subprocesses.
REPLAY_HASH_SEEDS: Tuple[str, ...] = ("0", "12345")

#: Seconds before a subprocess is considered hung.
SUBPROCESS_TIMEOUT: float = 120.0

#: (text, parse_replay(text)) for accepted --replay arguments.
PARSE_REPLAY_OK: Tuple[Tuple[str, Tuple[int, int]], ...] = (
    ("0:17", (0, 17)),
    ("12:0", (12, 0)),
    ("007:010", (7, 10)),
)

#: --replay arguments that parse_replay must reject with
#: argparse.ArgumentTypeError (the last one uses an Arabic-Indic digit one,
#: which str.isdigit accepts; only ASCII digits are allowed).
PARSE_REPLAY_BAD: Tuple[str, ...] = (
    "0-17",
    "0:",
    ":17",
    "a:1",
    "1:b",
    "-1:2",
    "1:-2",
    "1:2:3",
    " 1:2",
    "1:2 ",
    "",
    "1.0:2",
    "\u0661:2",
)

# ---------------------------------------------------------------------------
# Specification data: report formats
# ---------------------------------------------------------------------------

#: (id, mismatch, format_mismatch(mismatch)). The source lines are numbered
#: with f"{i:4}  {text}"; " at state ..." only with a state, the replay line
#: only when seed >= 0.
FORMAT_MISMATCH_CASES: Tuple[Tuple[str, Mismatch, str], ...] = (
    (
        "complete",
        Mismatch(
            CHECK_POST,
            0,
            17,
            "t=fly(x)",
            "checker in wp(P, Q), explorer final state t=fin(x) not in Q",
            "t = send(x)\nx = 1\n",
        ),
        "--- check (c) fails on program 0:17 at state t=fly(x): checker in wp(P, Q),"
        " explorer final state t=fin(x) not in Q\n"
        "   1  t = send(x)\n"
        "   2  x = 1\n"
        "replay: python -m cereal.compare --replay 0:17",
    ),
    (
        "no-state",
        Mismatch(
            CHECK_BOUNDS,
            2,
            5,
            "",
            "loop at line 1: 5 rounds, 4 strict decreases; bounds |S| + 1 = 4 and |S| = 3",
            "while maybe():\n    pass\n",
        ),
        "--- check (bounds) fails on program 2:5: loop at line 1: 5 rounds,"
        " 4 strict decreases; bounds |S| + 1 = 4 and |S| = 3\n"
        "   1  while maybe():\n"
        "   2      pass\n"
        "replay: python -m cereal.compare --replay 2:5",
    ),
    (
        "no-source",
        Mismatch(CHECK_CRASH, 1, 9, "", "generator: ValueError: boom", ""),
        "--- check (crash) fails on program 1:9: generator: ValueError: boom\n"
        "replay: python -m cereal.compare --replay 1:9",
    ),
    (
        "unstamped",
        Mismatch(
            CHECK_VERDICT, -1, -1, "t=idle", "checker SAFE, explorer UNSAFE (rule 1), run 1, 2", ""
        ),
        "--- check (a) fails on program -1:-1 at state t=idle: checker SAFE,"
        " explorer UNSAFE (rule 1), run 1, 2",
    ),
)

#: Coverage counts of a fictitious run, one per key of compare.CONSTRUCTS.
COVERAGE_COUNTS: Dict[str, int] = {
    "write": 1644,
    "send": 1763,
    "wait": 912,
    "pass": 650,
    "if": 1012,
    "else": 455,
    "elif": 230,
    "if-no-else": 700,
    "while": 840,
    "while-true": 160,
    "True": 420,
    "False": 260,
    "done": 1300,
    "maybe()": 980,
    "data": 350,
    "not": 610,
    "and": 330,
    "or": 340,
}

#: The coverage line of format_summary for COVERAGE_COUNTS (CONSTRUCTS order).
COVERAGE_LINE: str = (
    "coverage (programs containing it): write 1644, send 1763, wait 912, pass 650,"
    " if 1012, else 455, elif 230, if-no-else 700, while 840, while-true 160,"
    " True 420, False 260, done 1300, maybe() 980, data 350, not 610, and 330, or 340"
)

#: (id, summary, format_summary(summary)): the example of format_summary's
#: docstring, the same counts with mismatches, and the empty run.
FORMAT_SUMMARY_CASES: Tuple[Tuple[str, Summary, str], ...] = (
    (
        "passed",
        Summary(2000, 1122, 336, 542, COVERAGE_COUNTS, 25, 271, 3, [], 28.14),
        "programs: 2000, 28.1 s\n"
        "verdicts: SAFE 1122 (56.1%), UNSAFE rule 1 336 (16.8%), UNSAFE rule 2 542 (27.1%)\n"
        + COVERAGE_LINE
        + "\nResult 3: max |S| 25, max configurations 271, max loop rounds 3\n"
        "mismatches: 0\n"
        "ALL CHECKS PASSED",
    ),
    (
        "failed",
        Summary(
            2000,
            1122,
            336,
            542,
            COVERAGE_COUNTS,
            25,
            271,
            3,
            [
                Mismatch(CHECK_VERDICT, 0, 3, "t=idle", "checker SAFE, explorer no error", "x"),
                Mismatch(CHECK_ALL_STARTS, 0, 3, "t=fly(x)", "1 of 3 start states disagree", "x"),
                Mismatch(CHECK_POST, 0, 3, "t=fly(x)", "Q = {}", "x"),
                Mismatch(CHECK_POST, 0, 8, "t=idle", "Q = {t=idle}", "y"),
            ],
            30.0,
        ),
        "programs: 2000, 30.0 s\n"
        "verdicts: SAFE 1122 (56.1%), UNSAFE rule 1 336 (16.8%), UNSAFE rule 2 542 (27.1%)\n"
        + COVERAGE_LINE
        + "\nResult 3: max |S| 25, max configurations 271, max loop rounds 3\n"
        "mismatches: 4 (a: 1, b: 1, c: 2)\n"
        "CHECKS FAILED",
    ),
    (
        "empty-run",
        Summary(0, 0, 0, 0, {key: 0 for key in CONSTRUCTS}, 0, 0, 0, [], 0.0),
        "programs: 0, 0.0 s\n"
        "verdicts: SAFE 0 (0.0%), UNSAFE rule 1 0 (0.0%), UNSAFE rule 2 0 (0.0%)\n"
        "coverage (programs containing it): write 0, send 0, wait 0, pass 0, if 0, else 0,"
        " elif 0, if-no-else 0, while 0, while-true 0, True 0, False 0, done 0, maybe() 0,"
        " data 0, not 0, and 0, or 0\n"
        "Result 3: max |S| 0, max configurations 0, max loop rounds 0\n"
        "mismatches: 0\n"
        "ALL CHECKS PASSED",
    ),
)

# ---------------------------------------------------------------------------
# Specification data: coverage and the checks on hand-made input
# ---------------------------------------------------------------------------

#: (id, source, coverage_of(lang.parse(source))).
COVERAGE_CASES: Tuple[Tuple[str, str, FrozenSet[str]], ...] = (
    (
        "docstring-example",
        "t = send(x)\nif done(t):\n    x = 1\n",
        frozenset({"send", "write", "if", "if-no-else", "done"}),
    ),
    (
        "elif",
        "if maybe():\n    x = 1\nelif maybe():\n    x = 2\n",
        frozenset({"if", "elif", "if-no-else", "maybe()", "write"}),
    ),
    (
        # "else:" with an if on the next line is NOT an elif (D6).
        "else-then-nested-if",
        "if maybe():\n    x = 1\nelse:\n    if maybe():\n        x = 2\n",
        frozenset({"if", "else", "if-no-else", "maybe()", "write"}),
    ),
    (
        "while-true-pass",
        "while True:\n    pass\n",
        frozenset({"while", "while-true", "True", "pass"}),
    ),
    (
        "polling-loop",
        "t = send(x)\nwhile not done(t):\n    pass\n",
        frozenset({"send", "while", "not", "done", "pass"}),
    ),
    (
        # A data condition is read as maybe() (D10); i and n are only read.
        "data-condition",
        "if i < n:\n    x = 1\nelse:\n    wait(t)\n",
        frozenset({"if", "else", "data", "write", "wait"}),
    ),
    (
        "not-and-or-false",
        "t = send(x)\nu = send(y)\nif not (done(t) and done(u)) or False:\n    wait(t)\n",
        frozenset({"send", "if", "if-no-else", "not", "and", "or", "done", "False", "wait"}),
    ),
    ("empty-program", "", frozenset()),
)

#: (id, loop_rounds, n_configs, n_conts, number of mismatches) for
#: check_bounds on examples/table/L1.py: program_points 4, |S| 3, so the
#: bounds are 4 rounds, 3 strict decreases, 12 configurations and 4
#: continuations. Only the worst loop is reported.
BOUNDS_CASES: Tuple[Tuple[str, Tuple[Tuple[int, int, int, int], ...], int, int, int], ...] = (
    ("within-bounds", ((1, 3, 2, 3),), 11, 4, 0),
    ("too-many-rounds", ((1, 5, 4, 3),), 11, 4, 1),
    ("too-many-configurations", ((1, 3, 2, 3),), 13, 4, 1),
    ("too-many-continuations", ((1, 3, 2, 3),), 11, 5, 1),
    ("all-three", ((1, 5, 4, 3),), 13, 5, 3),
    ("worst-loop-only", ((1, 5, 4, 3), (1, 6, 5, 3)), 11, 4, 1),
)

#: (id, check name, exception raised by the thunk, Mismatch.check, detail)
#: for _run_check. The detail is one ASCII line: newlines become spaces and
#: non-ASCII characters backslash escapes.
RUN_CHECK_CASES: Tuple[Tuple[str, str, Exception, str, str], ...] = (
    (
        "invariant-violation",
        "b",
        InvariantViolation("line 3: more than |S| + 1 = 4 rounds"),
        CHECK_BOUNDS,
        "check b: InvariantViolation: line 3: more than |S| + 1 = 4 rounds",
    ),
    (
        "other-exception",
        "a",
        ValueError("bad\nvalue \u00e9"),
        CHECK_CRASH,
        "check a: ValueError: bad value \\xe9",
    ),
    (
        "unfinished-skeleton",
        "c",
        NotImplementedError("TODO(GG): explorer.explore"),
        CHECK_CRASH,
        "check c: NotImplementedError: TODO(GG): explorer.explore",
    ),
)

#: (id, source, line, category) of texts that lang.parse rejects; for them
#: check_source returns exactly one compare.CHECK_PARSE mismatch whose
#: detail starts with f"line {line}: {category}".
CHECK_SOURCE_PARSE_CASES: Tuple[Tuple[str, str, int, str], ...] = (
    ("token-buffer-clash", "t = send(x)\nt = 1\n", 2, "token-buffer-clash"),
    ("bare-send", "send(x)\n", 1, "bare-send"),
    ("syntax", "t = send(x)\nx = = 1\n", 2, "syntax"),
)

#: The program and the expected detail of the simulated disagreement: with
#: checker.is_safe patched to return the wrong verdict, check_verdict on
#: examples/table/B.py reports this detail at state "t=idle".
DISAGREEMENT_EXAMPLE: str = "table/B"
DISAGREEMENT_DETAIL: str = "checker SAFE, explorer UNSAFE (rule 1), run 1, 2"

# ---------------------------------------------------------------------------
# Specification data: the command line
# ---------------------------------------------------------------------------

#: Command lines that main() must reject with EXIT_USAGE (2), without a
#: traceback ("--se" is an abbreviation: allow_abbrev=False).
MAIN_USAGE_ERRORS: Tuple[Tuple[str, ...], ...] = (
    ("--n", "x"),
    ("--replay", "0-17"),
    ("--unknown",),
    ("--se", "1"),
)

#: A small run that must pass (exit 0, last line "ALL CHECKS PASSED").
MAIN_SMALL_ARGS: Tuple[str, ...] = ("--n", "20", "--seed", "0")

# ---------------------------------------------------------------------------
# Specification data: P2 extras
# ---------------------------------------------------------------------------

#: Programs of the --extra run (checks a, b, c, bounds, replay, invariant).
EXTRA_N: int = 200

_A1: Step = Step(STEP_ACT, 1, None, None)
_A2: Step = Step(STEP_ACT, 2, None, None)
_A3: Step = Step(STEP_ACT, 3, None, None)
_A4: Step = Step(STEP_ACT, 4, None, None)
_NIC_T: Step = Step(STEP_NIC, None, "t", None)
_S0_1: State = (IDLE_STATUS,)
_S0_2: State = (IDLE_STATUS, IDLE_STATUS)
_FX_2: State = ((FLY, "x"), IDLE_STATUS)
_FXFX_2: State = ((FLY, "x"), (FLY, "x"))

#: (id, example, a run that is NOT an error run of the example from s0, a
#: substring of the reason _replay_run must give). The states of these runs
#: are not used by _replay_run (it replays from (p.body, s0) itself).
REPLAY_BAD_RUNS: Tuple[Tuple[str, str, ErrorRun, str], ...] = (
    (
        # The proposal's run of W (correction 1): wait(t) is blocked at step 3.
        "proposal-W-run",
        "table/W",
        ErrorRun(1, "u", "x is written while u=fly(x)", (_A1, _A2, _A3, _A4),
                 (_S0_2, _FX_2, _FXFX_2, _FXFX_2)),
        "step 3",
    ),
    (
        "wrong-line",
        "table/W",
        ErrorRun(1, "u", "x is written while u=fly(x)", (_A1, _A2, _NIC_T, _A4),
                 (_S0_2, _FX_2, _FXFX_2, _FXFX_2)),
        "step 4",
    ),
    (
        "nic-step-not-in-flight",
        "table/B",
        ErrorRun(1, "t", "x is written while t=fly(x)", (_NIC_T, _A1, _A2),
                 (_S0_1, _S0_1, _S0_1)),
        "step 1",
    ),
    (
        "nic-step-after-the-end",
        "table/C",
        ErrorRun(1, "t", "", (_A1, _A2, _NIC_T), (_S0_2, _FX_2, _FXFX_2)),
        "step 3",
    ),
    (
        "wrong-rule",
        "table/B",
        ErrorRun(2, "t", "t is reused while t=fly(x)", (_A1, _A2), (_S0_1, _S0_1)),
        "rule 2",
    ),
    (
        "too-short",
        "table/B",
        ErrorRun(1, "t", "x is written while t=fly(x)", (_A1,), (_S0_1,)),
        "rule 1",
    ),
)

#: The example of _shrink_candidates' docstring and its exact result.
SHRINK_CANDIDATES_SOURCE: str = "if done(t):\n    x = 1\nelse:\n    y = 0\n"
SHRINK_CANDIDATES_EXPECTED: Tuple[str, ...] = (
    "",
    "x = 1\n",
    "y = 0\n",
    "if maybe():\n    x = 1\nelse:\n    y = 0\n",
    "if done(t):\n    pass\nelse:\n    y = 0\n",
    "if done(t):\n    x = 1\n",
    "if done(t):\n    x = 1\nelse:\n    pass\n",
)

#: (id, source, failure predicate, shrink(source, predicate)).
SHRINK_CASES: Tuple[Tuple[str, str, Callable[[str], bool], str], ...] = (
    (
        "keep-one-write",
        "t = send(x)\nif done(t):\n    wait(t)\nelse:\n    pass\ny = 0\nx = 1\n",
        lambda src: "x = 1" in src.splitlines(),
        "x = 1\n",
    ),
    (
        "unnest-a-write",
        "while maybe():\n    if maybe():\n        x = 1\n",
        lambda src: any(line.strip() == "x = 1" for line in src.splitlines()),
        "x = 1\n",
    ),
)

#: Mismatches given to save_failures: two of program 0:17, one of 1:3 and a
#: generator crash without source (no file).
SAVE_MISMATCHES: Tuple[Mismatch, ...] = (
    Mismatch(CHECK_POST, 0, 17, "t=fly(x)", "detail one", "t = send(x)\nx = 1\n"),
    Mismatch(CHECK_VERDICT, 0, 17, "", "detail two", "t = send(x)\nx = 1\n"),
    Mismatch(CHECK_BOUNDS, 1, 3, "", "detail three", "while maybe():\n    pass\n"),
    Mismatch(CHECK_CRASH, 2, 0, "", "generator: ValueError: boom", ""),
)

#: (file name, exact file content) written by save_failures, in this order.
SAVE_EXPECTED: Tuple[Tuple[str, str], ...] = (
    (
        "seed0_index17.py",
        "t = send(x)\nx = 1\n"
        "# compare: check (c) at t=fly(x): detail one\n"
        "# compare: check (a): detail two\n",
    ),
    (
        "seed1_index3.py",
        "while maybe():\n    pass\n# compare: check (bounds): detail three\n",
    ),
)


# ---------------------------------------------------------------------------
# Fixture
# ---------------------------------------------------------------------------


@pytest.fixture(scope="module")
def agreement_summary() -> Summary:
    """Return the Summary of the agreement run, computed once per module.

    Description:
        compare.run(AGREEMENT_N, AGREEMENT_SEED, compare.DEFAULT_CONFIG): the
        2000 random programs of the one command with checks (a), (b), (c)
        and the Result 3 bounds. Several tests read it, so it is computed
        only once.

    Input:
        None.

    Output:
        Summary: the result of the run.

    Requires:
        compare.py, checker.py, explorer.py, model.py and lang.py are
        implemented.

    Modifies:
        Nothing.

    Effects:
        Takes most of the time budget of the one command (17 s to 28 s in a
        throwaway implementation, depending on the machine); prints nothing.

    Raises:
        None (compare.run turns every exception into a mismatch).

    Spec:
        docs/architecture.md sections 7.1 and 7.4; docs/evaluation.md
        section 4.3 (the one-command run).
    """
    # How to implement:
    #   1. return compare.run(AGREEMENT_N, AGREEMENT_SEED, compare.DEFAULT_CONFIG)
    # Pitfalls:
    #   - Keep scope="module": a function-scoped fixture would run the 2000
    #     programs once per test and blow the one-minute budget.
    #   - Do not pass extra=True here; the P2 checks have their own, smaller run
    #     (test_extra_run_has_no_mismatches).
    pytest.skip("TODO(GG): test_compare.agreement_summary")


# ---------------------------------------------------------------------------
# Tests: the agreement run of the one command
# ---------------------------------------------------------------------------


def test_agreement_run_has_no_mismatches(agreement_summary: Summary) -> None:
    """On 2000 random programs the checker and the explorer agree in every check.

    Description:
        Results 1, 2 and 3 checked on random programs: (a) the verdict from
        s0, (b) every start state, (c) random postconditions and final
        states, and the bounds of Result 3; in addition no generated program
        is rejected (parse) and nothing crashes (crash).

    Checks:
        agreement_summary.mismatches == [] and agreement_summary.n ==
        AGREEMENT_N.

    Setup:
        The agreement_summary fixture (seed 0, 2000 programs).

    Expected:
        No mismatch. On failure the message shows format_mismatch of the
        first few mismatches, so the program can be replayed with
        "python -m cereal.compare --replay SEED:INDEX".

    Spec:
        proposal Results 1, 2 and 3; docs/semantics.md sections 8.5 and 9.7;
        docs/evaluation.md section 4.4.
    """
    # How to write:
    #   1. s = agreement_summary; assert s.n == AGREEMENT_N
    #   2. shown = "\n".join(compare.format_mismatch(m) for m in s.mismatches[:3])
    #      assert s.mismatches == [], shown
    pytest.skip("TODO(GG): test_compare.test_agreement_run_has_no_mismatches")


def test_agreement_run_is_fast_enough(agreement_summary: Summary) -> None:
    """The agreement run fits in the time budget of the one command.

    Description:
        "python -m pytest" must finish in under about one minute on the CI
        machines (Windows and Linux, Python 3.9 and 3.12).

    Checks:
        agreement_summary.seconds < AGREEMENT_MAX_SECONDS.

    Setup:
        The agreement_summary fixture.

    Expected:
        Well under the limit: a throwaway implementation of compare.py's
        hints needed 17 s to 28 s, depending on the machine (caching node
        hashes in lang.py saved about 45%).

    Spec:
        docs/architecture.md section 7.1; compare.run docstring (Complexity).
    """
    # How to write:
    #   1. assert agreement_summary.seconds < AGREEMENT_MAX_SECONDS, (
    #          f"{agreement_summary.seconds:.1f} s")
    # Pitfalls:
    #   - If this fails on CI only, first make the generator smaller (fewer
    #     statements), not the limit larger; record the times in
    #     docs/evaluation.md section 1.1.
    pytest.skip("TODO(GG): test_compare.test_agreement_run_is_fast_enough")


def test_safe_share_is_balanced(agreement_summary: Summary) -> None:
    """Between 30% and 70% of the random programs are SAFE.

    Description:
        The guards after sends (GenConfig.p_guard) exist so that roughly half
        of the programs are SAFE; otherwise agreement would say little.

    Checks:
        SAFE_SHARE_MIN <= safe / n <= SAFE_SHARE_MAX, and safe + rule1 +
        rule2 == n (no program fell out of the verdict counts, i.e. none was
        rejected or crashed).

    Setup:
        The agreement_summary fixture.

    Expected:
        About 56% (a throwaway implementation gave 56% to 58% on seeds 0, 1
        and 2).

    Spec:
        docs/architecture.md section 7.4 (generator); docs/evaluation.md
        sections 4.1 and 4.4.
    """
    # How to write:
    #   1. s = agreement_summary; share = s.safe / s.n
    #   2. assert SAFE_SHARE_MIN <= share <= SAFE_SHARE_MAX, f"{share:.1%}"
    #   3. assert s.safe + s.rule1 + s.rule2 == s.n
    # Pitfalls:
    #   - If the share drifts, tune compare.ACTION_WEIGHTS, not this range,
    #     and record the measured shares in docs/evaluation.md.
    pytest.skip("TODO(GG): test_compare.test_safe_share_is_balanced")


def test_every_construct_is_covered(agreement_summary: Summary) -> None:
    """Every construct of the language occurs in at least one random program.

    Description:
        Summary.coverage counts, for each key of compare.CONSTRUCTS (write,
        send, wait, pass, if, else, elif, if-no-else, while, while-true,
        True, False, done, maybe(), data, not, and, or), the programs that
        contain it; a 0 is a coverage hole of the generator.

    Checks:
        set(coverage) == set(CONSTRUCTS) and every count is >= 1.

    Setup:
        The agreement_summary fixture.

    Expected:
        Every count positive (a throwaway implementation covered every
        construct in at least 17% of the programs).

    Spec:
        compare.coverage_of and compare.Summary docstrings; docs/evaluation.md
        section 4.5.
    """
    # How to write:
    #   1. cov = agreement_summary.coverage
    #   2. assert set(cov) == set(CONSTRUCTS)
    #   3. holes = [k for k in CONSTRUCTS if cov[k] < 1]; assert holes == []
    pytest.skip("TODO(GG): test_compare.test_every_construct_is_covered")


def test_result3_maxima_are_plausible(agreement_summary: Summary) -> None:
    """The Result 3 maxima of the summary are consistent with the generator.

    Description:
        The default pools have 2 tokens and 2 buffers, so |S| <= 25; a loop
        needs at most |S| + 1 rounds.

    Checks:
        1 <= max_states <= MAX_STATES_DEFAULT; 0 <= max_rounds <= max_states
        + 1; max_configs >= 1.

    Setup:
        The agreement_summary fixture.

    Expected:
        max_states == 25 in practice (some program uses both tokens and both
        buffers).

    Spec:
        proposal Result 3; docs/semantics.md sections 8.5 and 13 (item 2).
    """
    # How to write:
    #   1. s = agreement_summary
    #   2. assert 1 <= s.max_states <= MAX_STATES_DEFAULT
    #   3. assert 0 <= s.max_rounds <= s.max_states + 1 and s.max_configs >= 1
    pytest.skip("TODO(GG): test_compare.test_result3_maxima_are_plausible")


# ---------------------------------------------------------------------------
# Tests: the generator
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("seed", GEN_SEEDS)
def test_generated_programs_parse(seed: int) -> None:
    """Every generated program is accepted by lang.parse.

    Description:
        The generator writes source text that must stay inside the language
        of docs/semantics.md sections 2 and 3: one program point per line
        (D9), send and wait only as statements (D10), disjoint token and
        buffer names (D11), each token at most once per condition.

    Checks:
        For i in range(GEN_N), lang.parse(gen_source(program_rng(seed, i),
        DEFAULT_CONFIG)) raises no LangError.

    Setup:
        GEN_SEEDS x GEN_N programs.

    Expected:
        No rejection; a failure names "seed:index", the LangError and the
        source.

    Spec:
        docs/semantics.md sections 2, 3 and 11; decisions D9, D10, D11;
        compare.gen_source docstring (Effects).
    """
    # How to write:
    #   1. for i in range(GEN_N):
    #          source = compare.gen_source(compare.program_rng(seed, i), compare.DEFAULT_CONFIG)
    #          try: lang.parse(source)
    #          except lang.LangError as err: pytest.fail(f"{seed}:{i}: {err}\n{source}")
    pytest.skip("TODO(GG): test_compare.test_generated_programs_parse")


@pytest.mark.parametrize("seed", GEN_SEEDS)
def test_generated_text_format(seed: int) -> None:
    """Generated programs have the documented text format.

    Description:
        gen_source returns lines joined with "\\n" and ending with "\\n",
        four spaces per indentation level, no comments, no blank lines, the
        first statement on line 1, ASCII only, and no ";" (one program point
        per line, D9).

    Checks:
        For i in range(GEN_N): text.endswith("\\n"); text.isascii(); no line
        is empty or only spaces; no "#" and no ";" in the text; every line's
        indentation is a multiple of 4; line 1 is not indented.

    Setup:
        GEN_SEEDS x GEN_N programs.

    Expected:
        All hold.

    Spec:
        compare.gen_source docstring (Output); decision D9;
        docs/architecture.md section 8 (ASCII, LF).
    """
    # How to write:
    #   1. text = compare.gen_source(compare.program_rng(seed, i), compare.DEFAULT_CONFIG)
    #   2. lines = text.split("\n"); assert lines[-1] == "" (final newline) and
    #      all(ln.strip() for ln in lines[:-1]) (no blank line).
    #   3. assert text.isascii() and "#" not in text and ";" not in text
    #   4. for ln in lines[:-1]: indent = len(ln) - len(ln.lstrip(" ")); assert indent % 4 == 0
    #      and "\t" not in ln; assert not lines[0].startswith(" ").
    pytest.skip("TODO(GG): test_compare.test_generated_text_format")


@pytest.mark.parametrize("seed", GEN_SEEDS)
def test_each_token_at_most_once_per_condition(seed: int) -> None:
    """Every generated condition tests each token at most once; names come from the pools.

    Description:
        The generator passes down the tokens still available in a condition
        (an elif starts afresh). This inspects the parsed conditions directly
        with lang.cond_tokens, independently of the parser's own check.

    Checks:
        For every If and While of every program (lang.iter_stmts): the tuple
        lang.cond_tokens(cond) has no duplicates. Also p.tokens is a subset
        of DEFAULT_CONFIG.tokens and p.buffers of DEFAULT_CONFIG.buffers.

    Setup:
        GEN_SEEDS x GEN_N programs, parsed with lang.parse.

    Expected:
        No duplicate token in any condition.

    Spec:
        proposal Section 3 ("a condition can use each token at most once");
        docs/semantics.md sections 2.3 and 3; decision D11.
    """
    # How to write:
    #   1. p = lang.parse(compare.gen_source(compare.program_rng(seed, i), compare.DEFAULT_CONFIG))
    #   2. for st in lang.iter_stmts(p.body):
    #          if isinstance(st, (lang.If, lang.While)):
    #              toks = lang.cond_tokens(st.cond); assert len(toks) == len(set(toks))
    #   3. assert set(p.tokens) <= set(compare.DEFAULT_CONFIG.tokens)
    #      assert set(p.buffers) <= set(compare.DEFAULT_CONFIG.buffers)
    pytest.skip("TODO(GG): test_compare.test_each_token_at_most_once_per_condition")


def test_gen_cond_removes_used_tokens() -> None:
    """_gen_cond removes every token it uses from available_tokens.

    Description:
        Unit test of the mechanism behind "each token at most once": the
        list passed in is mutated, and the tokens of the generated condition
        are exactly the tokens removed from it.

    Checks:
        For 200 generators random.Random(k): avail = ["t", "u"]; text =
        compare._gen_cond(rng, DEFAULT_CONFIG, avail, 0); cond =
        lang.parse(f"if {text}:\\n    pass\\n").body[0].cond; toks =
        lang.cond_tokens(cond) has no duplicates, set(toks) and set(avail)
        are disjoint, and their union is {"t", "u"}.

    Setup:
        random.Random(k) for k in range(200); DEFAULT_CONFIG.

    Expected:
        All hold.

    Spec:
        compare._gen_cond docstring (Modifies, Effects).
    """
    # How to write:
    #   1. for k in range(200):
    #          avail = ["t", "u"]; text = compare._gen_cond(random.Random(k),
    #                                                     compare.DEFAULT_CONFIG, avail, 0)
    #          cond = lang.parse(f"if {text}:\n    pass\n").body[0].cond
    #          toks = lang.cond_tokens(cond)
    #          assert len(toks) == len(set(toks)) and not set(toks) & set(avail)
    #          assert set(toks) | set(avail) == {"t", "u"}
    pytest.skip("TODO(GG): test_compare.test_gen_cond_removes_used_tokens")


@pytest.mark.parametrize("seed, index", REPLAY_CASES, ids=[f"{s}:{i}" for s, i in REPLAY_CASES])
def test_program_rng_is_reproducible(seed: int, index: int) -> None:
    """program_rng(seed, index) is Random(seed * SEED_STRIDE + index), and programs repeat.

    Description:
        Every program has its own generator, so program i does not depend
        on programs 0..i-1 and can be regenerated alone.

    Checks:
        program_rng(seed, index).random() == random.Random(seed *
        compare.SEED_STRIDE + index).random(); gen_source on two fresh
        program_rng(seed, index) gives the same text; the program is the same
        whether or not programs 0..index-1 were generated first in this
        process.

    Setup:
        REPLAY_CASES; DEFAULT_CONFIG.

    Expected:
        Equal numbers and equal texts.

    Spec:
        compare.program_rng docstring; docs/architecture.md section 7.4
        (generator: one Random per program).
    """
    # How to write:
    #   1. assert compare.program_rng(seed, index).random() == random.Random(
    #          seed * compare.SEED_STRIDE + index).random()
    #   2. a = compare.gen_source(compare.program_rng(seed, index), compare.DEFAULT_CONFIG)
    #      for i in range(min(index, 50)): compare.gen_source(compare.program_rng(seed, i), ...)
    #      b = compare.gen_source(compare.program_rng(seed, index), compare.DEFAULT_CONFIG)
    #      assert a == b
    pytest.skip("TODO(GG): test_compare.test_program_rng_is_reproducible")


@pytest.mark.parametrize("seed, index", REPLAY_CASES, ids=[f"{s}:{i}" for s, i in REPLAY_CASES])
def test_replay_regenerates_the_same_program(seed: int, index: int) -> None:
    """The --replay option prints the same program in every process.

    Description:
        A failure is reported with its seed:index; the replay must regenerate
        exactly that program in a new process, whatever its PYTHONHASHSEED
        (str hashing differs between processes, so the generator must never
        pick from a set).

    Checks:
        "python -m cereal.compare --replay SEED:INDEX" run with each
        PYTHONHASHSEED of REPLAY_HASH_SEEDS exits with 0 and writes the same
        stdout bytes; the first line is f"program {seed}:{index}"; every line
        of gen_source(program_rng(seed, index), DEFAULT_CONFIG) computed in
        this process appears, in order, in the numbered listing; the last
        line is "ALL CHECKS PASSED"; the output is ASCII.

    Setup:
        subprocess.run([sys.executable, "-m", "cereal.compare", "--replay",
        f"{seed}:{index}"], cwd=REPO_ROOT, env=dict(os.environ,
        PYTHONHASHSEED=h), capture_output=True, timeout=SUBPROCESS_TIMEOUT).

    Expected:
        Identical outputs for both hash seeds.

    Spec:
        compare.main and compare.program_rng docstrings; docs/architecture.md
        section 7.4; docs/evaluation.md section 4.6.
    """
    # How to write:
    #   1. outs = [subprocess.run(..., env=dict(os.environ, PYTHONHASHSEED=h), ...)
    #              for h in REPLAY_HASH_SEEDS]
    #   2. assert all(o.returncode == 0 for o in outs) and outs[0].stdout == outs[1].stdout
    #   3. lines = outs[0].stdout.decode("ascii").splitlines()
    #      assert lines[0] == f"program {seed}:{index}" and lines[-1] == "ALL CHECKS PASSED"
    #   4. source = compare.gen_source(compare.program_rng(seed, index), compare.DEFAULT_CONFIG)
    #      listing = lines[1:1 + len(source.splitlines())]
    #      assert all(row.endswith(text) for row, text in zip(listing, source.splitlines()))
    # Pitfalls:
    #   - The numbering format of the listing is not part of the contract;
    #     compare only the program text at the end of each line.
    pytest.skip("TODO(GG): test_compare.test_replay_regenerates_the_same_program")


@pytest.mark.parametrize(
    "text, expected", PARSE_REPLAY_OK, ids=[case[0] for case in PARSE_REPLAY_OK]
)
def test_parse_replay_accepts(text: str, expected: Tuple[int, int]) -> None:
    """parse_replay accepts "SEED:INDEX" with two non-negative decimal integers.

    Description:
        The type= function of "--replay".

    Checks:
        compare.parse_replay(text) == expected.

    Setup:
        PARSE_REPLAY_OK.

    Expected:
        (0, 17), (12, 0), (7, 10).

    Spec:
        compare.parse_replay docstring.
    """
    # How to write:
    #   1. assert compare.parse_replay(text) == expected
    pytest.skip("TODO(GG): test_compare.test_parse_replay_accepts")


@pytest.mark.parametrize("text", PARSE_REPLAY_BAD, ids=[ascii(t) for t in PARSE_REPLAY_BAD])
def test_parse_replay_rejects(text: str) -> None:
    """parse_replay rejects everything that is not "SEED:INDEX" in ASCII digits.

    Description:
        Bad separators, missing parts, signs, spaces, extra colons, decimals
        and non-ASCII digits are usage errors (argparse then exits with 2).

    Checks:
        compare.parse_replay(text) raises argparse.ArgumentTypeError, whose
        message is ASCII.

    Setup:
        PARSE_REPLAY_BAD.

    Expected:
        argparse.ArgumentTypeError for every case.

    Spec:
        compare.parse_replay docstring (Raises, Pitfalls); decision D12
        (ASCII output).
    """
    # How to write:
    #   1. with pytest.raises(argparse.ArgumentTypeError) as info: compare.parse_replay(text)
    #   2. assert str(info.value).isascii()
    pytest.skip("TODO(GG): test_compare.test_parse_replay_rejects")


# ---------------------------------------------------------------------------
# Tests: report formats
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "m, expected", [c[1:] for c in FORMAT_MISMATCH_CASES], ids=[c[0] for c in FORMAT_MISMATCH_CASES]
)
def test_format_mismatch(m: Mismatch, expected: str) -> None:
    """format_mismatch prints the check, the program number, the state, the source and the replay.

    Description:
        The text a failure is reported with, ready for a bug report.

    Checks:
        compare.format_mismatch(m) == expected (exact text, no trailing
        newline, ASCII).

    Setup:
        FORMAT_MISMATCH_CASES: complete, without state, without source, and
        unstamped (seed -1: no replay line).

    Expected:
        See FORMAT_MISMATCH_CASES.

    Spec:
        compare.format_mismatch docstring; docs/architecture.md section 7.4.
    """
    # How to write:
    #   1. text = compare.format_mismatch(m); assert text == expected and text.isascii()
    pytest.skip("TODO(GG): test_compare.test_format_mismatch")


@pytest.mark.parametrize(
    "s, expected", [c[1:] for c in FORMAT_SUMMARY_CASES], ids=[c[0] for c in FORMAT_SUMMARY_CASES]
)
def test_format_summary(s: Summary, expected: str) -> None:
    """format_summary prints counts, shares, coverage, the Result 3 maxima and the result.

    Description:
        The summary that docs/evaluation.md section 4.5 copies its numbers
        from.

    Checks:
        compare.format_summary(s) == expected: one decimal for seconds and
        shares, shares 0.0% for an empty run, coverage in CONSTRUCTS order,
        mismatch counts in ALL_CHECKS order (non-zero only), the final line
        "ALL CHECKS PASSED" or "CHECKS FAILED".

    Setup:
        FORMAT_SUMMARY_CASES.

    Expected:
        See FORMAT_SUMMARY_CASES.

    Spec:
        compare.format_summary docstring; docs/evaluation.md section 4.5.
    """
    # How to write:
    #   1. text = compare.format_summary(s); assert text == expected and text.isascii()
    pytest.skip("TODO(GG): test_compare.test_format_summary")


# ---------------------------------------------------------------------------
# Tests: coverage and the checks on hand-made input
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "source, expected", [c[1:] for c in COVERAGE_CASES], ids=[c[0] for c in COVERAGE_CASES]
)
def test_coverage_of(source: str, expected: FrozenSet[str]) -> None:
    """coverage_of names exactly the constructs a program contains.

    Description:
        pass is seen in the source lines (D5: no AST node); an elif is told
        apart from "else:" followed by an if by the keyword on the nested
        If's line (D6); a data condition counts as "data", a literal maybe()
        as "maybe()" (D10).

    Checks:
        compare.coverage_of(lang.parse(source)) == expected, and the result
        is a subset of CONSTRUCTS.

    Setup:
        COVERAGE_CASES.

    Expected:
        See COVERAGE_CASES.

    Spec:
        compare.coverage_of docstring; decisions D5, D6, D10.
    """
    # How to write:
    #   1. got = compare.coverage_of(lang.parse(source))
    #   2. assert got == expected and got <= frozenset(CONSTRUCTS)
    pytest.skip("TODO(GG): test_compare.test_coverage_of")


@pytest.mark.parametrize(
    "loop_rounds, n_configs, n_conts, n_mismatches",
    [c[1:] for c in BOUNDS_CASES],
    ids=[c[0] for c in BOUNDS_CASES],
)
def test_check_bounds_detects_violations(
    loop_rounds: Tuple[Tuple[int, int, int, int], ...],
    n_configs: int,
    n_conts: int,
    n_mismatches: int,
) -> None:
    """check_bounds reports each violated claim of Result 3, and only those.

    Description:
        check_bounds is tested on fabricated statistics and explorations of
        examples/table/L1.py (program_points 4, |S| 3): rounds above
        |S| + 1, more than program_points * |S| configurations, more than
        program_points continuations; only the worst loop is reported.

    Checks:
        len(compare.check_bounds(p, u, stats, exploration)) == n_mismatches;
        every mismatch has check CHECK_BOUNDS, seed and index -1, and a
        one-line ASCII detail.

    Setup:
        p = lang.parse_file(EXAMPLES_DIR / "table/L1.py"); u =
        Universe.of(p); stats = checker.CheckerStats(loop_rounds=
        list(loop_rounds)); exploration = explorer.Exploration(None,
        n_configs, n_conts, frozenset()).

    Expected:
        See BOUNDS_CASES.

    Spec:
        compare.check_bounds docstring; proposal Result 3; docs/semantics.md
        sections 8.5 and 13 (item 2).
    """
    # How to write:
    #   1. p = lang.parse_file(EXAMPLES_DIR / "table/L1.py"); u = model.Universe.of(p)
    #   2. stats = checker.CheckerStats(loop_rounds=list(loop_rounds))
    #      e = explorer.Exploration(None, n_configs, n_conts, frozenset())
    #   3. out = compare.check_bounds(p, u, stats, e); assert len(out) == n_mismatches
    #   4. for m in out: assert m.check == compare.CHECK_BOUNDS and (m.seed, m.index) == (-1, -1)
    #                    and "\n" not in m.detail and m.detail.isascii()
    pytest.skip("TODO(GG): test_compare.test_check_bounds_detects_violations")


@pytest.mark.parametrize(
    "check, error, mismatch_check, detail",
    [c[1:] for c in RUN_CHECK_CASES],
    ids=[c[0] for c in RUN_CHECK_CASES],
)
def test_run_check_turns_exceptions_into_mismatches(
    check: str, error: Exception, mismatch_check: str, detail: str
) -> None:
    """_run_check turns an exception of a check into one mismatch; results pass through.

    Description:
        A crashing check must not stop the other checks or the run:
        checker.InvariantViolation becomes a CHECK_BOUNDS mismatch, any other
        exception a CHECK_CRASH mismatch, with a one-line ASCII detail.

    Checks:
        compare._run_check(check, thunk) with a thunk that raises error
        returns [Mismatch(mismatch_check, -1, -1, "", detail, "")]; with a
        thunk that returns a list L it returns L unchanged.

    Setup:
        RUN_CHECK_CASES; a thunk "def thunk(): raise error".

    Expected:
        See RUN_CHECK_CASES; e.g. "check a: ValueError: bad value \\xe9".

    Spec:
        compare._run_check docstring; decision D12 (ASCII).
    """
    # How to write:
    #   1. def boom(): raise error
    #      assert compare._run_check(check, boom) == [
    #          Mismatch(mismatch_check, -1, -1, "", detail, "")]
    #   2. ok = [Mismatch(compare.CHECK_VERDICT, -1, -1, "", "d", "")]
    #      assert compare._run_check(check, lambda: ok) == ok
    pytest.skip("TODO(GG): test_compare.test_run_check_turns_exceptions_into_mismatches")


def test_run_check_lets_keyboard_interrupt_through() -> None:
    """_run_check does not swallow KeyboardInterrupt.

    Description:
        Ctrl+C must stop a long run; only Exception subclasses become
        mismatches.

    Checks:
        compare._run_check("a", thunk) with a thunk that raises
        KeyboardInterrupt raises KeyboardInterrupt.

    Setup:
        A thunk raising KeyboardInterrupt.

    Expected:
        KeyboardInterrupt propagates.

    Spec:
        compare._run_check docstring (Raises).
    """
    # How to write:
    #   1. def stop(): raise KeyboardInterrupt
    #   2. with pytest.raises(KeyboardInterrupt): compare._run_check("a", stop)
    pytest.skip("TODO(GG): test_compare.test_run_check_lets_keyboard_interrupt_through")


@pytest.mark.parametrize(
    "source, line, category",
    [c[1:] for c in CHECK_SOURCE_PARSE_CASES],
    ids=[c[0] for c in CHECK_SOURCE_PARSE_CASES],
)
def test_check_source_reports_a_rejected_text(source: str, line: int, category: str) -> None:
    """check_source reports a text that lang.parse rejects as one CHECK_PARSE mismatch.

    Description:
        For a generated text a rejection is a generator bug; it is reported,
        stamped with seed, index and source, instead of crashing the run.

    Checks:
        compare.check_source(source, 4, 2, DEFAULT_CONFIG) returns exactly
        one Mismatch m with m.check == compare.CHECK_PARSE, (m.seed, m.index)
        == (4, 2), m.state == "", m.source == source and
        m.detail.startswith(f"line {line}: {category}").

    Setup:
        CHECK_SOURCE_PARSE_CASES.

    Expected:
        One mismatch per case.

    Spec:
        compare.check_source docstring; docs/semantics.md section 11.
    """
    # How to write:
    #   1. out = compare.check_source(source, 4, 2, compare.DEFAULT_CONFIG); assert len(out) == 1
    #   2. m = out[0]; assert m.check == compare.CHECK_PARSE and (m.seed, m.index) == (4, 2)
    #   3. assert m.state == "" and m.source == source
    #      and m.detail.startswith(f"line {line}: {category}")
    pytest.skip("TODO(GG): test_compare.test_check_source_reports_a_rejected_text")


def test_check_verdict_reports_a_disagreement(monkeypatch: pytest.MonkeyPatch) -> None:
    """check_verdict and check_program report a (simulated) checker bug at s0.

    Description:
        With checker.is_safe patched to return the opposite verdict, check
        (a) must report the disagreement with the documented detail, and
        check_program must stamp seed, index and source into it. Checks (b),
        (c) and the bounds use checker.Checker directly and stay silent.

    Checks:
        check_verdict(p, u) == [Mismatch(CHECK_VERDICT, -1, -1, "t=idle",
        DISAGREEMENT_DETAIL, "")]; check_program(p, source, 5, 7,
        DEFAULT_CONFIG) == [Mismatch(CHECK_VERDICT, 5, 7, "t=idle",
        DISAGREEMENT_DETAIL, source)].

    Setup:
        source = the text of examples/table/B.py; p = lang.parse(source); u =
        Universe.of(p); monkeypatch.setattr(checker, "is_safe",
        lambda p, u=None, real=checker.is_safe: not real(p, u)).

    Expected:
        One mismatch, "checker SAFE, explorer UNSAFE (rule 1), run 1, 2".

    Spec:
        compare.check_verdict and compare.check_program docstrings; proposal
        Result 2.
    """
    # How to write:
    #   1. path = EXAMPLES_DIR / f"{DISAGREEMENT_EXAMPLE}.py"
    #      source = path.read_text(encoding="utf-8-sig"); p = lang.parse(source)
    #      u = model.Universe.of(p)
    #   2. real = checker.is_safe
    #      monkeypatch.setattr(checker, "is_safe", lambda p, u=None: not real(p, u))
    #   3. assert compare.check_verdict(p, u) == [
    #          Mismatch(compare.CHECK_VERDICT, -1, -1, "t=idle", DISAGREEMENT_DETAIL, "")]
    #   4. assert compare.check_program(p, source, 5, 7, compare.DEFAULT_CONFIG) == [
    #          Mismatch(compare.CHECK_VERDICT, 5, 7, "t=idle", DISAGREEMENT_DETAIL, source)]
    # Pitfalls:
    #   - compare calls checker.is_safe as a module attribute, so patching the
    #     attribute of cereal.checker reaches it.
    pytest.skip("TODO(GG): test_compare.test_check_verdict_reports_a_disagreement")


@pytest.mark.parametrize("name", ALL_EXAMPLES)
def test_all_checks_pass_on_every_example(name: str) -> None:
    """Every check, the P2 checks included, passes on every example program.

    Description:
        The 32 examples exercise corner cases the generator rarely makes
        (two adjacent tests on two flying tokens, data conditions twice,
        endless loops); checks (a), (b), (c), the bounds, replay and
        invariant must all pass on them.

    Checks:
        compare.check_source(source, 0, i, DEFAULT_CONFIG, extra=True) == []
        where i is the example's position in ALL_EXAMPLES.

    Setup:
        source = (EXAMPLES_DIR / f"{name}.py").read_text(encoding="utf-8-sig").

    Expected:
        [] for every example.

    Spec:
        proposal Results 1, 2 and 3; docs/semantics.md section 9.7;
        docs/architecture.md section 7.4 (P2 extras (d) and (e)).
    """
    # How to write:
    #   1. source = (EXAMPLES_DIR / f"{name}.py").read_text(encoding="utf-8-sig")
    #   2. out = compare.check_source(source, 0, ALL_EXAMPLES.index(name),
    #                                 compare.DEFAULT_CONFIG, extra=True)
    #   3. assert out == [], "\n".join(compare.format_mismatch(m) for m in out)
    # Pitfalls:
    #   - Read with "utf-8-sig" (a BOM breaks ast.parse); the "# Why:" comments
    #     after the programs are harmless.
    pytest.skip("TODO(GG): test_compare.test_all_checks_pass_on_every_example")


def test_default_config_satisfies_its_invariant() -> None:
    """DEFAULT_CONFIG equals GenConfig() and satisfies GenConfig's representation invariant.

    Description:
        Disjoint, duplicate-free, non-reserved pools that avoid the names of
        the data conditions; sane sizes and probabilities.

    Checks:
        DEFAULT_CONFIG == GenConfig(); tokens and buffers non-empty,
        duplicate-free and disjoint; no name in lang.RESERVED_NAMES or
        DATA_NAMES; every name an identifier; max_depth >= 0, max_block >= 1,
        max_top >= 1; every p_* in [0, 1]; p_if + p_while <= 1;
        n_random_q >= 0.

    Setup:
        compare.DEFAULT_CONFIG.

    Expected:
        All hold.

    Spec:
        compare.GenConfig docstring (Representation invariant); decision D11.
    """
    # How to write:
    #   1. c = compare.DEFAULT_CONFIG; assert c == compare.GenConfig()
    #   2. names = c.tokens + c.buffers; assert len(set(names)) == len(names) and c.tokens
    #      and c.buffers; assert all(n.isidentifier() for n in names)
    #   3. assert not set(names) & (lang.RESERVED_NAMES | DATA_NAMES)
    #   4. assert c.max_depth >= 0 and c.max_block >= 1 and c.max_top >= 1 and c.n_random_q >= 0
    #   5. for v in (c.p_guard, c.p_if, c.p_while, c.p_data_cond): assert 0.0 <= v <= 1.0
    #      assert c.p_if + c.p_while <= 1.0
    pytest.skip("TODO(GG): test_compare.test_default_config_satisfies_its_invariant")


# ---------------------------------------------------------------------------
# Tests: the command line
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("argv", MAIN_USAGE_ERRORS, ids=[" ".join(a) for a in MAIN_USAGE_ERRORS])
def test_main_usage_errors(argv: Tuple[str, ...], capsys: pytest.CaptureFixture[str]) -> None:
    """main() returns EXIT_USAGE (2) for a bad command line instead of raising.

    Description:
        argparse's SystemExit is caught and turned into the returned code.

    Checks:
        compare.main(list(argv)) == compare.EXIT_USAGE; nothing written is
        non-ASCII.

    Setup:
        MAIN_USAGE_ERRORS; capsys captures the usage message.

    Expected:
        2 for every case.

    Spec:
        compare.main and compare.build_arg_parser docstrings
        (allow_abbrev=False).
    """
    # How to write:
    #   1. assert compare.main(list(argv)) == compare.EXIT_USAGE
    #   2. out, err = capsys.readouterr(); assert (out + err).isascii()
    pytest.skip("TODO(GG): test_compare.test_main_usage_errors")


def test_main_small_run_passes(capsys: pytest.CaptureFixture[str]) -> None:
    """A small run of the command line passes and prints the summary.

    Description:
        "python -m cereal.compare --n 20 --seed 0" in process.

    Checks:
        compare.main(list(MAIN_SMALL_ARGS)) == compare.EXIT_OK; stdout starts
        with "programs: 20, " and its last line is "ALL CHECKS PASSED"; all
        output is ASCII.

    Setup:
        MAIN_SMALL_ARGS; capsys.

    Expected:
        Exit code 0.

    Spec:
        compare.main and compare.format_summary docstrings.
    """
    # How to write:
    #   1. assert compare.main(list(MAIN_SMALL_ARGS)) == compare.EXIT_OK
    #   2. out, err = capsys.readouterr()
    #      assert out.startswith("programs: 20, ") and out.splitlines()[-1] == "ALL CHECKS PASSED"
    #      assert (out + err).isascii()
    pytest.skip("TODO(GG): test_compare.test_main_small_run_passes")


# ---------------------------------------------------------------------------
# Tests: P2 extras
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("name", ALL_EXAMPLES)
def test_shortest_error_distance_matches_goldens(name: str) -> None:
    """(P2) The independent BFS distance equals the length of the golden run.

    Description:
        _shortest_error_distance does not use explorer.successors; on every
        example it must give the number of labels of the golden run (NIC
        steps included, D1), or None for a SAFE example.

    Checks:
        For a golden "UNSAFE (rule N), run L1, ..., Lk":
        _shortest_error_distance(p, u, u.sigma0()) == k; for "SAFE": None.

    Setup:
        p = lang.parse_file(EXAMPLES_DIR / f"{name}.py"); u = Universe.of(p);
        the golden from EXAMPLES_DIR / f"{name}.expected" ("utf-8-sig").

    Expected:
        E.g. 5 for table/W, 8 for extra/nic_order, None for table/D.

    Spec:
        compare._shortest_error_distance docstring; decisions D1, D4, D7.
    """
    # How to write:
    #   1. line = (EXAMPLES_DIR / f"{name}.expected").read_text(encoding="utf-8-sig").strip()
    #   2. want = None if line == "SAFE" else len(line.split(", run ", 1)[1].split(", "))
    #   3. assert compare._shortest_error_distance(p, u, u.sigma0()) == want
    pytest.skip("TODO(GG): test_compare.test_shortest_error_distance_matches_goldens")


@pytest.mark.parametrize(
    "name, run, reason_part", [c[1:] for c in REPLAY_BAD_RUNS], ids=[c[0] for c in REPLAY_BAD_RUNS]
)
def test_replay_rejects_wrong_runs(name: str, run: ErrorRun, reason_part: str) -> None:
    """(P2) _replay_run rejects runs that are not error runs, e.g. the proposal's run of W.

    Description:
        _replay_run replays a run with model.py alone. The proposal printed
        "run 1, 2, 3, 4" for W, but wait(t) on line 3 is blocked until
        "NIC t" (correction 1): that is not a run at all. Wrong lines, NIC
        steps on idle tokens or after the end, the wrong rule and runs that
        stop too early are rejected too.

    Checks:
        reason = compare._replay_run(p, u, run) is a one-line ASCII string
        (not None) containing reason_part; the golden run of the example
        (explore(p, u).error) replays with None.

    Setup:
        REPLAY_BAD_RUNS; p = lang.parse_file(EXAMPLES_DIR / f"{name}.py");
        u = Universe.of(p).

    Expected:
        E.g. a reason containing "step 3" for the proposal's W run.

    Spec:
        compare._replay_run docstring; docs/semantics.md sections 9.3 and 13
        (item 1); decisions D1, D4, D7.
    """
    # How to write:
    #   1. reason = compare._replay_run(p, u, run)
    #   2. assert reason is not None and reason_part in reason
    #      and "\n" not in reason and reason.isascii()
    #   3. good = explorer.explore(p, u).error
    #      if good is not None: assert compare._replay_run(p, u, good) is None
    pytest.skip("TODO(GG): test_compare.test_replay_rejects_wrong_runs")


def test_extra_run_has_no_mismatches() -> None:
    """(P2) With --extra, the replay and invariant checks also pass on random programs.

    Description:
        compare.run(EXTRA_N, AGREEMENT_SEED, extra=True): checks (a), (b),
        (c), the bounds, (d) replay and shortest length, and (e) the
        invariant of the Result 2 proof.

    Checks:
        The summary has no mismatch.

    Setup:
        EXTRA_N programs of seed AGREEMENT_SEED.

    Expected:
        No mismatch.

    Spec:
        compare.check_replay and compare.check_invariant docstrings;
        docs/semantics.md section 9.7; docs/architecture.md section 7.4.
    """
    # How to write:
    #   1. s = compare.run(EXTRA_N, AGREEMENT_SEED, compare.DEFAULT_CONFIG, extra=True)
    #   2. shown = "\n".join(compare.format_mismatch(m) for m in s.mismatches[:3])
    #      assert s.mismatches == [], shown
    # Pitfalls:
    #   - Keep EXTRA_N small: check (e) explores from every reachable
    #     configuration; time this test together with the agreement run.
    pytest.skip("TODO(GG): test_compare.test_extra_run_has_no_mismatches")


def test_shrink_candidates_example() -> None:
    """(P2) _shrink_candidates gives the variants of its docstring, in that order.

    Description:
        Delete a statement (an if with all branches), replace an if by one
        branch or a while by its body, replace a condition by maybe();
        an emptied block gets "pass"; no duplicates, never the source itself.

    Checks:
        compare._shrink_candidates(SHRINK_CANDIDATES_SOURCE) ==
        list(SHRINK_CANDIDATES_EXPECTED).

    Setup:
        SHRINK_CANDIDATES_SOURCE.

    Expected:
        The seven variants of SHRINK_CANDIDATES_EXPECTED.

    Spec:
        compare._shrink_candidates docstring (Example).
    """
    # How to write:
    #   1. assert compare._shrink_candidates(SHRINK_CANDIDATES_SOURCE) == list(
    #          SHRINK_CANDIDATES_EXPECTED)
    pytest.skip("TODO(GG): test_compare.test_shrink_candidates_example")


@pytest.mark.parametrize(
    "source, fails, expected", [c[1:] for c in SHRINK_CASES], ids=[c[0] for c in SHRINK_CASES]
)
def test_shrink_finds_a_minimal_program(
    source: str, fails: Callable[[str], bool], expected: str
) -> None:
    """(P2) shrink reduces a failing program to a 1-minimal one.

    Description:
        Greedy delta debugging with the candidates of _shrink_candidates.

    Checks:
        result = compare.shrink(source, fails) == expected; fails(result) is
        True; no candidate of the result fails.

    Setup:
        SHRINK_CASES (predicates on the text only, so no tool is needed).

    Expected:
        "x = 1\\n" in both cases.

    Spec:
        compare.shrink docstring.
    """
    # How to write:
    #   1. result = compare.shrink(source, fails); assert result == expected and fails(result)
    #   2. assert not any(fails(c) for c in compare._shrink_candidates(result))
    pytest.skip("TODO(GG): test_compare.test_shrink_finds_a_minimal_program")


def test_save_failures_writes_replayable_files(tmp_path: Path) -> None:
    """(P2) save_failures writes one file per failing program, LF line endings, ASCII.

    Description:
        Each file holds the program and one "# compare: ..." comment per
        mismatch; comments after the program do not change its line
        numbers, so the file can be given to the CLI or kept as an example.
        A mismatch without source (generator crash) gives no file.

    Checks:
        paths = save_failures(SAVE_MISMATCHES, tmp_path / "failures") lists
        the files of SAVE_EXPECTED in order; each file's bytes equal the
        expected content encoded as ASCII (no "\\r"); lang.parse_file(path)
        gives the same Program body as lang.parse(source).

    Setup:
        SAVE_MISMATCHES; a temporary directory (created by save_failures).

    Expected:
        seed0_index17.py and seed1_index3.py with the contents of
        SAVE_EXPECTED.

    Spec:
        compare.save_failures docstring; docs/architecture.md section 8
        (LF, no BOM).
    """
    # How to write:
    #   1. target = tmp_path / "failures"
    #      paths = compare.save_failures(list(SAVE_MISMATCHES), target)
    #   2. assert [p.name for p in paths] == [name for name, _ in SAVE_EXPECTED]
    #   3. for path, (_name, content) in zip(paths, SAVE_EXPECTED):
    #          assert path.read_bytes() == content.encode("ascii")
    #   4. assert lang.parse_file(paths[0]).body == lang.parse("t = send(x)\nx = 1\n").body
    pytest.skip("TODO(GG): test_compare.test_save_failures_writes_replayable_files")
