"""cli.py -- command line: prints SAFE, or UNSAFE (rule N) with a shortest run (Figure 1).

Role:
    Last stage of Figure 1 ("cli.py: Safe or Unsafe with a shortest run").
    For every program file it builds ONE Universe, asks the checker for the
    verdict (s0 in wp(P, S)) and the explorer for the rule and a shortest
    error run, cross-checks the two (so every run of the CLI also checks
    Result 2 on that program), and prints exactly one ASCII line per file
    (decision D12) with the exit code of decision D13. It also:
      - expands directories and wildcard patterns itself (PowerShell expands
        neither);
      - compares outputs with the hand-written .expected goldens (--check);
        tests/test_examples.py reuses that comparison through
        check_examples(), so the golden comparison exists exactly once;
      - prints the optional reports --trace (P1), --wp and --stats (P2)
        after the verdict line.

    cli.py does NOT analyse programs itself: parsing is lang.py, the
    semantics is model.py, the verdict is checker.py and the run is
    explorer.py. It never decides SAFE/UNSAFE on its own, and it never
    searches for a run: the printed rule and run always come from the
    explorer (proposal: "The printed run always comes from the explorer").

Depends on:
    cereal.lang, cereal.model, cereal.checker, cereal.explorer; Python
    standard library only (argparse, dataclasses, glob, pathlib, sys,
    traceback, typing).

Must not import:
    cereal.compare (cli and compare are both layer L3 and never import each
    other; tests/test_style.py enforces the import graph of
    docs/architecture.md section 3).

Public API:
    - EXIT_SAFE, EXIT_UNSAFE, EXIT_REJECTED, EXIT_INTERNAL,
      EXIT_CHECK_MISMATCH: the exit codes of decision D13.
    - Report: everything known about one analysed program.
    - Disagreement: the checker and the explorer disagree (exit code 3).
    - analyze(p, *, path, u) -> Report: both tools on ONE Universe.
    - verdict_line(r) -> str: "SAFE" or "UNSAFE (rule N), run ...".
    - render(r, *, trace, wp, stats) -> str: the stdout text for one file.
    - render_trace(r) -> str: the printed run step by step (--trace).
    - render_wp(r) -> str: wp(P, S) and the wp before each program point
      (--wp, P2).
    - render_stats(r) -> str: |S|, rounds, configurations vs the bounds of
      Result 3 (--stats, P2).
    - expand_paths(args) -> list[Path]: files, directories, patterns.
    - run_one(path, *, trace, wp, stats) -> (stdout, stderr, exit code).
    - read_expected(path) -> list[str] | None: the normalised golden lines.
    - golden_rows(paths) -> list[(path, expected, actual, ok)].
    - check_examples(paths) -> list[(path, expected, actual)]: mismatches.
    - format_check_table(rows) -> str: the --check table.
    - build_arg_parser() -> argparse.ArgumentParser.
    - main(argv) -> int: the command line; also "python -m cereal.cli" and
      "python -m cereal" (cereal/__main__.py).

Spec:
    docs/semantics.md section 9 (runs, the explorer and the tie-break) and
    section 10 (output format and exit codes); decisions D1 (NIC steps are
    printed), D2 (which shortest run), D3 (the reported rule), D10 (notes go
    to stderr), D12 (one ASCII line on stdout), D13 (exit codes);
    docs/architecture.md sections 3 (data flow), 6 and 8 (Windows notes).
"""

from __future__ import annotations

import argparse
import glob  # noqa: F401  (used by expand_paths)
import sys  # noqa: F401  (used by main)
import traceback  # noqa: F401  (used by run_one for internal errors)
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

from cereal import checker, explorer, lang  # noqa: F401  (called by the implementation)
from cereal.checker import CheckerStats, StateSet
from cereal.explorer import Exploration, Step
from cereal.lang import LangError, Program  # noqa: F401  (LangError is caught by run_one)
from cereal.model import Universe

__all__ = [
    "EXIT_SAFE",
    "EXIT_UNSAFE",
    "EXIT_REJECTED",
    "EXIT_INTERNAL",
    "EXIT_CHECK_MISMATCH",
    "SAFE_TEXT",
    "UNSAFE_TEXT",
    "REJECTED_TEXT",
    "INTERNAL_TEXT",
    "NOTE_PREFIX",
    "EXPECTED_SUFFIX",
    "MISSING_EXPECTED",
    "UNREADABLE_EXPECTED",
    "Report",
    "Disagreement",
    "analyze",
    "verdict_line",
    "render",
    "render_trace",
    "render_wp",
    "render_stats",
    "expand_paths",
    "run_one",
    "read_expected",
    "golden_rows",
    "check_examples",
    "format_check_table",
    "build_arg_parser",
    "main",
]

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Exit codes (decision D13). With several files main() returns the maximum,
# so 1 always means "some program is UNSAFE and nothing worse happened".
EXIT_SAFE = 0  # every program is SAFE (also: --check found no mismatch)
EXIT_UNSAFE = 1  # some program is UNSAFE
EXIT_REJECTED = 2  # rejected input (LangError), unreadable file, or usage error
EXIT_INTERNAL = 3  # checker/explorer disagreement or any unexpected exception
EXIT_CHECK_MISMATCH = 4  # --check: some output differs from its .expected file

# First words of the four forms of the verdict line (decision D12):
#   SAFE | UNSAFE (rule N), run L1, L2, ... | REJECTED line N: <category>
#   | INTERNAL ERROR: <text>
SAFE_TEXT = "SAFE"
UNSAFE_TEXT = "UNSAFE"
REJECTED_TEXT = "REJECTED"
INTERNAL_TEXT = "INTERNAL ERROR"

#: Prefix of every note written to stderr (notes come from Program.notes, D10).
NOTE_PREFIX = "note: "

#: Suffix of the golden file next to a program: examples/table/B.py ->
#: examples/table/B.expected.
EXPECTED_SUFFIX = ".expected"

#: Placeholder for the "expected" column when the golden file does not exist.
MISSING_EXPECTED = "<missing .expected file>"

#: Placeholder for the "expected" column when the golden file is not UTF-8
#: (typically UTF-16 written by Windows PowerShell 5.1's ">" redirection).
UNREADABLE_EXPECTED = "<unreadable .expected file: not UTF-8>"

#: Characters that make a command-line argument a wildcard pattern.
WILDCARD_CHARS = "*?"


