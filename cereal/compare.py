"""compare.py -- random programs on which the checker and the explorer must agree (Figure 1).

Role:
    The "compare.py: the two must agree" box of Figure 1. It generates random
    programs as SOURCE TEXT (then parsed with lang.parse, so line numbers are
    real and the parser is exercised too), runs both tools on each program
    with ONE shared Universe, and reports every disagreement:
      (a)    s0 in wp(P, S) iff the explorer finds no error from s0
             (Result 2 as stated);
      (b)    the same for every start state s in S (Result 1 with Q = S);
      (c)    for random postconditions Q: s in wp(P, Q) iff no error is
             reachable from s and every final state of a full exploration
             from s is in Q (Result 1 in full, for the atomic conditions of
             decision D4);
      bounds |S| = (1 + 2|B|) ** |T|, loop rounds <= |S| + 1, configurations
             <= program_points * |S| (Result 3);
      P2     (--extra) the printed run replays through model.py and is as
             short as an independently computed shortest error distance; and
             the invariant of the Result 2 proof holds on every reachable
             configuration; failing programs can be shrunk (delta debugging).
    It also counts verdicts, construct coverage and the Result 3 maxima for
    docs/evaluation.md.

    What compare.py can NOT see (docs/architecture.md section 3.4). Both
    tools share model.py and the conventions of docs/semantics.md, so
    agreement proves nothing about:
      1. bugs in the shared model.py functions: a wrong cell of Table 3 in
         action_step, test_values or nic_steps fools both tools at once;
      2. shared misreadings of where the NIC may act (D4) or of pass (D5),
         e.g. both tools skipping the NIC point before tests, or both taking
         NIC steps after the end;
      3. explorer bugs that only change WHICH shortest run is printed
         (successor order, a parent overwritten after its first discovery,
         NIC steps ordered by first appearance instead of by token name):
         verdicts, final states and run lengths stay the same (in the
         prototype three such mutants passed every check with 0 failures
         while changing 23, 89 and 33 of 3000 printed outputs).
    These are guarded by tests/test_model.py (Table 3 cell by cell), the
    hand-written goldens (done_idle, wait_idle, poll_then_reuse,
    nic_before_test, double_nic, or_condition, hidden_branch, nic_order,
    two_nic_steps, tie_rule) and the exhaustive tie-break check of
    tests/test_explorer.py. Conversely, model.nic_closure and
    Universe.all_states are used by the checker only, so their bugs DO
    show up here (a one-step closure is rare in random programs, though:
    golden double_nic is its real guard).

Depends on:
    cereal.lang, cereal.model, cereal.checker, cereal.explorer; Python
    standard library only (argparse, dataclasses, pathlib, random, time,
    typing).

Must not import:
    cereal.cli (cli and compare are both layer L3 and never import each
    other; tests/test_style.py enforces the import graph).

Public API:
    - GenConfig, DEFAULT_CONFIG: knobs of the random program generator.
    - Mismatch: one failed check on one program (replayable by seed:index).
    - Summary: the result of a run (counts, coverage, maxima, mismatches).
    - CHECK_* and ALL_CHECKS: the names of the checks.
    - program_rng(seed, index) -> random.Random: the generator of program
      index of seed.
    - gen_source(rng, cfg) -> str: one random program as source text.
    - coverage_of(p) -> frozenset[str]: the constructs a program contains.
    - check_verdict(p, u), check_all_starts(p, u),
      check_postconditions(p, u, rng, n_q), check_bounds(p, u, stats,
      exploration) -> list[Mismatch]: checks (a), (b), (c) and Result 3.
    - check_program(p, source, seed, index, cfg) -> list[Mismatch]: all four.
    - check_source(source, seed, index, cfg, *, extra) -> list[Mismatch]:
      parse, then all checks (P2 checks with extra).
    - check_replay(p, u), check_invariant(p, u) -> list[Mismatch]: P2.
    - shrink(source, fails) -> str: greedy delta debugging (P2).
    - run(n, seed, cfg, *, extra) -> Summary; format_summary(s) -> str;
      format_mismatch(m) -> str.
    - parse_replay(text), save_failures(mismatches, directory),
      build_arg_parser(), main(argv) -> int: the command line
      "python -m cereal.compare [--n N] [--seed S] [--replay SEED:INDEX]
      [--extra] [--shrink] [--save DIR]".

Spec:
    proposal Results 1, 2 and 3, Section 3 ("Evaluation"); docs/semantics.md
    sections 2 and 3 (the generated language), 5 to 9 (the semantics both
    tools implement), 8 (bounds); decisions D1, D2, D4, D5, D6, D7, D9, D10,
    D11; docs/architecture.md sections 3.4 (blind spots), 6 and 7.4 (the
    checks, the generator, the summary and the P2 extras).
"""

from __future__ import annotations

import argparse
import random
import time  # noqa: F401  (used by run)
from dataclasses import dataclass, replace  # noqa: F401  (replace is used by the implementation)
from pathlib import Path
from typing import Callable, Dict, FrozenSet, List, Optional, Sequence, Tuple

from cereal import checker, explorer, lang, model  # noqa: F401  (called by the implementation)
from cereal.checker import CheckerStats
from cereal.explorer import ErrorRun, Exploration
from cereal.lang import Program
from cereal.model import State, Universe

__all__ = [
    "CHECK_VERDICT",
    "CHECK_ALL_STARTS",
    "CHECK_POST",
    "CHECK_BOUNDS",
    "CHECK_PARSE",
    "CHECK_CRASH",
    "CHECK_REPLAY",
    "CHECK_INVARIANT",
    "ALL_CHECKS",
    "SEED_STRIDE",
    "DATA_CONDITIONS",
    "CONSTRUCTS",
    "GenConfig",
    "DEFAULT_CONFIG",
    "Mismatch",
    "Summary",
    "program_rng",
    "gen_source",
    "coverage_of",
    "check_verdict",
    "check_all_starts",
    "check_postconditions",
    "check_bounds",
    "check_program",
    "check_source",
    "check_replay",
    "check_invariant",
    "shrink",
    "run",
    "format_summary",
    "format_mismatch",
    "parse_replay",
    "save_failures",
    "build_arg_parser",
    "main",
]

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Names of the checks, as stored in Mismatch.check.
CHECK_VERDICT = "a"  # (a) s0 in wp(P, S) iff no error from s0 (Result 2)
CHECK_ALL_STARTS = "b"  # (b) the same for every start state (Result 1 with Q = S)
CHECK_POST = "c"  # (c) random Q: wp(P, Q) vs errors and final states (Result 1)
CHECK_BOUNDS = "bounds"  # Result 3: |S| formula, loop rounds, configurations
CHECK_PARSE = "parse"  # the generator produced a program that lang.parse rejects
CHECK_CRASH = "crash"  # a tool or the generator raised an unexpected exception
CHECK_REPLAY = "replay"  # P2: the printed run replays and is shortest
CHECK_INVARIANT = "invariant"  # P2: the invariant of the Result 2 proof

#: Every check name, in report order.
ALL_CHECKS: Tuple[str, ...] = (
    CHECK_VERDICT,
    CHECK_ALL_STARTS,
    CHECK_POST,
    CHECK_BOUNDS,
    CHECK_PARSE,
    CHECK_CRASH,
    CHECK_REPLAY,
    CHECK_INVARIANT,
)

#: Program index i of seed s is generated by random.Random(s * SEED_STRIDE + i).
SEED_STRIDE = 1000003

#: Conditions outside the grammar; lang reads each one as maybe() and adds a
#: note (D10). Their names are only read, so they are never classified as
#: tokens or buffers (D11).
DATA_CONDITIONS: Tuple[str, ...] = ("i < n", "flag", "len(q) > 0")

#: Right-hand sides of generated writes; the value is ignored (example H
#: writes x = x). "{buf}" stands for the written buffer itself.
WRITE_VALUES: Tuple[str, ...] = ("1", "0", "None", "{buf}")

#: Relative weights of the simple statements (used when the generator does
#: not pick an if or a while). Sends outweigh waits so that, together with
#: the guards of GenConfig.p_guard, roughly half of the programs are SAFE.
ACTION_WEIGHTS: Tuple[Tuple[str, float], ...] = (
    ("write", 3.0),
    ("send", 4.0),
    ("wait", 1.0),
    ("pass", 0.5),
)

#: Relative weights of the condition shapes of _gen_cond.
COND_WEIGHTS: Tuple[Tuple[str, float], ...] = (
    ("True", 1.0),
    ("False", 0.6),
    ("maybe", 2.0),
    ("done", 4.0),
    ("not", 2.0),
    ("and", 1.2),
    ("or", 1.2),
)

#: Relative weights of the loop-condition shapes of _gen_loop_cond.
LOOP_COND_WEIGHTS: Tuple[Tuple[str, float], ...] = (
    ("not done", 3.0),
    ("maybe", 4.0),
    ("True", 1.0),
    ("done", 1.0),
    ("any", 1.0),
)

#: Probability that a generated if gets one or two elif branches.
P_ELIF = 0.25
#: Probability that a generated if gets an else branch.
P_ELSE = 0.5
#: Maximum nesting of not/and/or inside one generated condition.
MAX_COND_DEPTH = 2

#: Densities of the random postconditions Q of check (c), used in turn.
Q_DENSITIES: Tuple[float, ...] = (0.25, 0.5, 0.75, 0.9)

#: Constructs counted in Summary.coverage, in report order (see coverage_of).
CONSTRUCTS: Tuple[str, ...] = (
    "write",
    "send",
    "wait",
    "pass",
    "if",
    "else",
    "elif",
    "if-no-else",
    "while",
    "while-true",
    "True",
    "False",
    "done",
    "maybe()",
    "data",
    "not",
    "and",
    "or",
)