# ---------------------------------------------------------------------------
# Report and errors
# ---------------------------------------------------------------------------


@dataclass
class Report:
    """Everything the CLI knows about one analysed program.

    Description:
        The result of analyze(): the parsed program, its universe, the
        checker's verdict and statistics, and the explorer's search result
        from s0. The verdict comes from the checker; the rule and the run
        come from the explorer (D3; proposal Section 3, "Explorer").

    Attributes:
        path (str): the file the program came from, used in messages only;
            "" when the program did not come from a file.
        program (Program): the parsed program.
        universe (Universe): the ONE universe that both tools were given.
        safe (bool): the checker's verdict, s0 in wp(P, S).
        exploration (Exploration): the explorer's BFS result from s0
            (explorer.explore(p, u), full=False). Its error field is the
            shortest error run chosen by the tie-break of D2, or None.
        checker_stats (CheckerStats): statistics of the Checker object that
            computed the verdict (rounds of every loop fixpoint, number of
            wp calls); used by --stats.
        notes (tuple[str, ...]): human-readable notes for stderr; at least
            program.notes (one per condition read as maybe(), D10).

    Representation invariant:
        safe == (exploration.error is None) (analyze raises Disagreement
        otherwise); universe contains every token and buffer of program
        (normally universe == Universe.of(program)); every note is one line
        without a trailing newline.

    Abstraction function:
        Report(path, p, u, safe, e, st, n) represents "program p from path is
        SAFE (safe) or UNSAFE with the shortest error run e.error", together
        with the evidence (wp statistics st, explored configurations of e)
        and the notes n.

    Mutability:
        Mutable dataclass, but treated as read-only after analyze() returns.
    """

    path: str
    program: Program
    universe: Universe
    safe: bool
    exploration: Exploration
    checker_stats: CheckerStats
    notes: Tuple[str, ...]


class Disagreement(RuntimeError):
    """The checker and the explorer disagree on one program (exit code 3).

    Description:
        Raised by analyze() when the checker says SAFE but the explorer found
        an error run, or the checker says UNSAFE but the explorer found no
        error. That contradicts Result 2, so it is always a bug in
        checker.py, in explorer.py, or in a helper that only one of them uses
        (e.g. model.nic_closure). The CLI prints "INTERNAL ERROR: <str(e)>"
        and exits with EXIT_INTERNAL (D12, D13).

    Attributes:
        path (str): the file of the program ("" if unknown).
        safe (bool): the checker's verdict (s0 in wp(P, S)).
        exploration (Exploration): the explorer's result from s0.

    Representation invariant:
        safe == (exploration.error is not None), i.e. the two tools really
        disagree.

    Abstraction function:
        Disagreement(path, safe, e) represents "Result 2 fails for the
        program in path: the checker says safe, the explorer says e".

    Mutability:
        Immutable after construction (by convention).
    """

    path: str
    safe: bool
    exploration: Exploration

    def __init__(self, safe: bool, exploration: Exploration, path: str = "") -> None:
        """Create the error.

        Description:
            Store both verdicts and the file name.

        Input:
            safe (bool): the checker's verdict.
            exploration (Exploration): the explorer's result from s0.
            path (str): the program's file, "" if unknown.

        Output:
            None.

        Requires:
            safe == (exploration.error is not None).

        Modifies:
            self.

        Effects:
            self.safe, self.exploration and self.path are set; the exception
            message (args[0]) equals str(self).

        Raises:
            None.

        Spec:
            docs/semantics.md section 10 (INTERNAL ERROR line); decision D13.
        """
        # How to implement:
        #   1. Assign the three attributes.
        #   2. Call super().__init__(<message>) with the text that __str__
        #      returns, so that tracebacks show it too.
        raise NotImplementedError("TODO(CG): cli.Disagreement.__init__")

    def __str__(self) -> str:
        """Return the one-line description printed after "INTERNAL ERROR: ".

        Description:
            Say what each tool answered, e.g.
            "checker and explorer disagree: checker says SAFE, explorer found
            UNSAFE (rule 1), run 1, 2" or
            "checker and explorer disagree: checker says UNSAFE, explorer
            found no error".

        Input:
            None.

        Output:
            str: one ASCII line, without a trailing newline.

        Requires:
            None.

        Modifies:
            Nothing.

        Effects:
            None (pure).

        Raises:
            None.

        Spec:
            docs/semantics.md section 10; decision D12.
        """
        # How to implement:
        #   1. checker_text = "SAFE" if self.safe else "UNSAFE".
        #   2. run = self.exploration.error; explorer_text = "found no error"
        #      if run is None else
        #      f"found UNSAFE (rule {run.rule}), run {explorer.format_run(run)}".
        #   3. return f"checker and explorer disagree: checker says "
        #             f"{checker_text}, explorer {explorer_text}".
        # Pitfalls:
        #   - Do not include the path: run_one/main add the "<path>: " prefix
        #     when several files are checked, and the path would appear twice.
        raise NotImplementedError("TODO(CG): cli.Disagreement.__str__")


# ---------------------------------------------------------------------------
# Analysis and rendering
# ---------------------------------------------------------------------------


def analyze(p: Program, *, path: str = "", u: Optional[Universe] = None) -> Report:
    """Run the checker and the explorer on one program and cross-check them.

    Description:
        Build ONE Universe (or use u), compute the checker's verdict
        s0 in wp(P, S) with a checker.Checker object (so that its statistics
        are kept for --stats), run the explorer's BFS from s0, and require the
        two answers to agree (Result 2). This is the only place where the CLI
        touches the two tools.

    Input:
        p (Program): a parsed program.
        path (str): the file name, for messages only; "" if none.
        u (Universe | None): the universe to use; None means Universe.of(p).

    Output:
        Report: path, p, the universe, the verdict, the exploration from s0,
        the checker statistics and the notes (p.notes).

    Requires:
        u is None or u contains every token and buffer name of p.

    Modifies:
        Nothing observable (model.py and checker.py may fill internal caches).

    Effects:
        Returns Report(path, p, u, safe, exploration, ck.stats, p.notes) where
        safe == (u.sigma0() in the checker's wp(p.body, S)) and exploration
        == explorer.explore(p, u). Prints nothing.

    Raises:
        Disagreement: if safe != (exploration.error is None).
        checker.InvariantViolation: if a loop fixpoint needs more than
            |S| + 1 rounds (a checker bug; run_one maps it to exit code 3).
        Exception: any other exception of the tools propagates unchanged
            (run_one maps it to exit code 3).

    Example:
        For the program of examples/table/B.py, analyze(p).safe is False and
        verdict_line(analyze(p)) == "UNSAFE (rule 1), run 1, 2".

    Spec:
        docs/semantics.md sections 7 (SAFE) and 9 (runs); proposal Result 2
        and Figure 1; docs/architecture.md section 3 (data flow).
    """
    # How to implement:
    #   1. if u is None: u = Universe.of(p).
    #   2. ck = checker.Checker(u)
    #      safe = u.sigma0() in ck.wp(p.body, ck.S)       (ck.S is the whole S)
    #      (not checker.is_safe(p, u): it hides the Checker and its stats).
    #   3. exploration = explorer.explore(p, u)          (from s0, full=False)
    #   4. if safe != (exploration.error is None):
    #          raise Disagreement(safe, exploration, path)
    #   5. return Report(path, p, u, safe, exploration, ck.stats, tuple(p.notes)).
    # Pitfalls:
    #   - Give the SAME u object to both tools. Result 2 assumes one state
    #     space, and the token order inside a State (sorted by name, D2) must
    #     be identical on both sides.
    #   - Do not use assert for the agreement check: "python -O" removes it.
    #   - Do not catch exceptions here; run_one decides the exit code.
    raise NotImplementedError("TODO(CG): cli.analyze")


def verdict_line(r: Report) -> str:
    """Return the one-line verdict for an analysed program (decision D12).

    Description:
        "SAFE" when the program is safe; otherwise
        "UNSAFE (rule N), run L1, L2, ..." where N and the run are those of
        the explorer's shortest error run: NIC steps are printed as "NIC t"
        (D1), the run is the least step sequence among the shortest error
        runs (D2), and N is the rule that this run breaks (D3).

    Input:
        r (Report): an analysed program.

    Output:
        str: the verdict line, ASCII, without a trailing newline.

    Requires:
        r.safe == (r.exploration.error is None) (guaranteed by analyze).

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Example:
        For examples/table/W.py: "UNSAFE (rule 1), run 1, 2, NIC t, 3, 4".

    Spec:
        docs/semantics.md sections 9 and 10; decisions D1, D2, D3, D12.
    """
    # How to implement:
    #   1. if r.safe: return SAFE_TEXT.
    #   2. run = r.exploration.error
    #      return f"{UNSAFE_TEXT} (rule {run.rule}), run {explorer.format_run(run)}"
    # Pitfalls:
    #   - Print SAFE/UNSAFE in capitals (the proposal typesets them in small
    #     caps; docs/semantics.md section 13 records the change).
    #   - Take the rule from the printed run, never from a separate search:
    #     the reported rule is the rule broken by the printed run (D3,
    #     example extra/shortest_rule_wins).
    #   - Never format the run here: explorer.format_run is the single
    #     definition of the run syntax ("1, 2, NIC t, 3, 4").
    raise NotImplementedError("TODO(CG): cli.verdict_line")


def render(r: Report, *, trace: bool = False, wp: bool = False, stats: bool = False) -> str:
    """Return the complete stdout text for one analysed program.

    Description:
        The verdict line, followed (in this order, each only when requested)
        by the --trace, --wp and --stats reports. Without options the result
        is exactly one line (D12), which is what the .expected goldens hold.

    Input:
        r (Report): an analysed program.
        trace (bool): append render_trace(r).
        wp (bool): append render_wp(r) (P2).
        stats (bool): append render_stats(r) (P2).

    Output:
        str: the lines joined with "\\n", WITHOUT a trailing newline.

    Requires:
        r was produced by analyze().

    Modifies:
        Nothing.

    Effects:
        None (pure). The first line is always verdict_line(r).

    Raises:
        None (render_wp may re-run the checker; see render_wp).

    Example:
        For examples/table/C.py: render(r) == "SAFE" and
        render(r, trace=True) == "SAFE\\nno error is reachable; configurations
        explored: 5" (5 == r.exploration.n_configs: the start, the state
        after line 1, its NIC t successor, and the two finished
        configurations).

    Spec:
        docs/semantics.md section 10; decision D12.
    """
    # How to implement:
    #   1. parts = [verdict_line(r)].
    #   2. if trace: parts.append(render_trace(r)).
    #   3. if wp: parts.append(render_wp(r)).
    #   4. if stats: parts.append(render_stats(r)).
    #   5. return "\n".join(parts).
    # Pitfalls:
    #   - Never add anything to the first line: tests/test_examples.py and
    #     --check compare it with the goldens.
    raise NotImplementedError("TODO(CG): cli.render")


def render_trace(r: Report) -> str:
    """Return the --trace report: the printed run, one step per line.

    Description:
        "One concrete run to follow by hand" (proposal Section 1). For an
        UNSAFE program, line 0 shows the start state s0 and each following
        line shows one step of the printed run and the state after it; the
        last line shows the error. Exact format (ASCII, one line per step):
            0. start -> t=idle u=idle
            1. line 1: t = send(x) -> t=fly(x) u=idle
            2. line 2: u = send(x) -> t=fly(x) u=fly(x)
            3. NIC t -> t=fin(x) u=fly(x)
            4. line 3: wait(t) -> t=idle u=fly(x)
            5. line 4: x = 1 -> ERROR (rule 1): x is written while u=fly(x)
        (examples/table/W.py). A test step also shows the branch taken:
            2. line 2: if done(t): [false] -> t=fly(x)
        For a SAFE program the report is the single line
            no error is reachable; configurations explored: N
        where N is r.exploration.n_configs.

    Input:
        r (Report): an analysed program.

    Output:
        str: the report, lines joined with "\\n", no trailing newline.

    Requires:
        r was produced by analyze().

    Modifies:
        Nothing.

    Effects:
        None (pure). The step numbers count every step, NIC steps included
        (D1), so the last number equals the length of the printed run.

    Raises:
        None.

    Spec:
        docs/semantics.md sections 9 and 10; decisions D1, D12; proposal
        Section 1 ("Benefit").
    """
    # How to implement:
    #   1. If r.exploration.error is None: return
    #      f"no error is reachable; configurations explored: {r.exploration.n_configs}".
    #   2. run = r.exploration.error; u = r.universe.
    #      lines = [f"0. start -> {u.fmt_state(run.states[0])}"].
    #   3. explorer.ErrorRun.states[j] is the state BEFORE run.steps[j]
    #      (len(states) == len(steps), states[0] is s0), so the state AFTER
    #      the i-th step (1-based, not the last) is run.states[i]:
    #      for i, step in enumerate(run.steps, 1):
    #          what = _describe_step(r.program, step)
    #          if i < len(run.steps):
    #              lines.append(f"{i}. {what} -> {u.fmt_state(run.states[i])}")
    #          else:   (the last step is the error edge)
    #              lines.append(f"{i}. {what} -> ERROR (rule {run.rule}): {run.reason}")
    #   4. return "\n".join(lines).
    # Pitfalls:
    #   - The state shown after a step is the state AFTER it; the error line
    #     shows no state (the error step has no successor state).
    #   - Source lines may contain non-ASCII text (comments, strings);
    #     _describe_step sanitises it with _ascii().
    raise NotImplementedError("TODO(CG): cli.render_trace")