#: Number of failing programs that main() prints in full.
MAX_SHOWN = 5

# Exit codes of main() (compare.py is a test driver, not the CLI of D13).
EXIT_OK = 0  # every check passed
EXIT_MISMATCH = 1  # at least one mismatch
EXIT_USAGE = 2  # bad command line (argparse)


# ---------------------------------------------------------------------------
# Data types
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GenConfig:
    """Knobs of the random program generator.

    Description:
        Bounds the size and shape of generated programs and the mix of
        constructs. The defaults give programs with 1-2 tokens and 1-2
        buffers (|S| <= 25), nesting depth <= 3, about 20 lines on average,
        and every construct of the language, with roughly half of the
        programs SAFE (a throwaway implementation of the hints of this
        module gave 56% to 58% SAFE on seeds 0, 1 and 2, 2000 programs
        each, and covered every construct in at least 17% of the programs).

    Attributes:
        tokens (tuple[str, ...]): pool of token names; each program uses the
            first k of them, k uniform in 1..len(tokens).
        buffers (tuple[str, ...]): pool of buffer names; each program uses
            the first m of them, m uniform in 1..len(buffers).
        max_depth (int): maximum nesting of if/while statements (the
            polling guard "while not done(t): pass" after a send may add one
            more level; its body is only pass).
        max_block (int): maximum number of statements in a nested block; the
            number is drawn with halving weights (for 4: weights 8, 4, 2, 1
            for 1, 2, 3, 4 statements), which keeps programs small.
        max_top (int): maximum number of top-level statements (the number is
            uniform in 1..max_top).
        p_guard (float): probability that a send is followed by a guard for
            its token ("wait(t)" or the loop "while not done(t): pass").
        p_if (float): probability that a statement (below max_depth) is an
            if.
        p_while (float): probability that a statement (below max_depth) is
            a while.
        p_data_cond (float): probability that a condition or sub-condition
            is a data condition from DATA_CONDITIONS (read as maybe(), D10).
        n_random_q (int): number of random postconditions Q per program in
            check (c).

    Representation invariant:
        tokens and buffers are non-empty, duplicate-free and disjoint; every
        name is a valid identifier, not in lang.RESERVED_NAMES, and not used
        by DATA_CONDITIONS (i, n, flag, len, q); max_depth >= 0;
        max_block >= 1; max_top >= 1; every p_* is in [0, 1];
        p_if + p_while <= 1; n_random_q >= 0.

    Abstraction function:
        GenConfig(...) represents the probability distribution over programs
        that gen_source draws from.

    Mutability:
        Immutable (frozen dataclass); per-program variants are made with
        dataclasses.replace.
    """

    tokens: Tuple[str, ...] = ("t", "u")
    buffers: Tuple[str, ...] = ("x", "y")
    max_depth: int = 3
    max_block: int = 4
    max_top: int = 5
    p_guard: float = 0.5
    p_if: float = 0.25
    p_while: float = 0.2
    p_data_cond: float = 0.1
    n_random_q: int = 4


#: The configuration used by main() and the default of run(). A module-level
#: instance instead of a call in the default argument (GenConfig is frozen,
#: so sharing it is safe; ruff's B008 forbids calls in defaults).
DEFAULT_CONFIG: GenConfig = GenConfig()


@dataclass(frozen=True)
class Mismatch:
    """One failed check on one generated program.

    Description:
        Everything needed to understand and replay a failure: which check
        failed, on which program (seed:index, plus its source), at which
        start state, and why.

    Attributes:
        check (str): one of ALL_CHECKS.
        seed (int): the seed of the run (-1 while a check function has not
            been told; check_program fills it in).
        index (int): the index of the program in its run (-1 likewise).
        state (str): the start state where the tools disagree, formatted
            with Universe.fmt_state; "" when not state-specific.
        detail (str): one ASCII line saying what each side answered.
        source (str): the program text ("" while unknown, or when the
            generator itself crashed).

    Representation invariant:
        check in ALL_CHECKS; detail contains no newline; seed and index are
        both -1 or both >= 0.

    Abstraction function:
        Mismatch(c, s, i, st, d, src) represents "check c fails on program
        src (program i of seed s) at state st, because d".

    Mutability:
        Immutable (frozen dataclass); use dataclasses.replace to fill in
        seed, index and source.
    """

    check: str
    seed: int
    index: int
    state: str
    detail: str
    source: str


@dataclass
class Summary:
    """The result of checking many random programs (run).

    Description:
        Counts for docs/evaluation.md and the list of every mismatch.

    Attributes:
        n (int): number of programs generated.
        safe (int): programs the explorer found SAFE from s0.
        rule1 (int): programs UNSAFE because of rule 1.
        rule2 (int): programs UNSAFE because of rule 2.
        coverage (dict[str, int]): for every key of CONSTRUCTS, the number of
            programs that contain the construct (0 counts are kept, they show
            coverage holes).
        max_states (int): largest |S| over all programs.
        max_configs (int): largest number of configurations of a full
            exploration from s0.
        max_rounds (int): largest number of rounds of one loop fixpoint while
            computing wp(P, S).
        mismatches (list[Mismatch]): every mismatch, in program order.
        seconds (float): wall-clock time of the run.

    Representation invariant:
        All counts are >= 0; safe + rule1 + rule2 <= n (programs that did not
        parse or crashed are in no verdict class); the keys of coverage are
        exactly CONSTRUCTS.

    Abstraction function:
        Summary(...) represents the outcome of run(n, seed, cfg): "all checks
        passed" iff mismatches == [].

    Mutability:
        Mutable dataclass; run() builds it once and nobody changes it later.
    """

    n: int
    safe: int
    rule1: int
    rule2: int
    coverage: Dict[str, int]
    max_states: int
    max_configs: int
    max_rounds: int
    mismatches: List[Mismatch]
    seconds: float


# ---------------------------------------------------------------------------
# The random program generator
# ---------------------------------------------------------------------------


def program_rng(seed: int, index: int) -> random.Random:
    """Return the random generator of program index of a seed.

    Description:
        Every program has its own generator, Random(seed * SEED_STRIDE +
        index), so any program can be regenerated alone ("--replay
        SEED:INDEX") and program i does not depend on programs 0..i-1.

    Input:
        seed (int): the seed of the run, >= 0.
        index (int): the index of the program, >= 0.

    Output:
        random.Random: a new generator in its initial state.

    Requires:
        seed >= 0 and 0 <= index < SEED_STRIDE (so that different
        (seed, index) pairs give different seeds).

    Modifies:
        Nothing.

    Effects:
        program_rng(s, i).random() is the same number in every process and
        on every OS.

    Raises:
        None.

    Example:
        gen_source(program_rng(0, 17), DEFAULT_CONFIG) is the program printed
        for "0:17".

    Spec:
        docs/architecture.md section 7.4 (generator: one Random per program,
        --replay SEED:I).
    """
    # How to implement:
    #   1. return random.Random(seed * SEED_STRIDE + index)
    # Pitfalls:
    #   - Never use the module-level random functions in the generator: one
    #     shared stream would make program i depend on every earlier program.
    raise NotImplementedError("TODO(GG): compare.program_rng")


def gen_source(rng: random.Random, cfg: GenConfig) -> str:
    """Generate one random program as source text.

    Description:
        A program of the language of docs/semantics.md section 2 that uses
        the first k tokens and the first m buffers of the pools (k and m
        uniform) and 1..cfg.max_top top-level statements, built from every
        construct: writes (with different ignored values), sends (often
        followed by a guard), waits, pass, if with and without else, elif
        chains, while loops (polling loops, maybe() loops, while True), and
        conditions with True, False, done, maybe(), not, and, or and data
        conditions. Each token occurs at most once per condition, every line
        holds at most one program point (D9), and send/wait never occur
        inside an expression (D10), so lang.parse accepts every generated
        program.

    Input:
        rng (random.Random): the program's generator (see program_rng).
        cfg (GenConfig): the generator knobs.

    Output:
        str: the source; lines joined with "\\n" and ending with "\\n"; four
        spaces per indentation level; no comments and no blank lines; line 1
        holds the first statement.

    Requires:
        cfg satisfies the representation invariant of GenConfig.

    Modifies:
        rng (advances its state).

    Effects:
        Deterministic: the same rng state and cfg give the same text.
        lang.parse(result) succeeds; a failure is a generator bug and is
        reported as a CHECK_PARSE mismatch.

    Raises:
        None.

    Example:
        A possible result: "t = send(x)\\nif done(t):\\n    x = 1\\n".

    Spec:
        docs/semantics.md sections 2, 3 and 11; decisions D5, D6, D9, D10,
        D11; docs/architecture.md section 7.4 (generator).
    """
    # How to implement:
    #   1. k = rng.randint(1, len(cfg.tokens)); m = rng.randint(1, len(cfg.buffers)).
    #   2. pcfg = replace(cfg, tokens=cfg.tokens[:k], buffers=cfg.buffers[:m])
    #      (dataclasses.replace; the helpers then draw names from pcfg only).
    #   3. lines = []
    #      for _ in range(rng.randint(1, cfg.max_top)):
    #          lines += _gen_stmt(rng, pcfg, 0, "")
    #   4. return "\n".join(lines) + "\n".
    # Pitfalls:
    #   - Draw every random number from rng, and pick from tuples or lists,
    #     never from sets: --replay must regenerate exactly the same program
    #     in a new process, and str hashing differs between processes.
    #   - The SAFE fraction checked by tests/test_compare.py must lie between
    #     30% and 70%; agreement on programs that are almost all UNSAFE (or
    #     all SAFE) would prove little. Smaller programs are SAFE more often.
    #     If the fraction drifts, tune ACTION_WEIGHTS (sends make programs
    #     UNSAFE, waits make them SAFE), not the GenConfig defaults, and
    #     record the measured fractions in docs/evaluation.md.
    #   - Keep programs small: the cost of checks (b) and (c) grows with the
    #     program size times |S|. Uniform block sizes (randint(1, max_block))
    #     doubled the average program length (about 40 lines instead of 20)
    #     and roughly tripled the run time in a throwaway implementation of
    #     these hints.
    #   - Changing the generator changes every program of every seed; quote
    #     seeds in docs/evaluation.md together with the commit.
    raise NotImplementedError("TODO(GG): compare.gen_source")