def render_wp(r: Report) -> str:
    """Return the --wp report: wp(P, S) and the wp before each program point (P2).

    Description:
        Reproduces the hand computations of the proposal (Section 3,
        "Checker"), e.g. for the slides. First wp(P, S), the set of start
        states from which the program cannot go wrong, one state per line;
        then, from checker.annotate, the wp for the postcondition S before
        every program point (for a while test: the loop invariant). For
        examples/table/D.py (one token t, one buffer x):
            wp(P, S): 2 of 3 states (s0 is in it)
              t=idle
              t=fin(x)
            wp before each program point:
              line 1: {t=idle, t=fin(x)}
              line 2: {t=idle, t=fly(x), t=fin(x)}
              line 3: {t=idle, t=fin(x)}
        Line 3 is the proposal's wp(x = 1, S) = {idle, fin(x)}, line 2 its
        wp(wait(t); x = 1, S) = S, and line 1 is wp(D, S), which is not S:
        from fly(x) the send on line 1 breaks rule 2. An empty wp(P, S) is
        printed as the header followed by the line "  {}"; an empty set in
        the second part as "{}". The second part (including its title line)
        is left out when the program has no program point (the empty
        program).

    Input:
        r (Report): an analysed program.

    Output:
        str: the report, lines joined with "\\n", no trailing newline, ASCII.

    Requires:
        r was produced by analyze().

    Modifies:
        Nothing observable (the checker may fill caches).

    Effects:
        None observable. Inside every set the states appear in
        r.universe.all_states() order (idle before fly before fin), never in
        set iteration order; the program points appear sorted by line.

    Raises:
        checker.InvariantViolation: as analyze() (cannot happen when analyze
            succeeded on the same program and universe).

    Example:
        For examples/table/B.py ("t = send(x)" / "x = 1"):
            wp(P, S): 0 of 3 states (s0 is not in it)
              {}
            wp before each program point:
              line 1: {}
              line 2: {t=idle, t=fin(x)}

    Spec:
        proposal Section 3 ("Checker"); docs/semantics.md section 8
        (worked examples 8.4); docs/architecture.md section 6 (checker.py:
        annotate is for --wp).
    """
    # How to implement:
    #   1. u = r.universe; w = checker.wp(r.program, None, u)    (q = None means S).
    #   2. ordered = [s for s in u.all_states() if s in w].
    #   3. header = f"wp(P, S): {len(ordered)} of {len(u.all_states())} states "
    #               f"(s0 is {'in' if u.sigma0() in w else 'not in'} it)".
    #   4. lines = [header] + (["  " + u.fmt_state(s) for s in ordered] or ["  {}"]).
    #   5. points = checker.annotate(r.program, u)        (list of (line, StateSet))
    #      if points: lines.append("wp before each program point:") and, for
    #      each (line, ws): lines.append(f"  line {line}: {_fmt_set(u, ws)}").
    #   6. return "\n".join(lines).
    # Pitfalls:
    #   - Never iterate a frozenset of states directly: its order depends on
    #     string hashing, which changes between processes (PYTHONHASHSEED).
    #     _fmt_set walks u.all_states() instead.
    #   - "s0 is in it" must agree with r.safe; do not re-derive the verdict
    #     from anything else.
    raise NotImplementedError("TODO(CG): cli.render_wp")


def _fmt_set(u: Universe, states: StateSet) -> str:
    """Format a set of states as one ASCII line, in a reproducible order.

    Description:
        "{" + the states of the set, each formatted with u.fmt_state and
        listed in u.all_states() order, separated by ", " + "}"; the empty
        set is "{}".

    Input:
        u (Universe): the universe the states belong to.
        states (StateSet): a set of states of u.

    Output:
        str: e.g. "{t=idle, t=fin(x)}", "{t=idle u=idle, t=fin(x) u=idle}"
        or "{}".

    Requires:
        states is a subset of the states of u.

    Modifies:
        Nothing.

    Effects:
        None (pure). The result does not depend on PYTHONHASHSEED.

    Raises:
        None.

    Spec:
        docs/semantics.md section 4 (formatting of states); decision D12
        (ASCII only: "{}" is the empty set).
    """
    # How to implement:
    #   1. inside = [u.fmt_state(s) for s in u.all_states() if s in states]
    #   2. return "{" + ", ".join(inside) + "}"
    raise NotImplementedError("TODO(CG): cli._fmt_set")


def render_stats(r: Report) -> str:
    """Return the --stats report: the measured sizes against Result 3 (P2).

    Description:
        Shows, for this program, the quantities that Result 3 bounds, next
        to their bounds. For examples/table/L1.py:
            |S| = 3 = (1 + 2*1) ** 1 (tokens: t; buffers: x)
            program points: 4
            loop at line 1: 3 rounds, 2 strict decreases (bounds 4 and 3)
            wp calls: 11
            configurations: 11 (bound program points * |S| = 12); continuations: 4 (bound 4)
            the search for the printed run stopped after 8 configurations
        - One "loop at line L" line per entry of
          r.checker_stats.loop_rounds, i.e. per fixpoint computation (an
          inner loop is solved once per round of the enclosing loop, so the
          same line may appear several times); "loops: none" when there is
          none. The bounds are |S| + 1 rounds and |S| strict decreases.
        - "wp calls" is r.checker_stats.wp_calls (recursive calls included;
          the number depends on the implementation, not on the machine).
        - The configuration line counts every configuration reachable from
          s0, i.e. a full exploration: r.exploration itself for a SAFE
          program (a search without error visits everything), and
          explorer.explore(r.program, r.universe, full=True) for an UNSAFE
          one, whose BFS stopped at the first error; for an UNSAFE program
          the last line gives the size of that stopped search
          (r.exploration.n_configs).

    Input:
        r (Report): an analysed program.

    Output:
        str: the report, lines joined with "\\n", no trailing newline, ASCII.

    Requires:
        r was produced by analyze().

    Modifies:
        Nothing.

    Effects:
        None (pure; for an UNSAFE program it runs one more exploration).

    Raises:
        None.

    Spec:
        proposal Result 3; docs/semantics.md section 8.5 (bounds, including
        the corrected round bound |S| + 1 of section 13, item 2).
    """
    # How to implement:
    #   1. u = r.universe; n = u.state_count(); nb = len(u.buffers); nt = len(u.tokens).
    #   2. Line 1: f"|S| = {n} = (1 + 2*{nb}) ** {nt} (tokens: {' '.join(u.tokens) or '-'};"
    #              f" buffers: {' '.join(u.buffers) or '-'})".
    #   3. pp = lang.program_points(r.program); line 2: f"program points: {pp}".
    #   4. Every entry of r.checker_stats.loop_rounds is a tuple
    #      (while line, rounds, strict decreases, |S|) (checker.CheckerStats):
    #      for line, rounds, decreases, _n in r.checker_stats.loop_rounds:
    #          f"loop at line {line}: {rounds} rounds, {decreases} strict"
    #          f" decreases (bounds {n + 1} and {n})"
    #      If the list is empty: "loops: none".
    #   5. f"wp calls: {r.checker_stats.wp_calls}".
    #   6. full = r.exploration if r.exploration.error is None
    #             else explorer.explore(r.program, u, full=True)
    #      f"configurations: {full.n_configs} (bound program points * |S| ="
    #      f" {pp * n}); continuations: {full.n_conts} (bound {pp})".
    #   7. If r.exploration.error is not None: f"the search for the printed run"
    #      f" stopped after {r.exploration.n_configs} configurations".
    #   8. return "\n".join(lines).
    # Pitfalls:
    #   - Report the numbers; do not judge them here. compare.check_bounds is
    #     the place that checks the bounds on thousands of programs.
    #   - Compare a FULL exploration with the bound: a search stopped at the
    #     first error says nothing about the bound.
    raise NotImplementedError("TODO(CG): cli.render_stats")


def _describe_step(p: Program, step: Step) -> str:
    """Return the text of one step for --trace, without its state.

    Description:
        "NIC t" for a NIC step; "line L: <source text of line L>" for an
        action; "line L: <source text> [true]" or "... [false]" for a test
        (the branch taken).

    Input:
        p (Program): the program the step belongs to (for p.lines).
        step (Step): one step of an explorer run.

    Output:
        str: ASCII text, without a trailing newline.

    Requires:
        step.line, when not None, is a line of p (1 <= line <= len(p.lines)).

    Modifies:
        Nothing.

    Effects:
        None (pure). The source text is p.lines[line - 1] with surrounding
        whitespace removed and non-ASCII characters escaped by _ascii().

    Raises:
        None.

    Example:
        _describe_step(p, NIC step of t) == "NIC t";
        _describe_step(p, test step of line 2, branch False) ==
        "line 2: if done(t): [false]".

    Spec:
        docs/semantics.md section 10 (trace format); decision D1.
    """
    # How to implement:
    #   1. if step.kind == explorer.STEP_NIC: return step.label()   ("NIC t").
    #   2. text = _ascii(p.lines[step.line - 1].strip()).
    #   3. if step.kind == explorer.STEP_TEST:
    #          text += " [true]" if step.branch else " [false]".
    #   4. return f"line {step.line}: {text}".
    # Pitfalls:
    #   - Do not try to strip comments from the source line ("#" can occur
    #     inside a string); the text is informative only.
    raise NotImplementedError("TODO(CG): cli._describe_step")


def _ascii(text: str) -> str:
    """Return text with every non-ASCII character escaped.

    Description:
        Decision D12 requires ASCII-only output: on Windows, stdout that is
        piped or redirected uses the ANSI code page, and printing a character
        outside it raises UnicodeEncodeError. Non-ASCII text can enter the
        output only through text that comes from outside the tool: paths,
        source lines (--trace), notes and rejection details (which quote the
        source) and exception messages (INTERNAL ERROR).

    Input:
        text (str): any text.

    Output:
        str: text where each non-ASCII character is replaced by its Python
        backslash escape: "\\xNN" below U+0100 (U+00E9 -> "\\xe9"), "\\uNNNN"
        below U+10000 (U+4E2D -> "\\u4e2d"), "\\UNNNNNNNN" above.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure). ASCII text is returned unchanged.

    Raises:
        None.

    Spec:
        decision D12; docs/architecture.md section 8 (Windows notes).
    """
    # How to implement:
    #   1. return text.encode("ascii", "backslashreplace").decode("ascii")
    raise NotImplementedError("TODO(CG): cli._ascii")


def _prefix_lines(text: str, prefix: str) -> str:
    """Put a prefix in front of every line of a text.

    Description:
        Used by main() when several files are checked: every stdout and
        stderr line of a file starts with "<path>: " (D12).

    Input:
        text (str): lines, each ending with "\\n" (or "" for no output).
        prefix (str): the prefix, e.g. "examples/table/B.py: ".

    Output:
        str: the same lines, each starting with prefix and ending with "\\n";
        "" when text is "".

    Requires:
        text is "" or ends with "\\n".

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Example:
        _prefix_lines("SAFE\\n", "a.py: ") == "a.py: SAFE\\n".

    Spec:
        decision D12.
    """
    # How to implement:
    #   1. return "".join(prefix + line + "\n" for line in text.splitlines())
    raise NotImplementedError("TODO(CG): cli._prefix_lines")


# ---------------------------------------------------------------------------
# Files, goldens and the command line
# ---------------------------------------------------------------------------