def _gen_block(rng: random.Random, cfg: GenConfig, depth: int, indent: str) -> List[str]:
    """Generate a non-empty block of statements.

    Description:
        k statements at one nesting level, each generated by _gen_stmt
        (compound statements and guards add further lines), where k in
        1..cfg.max_block is drawn with halving weights: k has weight
        2 ** (cfg.max_block - k), i.e. 8, 4, 2, 1 for max_block = 4, so a
        block of one statement is twice as likely as a block of two.

    Input:
        rng (random.Random): the program's generator.
        cfg (GenConfig): the per-program configuration (its token and buffer
            pools are the names this program may use).
        depth (int): number of enclosing if/while statements.
        indent (str): the indentation prefix of the block's own lines.

    Output:
        list[str]: the source lines of the block (at least one).

    Requires:
        0 <= depth <= cfg.max_depth; indent == "    " * depth.

    Modifies:
        rng.

    Effects:
        Every returned line starts with indent.

    Raises:
        None.

    Spec:
        docs/semantics.md section 2.
    """
    # How to implement:
    #   1. sizes = list(range(1, cfg.max_block + 1))
    #      weights = [2 ** (cfg.max_block - k) for k in sizes]
    #      k = rng.choices(sizes, weights)[0]
    #   2. lines = []
    #      for _ in range(k):
    #          lines += _gen_stmt(rng, cfg, depth, indent)
    #   3. return lines.
    # Pitfalls:
    #   - A Python block can never be empty; at least one statement (pass
    #     counts) is always generated.
    #   - Do not switch to rng.randint(1, cfg.max_block): it changes every
    #     program, doubles the average size and triples the run time (see
    #     gen_source).
    raise NotImplementedError("TODO(GG): compare._gen_block")


def _gen_stmt(rng: random.Random, cfg: GenConfig, depth: int, indent: str) -> List[str]:
    """Generate one statement, possibly compound, possibly followed by a guard.

    Description:
        Picks the kind of statement: below cfg.max_depth an "if" with
        probability cfg.p_if or a "while" with probability cfg.p_while;
        otherwise a simple statement weighted by ACTION_WEIGHTS (write, send,
        wait, pass).
          - write: "x = <value>" with a value from WRITE_VALUES.
          - send: "t = send(x)", followed with probability cfg.p_guard by a
            guard for t on its own line(s): "wait(t)" or the polling loop
            "while not done(t):" / "    pass" (probability 1/2 each).
          - if: "if <cond>:" and a block; with probability P_ELIF one or two
            "elif <cond>:" branches; with probability P_ELSE an "else:"
            branch (a missing else is the empty block, D6).
          - while: "while <loop cond>:" and a block.

    Input:
        rng (random.Random): the program's generator.
        cfg (GenConfig): the per-program configuration.
        depth (int): number of enclosing if/while statements.
        indent (str): the indentation prefix of the statement.

    Output:
        list[str]: the source lines (the first starts with indent, nested
        lines with indent + 4 spaces per level).

    Requires:
        0 <= depth <= cfg.max_depth; indent == "    " * depth.

    Modifies:
        rng.

    Effects:
        Every line holds at most one program point (D9); names come only
        from cfg.tokens and cfg.buffers (plus the read-only names of
        DATA_CONDITIONS).

    Raises:
        None.

    Spec:
        docs/semantics.md section 2; decisions D5, D6, D9.
    """
    # How to implement:
    #   1. r = rng.random()
    #      if depth < cfg.max_depth and r < cfg.p_if: kind = "if"
    #      elif depth < cfg.max_depth and r < cfg.p_if + cfg.p_while: kind = "while"
    #      else: kind = rng.choices([k for k, _ in ACTION_WEIGHTS],
    #                               [w for _, w in ACTION_WEIGHTS])[0]
    #   2. write: b = rng.choice(cfg.buffers)
    #             return [f"{indent}{b} = {rng.choice(WRITE_VALUES).format(buf=b)}"]
    #   3. send:  t = rng.choice(cfg.tokens); b = rng.choice(cfg.buffers)
    #             lines = [f"{indent}{t} = send({b})"]
    #             if rng.random() < cfg.p_guard:
    #                 if rng.random() < 0.5: lines.append(f"{indent}wait({t})")
    #                 else: lines += [f"{indent}while not done({t}):", f"{indent}    pass"]
    #   4. wait:  [f"{indent}wait({rng.choice(cfg.tokens)})"];  pass: [f"{indent}pass"].
    #   5. if:    inner = indent + "    "
    #             lines = [f"{indent}if {_gen_cond(rng, cfg, list(cfg.tokens), 0)}:"]
    #             lines += _gen_block(rng, cfg, depth + 1, inner)
    #             if rng.random() < P_ELIF:
    #                 for _ in range(rng.randint(1, 2)):
    #                     lines += [f"{indent}elif {_gen_cond(rng, cfg, list(cfg.tokens), 0)}:"]
    #                     lines += _gen_block(rng, cfg, depth + 1, inner)
    #             if rng.random() < P_ELSE:
    #                 lines += [f"{indent}else:"] + _gen_block(rng, cfg, depth + 1, inner)
    #   6. while: [f"{indent}while {_gen_loop_cond(rng, cfg)}:"]
    #             + _gen_block(rng, cfg, depth + 1, indent + "    ").
    # Pitfalls:
    #   - Give every condition a FRESH list(cfg.tokens): "each token at most
    #     once" holds per condition, and an elif is a separate condition.
    #   - Put a guard on its own line, never "t = send(x); wait(t)" (D9
    #     rejects two program points on one line).
    #   - The polling guard nests one level deeper than depth; that is fine
    #     because its body is only pass.
    raise NotImplementedError("TODO(GG): compare._gen_stmt")


def _gen_cond(
    rng: random.Random, cfg: GenConfig, available_tokens: List[str], depth: int
) -> str:
    """Generate a condition in which each token occurs at most once.

    Description:
        With probability cfg.p_data_cond a data condition from
        DATA_CONDITIONS (read as maybe() by lang, D10). Otherwise a shape
        weighted by COND_WEIGHTS: True, False, maybe(), done(t) for a token t
        still in available_tokens, or (below MAX_COND_DEPTH) not / and / or
        of sub-conditions. A token that is used is removed from
        available_tokens, so the sub-conditions of one condition never repeat
        a token (lang would reject that with ERR_TOKEN_TWICE).

    Input:
        rng (random.Random): the program's generator.
        cfg (GenConfig): the per-program configuration.
        available_tokens (list[str]): the tokens this condition may still
            test; MUTATED.
        depth (int): nesting depth inside the condition (0 at the top).

    Output:
        str: a Python expression; every sub-condition is parenthesised.

    Requires:
        available_tokens is a duplicate-free sublist of cfg.tokens;
        0 <= depth <= MAX_COND_DEPTH.

    Modifies:
        rng; available_tokens (every token used is removed).

    Effects:
        The result parses, and lowered by lang it tests each token at most
        once.

    Raises:
        None.

    Example:
        "(done(t)) and (not (maybe()))"

    Spec:
        docs/semantics.md section 2 (conditions); decision D10; proposal
        Section 3 ("a condition can use each token at most once").
    """
    # How to implement:
    #   1. if rng.random() < cfg.p_data_cond: return rng.choice(DATA_CONDITIONS).
    #   2. shapes = [(k, w) for k, w in COND_WEIGHTS
    #                if (k != "done" or available_tokens)
    #                and (k not in ("not", "and", "or") or depth < MAX_COND_DEPTH)]
    #      kind = rng.choices([k for k, _ in shapes], [w for _, w in shapes])[0]
    #   3. "True" / "False" -> the literal; "maybe" -> "maybe()".
    #   4. "done": t = rng.choice(available_tokens); available_tokens.remove(t)
    #              return f"done({t})".
    #   5. "not":  return f"not ({_gen_cond(rng, cfg, available_tokens, depth + 1)})".
    #   6. "and" / "or": left = _gen_cond(rng, cfg, available_tokens, depth + 1)
    #                    right = _gen_cond(rng, cfg, available_tokens, depth + 1)
    #                    return f"({left}) {kind} ({right})".
    # Pitfalls:
    #   - Parenthesise sub-conditions: "not a and b" means "(not a) and b".
    #   - rng.choice needs a sequence in a fixed order: available_tokens is a
    #     list, never a set.
    raise NotImplementedError("TODO(GG): compare._gen_cond")


def _gen_loop_cond(rng: random.Random, cfg: GenConfig) -> str:
    """Generate the condition of a while loop.

    Description:
        A shape weighted by LOOP_COND_WEIGHTS: "not done(t)" (a polling
        loop), "maybe()", "True" (an endless loop: exercises the greatest
        fixpoint and unreachable code, as in examples unreachable_after_loop
        and E), "done(t)", or any condition from _gen_cond.

    Input:
        rng (random.Random): the program's generator.
        cfg (GenConfig): the per-program configuration.

    Output:
        str: a Python expression.

    Requires:
        cfg.tokens is non-empty.

    Modifies:
        rng.

    Effects:
        The result tests each token at most once.

    Raises:
        None.

    Spec:
        docs/semantics.md sections 2 and 8 (greatest fixpoint).
    """
    # How to implement:
    #   1. kind = rng.choices([k for k, _ in LOOP_COND_WEIGHTS],
    #                         [w for _, w in LOOP_COND_WEIGHTS])[0]
    #   2. "not done": f"not done({rng.choice(cfg.tokens)})"; "maybe": "maybe()";
    #      "True": "True"; "done": f"done({rng.choice(cfg.tokens)})";
    #      "any": _gen_cond(rng, cfg, list(cfg.tokens), 0).
    raise NotImplementedError("TODO(GG): compare._gen_loop_cond")