def expand_paths(args: Sequence[str]) -> List[Path]:
    """Turn command-line arguments into the list of program files to check.

    Description:
        Expands each argument, in the order given:
          - an existing directory -> every *.py file below it, recursively,
            sorted by the POSIX form of the path;
          - an argument containing "*" or "?" -> the matches of glob.glob
            (with recursive=True, so "**" works), sorted the same way; a
            matching directory is expanded like a directory argument; a
            pattern without any match is kept literally, so that run_one
            reports it as an unreadable file (exit code 2), as a POSIX shell
            would;
          - anything else -> Path(arg) unchanged (it need not exist).
        The CLI expands patterns itself because PowerShell and cmd.exe do
        not.

    Input:
        args (Sequence[str]): the positional command-line arguments.

    Output:
        list[Path]: the files, in argument order; duplicates are kept.

    Requires:
        None.

    Modifies:
        Nothing (reads the file system only).

    Effects:
        Deterministic: the same arguments on the same file tree give the same
        list on Windows and on Linux.

    Raises:
        None.

    Example:
        expand_paths(["examples/table"]) == [Path("examples/table/B.py"),
        Path("examples/table/C.py"), ..., Path("examples/table/W.py")].

    Spec:
        docs/architecture.md sections 6 and 8 (Windows notes).
    """
    # How to implement:
    #   1. result = []. Let below(d) be
    #      sorted((q for q in d.rglob("*.py") if q.is_file()), key=Path.as_posix).
    #   2. For each arg:
    #        p = Path(arg)
    #        if p.is_dir(): result += below(p)
    #        elif any(c in arg for c in WILDCARD_CHARS):
    #            matches = sorted((Path(m) for m in glob.glob(arg, recursive=True)),
    #                             key=Path.as_posix)
    #            if not matches: result.append(p)          (kept literally)
    #            for m in matches: result += below(m) if m.is_dir() else [m]
    #        else: result.append(p).
    #   3. return result.
    # Pitfalls:
    #   - Sort by q.as_posix() (case-sensitive string order). sorted() on
    #     Path objects is case-INsensitive on Windows only, so the order
    #     would differ between the two CI systems.
    #   - Do not filter suffixes of plain file arguments: "cli prog.txt" is a
    #     legal request.
    #   - glob also interprets "[...]" once a pattern contains "*" or "?";
    #     that is acceptable.
    raise NotImplementedError("TODO(CG): cli.expand_paths")


def run_one(
    path: Path, *, trace: bool = False, wp: bool = False, stats: bool = False
) -> Tuple[str, str, int]:
    """Check one program file and return its stdout, stderr and exit code.

    Description:
        Parse the file, analyse it and render the result, mapping every
        failure to the output and exit code of decisions D12 and D13:
          - SAFE / UNSAFE: stdout render(r, ...); exit 0 / 1; every note of
            r.notes goes to stderr as "note: <note>";
          - lang.LangError: stdout "REJECTED line N: <category>"; stderr
            "error: " + str(err) (which includes the detail); exit 2;
          - OSError or UnicodeDecodeError while reading: stdout empty; stderr
            "error: cannot read <path>: <reason>", e.g. "No such file or
            directory" or "not a UTF-8 file (invalid start byte at byte 0)"
            (a UTF-16 file written by PowerShell's ">"); exit 2;
          - Disagreement or any other exception (including NotImplementedError
            while the skeleton is unfinished): stdout
            "INTERNAL ERROR: <text>", where <text> is str(err) for a
            Disagreement and "<exception type name>: <message>" for any other
            exception (e.g. "INTERNAL ERROR: RuntimeError: injected failure"),
            escaped by _ascii; stderr the traceback; exit 3.

    Input:
        path (Path): the program file.
        trace (bool): add the --trace report after the verdict line.
        wp (bool): add the --wp report (P2).
        stats (bool): add the --stats report (P2).

    Output:
        tuple[str, str, int]: (stdout text, stderr text, exit code). Each text
        is "" or a sequence of lines that each end with "\\n", ready to be
        written verbatim; both texts are ASCII-only.

    Requires:
        None.

    Modifies:
        Nothing (reads the file; writes nothing; prints nothing).

    Effects:
        Never raises for a bad program or file: every outcome is encoded in
        the returned triple. Without options the stdout text is exactly one
        line (D12).

    Raises:
        None (KeyboardInterrupt and SystemExit are not caught).

    Example:
        run_one(Path("examples/table/B.py")) ==
        ("UNSAFE (rule 1), run 1, 2\\n", "", 1).

    Spec:
        docs/semantics.md section 10; decisions D10, D12, D13.
    """
    # How to implement:
    #   1. try: p = lang.parse_file(path)
    #      except LangError as err:
    #          return (f"{REJECTED_TEXT} line {err.line}: {err.category}\n",
    #                  _ascii(f"error: {err}") + "\n", EXIT_REJECTED)
    #      except UnicodeDecodeError as err:
    #          reason = f"not a UTF-8 file ({err.reason} at byte {err.start})"
    #      except OSError as err:
    #          reason = err.strerror or str(err)
    #      (for both: return ("", _ascii(f"error: cannot read {path.as_posix()}:"
    #       f" {reason}") + "\n", EXIT_REJECTED))
    #      except Exception as err:  -> the internal-error triple of step 3.
    #   2. try: r = analyze(p, path=path.as_posix())
    #             out = render(r, trace=trace, wp=wp, stats=stats)
    #      except Disagreement as err: text = str(err)
    #      except Exception as err: text = f"{type(err).__name__}: {err}"
    #   3. Internal-error triple: (f"{INTERNAL_TEXT}: {_ascii(text)}\n",
    #      _ascii(traceback.format_exc()), EXIT_INTERNAL).
    #   4. Success: err_text = "".join(NOTE_PREFIX + _ascii(n) + "\n" for n in r.notes)
    #      return (_ascii(out) + "\n", err_text, EXIT_SAFE if r.safe else EXIT_UNSAFE).
    # Pitfalls:
    #   - Catch LangError BEFORE the generic Exception, and catch
    #     UnicodeDecodeError explicitly: it is a ValueError, not an OSError
    #     (a UTF-16 file written by PowerShell's ">" raises it).
    #   - The REJECTED line holds only line and category; the detail text may
    #     change freely and must not reach the goldens (docs/semantics.md
    #     sections 10.1 and 11). --trace adds nothing to a rejected program.
    #   - Never let notes reach stdout: data_false_alarm's golden is one line.
    raise NotImplementedError("TODO(CG): cli.run_one")


def read_expected(path: Path) -> Optional[List[str]]:
    """Read the golden output that belongs to a program file.

    Description:
        Reads the sibling file with suffix EXPECTED_SUFFIX
        (examples/table/B.py -> examples/table/B.expected) and normalises it
        for comparison: decoded as "utf-8-sig" (a byte-order mark is
        tolerated), split into lines, trailing whitespace removed from every
        line, trailing empty lines dropped.

    Input:
        path (Path): the program file (not the .expected file).

    Output:
        list[str] | None: the normalised lines, or None when the .expected
        file does not exist.

    Requires:
        None.

    Modifies:
        Nothing (reads the file system only).

    Effects:
        None observable.

    Raises:
        UnicodeDecodeError: if the .expected file is not UTF-8 (e.g. UTF-16
            written by Windows PowerShell 5.1's ">"); golden_rows reports it
            as UNREADABLE_EXPECTED.
        OSError: if the file exists but cannot be read.

    Example:
        A file containing "SAFE\\r\\n\\r\\n" gives ["SAFE"].

    Spec:
        docs/architecture.md section 8 (Windows notes: utf-8-sig, CRLF);
        docs/semantics.md section 10.
    """
    # How to implement:
    #   1. golden = path.with_suffix(EXPECTED_SUFFIX); if not golden.is_file(): return None.
    #   2. text = golden.read_text(encoding="utf-8-sig").
    #   3. lines = [line.rstrip() for line in text.splitlines()].
    #   4. while lines and lines[-1] == "": lines.pop().
    #   5. return lines.
    # Pitfalls:
    #   - Use "utf-8-sig", never "utf-8": a BOM written by
    #     Set-Content -Encoding UTF8 would otherwise become part of "SAFE".
    #   - splitlines() also removes "\r", so CRLF checkouts compare equal.
    raise NotImplementedError("TODO(CG): cli.read_expected")


def golden_rows(paths: Sequence[Path]) -> List[Tuple[Path, str, str, bool]]:
    """Compare the output of every program with its golden file.

    Description:
        For each program, run it like the CLI without options (run_one) and
        compare the FIRST stdout line, with trailing whitespace removed, with
        the normalised lines of its .expected file (read_expected). The
        comparison is line by line: the golden must consist of exactly that
        one line. This is the single implementation of the golden comparison;
        --check prints these rows and check_examples filters them.

    Input:
        paths (Sequence[Path]): program files (usually from expand_paths).

    Output:
        list[tuple[Path, str, str, bool]]: one row (path, expected, actual,
        ok) per path, in input order. expected is the golden lines joined
        with "\\n", or MISSING_EXPECTED / UNREADABLE_EXPECTED; actual is the
        first stdout line ("" if there is none); ok tells whether they match.

    Requires:
        None.

    Modifies:
        Nothing (reads files; prints nothing).

    Effects:
        A missing or unreadable .expected file always gives ok == False.

    Raises:
        None.

    Spec:
        docs/semantics.md section 10; decision D12; proposal Section 3
        ("Evaluation": every example has its expected output and one command
        runs them all).
    """
    # How to implement:
    #   1. rows = []
    #   2. For each path:
    #        out, _err, _code = run_one(path)
    #        actual = out.splitlines()[0].rstrip() if out else ""
    #        actual_lines = [actual] if out else []
    #        try:
    #            expected_lines = read_expected(path)
    #            expected = (MISSING_EXPECTED if expected_lines is None
    #                        else "\n".join(expected_lines))
    #        except (OSError, UnicodeDecodeError):
    #            expected_lines, expected = None, UNREADABLE_EXPECTED
    #        ok = expected_lines is not None and expected_lines == actual_lines
    #        rows.append((path, expected, actual, ok))
    #   3. return rows.
    # Pitfalls:
    #   - Compare lists of lines, not raw strings: an extra line in the
    #     golden must be a mismatch, a final newline must not.
    #   - Never use --trace output here; goldens cover the verdict line only.
    raise NotImplementedError("TODO(CG): cli.golden_rows")


def check_examples(paths: Sequence[Path]) -> List[Tuple[Path, str, str]]:
    """Return every program whose output differs from its .expected file.

    Description:
        The golden check used by tests/test_examples.py and by --check: the
        rows of golden_rows(paths) that do not match, including programs
        whose .expected file is missing or unreadable.

    Input:
        paths (Sequence[Path]): program files.

    Output:
        list[tuple[Path, str, str]]: (path, expected, actual) for every
        mismatch, in input order; [] when every output matches.

    Requires:
        None.

    Modifies:
        Nothing (reads files; prints nothing).

    Effects:
        check_examples(paths) == [(p, e, a) for (p, e, a, ok) in
        golden_rows(paths) if not ok].

    Raises:
        None.

    Example:
        check_examples([Path("examples/table/B.py")]) == [] once the tools
        work. While cli.py works but another module is unfinished, the
        actual text is a line such as
        "INTERNAL ERROR: NotImplementedError: TODO(BK): lang.parse_file".

    Spec:
        docs/semantics.md section 10; proposal Section 3 ("Evaluation").
    """
    # How to implement:
    #   1. return [(p, e, a) for (p, e, a, ok) in golden_rows(paths) if not ok]
    raise NotImplementedError("TODO(CG): cli.check_examples")


def format_check_table(rows: Sequence[Tuple[Path, str, str, bool]]) -> str:
    """Format the rows of golden_rows as the --check table.

    Description:
        One row per program, a two-line explanation under each mismatch, and
        a summary line:
            ok        examples/table/B.py
            MISMATCH  examples/table/W.py
                      expected: UNSAFE (rule 1), run 1, 2, NIC t, 3, 4
                      actual:   UNSAFE (rule 1), run 1, 2, 3, 4
            31/32 outputs match their .expected files

    Input:
        rows (Sequence[tuple[Path, str, str, bool]]): rows from golden_rows.

    Output:
        str: the table, lines joined with "\\n", no trailing newline, ASCII.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure). Paths are printed in POSIX form (forward slashes), so
        the table is identical on Windows and Linux.

    Raises:
        None.

    Spec:
        docs/architecture.md section 6 (cli.py, --check); decision D12.
    """
    # How to implement:
    #   1. For each (path, expected, actual, ok):
    #        lines.append(f"{'ok' if ok else 'MISMATCH':<8}  {_ascii(path.as_posix())}")
    #        if not ok: lines += [f"{'':<8}  expected: {expected}",
    #                             f"{'':<8}  actual:   {actual}"]
    #      (a multi-line expected or actual text is printed with each extra
    #      line indented by exactly 20 spaces, i.e. aligned under the text
    #      after "expected: "; tests/test_cli.py CHECK_CASES pins this).
    #   2. n_ok = number of ok rows; lines.append(
    #        f"{n_ok}/{len(rows)} outputs match their .expected files").
    #   3. return "\n".join(lines).
    raise NotImplementedError("TODO(CG): cli.format_check_table")