def coverage_of(p: Program) -> FrozenSet[str]:
    """Return the constructs that a parsed program contains.

    Description:
        The keys of CONSTRUCTS present in p:
          "write", "send", "wait": an action of that kind;
          "pass": a source line that is exactly "pass" (pass leaves no AST
            node, D5, so p.lines is the only place to see it);
          "if": any If; "if-no-else": an If whose orelse is ();
          "elif": an If whose orelse is one If written with the elif keyword;
          "else": an If with any other non-empty orelse;
          "while": any While; "while-true": a While whose condition is
            Const(True);
          "True", "False": a Const condition; "done": a Done;
          "maybe()": a Maybe whose text is "maybe()"; "data": any other Maybe
            (a condition read as maybe(), D10); "not", "and", "or".

    Input:
        p (Program): a parsed program.

    Output:
        frozenset[str]: a subset of CONSTRUCTS.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Example:
        coverage_of(lang.parse("t = send(x)\\nif done(t):\\n    x = 1\\n")) ==
        frozenset({"send", "write", "if", "if-no-else", "done"}).

    Spec:
        docs/semantics.md section 2; decisions D5, D6, D10.
    """
    # How to implement:
    #   1. found = set(); for st in lang.iter_stmts(p.body): dispatch with
    #      isinstance on lang.Write / Send / Wait / If / While.
    #   2. For an If: add "if"; then
    #        not st.orelse                                   -> "if-no-else"
    #        len(st.orelse) == 1 and isinstance(st.orelse[0], lang.If) and
    #        p.lines[st.orelse[0].line - 1].lstrip().startswith("elif")  -> "elif"
    #        otherwise                                       -> "else".
    #   3. For an If or a While, walk its condition (recursion or a stack over
    #      Not.arg, And/Or.left/right) and add "True"/"False" (Const),
    #      "done", "maybe()" or "data" (Maybe, by its text), "not", "and", "or".
    #      A While with cond == lang.Const(True) also adds "while-true".
    #   4. if any(line.strip() == "pass" for line in p.lines): add "pass".
    #   5. return frozenset(found).
    # Pitfalls:
    #   - "else:" followed by a nested "if" on the next line is NOT an elif:
    #     both are an If nested in orelse (D6); only the keyword on the
    #     nested If's own line tells them apart.
    raise NotImplementedError("TODO(GG): compare.coverage_of")


# ---------------------------------------------------------------------------
# The checks
# ---------------------------------------------------------------------------


def check_verdict(p: Program, u: Universe) -> List[Mismatch]:
    """Check (a): the checker's verdict agrees with the explorer from s0.

    Description:
        Result 2 as stated: s0 in wp(P, S) (checker.is_safe) iff the
        explorer's BFS from s0 finds no error (explorer.explore(p, u).error
        is None).

    Input:
        p (Program): a parsed program.
        u (Universe): the ONE universe given to both tools.

    Output:
        list[Mismatch]: [] when the tools agree; otherwise one Mismatch with
        check CHECK_VERDICT, state u.fmt_state(s0) and a detail such as
        "checker SAFE, explorer UNSAFE (rule 1), run 1, 2". seed, index and
        source are placeholders (-1, -1, "") that check_program fills in.

    Requires:
        u contains every token and buffer of p.

    Modifies:
        Nothing.

    Effects:
        None observable.

    Raises:
        Exception: any exception of the tools propagates (check_program turns
            it into a CHECK_CRASH or CHECK_BOUNDS mismatch).

    Spec:
        proposal Result 2; docs/semantics.md sections 7 and 9.
    """
    # How to implement:
    #   1. safe = checker.is_safe(p, u); e = explorer.explore(p, u).
    #   2. if safe == (e.error is None): return [].
    #   3. explorer_text = "no error" if e.error is None else
    #      f"UNSAFE (rule {e.error.rule}), run {explorer.format_run(e.error)}"
    #      return [Mismatch(CHECK_VERDICT, -1, -1, u.fmt_state(u.sigma0()),
    #              f"checker {'SAFE' if safe else 'UNSAFE'}, explorer {explorer_text}", "")].
    raise NotImplementedError("TODO(GG): compare.check_verdict")


def check_all_starts(p: Program, u: Universe) -> List[Mismatch]:
    """Check (b): for every start state s, s in wp(P, S) iff no error from s.

    Description:
        Result 1 with Q = S, from every state of S instead of s0 only. It
        catches checker bugs that s0 rarely exercises: in the prototype,
        "no pre_N before tests" was caught by (a) in 13 of 3000 programs and
        by (b) in 107 (docs/architecture.md section 7.4).

    Input:
        p (Program): a parsed program.
        u (Universe): the ONE universe given to both tools.

    Output:
        list[Mismatch]: [] when every state agrees; otherwise one Mismatch
        (check CHECK_ALL_STARTS) for the first disagreeing state in
        u.all_states() order, whose detail also says how many states
        disagree in total. Placeholders as in check_verdict.

    Requires:
        u contains every token and buffer of p.

    Modifies:
        Nothing.

    Effects:
        None observable.

    Raises:
        Exception: any exception of the tools propagates.

    Complexity:
        One wp computation and |S| explorations (|S| <= 25 with the default
        GenConfig).

    Spec:
        proposal Result 1; docs/semantics.md sections 8 and 9.
    """
    # How to implement:
    #   1. states = u.all_states(); ck = checker.Checker(u)
    #      w = ck.wp(p.body, ck.S)                (ck.S == frozenset(states))
    #   2. bad = [s for s in states
    #             if (s in w) != (explorer.explore(p, u, start=s).error is None)]
    #   3. if not bad: return [].
    #   4. return [Mismatch(CHECK_ALL_STARTS, -1, -1, u.fmt_state(bad[0]),
    #              f"{len(bad)} of {len(states)} start states disagree; at the first "
    #              f"the checker says {'in' if bad[0] in w else 'not in'} wp(P, S), the "
    #              f"explorer {<its error or 'no error'>}", "")].
    # Pitfalls:
    #   - Iterate u.all_states() (a tuple), never the frozenset w: the
    #     reported first state must be the same in every process.
    raise NotImplementedError("TODO(GG): compare.check_all_starts")


def check_postconditions(
    p: Program, u: Universe, rng: random.Random, n_q: int
) -> List[Mismatch]:
    """Check (c): wp(P, Q) for random postconditions Q (Result 1 in full).

    Description:
        For n_q random subsets Q of S and every state s:
            s in wp(P, Q)  iff  no error is reachable from s and every final
                                state from s is in Q,
        where the final states are explore(p, u, start=s, full=True).finals,
        the states in which a run finished normally. They are the final
        states of the atomic semantics of D4 (a condition is evaluated in one
        state; the NIC takes no step after the end), which is exactly what
        Result 1 is stated for. This is the only check that catches an
        explorer that lets the NIC act after the end (231 of 3000 programs in
        the prototype; docs/architecture.md section 7.4).

    Input:
        p (Program): a parsed program.
        u (Universe): the ONE universe given to both tools.
        rng (random.Random): source of the random subsets Q.
        n_q (int): how many postconditions to try.

    Output:
        list[Mismatch]: [] when everything agrees; otherwise one Mismatch
        (check CHECK_POST) for the first disagreement (first Q, then first
        state in u.all_states() order). Its detail lists Q, the checker's
        answer, the explorer's error and the final states (each set
        formatted in u.all_states() order). Placeholders as in
        check_verdict.

    Requires:
        n_q >= 0; u contains every token and buffer of p.

    Modifies:
        rng (advances its state by exactly n_q * |S| draws).

    Effects:
        For a fixed rng state the same postconditions are drawn in every
        process.

    Raises:
        Exception: any exception of the tools propagates.

    Complexity:
        |S| full explorations (shared by all Q) and n_q wp computations.

    Spec:
        proposal Result 1; docs/semantics.md sections 6 (atomic conditions,
        why final states need care), 8 and 9; decision D4.
    """
    # How to implement:
    #   1. states = u.all_states(); ck = checker.Checker(u)
    #      runs = {s: explorer.explore(p, u, start=s, full=True) for s in states}
    #   2. for j in range(n_q):
    #          density = Q_DENSITIES[j % len(Q_DENSITIES)]
    #          q = frozenset(s for s in states if rng.random() < density)
    #          w = ck.wp(p.body, q)
    #          for s in states:
    #              want = runs[s].error is None and runs[s].finals <= q
    #              if (s in w) != want: remember the first (q, s); count all.
    #   3. return [] or the one Mismatch(CHECK_POST, -1, -1, u.fmt_state(s), detail, "").
    # Pitfalls:
    #   - Draw exactly one rng.random() per state, in u.all_states() order,
    #     so that Q depends only on the rng state and |S|.
    #   - Q may be empty or all of S; both are legal postconditions.
    #   - finals is only complete with full=True; a stopped search would
    #     miss final states.
    raise NotImplementedError("TODO(GG): compare.check_postconditions")