def build_arg_parser() -> argparse.ArgumentParser:
    """Build the argument parser of the command line.

    Description:
        Usage: cereal PATH [PATH ...] [--trace] [--check] [--wp] [--stats]
        (also "python -m cereal.cli ..." and "python -m cereal ...").
          PATH     a program file, a directory (every *.py below it) or a
                   wildcard pattern (expanded by the CLI itself).
          --trace  print the printed run step by step with the state after
                   each step (P1, for the demo).
          --check  compare each output with its .expected file and print a
                   table; exit code 4 on any mismatch.
          --wp     print wp(P, S) and the wp before each program point
                   (P2).
          --stats  print |S|, loop rounds and configurations against the
                   bounds of Result 3 (P2).
        --trace, --wp and --stats may be combined; their reports follow
        the verdict line in this order.
        The epilog lists the exit codes of decision D13.

    Input:
        None.

    Output:
        argparse.ArgumentParser: a new parser whose namespace has the fields
        paths (list[str]), trace, check, wp, stats (bool).

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure; a new parser per call).

    Raises:
        None.

    Spec:
        docs/semantics.md section 10; decision D13; docs/architecture.md
        section 6.
    """
    # How to implement:
    #   1. parser = argparse.ArgumentParser(prog="cereal", allow_abbrev=False,
    #          description="Static checker for writes to in-flight buffers in "
    #                      "zero-copy sends.",
    #          epilog="exit codes: 0 SAFE, 1 UNSAFE, 2 rejected input or usage "
    #                 "error, 3 internal error, 4 --check mismatch")
    #   2. parser.add_argument("paths", nargs="+", metavar="PATH", help=...).
    #   3. One add_argument(..., action="store_true", help=...) for each of
    #      --trace, --check, --wp, --stats.
    #   4. return parser.
    # Pitfalls:
    #   - allow_abbrev=False: otherwise "--c" or "--st" are silently accepted.
    #   - Keep help texts ASCII (argparse prints them on the console).
    #   - prog="cereal" matches the console script of pyproject.toml.
    raise NotImplementedError("TODO(CG): cli.build_arg_parser")


def main(argv: Optional[Sequence[str]] = None) -> int:
    """Run the command line and return the exit code.

    Description:
        Parses the arguments, expands the paths and then either
          - checks every file with run_one and writes its stdout and stderr
            text; with several files every line is prefixed with
            "<path>: " (POSIX form); the exit code is the maximum of the
            per-file codes (D13); or
          - with --check, prints format_check_table(golden_rows(paths)) on
            stdout (per-file stderr text, such as notes, is not printed) and
            returns 4 if any row is a mismatch, else 0.

    Input:
        argv (Sequence[str] | None): the arguments without the program name;
            None means sys.argv[1:].

    Output:
        int: the exit code (decision D13): 0 SAFE (or --check all matching),
        1 UNSAFE, 2 rejected input, unreadable file or usage error, 3
        internal error, 4 --check mismatch.

    Requires:
        None.

    Modifies:
        sys.stdout and sys.stderr (writes the output).

    Effects:
        Writes ASCII text only. Without options, stdout holds exactly one
        line per file (D12). --check combined with --trace, --wp or --stats
        is a usage error (exit 2). An argument list that expands to no file
        writes "error: no program files found" to stderr and returns 2.

    Raises:
        None (argparse's SystemExit for usage errors and --help is caught
        and turned into the returned code).

    Example:
        main(["examples/table/B.py"]) prints "UNSAFE (rule 1), run 1, 2" and
        returns 1; main(["examples", "--check"]) returns 0 when every golden
        matches.

    Spec:
        docs/semantics.md section 10; decisions D12, D13; docs/architecture.md
        section 6.
    """
    # How to implement:
    #   1. parser = build_arg_parser()
    #      try: args = parser.parse_args(argv)
    #      except SystemExit as stop: return int(stop.code or 0)
    #      (argparse exits with 2 on usage errors and 0 for --help).
    #   2. if args.check and (args.trace or args.wp or args.stats):
    #          write "error: --check cannot be combined with --trace, --wp or
    #          --stats" to stderr; return EXIT_REJECTED.
    #   3. paths = expand_paths(args.paths); if not paths: write
    #      "error: no program files found" to stderr; return EXIT_REJECTED.
    #   4. if args.check:
    #          rows = golden_rows(paths)
    #          sys.stdout.write(format_check_table(rows) + "\n")
    #          return EXIT_CHECK_MISMATCH if any(not ok for *_, ok in rows) else EXIT_SAFE
    #   5. code = EXIT_SAFE; several = len(paths) > 1
    #      for path in paths:
    #          out, err, c = run_one(path, trace=args.trace, wp=args.wp, stats=args.stats)
    #          if several: prefix = _ascii(path.as_posix()) + ": "
    #                      out, err = _prefix_lines(out, prefix), _prefix_lines(err, prefix)
    #          sys.stdout.write(out); sys.stdout.flush()
    #          sys.stderr.write(err); sys.stderr.flush()
    #          code = max(code, c)
    #   6. return code.
    # Pitfalls:
    #   - In --check mode the per-file verdict codes do not matter (UNSAFE
    #     examples are expected): only 0 or 4. CI runs
    #     "python -m cereal.cli examples --check" and needs 0.
    #   - Flush stdout before writing stderr so that, on a console, the notes
    #     of a file appear after its verdict line.
    #   - Never print with end="" tricks or non-ASCII characters; the texts
    #     from run_one already end with "\n".
    raise NotImplementedError("TODO(CG): cli.main")


if __name__ == "__main__":
    raise SystemExit(main())