def check_bounds(
    p: Program, u: Universe, stats: CheckerStats, exploration: Exploration
) -> List[Mismatch]:
    """Check the counting claims of Result 3 on one program.

    Description:
        Three claims (docs/semantics.md section 8.5, with the correction of
        section 13):
          - |S| = (1 + 2|B|) ** |T|: u.state_count() == len(u.all_states())
            == the formula;
          - every loop fixpoint takes at most |S| strict decreases and at
            most |S| + 1 rounds (one more round confirms the fixpoint);
          - a full exploration from s0 discovers at most
            program_points(p) * |S| configurations, and at most
            program_points(p) distinct continuations.

    Input:
        p (Program): a parsed program.
        u (Universe): its universe.
        stats (CheckerStats): statistics of a Checker over u that has
            computed at least wp(p.body, S), so every loop was solved at
            least once.
        exploration (Exploration): a FULL exploration from s0
            (explorer.explore(p, u, full=True)).

    Output:
        list[Mismatch]: one Mismatch (check CHECK_BOUNDS) per violated claim
        (for the rounds, only the worst loop); [] when all hold. Placeholders
        as in check_verdict.

    Requires:
        As described under Input.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Spec:
        proposal Result 3; docs/semantics.md sections 8 and 13.
    """
    # How to implement:
    #   1. n = len(u.all_states()); formula = (1 + 2 * len(u.buffers)) ** len(u.tokens)
    #      if not (u.state_count() == n == formula): Mismatch naming all three.
    #   2. Every entry of stats.loop_rounds is (while line, rounds, strict
    #      decreases, |S|) (checker.CheckerStats). Take the entry with the
    #      most rounds; if rounds > n + 1 or decreases > n: one Mismatch
    #      f"loop at line {line}: {rounds} rounds, {decreases} strict decreases;"
    #      f" bounds |S| + 1 = {n + 1} and |S| = {n}".
    #   3. pp = lang.program_points(p)
    #      if exploration.n_configs > pp * n: Mismatch with both numbers.
    #      if exploration.n_conts > pp: Mismatch with both numbers.
    #   4. return the list.
    # Pitfalls:
    #   - A stopped search (full=False on an UNSAFE program) satisfies the
    #     configuration bound trivially; always pass a full exploration.
    #   - The checker raises checker.InvariantViolation itself when a loop
    #     exceeds |S| + 1 rounds; check_program reports that as CHECK_BOUNDS.
    raise NotImplementedError("TODO(GG): compare.check_bounds")


def _run_check(check: str, thunk: Callable[[], List[Mismatch]]) -> List[Mismatch]:
    """Run one check and turn an exception into a mismatch.

    Description:
        A check that raises must not stop the other checks or the run:
        checker.InvariantViolation (a loop needed more than |S| + 1 rounds)
        becomes a CHECK_BOUNDS mismatch, any other exception a CHECK_CRASH
        mismatch.

    Input:
        check (str): the name of the check, for the detail text.
        thunk (Callable[[], list[Mismatch]]): runs the check.

    Output:
        list[Mismatch]: the thunk's result, or one Mismatch whose detail is
        f"check {check}: {type(e).__name__}: {e}" (ASCII), with placeholders
        as in check_verdict.

    Requires:
        None.

    Modifies:
        Whatever the thunk modifies.

    Effects:
        Never raises an Exception subclass.

    Raises:
        None (KeyboardInterrupt still propagates).

    Spec:
        docs/architecture.md section 7.4.
    """
    # How to implement:
    #   1. try: return list(thunk())
    #      except checker.InvariantViolation as e: -> [Mismatch(CHECK_BOUNDS, -1, -1, "", text, "")]
    #      except Exception as e: -> [Mismatch(CHECK_CRASH, -1, -1, "", text, "")]
    #      with text = f"check {check}: {type(e).__name__}: {e}".
    # Pitfalls:
    #   - Catch InvariantViolation BEFORE Exception.
    #   - Keep the detail on one ASCII line: replace newlines by spaces and
    #     use .encode("ascii", "backslashreplace").decode("ascii").
    raise NotImplementedError("TODO(GG): compare._run_check")


def check_program(
    p: Program, source: str, seed: int, index: int, cfg: GenConfig
) -> List[Mismatch]:
    """Run checks (a), (b), (c) and the Result 3 bounds on one program.

    Description:
        Builds ONE Universe for both tools (Universe.of(p)) and runs, each
        through _run_check: check_verdict, check_all_starts,
        check_postconditions (cfg.n_random_q postconditions from
        random.Random(f"Q:{seed}:{index}")) and check_bounds (on the stats of
        a Checker that computed wp(p.body, S) and on a full exploration from
        s0). Then stamps seed, index and source into every mismatch so that
        it can be replayed alone.

    Input:
        p (Program): the parsed program.
        source (str): its source text (stored in the mismatches).
        seed (int): the seed of the run.
        index (int): the index of the program.
        cfg (GenConfig): the configuration (n_random_q is used).

    Output:
        list[Mismatch]: every mismatch, in the order a, b, c, bounds; [] when
        all checks pass.

    Requires:
        p == lang.parse(source).

    Modifies:
        Nothing.

    Effects:
        Deterministic for fixed arguments; the postconditions of (c) do not
        depend on the generator's stream.

    Raises:
        None (every exception becomes a mismatch).

    Spec:
        proposal Results 1, 2 and 3; docs/semantics.md sections 8.5 and 9.7;
        docs/architecture.md section 7.4.
    """
    # How to implement:
    #   1. u = Universe.of(p); out = []
    #   2. out += _run_check(CHECK_VERDICT, lambda: check_verdict(p, u))
    #      out += _run_check(CHECK_ALL_STARTS, lambda: check_all_starts(p, u))
    #      out += _run_check(CHECK_POST, lambda: check_postconditions(
    #                 p, u, random.Random(f"Q:{seed}:{index}"), cfg.n_random_q))
    #   3. For the bounds, a local function that builds ck = checker.Checker(u),
    #      calls ck.wp(p.body, ck.S) and returns
    #      check_bounds(p, u, ck.stats, explorer.explore(p, u, full=True));
    #      out += _run_check(CHECK_BOUNDS, that_function).
    #   4. return [replace(m, seed=seed, index=index, source=source) for m in out].
    # Pitfalls:
    #   - Seed the postcondition generator with a str: random.seed hashes str
    #     seeds with SHA-512, which is reproducible in every process, whereas
    #     hash() of a str is randomised per process.
    #   - Give the same u to every check; never build a second Universe.
    raise NotImplementedError("TODO(GG): compare.check_program")


def check_source(
    source: str, seed: int, index: int, cfg: GenConfig, *, extra: bool = False
) -> List[Mismatch]:
    """Parse a program text and run every check on it.

    Description:
        The unit of work of run(), --replay and the shrink predicate: a
        CHECK_PARSE mismatch if lang.parse rejects the text (for a generated
        text that is a generator bug), otherwise check_program plus, when
        extra is set, check_replay and check_invariant (P2), each through
        _run_check.

    Input:
        source (str): the program text.
        seed (int): the seed of the run.
        index (int): the index of the program.
        cfg (GenConfig): the configuration.
        extra (bool): also run the P2 checks.

    Output:
        list[Mismatch]: every mismatch, each stamped with seed, index and
        source; [] when everything passes.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Deterministic for fixed arguments.

    Raises:
        None (every exception becomes a mismatch).

    Spec:
        docs/semantics.md section 11 (rejected programs); docs/architecture.md
        section 7.4.
    """
    # How to implement:
    #   1. try: p = lang.parse(source)
    #      except lang.LangError as e:
    #          return [Mismatch(CHECK_PARSE, seed, index, "",
    #                           f"line {e.line}: {e.category}: {e.detail}", source)]
    #      except Exception as e: return a CHECK_CRASH mismatch (detail "parse: ...").
    #   2. out = check_program(p, source, seed, index, cfg)
    #   3. if extra: u = Universe.of(p)
    #          more = (_run_check(CHECK_REPLAY, lambda: check_replay(p, u))
    #                  + _run_check(CHECK_INVARIANT, lambda: check_invariant(p, u)))
    #          out += [replace(m, seed=seed, index=index, source=source) for m in more]
    #   4. return out.
    raise NotImplementedError("TODO(GG): compare.check_source")


# ---------------------------------------------------------------------------
# P2 checks: replay, shortest distance, proof invariant, shrinking
# ---------------------------------------------------------------------------


def check_replay(p: Program, u: Universe) -> List[Mismatch]:
    """Check (P2): the printed run is a real error run and a shortest one.

    Description:
        Extra (d) of docs/architecture.md section 7.4. Takes the explorer's
        error run from s0 and
          1. replays it step by step on (continuation, state) pairs kept HERE,
             with model.action_step, model.test_values and model.nic_steps
             only (not explorer.successors): every program step must match
             the head of the continuation (same line; a test step's branch
             must be a possible value; an action must not block), every NIC
             step must finish a send in flight while the program has not
             finished (D4), and the last step must break the reported rule;
          2. compares its length with the shortest error distance of an
             independent layered BFS (_shortest_error_distance).
        A DFS instead of a BFS (queue.pop() instead of popleft()) gives
        longer runs and fails here; it also changes several goldens, W
        among them (5 in the prototype, 7 of the 32 goldens in a throwaway
        implementation of these hints). In that implementation the mutant
        failed this check on 147 of 1000 random programs and no other check.

    Input:
        p (Program): a parsed program.
        u (Universe): its universe.

    Output:
        list[Mismatch]: [] for a SAFE program or a correct run; otherwise one
        Mismatch (check CHECK_REPLAY) saying why. Placeholders as in
        check_verdict.

    Requires:
        u contains every token and buffer of p.

    Modifies:
        Nothing.

    Effects:
        None observable.

    Raises:
        Exception: any exception of the tools propagates.

    Notes:
        A few lines of explorer logic are duplicated here on purpose (an
        independent second implementation). This check still cannot see
        WHICH of several shortest runs is printed (D2); see the module
        docstring.

    Spec:
        proposal Section 3 ("Explorer": the first error gives a run with the
        fewest steps); docs/semantics.md section 9; decisions D1, D4;
        docs/architecture.md section 7.4 (P2 extra (d)).
    """
    # How to implement:
    #   1. e = explorer.explore(p, u); if e.error is None: return []
    #      (whether SAFE is right is the business of check (a)).
    #   2. why = _replay_run(p, u, e.error)
    #      if why is not None: return [Mismatch(CHECK_REPLAY, -1, -1, u.fmt_state(u.sigma0()),
    #          f"run {explorer.format_run(e.error)} does not replay: {why}", "")].
    #   3. d = _shortest_error_distance(p, u, u.sigma0())
    #      if d != len(e.error.steps): one Mismatch "printed run has N steps,
    #      shortest error run has d".
    #   4. return [].
    raise NotImplementedError("TODO(GG): compare.check_replay")


def _replay_run(p: Program, u: Universe, run: ErrorRun) -> Optional[str]:
    """Replay an error run on the semantics of model.py; say why it fails.

    Description:
        Follows run.steps from the configuration (p.body, s0), keeping the
        continuation (the rest of the program) and the state, and checks that
        each step is possible and that the last one breaks run.rule.

    Input:
        p (Program): the program.
        u (Universe): its universe.
        run (ErrorRun): the run to replay.

    Output:
        str | None: None when the run is a real error run from s0 that breaks
        run.rule at its last step; otherwise a short ASCII reason naming the
        first bad step, e.g. "step 3: expected line 4, got line 5".

    Requires:
        u contains every token and buffer of p.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Spec:
        docs/semantics.md sections 5, 6 and 9; decisions D1, D4, D7.
    """
    # How to implement:
    #   1. k, s = p.body, u.sigma0()
    #   2. for i, step in enumerate(run.steps, 1); last = (i == len(run.steps)):
    #        NIC step (step.kind == explorer.STEP_NIC):
    #          - if not k: return f"step {i}: NIC step after the program finished" (D4)
    #          - pick (t, s2) in model.nic_steps(u, s) with t == step.token,
    #            else return f"step {i}: {step.token} is not in flight"
    #          - if last: return "the run ends with a NIC step"; s = s2.
    #        program step:
    #          - if not k: return f"step {i}: the program has already finished"
    #          - head = k[0]; if head.line != step.line: return the mismatch.
    #          - test (isinstance(head, (lang.If, lang.While))):
    #              if step.branch not in model.test_values(u, head.cond, s): impossible branch
    #              if last: return "the run ends with a test"
    #              If:    k = (head.then if step.branch else head.orelse) + k[1:]
    #              While: k = (head.body + k) if step.branch else k[1:]
    #          - action: out = model.action_step(u, head, s)
    #              if last: return None if isinstance(out, model.Err) and
    #                       out.rule == run.rule else "the last step does not break rule N"
    #              if not isinstance(out, model.Ok): return "step i: blocked or error too early"
    #              s = out.state; k = k[1:]
    #   3. return "the run is empty".
    # Pitfalls:
    #   - A While whose test is true stays in the continuation: body + k,
    #     where k still starts with the While (docs/semantics.md section 9).
    #   - A blocked wait (model.Blocked) has no program step (D7); a run that
    #     takes it is wrong.
    raise NotImplementedError("TODO(GG): compare._replay_run")


def _shortest_error_distance(p: Program, u: Universe, start: State) -> Optional[int]:
    """Return the length of a shortest error run from start, by an independent BFS.

    Description:
        Layered breadth-first search over configurations (continuation,
        state) whose successors are computed HERE from model.py (not by
        explorer.successors): the program step of the head (action: Ok ->
        next configuration, Err -> an error, Blocked -> none; test: one
        successor per value of model.test_values, continuation as in
        _replay_run) plus one NIC successor per pair of model.nic_steps while
        the continuation is non-empty (D4). No parent links and no
        tie-break: only the distance.

    Input:
        p (Program): the program.
        u (Universe): its universe.
        start (State): the start state.

    Output:
        int | None: the number of steps (program steps plus NIC steps, D1) of
        a shortest error run from (p.body, start); None if no error is
        reachable.

    Requires:
        start belongs to u.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Spec:
        docs/semantics.md section 9; decisions D1, D4, D7.
    """
    # How to implement:
    #   1. c0 = (p.body, start); seen = {c0}; layer = [c0]; d = 0.
    #   2. while layer:
    #          next_layer = []
    #          for (k, s) in layer:
    #              for each successor of (k, s) (see Description):
    #                  if it is an error: return d + 1
    #                  if it is a new configuration: seen.add(it); next_layer.append(it)
    #          layer = next_layer; d += 1
    #   3. return None.
    # Pitfalls:
    #   - An error edge that leaves layer d costs d + 1 steps; return at once.
    #   - No NIC successors when k is empty: the NIC never acts after the end.
    raise NotImplementedError("TODO(GG): compare._shortest_error_distance")


def check_invariant(p: Program, u: Universe) -> List[Mismatch]:
    """Check (P2): the invariant of the Result 2 proof on reachable configurations.

    Description:
        Extra (e) of docs/architecture.md section 7.4. For every
        configuration (k, s) reachable from (p.body, s0), where k is the
        continuation (the rest of the program):
            s in Checker.wp_seq(k, S)  iff  no error is reachable from (k, s).
        This is the induction hypothesis of the proof of Result 2
        (docs/semantics.md section 9.7), checked on every reachable
        configuration instead of s0 only; a failure points at the first
        continuation where the two tools part ways.

    Input:
        p (Program): a parsed program.
        u (Universe): its universe.

    Output:
        list[Mismatch]: [] when the invariant holds; otherwise one Mismatch
        (check CHECK_INVARIANT) for the first bad configuration in BFS
        discovery order, with its state and the line of the head of k ("end"
        when k is empty) in the detail. Placeholders as in check_verdict.

    Requires:
        u contains every token and buffer of p.

    Modifies:
        Nothing.

    Effects:
        None observable.

    Raises:
        Exception: any exception of the tools propagates.

    Complexity:
        One pass over the reachable graph (at most program_points * |S|
        configurations) and one wp_seq per distinct continuation.

    Spec:
        proposal Result 2; docs/semantics.md sections 8 and 9.7;
        docs/architecture.md section 7.4 (P2 extra (e)).
    """
    # How to implement:
    #   1. Explore the whole reachable graph from c0 = (p.body, u.sigma0()) with
    #      explorer.successors(u, cfg) (FIFO queue; a dict keeps the discovery
    #      order): record whether a configuration has an error successor (an
    #      Err instead of a Config) and the reverse edges to its predecessors.
    #   2. bad = every configuration with an error successor; propagate
    #      backwards over the reverse edges (worklist) until nothing changes.
    #      Now "(k, s) in bad" means "an error is reachable from (k, s)".
    #      (Simpler but slower alternative, as explorer.explore's Notes say:
    #      bad iff explore(replace(p, body=k), u, s).error is not None.)
    #   3. ck = checker.Checker(u); cache = {}  (continuation -> ck.wp_seq(k, ck.S)).
    #   4. For (k, s) in discovery order: if (s in cache[k]) == ((k, s) in bad):
    #      the first such configuration gives the Mismatch.
    #   5. return [] if there is none.
    # Pitfalls:
    #   - "s in wp_seq(k, S)" must hold exactly when (k, s) is NOT bad.
    #   - Use explorer.successors here (not the independent stepper of
    #     check_replay): the invariant relates the checker to the explorer's
    #     own configurations.
    #   - Memoise wp_seq per continuation: many configurations share one k.
    raise NotImplementedError("TODO(GG): compare.check_invariant")


def shrink(source: str, fails: Callable[[str], bool]) -> str:
    """Shrink a failing program by greedy delta debugging (P2).

    Description:
        Repeatedly tries the simpler variants of the current program given by
        _shrink_candidates, in order, and continues from the first variant
        for which fails() is still True, until no variant fails.

    Input:
        source (str): a program text for which fails(source) is True.
        fails (Callable[[str], bool]): the failure predicate, e.g. "check_source
            reports a mismatch of the same check". It must return False
            rather than raise for a variant that does not parse (unless a
            parse failure is what is being shrunk).

    Output:
        str: a program text s2 with fails(s2) True such that no variant from
        _shrink_candidates(s2) fails (1-minimal for those variants); source
        itself when nothing smaller fails.

    Requires:
        fails(source) is True; fails is deterministic.

    Modifies:
        Nothing (only calls fails).

    Effects:
        Terminates: every variant of _shrink_candidates is smaller in the
        order (number of lines, number of lines other than "pass", number
        of conditions other than maybe()), compared lexicographically.

    Raises:
        Exception: whatever fails raises.

    Example:
        With a mutant explorer that lets the NIC act after the end, failures
        of check (c) shrink to programs such as the single line
        "t = send(x)": its only final state from s0 is t=fly(x), but the
        mutant also reports t=fin(x).

    Spec:
        docs/architecture.md section 7.4 (P2 extras: automatic shrinking of
        counterexamples).
    """
    # How to implement:
    #   1. current = source
    #   2. loop:
    #        for candidate in _shrink_candidates(current):
    #            if candidate != current and fails(candidate):
    #                current = candidate; break       (restart with the new program)
    #        else:
    #            return current                       (no variant fails)
    # Pitfalls:
    #   - fails() runs every check; shrinking is slow, so main() shrinks only
    #     the few programs it prints.
    raise NotImplementedError("TODO(GG): compare.shrink")


def _shrink_candidates(source: str) -> List[str]:
    """List the one-step simplifications of a program text, in a fixed order.

    Description:
        For every line i from the top, in this order:
          1. delete the statement that starts on line i: a simple statement,
             a while with its body, or an if with its body and all its elif
             and else parts; when line i is an "elif ...:" or "else:" line,
             delete only that branch (its header and its body);
          2. when line i starts an if: replace the whole if statement (all
             branches) by the body of one of its branches, dedented by 4
             spaces, one variant per branch in source order; when line i
             starts a while: replace the loop by its body, dedented;
          3. when line i is an if/elif/while header whose condition is not
             already maybe(): replace the condition by maybe().
        A block that a deletion would leave empty gets a "pass" line (with
        the indentation of the deleted statement) instead. Variants need not
        parse (e.g. deleting the if of an if/elif leaves a dangling elif);
        the predicate of shrink decides.

    Input:
        source (str): a program text (4 spaces per indentation level, as
            generated by gen_source).

    Output:
        list[str]: the variant texts, each ending with "\\n" (the empty
        program is ""), without duplicates and without source itself.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure). Every variant is smaller than source in the order of
        shrink's Effects: it has fewer lines; or the same number of lines
        and fewer lines other than "pass" (a deleted simple statement that
        was the only statement of its block becomes "pass"); or the same
        lines with one condition replaced by maybe().

    Raises:
        None.

    Example:
        For "if done(t):\\n    x = 1\\nelse:\\n    y = 0\\n" the result is,
        in this order:
            ""                                          (the if deleted)
            "x = 1\\n"                                  (the then branch)
            "y = 0\\n"                                  (the else branch)
            "if maybe():\\n    x = 1\\nelse:\\n    y = 0\\n"
            "if done(t):\\n    pass\\nelse:\\n    y = 0\\n"    (line 2 deleted)
            "if done(t):\\n    x = 1\\n"                (the else branch deleted)
            "if done(t):\\n    x = 1\\nelse:\\n    pass\\n"    (line 4 deleted)

    Spec:
        docs/architecture.md section 7.4 (P2 extras).
    """
    # How to implement:
    #   1. lines = source.splitlines(); indent(j) = len(lines[j]) - len(lines[j].lstrip()).
    #   2. body_end(i) = the first j > i with indent(j) <= indent(i), else
    #      len(lines): lines i+1 .. body_end(i)-1 are the body of header i.
    #      stmt_end(i) = body_end(i), extended for an "if" over every
    #      following "elif ...:" / "else:" line of the same indent together
    #      with its body: lines i .. stmt_end(i)-1 are the whole statement.
    #   3. For each i, build the variants of the Description from slices:
    #        1. lines[:i] + lines[end:] with end = body_end(i) for an
    #           elif/else line and stmt_end(i) otherwise; if lines[i-1] is a
    #           header ("...:") and the next remaining line is not indented
    #           deeper than that header (or there is none), insert
    #           " " * indent(i) + "pass" at position i;
    #        2. walk the branch headers j = i, body_end(i), ... < stmt_end(i)
    #           and emit lines[:i] + [ln[4:] for ln in lines[j+1:body_end(j)]]
    #           + lines[stmt_end(i):] for each;
    #        3. lines[:i] + [" " * indent(i) + kw + " maybe():"] + lines[i+1:]
    #           with kw the keyword of line i (if, elif, while).
    #   4. Drop duplicates (keep the first) and source itself; join each
    #      variant with "\n" and add a final "\n" (an empty variant is "").
    # Pitfalls:
    #   - Deleting the last statement of a block must leave a "pass", or the
    #     variant is a syntax error and the shrinker gets stuck early.
    #   - Keep the order deterministic (no sets): shrink's result, and hence
    #     the printed counterexample, must be the same in every process.
    raise NotImplementedError("TODO(GG): compare._shrink_candidates")


# ---------------------------------------------------------------------------
# Running many programs
# ---------------------------------------------------------------------------


def _measure(p: Program, u: Universe) -> Tuple[Optional[int], int, int, int]:
    """Measure one program for the summary counts.

    Description:
        The verdict from s0 and the Result 3 quantities of one program.

    Input:
        p (Program): a parsed program.
        u (Universe): its universe.

    Output:
        tuple[int | None, int, int, int]: (rule, states, configs, rounds):
        rule is None for a SAFE program, else the rule of the explorer's run
        from s0; states is len(u.all_states()); configs is n_configs of a
        full exploration from s0; rounds is the largest number of rounds of
        one loop fixpoint while computing wp(P, S) (0 without loops). One
        full exploration gives both rule and configs, because the error
        found by explorer.explore does not depend on full.

    Requires:
        u contains every token and buffer of p.

    Modifies:
        Nothing.

    Effects:
        None observable.

    Raises:
        Exception: any exception of the tools propagates (run() ignores the
            program; check_source has already reported the crash).

    Spec:
        proposal Result 3; docs/semantics.md section 8.
    """
    # How to implement:
    #   1. full = explorer.explore(p, u, full=True)
    #      rule = None if full.error is None else full.error.rule
    #   2. ck = checker.Checker(u); ck.wp(p.body, ck.S)
    #      rounds = max((r for _line, r, _dec, _n in ck.stats.loop_rounds), default=0)
    #   3. return (rule, len(u.all_states()), full.n_configs, rounds).
    raise NotImplementedError("TODO(GG): compare._measure")


def run(n: int, seed: int, cfg: GenConfig = DEFAULT_CONFIG, *, extra: bool = False) -> Summary:
    """Generate n random programs and check every one of them.

    Description:
        For index in range(n): program_rng(seed, index) -> gen_source ->
        check_source (checks a, b, c and bounds; P2 checks with extra). Also
        counts, for docs/evaluation.md, the verdict from s0 (SAFE / rule 1 /
        rule 2), the constructs of every program (coverage_of) and the
        Result 3 maxima (|S|, configurations of a full exploration from s0,
        rounds of one loop fixpoint).

    Input:
        n (int): number of programs, >= 0.
        seed (int): the seed, >= 0.
        cfg (GenConfig): the generator knobs (default DEFAULT_CONFIG, equal
            to GenConfig()).
        extra (bool): also run the P2 checks (replay, invariant).

    Output:
        Summary: the counts and every mismatch.

    Requires:
        n >= 0; seed >= 0; cfg satisfies its representation invariant.

    Modifies:
        Nothing (no output; the global random state is not used).

    Effects:
        Deterministic except Summary.seconds: the same arguments give the
        same counts and mismatches in every process. Program i is the same
        program for every n > i.

    Raises:
        None (a generator crash becomes a CHECK_CRASH mismatch with source
        "").

    Complexity:
        Per program 2|S| + 3 explorations (check (a): 1, (b): |S|, (c): |S|
        full ones, bounds: 1, _measure: 1) and n_random_q + 4 wp
        computations. Most of the time goes into hashing configurations (a
        continuation is a tuple of frozen dataclasses, hashed in full on
        every dict lookup). In a throwaway implementation of these hints,
        caching node hashes in lang.py (the optional P2 speed-up named in
        explorer.explore) cut the time for 2000 programs by about 45%, and
        uniform block sizes instead of the halving weights of _gen_block
        roughly tripled it. Time tests/test_compare.py on the CI machines
        early: the whole of "python -m pytest" must stay under one minute.

    Spec:
        proposal Section 3 ("Evaluation"), Results 1, 2 and 3;
        docs/architecture.md sections 7.1 and 7.4.
    """
    # How to implement:
    #   1. t0 = time.perf_counter(); safe = rule1 = rule2 = 0
    #      coverage = {k: 0 for k in CONSTRUCTS}; maxima = 0; mismatches = []
    #   2. for index in range(n):
    #        try: source = gen_source(program_rng(seed, index), cfg)
    #        except Exception as e:
    #            mismatches.append(Mismatch(CHECK_CRASH, seed, index, "",
    #                                       f"generator: {type(e).__name__}: {e}", ""))
    #            continue
    #        mismatches += check_source(source, seed, index, cfg, extra=extra)
    #        try: p = lang.parse(source); u = Universe.of(p)
    #             rule, n_states, n_configs, rounds = _measure(p, u)
    #        except Exception: continue          (already reported by check_source)
    #        count the verdict; for key in coverage_of(p): coverage[key] += 1
    #        update max_states, max_configs, max_rounds.
    #   3. return Summary(n, safe, rule1, rule2, coverage, max_states, max_configs,
    #                     max_rounds, mismatches, time.perf_counter() - t0).
    # Pitfalls:
    #   - One generator per program (program_rng), never one shared stream:
    #     otherwise "--replay SEED:INDEX" could not regenerate program INDEX.
    raise NotImplementedError("TODO(GG): compare.run")


def format_summary(s: Summary) -> str:
    """Format a Summary for humans and for docs/evaluation.md.

    Description:
        For example (the numbers of a throwaway implementation of the hints
        of this module, seed 0; the time depends on the machine):
            programs: 2000, 28.1 s
            verdicts: SAFE 1122 (56.1%), UNSAFE rule 1 336 (16.8%),
            UNSAFE rule 2 542 (27.1%)
            coverage (programs containing it): write 1644, send 1763, ...
            Result 3: max |S| 25, max configurations 271, max loop rounds 3
            mismatches: 0
            ALL CHECKS PASSED
        (the verdict line and the coverage line are one line each; the
        coverage line lists every key of CONSTRUCTS). With mismatches the
        last two lines become e.g. "mismatches: 3 (a: 1, c: 2)" and
        "CHECKS FAILED". The programs themselves are printed by
        format_mismatch.

    Input:
        s (Summary): the result of run().

    Output:
        str: the text, lines joined with "\\n", no trailing newline, ASCII.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure). Coverage keys appear in CONSTRUCTS order and mismatch
        counts in ALL_CHECKS order (only non-zero counts).

    Raises:
        None.

    Spec:
        docs/architecture.md section 7.4 ("Summary").
    """
    # How to implement:
    #   1. pct(k) = 100.0 * k / s.n if s.n else 0.0; format with one decimal.
    #   2. Build the lines of the Description; coverage as
    #      ", ".join(f"{k} {s.coverage.get(k, 0)}" for k in CONSTRUCTS).
    #   3. Count s.mismatches per check (a dict filled in ALL_CHECKS order).
    #   4. return "\n".join(lines).
    raise NotImplementedError("TODO(GG): compare.format_summary")


def format_mismatch(m: Mismatch) -> str:
    """Format one mismatch together with its numbered program.

    Description:
        Ready to paste into a bug report or an issue:
            --- check (c) fails on program 0:17 at state t=fly(x): <detail>
               1  t = send(x)
               2  x = 1
            replay: python -m cereal.compare --replay 0:17
        The " at state ..." part appears only when m.state is non-empty, the
        numbered source only when m.source is non-empty, and the replay line
        only when m.seed >= 0.

    Input:
        m (Mismatch): a stamped mismatch.

    Output:
        str: the text, lines joined with "\\n", no trailing newline, ASCII.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Spec:
        docs/architecture.md section 7.4 (on a failure compare prints the
        source and seed:index).
    """
    # How to implement:
    #   1. at = f" at state {m.state}" if m.state else ""
    #      lines = [f"--- check ({m.check}) fails on program {m.seed}:{m.index}{at}: {m.detail}"]
    #   2. for i, text in enumerate(m.source.splitlines(), 1): lines.append(f"{i:4}  {text}")
    #   3. if m.seed >= 0: lines.append(
    #          f"replay: python -m cereal.compare --replay {m.seed}:{m.index}")
    #   4. return "\n".join(lines).
    raise NotImplementedError("TODO(GG): compare.format_mismatch")


# ---------------------------------------------------------------------------
# Command line
# ---------------------------------------------------------------------------


def parse_replay(text: str) -> Tuple[int, int]:
    """Parse the argument of --replay.

    Description:
        Accepts "SEED:INDEX" with two non-negative decimal integers; usable
        as an argparse type= function.

    Input:
        text (str): the argument.

    Output:
        tuple[int, int]: (seed, index).

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        argparse.ArgumentTypeError: if text is not of that form (argparse
            then prints a usage error and exits with 2).

    Example:
        parse_replay("0:17") == (0, 17); parse_replay("0-17") raises.

    Spec:
        docs/architecture.md sections 6 and 7.4 (--replay SEED:I).
    """
    # How to implement:
    #   1. seed_text, sep, index_text = text.partition(":")
    #   2. if (not sep or not text.isascii() or not seed_text.isdigit()
    #              or not index_text.isdigit()):
    #          raise argparse.ArgumentTypeError(f"expected SEED:INDEX, got {text!a}")
    #   3. return (int(seed_text), int(index_text)).
    # Pitfalls:
    #   - str.isdigit() also accepts non-ASCII digits (e.g. Arabic-Indic
    #     ones); that is why text.isascii() is checked (Python 3.7+).
    #   - Quote the argument with !a (ascii()), not !r: repr keeps
    #     non-ASCII characters, and every message must be ASCII (D12).
    raise NotImplementedError("TODO(GG): compare.parse_replay")


def save_failures(mismatches: Sequence[Mismatch], directory: Path) -> List[Path]:
    """Write the source of every failing program to a directory (--save).

    Description:
        One file per distinct (seed, index) with a non-empty source, named
        f"seed{seed}_index{index}.py", holding the program followed by one
        comment line per mismatch: "# compare: check (c) at t=fly(x): <detail>".
        Comment lines after the program do not change its line numbers, so
        the file can be given to the CLI directly or kept as a new example.

    Input:
        mismatches (Sequence[Mismatch]): stamped mismatches.
        directory (Path): the target directory; created if missing (the
            repository's .gitignore ignores failures/).

    Output:
        list[Path]: the files written, in order of first appearance.

    Requires:
        None.

    Modifies:
        The file system: creates directory and the files (overwriting files
        of the same name).

    Effects:
        Files are UTF-8 (in fact ASCII) with LF line endings.

    Raises:
        OSError: if the directory or a file cannot be written.

    Spec:
        docs/architecture.md sections 6 and 8 (Windows notes: LF, no BOM).
    """
    # How to implement:
    #   1. directory.mkdir(parents=True, exist_ok=True).
    #   2. Group the mismatches by (seed, index) in order of first appearance
    #      (a dict keeps insertion order); skip groups whose source is "".
    #   3. For each group: text = source + "".join(
    #          f"# compare: check ({m.check}){' at ' + m.state if m.state else ''}: {m.detail}\n"
    #          for m in group)
    #      with open(path, "w", encoding="utf-8", newline="\n") as f: f.write(text).
    #   4. return the paths.
    # Pitfalls:
    #   - Path.write_text(..., newline="\n") needs Python 3.10; on 3.9 use
    #     open() with newline="\n", otherwise Windows writes CRLF.
    raise NotImplementedError("TODO(GG): compare.save_failures")


def build_arg_parser() -> argparse.ArgumentParser:
    """Build the argument parser of "python -m cereal.compare".

    Description:
        Options:
          --n N               number of random programs (default 2000).
          --seed S            the seed (default 0).
          --replay SEED:INDEX check only that program; print its source and
                              every mismatch (type=parse_replay).
          --extra             also run the P2 checks (replay, invariant).
          --shrink            shrink every failing program that is printed
                              (P2).
          --save DIR          write the failing programs to DIR (type=Path).

    Input:
        None.

    Output:
        argparse.ArgumentParser: a new parser whose namespace has the fields
        n (int), seed (int), replay (tuple[int, int] | None), extra (bool),
        shrink (bool), save (Path | None).

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure; a new parser per call).

    Raises:
        None.

    Spec:
        docs/architecture.md sections 6 and 7.4.
    """
    # How to implement:
    #   1. parser = argparse.ArgumentParser(prog="python -m cereal.compare",
    #          allow_abbrev=False, description="Random programs: the checker "
    #          "and the explorer must agree.")
    #   2. add_argument("--n", type=int, default=2000, ...);
    #      add_argument("--seed", type=int, default=0, ...);
    #      add_argument("--replay", type=parse_replay, metavar="SEED:INDEX", default=None);
    #      add_argument("--extra", action="store_true");
    #      add_argument("--shrink", action="store_true");
    #      add_argument("--save", type=Path, metavar="DIR", default=None).
    #   3. return parser.
    # Pitfalls:
    #   - Keep help texts ASCII.
    raise NotImplementedError("TODO(GG): compare.build_arg_parser")


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the command line and return the exit code.

    Description:
        Without --replay: run(args.n, args.seed, DEFAULT_CONFIG,
        extra=args.extra), print format_summary, then format_mismatch for the
        first mismatch of each failing program (at most MAX_SHOWN programs).
        With --replay SEED:INDEX: regenerate that one program, print it with
        line numbers, run check_source on it and print every mismatch. In
        both modes --shrink prints a shrunk version of every printed failing
        program, and --save DIR writes the failing programs to DIR
        (save_failures) and prints the file names.

    Input:
        argv (Sequence[str] | None): the arguments without the program name;
            None means sys.argv[1:].

    Output:
        int: EXIT_OK (0) when every check passed, EXIT_MISMATCH (1) when some
        check failed, EXIT_USAGE (2) for a bad command line.

    Requires:
        None.

    Modifies:
        sys.stdout (the report); the file system with --save.

    Effects:
        Writes ASCII text only. The same arguments print the same report
        (except the time).

    Raises:
        None (argparse's SystemExit is caught and turned into the returned
        code; an OSError of --save is reported on stderr and gives
        EXIT_USAGE).

    Example:
        main(["--n", "200", "--seed", "1"]) prints a summary ending with
        "ALL CHECKS PASSED" and returns 0 once both tools are correct.

    Spec:
        proposal Section 3 ("Evaluation"); docs/architecture.md sections 6,
        7.1 and 7.4.
    """
    # How to implement:
    #   1. try: args = build_arg_parser().parse_args(argv)
    #      except SystemExit as stop: return int(stop.code or 0)
    #   2. if args.replay is not None:
    #          seed, index = args.replay
    #          source = gen_source(program_rng(seed, index), DEFAULT_CONFIG)
    #          print(f"program {seed}:{index}") and the source with line numbers
    #          mismatches = check_source(source, seed, index, DEFAULT_CONFIG, extra=args.extra)
    #          shown = mismatches; print format_mismatch(m) for each, then
    #          "ALL CHECKS PASSED" or "CHECKS FAILED".
    #      else:
    #          summary = run(args.n, args.seed, DEFAULT_CONFIG, extra=args.extra)
    #          mismatches = summary.mismatches; print(format_summary(summary))
    #          shown = the first mismatch of each failing (seed, index), at most MAX_SHOWN
    #          print(format_mismatch(m)) for m in shown.
    #   3. if args.shrink: for m in shown with a source:
    #          target = m.check
    #          fails = lambda src: any(x.check == target for x in
    #                      check_source(src, m.seed, m.index, DEFAULT_CONFIG, extra=args.extra))
    #          print(f"--- shrunk program for check ({target}):") and shrink(m.source, fails).
    #   4. if args.save is not None: for path in save_failures(mismatches, args.save):
    #          print(f"saved {path.as_posix()}")   (OSError -> message on stderr,
    #          return EXIT_USAGE).
    #   5. return EXIT_MISMATCH if mismatches else EXIT_OK.
    # Pitfalls:
    #   - A program is defined by (seed, index) AND by the generator code and
    #     DEFAULT_CONFIG: a replay only reproduces a failure with the same
    #     version of compare.py.
    #   - For a CHECK_PARSE failure the shrink predicate must also require the
    #     same LangError category; otherwise the shrinker happily turns the
    #     program into an unrelated syntax error.
    #   - Bind m and target per iteration (default arguments of the lambda or
    #     a helper function); a plain closure in a loop sees the last values.
    raise NotImplementedError("TODO(GG): compare.main")


if __name__ == "__main__":
    raise SystemExit(main())
