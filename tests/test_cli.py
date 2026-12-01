"""test_cli.py -- the command line: output forms, exit codes, paths, --check, --trace (P1).

Role:
    Tests cereal/cli.py, the last box of Figure 1, mostly from the outside
    (cli.main in-process, and "python -m ..." in a subprocess):
      - the four forms of the verdict line (SAFE, UNSAFE (rule N), run ...,
        REJECTED line N: <category>, INTERNAL ERROR: <text>) and the exit
        codes 0 to 4 of decision D13;
      - a simulated disagreement of the checker and the explorer, and other
        unexpected exceptions (INTERNAL ERROR, exit 3);
      - usage errors, unreadable, UTF-16, BOM and CRLF files;
      - notes on stderr while stdout stays one line (D10, D12);
      - several files: the "<path>: " prefix and the maximum exit code;
      - directory and wildcard expansion (expand_paths);
      - the --check table, read_expected, golden_rows and check_examples;
      - the exact --trace format (example W, docs/semantics.md section 10.3);
      - ASCII-only output, also for non-ASCII source text and file names;
      - analyze() and its Report; the P2 reports --wp and --stats;
      - the entry points "python -m cereal.cli" and "python -m cereal".

    Every test runs in a private temporary workspace (fixture workspace)
    with copies of some examples and the special files of WORKSPACE_FILES,
    and passes relative paths, so expected outputs contain no
    machine-dependent path. Which run and which rule a program gets is
    tested by tests/test_examples.py, tests/test_checker.py and
    tests/test_explorer.py; this file tests what cli.py adds. Implement the
    two fixtures first: until then every test that uses them is reported as
    skipped with the fixture's TODO.

Depends on:
    cereal.cli (main, run_one, analyze, verdict_line, render, expand_paths,
    read_expected, golden_rows, check_examples, the EXIT_* constants);
    cereal.lang, cereal.model, cereal.checker and cereal.explorer (to build
    programs and as monkeypatch targets); pytest (tmp_path, monkeypatch,
    capsys); Python standard library (os, shutil, subprocess, sys, pathlib,
    typing).

Must not import:
    cereal.compare: tests may import any cereal module, but this file tests
    cli.py only.

Public API:
    None (pytest collects the test_* functions). Fixtures: workspace,
    cli_run. Module constants: the workspace contents (WORKSPACE_COPIES,
    WORKSPACE_FILES, WORKSPACE_DIRS) and one case table per test
    (VERDICT_CASES, DISAGREEMENT_CASES, ..., SUBPROCESS_CASES), with the
    expected outputs written out as data.

Spec:
    docs/semantics.md section 10 (10.1 one line per file, 10.2 stderr, 10.3
    --trace, 10.4 --check, 10.5 ASCII only, 10.6 exit codes) and section 11
    (REJECTED lines); decisions D1, D2, D3, D10, D12, D13;
    docs/architecture.md sections 3.3 (data flow), 6.1 (cli.py), 7.2 and 8
    (Windows notes); the docstrings of cereal/cli.py.
"""

from __future__ import annotations

import os  # noqa: F401  (used by test_module_entry_points)
import shutil  # noqa: F401  (used by the workspace fixture)
import subprocess  # noqa: F401  (used by test_module_entry_points)
import sys  # noqa: F401  (used by test_module_entry_points)
from pathlib import Path
from typing import Callable, Dict, Optional, Sequence, Tuple, Type, Union

import pytest

from cereal import checker, cli, explorer, lang, model  # noqa: F401  (used by the tests)

# ---------------------------------------------------------------------------
# Paths, types and common lines
# ---------------------------------------------------------------------------

#: The repository root (tests/ is one level below it).
REPO_ROOT: Path = Path(__file__).resolve().parent.parent

#: The examples directory.
EXAMPLES_DIR: Path = REPO_ROOT / "examples"

#: What the cli_run fixture returns: run(argv) -> (stdout, stderr, exit code).
CliRun = Callable[[Sequence[str]], Tuple[str, str, int]]

#: Row types of the case tables below.
#: Lines: expected output lines (or argv, or prefixes of stderr lines).
Lines = Tuple[str, ...]
#: FileCase: (id, one file, expected stdout lines, exit code).
FileCase = Tuple[str, str, Lines, int]
#: RunCase: (id, argv, expected stdout lines, prefixes of the expected stderr
#: lines (one per line, in order), exit code).
RunCase = Tuple[str, Lines, Lines, Lines, int]
#: CheckCase: (id, program paths, goldens to overwrite (name -> bytes, None =
#: delete), expected stdout lines, exit code).
CheckCase = Tuple[str, Lines, Dict[str, Optional[bytes]], Lines, int]
#: ExpectedRead: what read_expected returns (the lines or None) or raises.
ExpectedRead = Union[Lines, None, Type[Exception]]

#: Verdict lines of examples used below (docs/architecture.md section 7.3).
B_LINE = "UNSAFE (rule 1), run 1, 2"
W_LINE = "UNSAFE (rule 1), run 1, 2, NIC t, 3, 4"

#: The proposal's W row, which decision D1 corrects (docs/semantics.md
#: section 13, item 1): a realistic wrong golden for the --check tests.
PROPOSAL_W_LINE = "UNSAFE (rule 1), run 1, 2, 3, 4"

#: The exit codes of decision D13, by constant name in cereal/cli.py.
EXIT_CODES: Dict[str, int] = {
    "EXIT_SAFE": 0,
    "EXIT_UNSAFE": 1,
    "EXIT_REJECTED": 2,
    "EXIT_INTERNAL": 3,
    "EXIT_CHECK_MISMATCH": 4,
}

# ---------------------------------------------------------------------------
# The workspace of every test
# ---------------------------------------------------------------------------

#: Examples copied into every workspace under their base names, program and
#: golden ("table/W.py" gives W.py and W.expected).
WORKSPACE_COPIES: Tuple[str, ...] = (
    "table/B.py",
    "table/C.py",
    "table/D.py",
    "table/G.py",
    "table/L1.py",
    "table/W.py",
    "coverage/data_false_alarm.py",
    "coverage/empty.py",
)

#: Further files of every workspace: relative path -> exact bytes. Names are
#: chosen so that no file shadows a standard-library module (the subprocess
#: tests run with the workspace as sys.path[0]).
WORKSPACE_FILES: Dict[str, bytes] = {
    # Rejected programs (docs/semantics.md section 11).
    "rejected.py": b"t = send(x)\nt = 1\n",  # line 2: token-buffer-clash
    "syntax.py": b"t = send(x)\nx = = 1\n",  # line 2: syntax
    "bare_send.py": b"send(x)\n",  # line 1: bare-send
    # Encodings and line endings (docs/architecture.md section 8).
    "bom.py": b"\xef\xbb\xbft = send(x)\nwait(t)\nx = 1\n",  # D with a UTF-8 BOM: SAFE
    "crlf.py": b"t = send(x)\r\nx = 1\r\n",  # B with CRLF line endings
    "utf16.py": "t = send(x)\nwait(t)\nx = 1\n".encode("utf-16"),  # PowerShell 5.1 ">"
    # Non-ASCII text that the CLI would echo (D12; docs/semantics.md section 10.5).
    "cjk_comment.py": "t = send(x)\nx = 1  # \u4e2d\n".encode("utf-8"),
    "cjk_condition.py": "t = send(x)\nif \u4e2d < n:\n    wait(t)\nx = 1\n".encode("utf-8"),
    "cjk_names.py": "\u4e2d = send(x)\n\u4e2d = 1\n".encode("utf-8"),
    "\u4e2d.py": b"t = send(x)\nx = 1\n",
    # A directory with a single program (one file: no prefix).
    "onefile/B.py": b"t = send(x)\nx = 1\n",
    # A tree for path expansion; only the .py files are programs.
    "progs/B.py": b"x = 1\n",  # SAFE
    "progs/a.py": b"t = send(x)\nx = 1\n",  # UNSAFE (rule 1), run 1, 2
    "progs/sub/c.py": b"t = send(x)\nt = send(y)\n",  # UNSAFE (rule 2), run 1, 2
    "progs/sub/deeper/d.py": b"pass\n",  # SAFE
    "progs/notes.txt": b"not a program\n",
    "progs/a.expected": b"UNSAFE (rule 1), run 1, 2\n",
}

#: Empty directories of every workspace.
WORKSPACE_DIRS: Tuple[str, ...] = ("emptydir",)

# ---------------------------------------------------------------------------
# Case tables (the specification data of the tests below)
# ---------------------------------------------------------------------------

#: The verdict forms SAFE, UNSAFE and REJECTED (D12) and their exit codes
#: (D13), one file per run (FileCase rows).
VERDICT_CASES: Tuple[FileCase, ...] = (
    ("safe", "D.py", ("SAFE",), 0),
    ("safe-empty-program", "empty.py", ("SAFE",), 0),
    ("unsafe-rule-1", "W.py", (W_LINE,), 1),
    ("unsafe-rule-2", "progs/sub/c.py", ("UNSAFE (rule 2), run 1, 2",), 1),
    ("rejected-syntax", "syntax.py", ("REJECTED line 2: syntax",), 2),
    ("rejected-token-buffer-clash", "rejected.py", ("REJECTED line 2: token-buffer-clash",), 2),
    ("rejected-bare-send", "bare_send.py", ("REJECTED line 1: bare-send",), 2),
)

#: Simulated disagreements of the two tools on B.py (Result 2 broken):
#: (id, the tool that is falsified, expected stdout line). Exit code 3.
DISAGREEMENT_CASES: Tuple[Tuple[str, str, str], ...] = (
    (
        "checker-says-safe",
        "checker",
        "INTERNAL ERROR: checker and explorer disagree: checker says SAFE,"
        " explorer found UNSAFE (rule 1), run 1, 2",
    ),
    (
        "explorer-finds-no-error",
        "explorer",
        "INTERNAL ERROR: checker and explorer disagree: checker says UNSAFE,"
        " explorer found no error",
    ),
)

#: Unexpected exceptions injected with monkeypatch while checking B.py:
#: (id, patched object, attribute, exception type, message, expected stdout
#: line). Exit code 3.
UNEXPECTED_EXCEPTION_CASES: Tuple[Tuple[str, object, str, Type[Exception], str, str], ...] = (
    # The object is the one cli.py reaches: "from cereal import checker,
    # explorer, lang" makes cli.py look these attributes up at call time.
    (
        "while-parsing",
        lang,
        "parse_file",
        RuntimeError,
        "injected failure",
        "INTERNAL ERROR: RuntimeError: injected failure",
    ),
    (
        "while-exploring",
        explorer,
        "explore",
        RuntimeError,
        "injected failure",
        "INTERNAL ERROR: RuntimeError: injected failure",
    ),
    (
        "invariant-violation",
        checker.Checker,
        "wp",
        checker.InvariantViolation,
        "line 1: more than |S| + 1 = 4 rounds",
        "INTERNAL ERROR: InvariantViolation: line 1: more than |S| + 1 = 4 rounds",
    ),
    (
        "non-ascii-message",
        explorer,
        "explore",
        RuntimeError,
        "\u4e2d",
        "INTERNAL ERROR: RuntimeError: \\u4e2d",
    ),
)

#: Usage errors (exit code 2, nothing on stdout): (id, argv, prefix of the
#: first stderr line).
USAGE_ERROR_CASES: Tuple[Tuple[str, Tuple[str, ...], str], ...] = (
    ("no-arguments", (), "usage: cereal"),
    ("unknown-option", ("--bogus", "B.py"), "usage: cereal"),
    ("abbreviated-option", ("--tr", "B.py"), "usage: cereal"),
    ("check-with-trace", ("--check", "--trace", "W.py"), "error: "),
    ("check-with-wp", ("--check", "--wp", "W.py"), "error: "),
    ("check-with-stats", ("--check", "--stats", "W.py"), "error: "),
    ("no-program-files", ("emptydir",), "error: no program files found"),
)

#: data_false_alarm reads "i < n" twice as maybe() (D10): one stdout line
#: and one note per condition on stderr.
DATA_FALSE_ALARM_STDOUT: Tuple[str, ...] = ("UNSAFE (rule 1), run 1, 2, 6, 7",)
DATA_FALSE_ALARM_STDERR: Tuple[str, ...] = (
    "note: line 2: 'i < n' is read as maybe()",
    "note: line 6: 'i < n' is read as maybe()",
)

#: The --trace output of example W, exactly as in docs/semantics.md section
#: 10.3 (D1: the NIC step is a numbered step).
EXPECTED_W_TRACE: Tuple[str, ...] = (
    W_LINE,
    "0. start -> t=idle u=idle",
    "1. line 1: t = send(x) -> t=fly(x) u=idle",
    "2. line 2: u = send(x) -> t=fly(x) u=fly(x)",
    "3. NIC t -> t=fin(x) u=fly(x)",
    "4. line 3: wait(t) -> t=idle u=fly(x)",
    "5. line 4: x = 1 -> ERROR (rule 1): x is written while u=fly(x)",
)

#: The --trace output of example G: a test step shows the outcome taken.
EXPECTED_G_TRACE: Tuple[str, ...] = (
    "UNSAFE (rule 1), run 1, 2, 5",
    "0. start -> t=idle",
    "1. line 1: t = send(x) -> t=fly(x)",
    "2. line 2: if done(t): [false] -> t=fly(x)",
    "3. line 5: x = 1 -> ERROR (rule 1): x is written while t=fly(x)",
)

#: The --trace output of example C, a SAFE program (cli.render's example).
EXPECTED_C_TRACE: Tuple[str, ...] = (
    "SAFE",
    "no error is reachable; configurations explored: 5",
)

#: The --trace output of cjk_comment.py: the non-ASCII comment of line 2 is
#: echoed as a backslash escape (docs/semantics.md section 10.5).
EXPECTED_CJK_TRACE: Tuple[str, ...] = (
    B_LINE,
    "0. start -> t=idle",
    "1. line 1: t = send(x) -> t=fly(x)",
    "2. line 2: x = 1  # \\u4e2d -> ERROR (rule 1): x is written while t=fly(x)",
)

#: --trace (docs/semantics.md section 10.3), with argv [file, "--trace"]
#: (FileCase rows). Rejected and unreadable files get no trace.
TRACE_CASES: Tuple[FileCase, ...] = (
    ("W", "W.py", EXPECTED_W_TRACE, 1),
    ("G-test-step", "G.py", EXPECTED_G_TRACE, 1),
    ("C-safe", "C.py", EXPECTED_C_TRACE, 0),
    (
        "empty-safe",
        "empty.py",
        ("SAFE", "no error is reachable; configurations explored: 1"),
        0,
    ),
    ("rejected-adds-nothing", "rejected.py", ("REJECTED line 2: token-buffer-clash",), 2),
    ("unreadable-adds-nothing", "utf16.py", (), 2),
)

#: Several files (D12, D13; RunCase rows). With more than one file every
#: line starts with "<path>: "; the exit code is the maximum over the files.
MULTI_FILE_CASES: Tuple[RunCase, ...] = (
    (
        "safe-and-unsafe",
        ("B.py", "C.py"),
        ("B.py: " + B_LINE, "C.py: SAFE"),
        (),
        1,
    ),
    (
        "notes-are-prefixed",
        ("data_false_alarm.py", "C.py"),
        ("data_false_alarm.py: UNSAFE (rule 1), run 1, 2, 6, 7", "C.py: SAFE"),
        (
            "data_false_alarm.py: note: line 2: 'i < n' is read as maybe()",
            "data_false_alarm.py: note: line 6: 'i < n' is read as maybe()",
        ),
        1,
    ),
    (
        "maximum-is-rejected",
        ("C.py", "rejected.py", "B.py"),
        ("C.py: SAFE", "rejected.py: REJECTED line 2: token-buffer-clash", "B.py: " + B_LINE),
        ("rejected.py: error: line 2: token-buffer-clash",),
        2,
    ),
    (
        "unreadable-file-has-no-verdict-line",
        ("C.py", "missing.py"),
        ("C.py: SAFE",),
        ("missing.py: error: cannot read missing.py: No such file or directory",),
        2,
    ),
    (
        "trace-lines-are-prefixed",
        ("W.py", "C.py", "--trace"),
        tuple("W.py: " + line for line in EXPECTED_W_TRACE)
        + tuple("C.py: " + line for line in EXPECTED_C_TRACE),
        (),
        1,
    ),
    (
        "directory",
        ("progs",),
        (
            "progs/B.py: SAFE",
            "progs/a.py: UNSAFE (rule 1), run 1, 2",
            "progs/sub/c.py: UNSAFE (rule 2), run 1, 2",
            "progs/sub/deeper/d.py: SAFE",
        ),
        (),
        1,
    ),
    (
        "pattern",
        ("progs/?.py",),
        ("progs/B.py: SAFE", "progs/a.py: UNSAFE (rule 1), run 1, 2"),
        (),
        1,
    ),
    (
        "one-file-from-a-directory-has-no-prefix",
        ("onefile",),
        (B_LINE,),
        (),
        1,
    ),
)

#: expand_paths on the progs/ tree of the workspace: (id, arguments, the
#: expected result as POSIX strings). Directories expand recursively to their
#: *.py files; patterns with "*" or "?" are expanded by the CLI itself; both
#: are sorted by POSIX path, case-sensitively ("B.py" before "a.py") on every
#: OS; everything else is kept as given.
EXPAND_CASES: Tuple[Tuple[str, Lines, Lines], ...] = (
    (
        "directory",
        ("progs",),
        ("progs/B.py", "progs/a.py", "progs/sub/c.py", "progs/sub/deeper/d.py"),
    ),
    (
        "directory-with-slash",
        ("progs/",),
        ("progs/B.py", "progs/a.py", "progs/sub/c.py", "progs/sub/deeper/d.py"),
    ),
    ("star", ("progs/*.py",), ("progs/B.py", "progs/a.py")),
    ("question-mark", ("progs/?.py",), ("progs/B.py", "progs/a.py")),
    (
        "double-star",
        ("progs/**/*.py",),
        ("progs/B.py", "progs/a.py", "progs/sub/c.py", "progs/sub/deeper/d.py"),
    ),
    (
        "pattern-matching-a-directory",
        ("progs/su?",),
        ("progs/sub/c.py", "progs/sub/deeper/d.py"),
    ),
    ("no-match-kept-literally", ("nomatch*.py",), ("nomatch*.py",)),
    ("plain-file-of-any-suffix", ("progs/notes.txt",), ("progs/notes.txt",)),
    ("missing-file-kept", ("missing.py",), ("missing.py",)),
    (
        "argument-order-and-duplicates",
        ("progs/sub", "progs/a.py", "progs/a.py"),
        ("progs/sub/c.py", "progs/sub/deeper/d.py", "progs/a.py", "progs/a.py"),
    ),
    ("empty-directory", ("emptydir",), ()),
)

#: Files the CLI must read carefully (docs/architecture.md section 8;
#: RunCase rows). A file that cannot be read gets no stdout line.
READ_CASES: Tuple[RunCase, ...] = (
    ("utf-8-bom", ("bom.py",), ("SAFE",), (), 0),
    ("crlf", ("crlf.py",), (B_LINE,), (), 1),
    (
        "utf-16",
        ("utf16.py",),
        (),
        ("error: cannot read utf16.py: not a UTF-8 file (invalid start byte at byte 0)",),
        2,
    ),
    (
        "missing-file",
        ("missing.py",),
        (),
        ("error: cannot read missing.py: No such file or directory",),
        2,
    ),
    # The reason differs between Windows and POSIX; only the prefix is fixed.
    ("unmatched-pattern", ("nomatch*.py",), (), ("error: cannot read nomatch*.py: ",), 2),
)

#: Inputs that would put non-ASCII text into the output (D12; RunCase rows).
#: The cli_run fixture also asserts that stdout and stderr are ASCII.
NON_ASCII_CASES: Tuple[RunCase, ...] = (
    ("source-line-in-trace", ("cjk_comment.py", "--trace"), EXPECTED_CJK_TRACE, (), 1),
    ("note", ("cjk_condition.py",), ("UNSAFE (rule 1), run 1, 2, 4",), ("note: line 2: '",), 1),
    (
        "rejection-detail",
        ("cjk_names.py",),
        ("REJECTED line 2: token-buffer-clash",),
        ("error: line 2: token-buffer-clash",),
        2,
    ),
    (
        "file-name-prefix",
        ("\u4e2d.py", "C.py"),
        ("\\u4e2d.py: " + B_LINE, "C.py: SAFE"),
        (),
        1,
    ),
)

#: --check (docs/semantics.md section 10.4; CheckCase rows). Notes are never
#: printed in this mode, and the per-file verdicts do not matter: only 0 or 4.
CHECK_CASES: Tuple[CheckCase, ...] = (
    (
        "all-match",
        ("B.py", "W.py", "data_false_alarm.py"),
        {},
        (
            "ok        B.py",
            "ok        W.py",
            "ok        data_false_alarm.py",
            "3/3 outputs match their .expected files",
        ),
        0,
    ),
    (
        "normalised-golden",
        ("W.py",),
        {"W.expected": b"\xef\xbb\xbf" + W_LINE.encode("ascii") + b"  \r\n\r\n"},
        ("ok        W.py", "1/1 outputs match their .expected files"),
        0,
    ),
    (
        "rejected-program",
        ("rejected.py",),
        {"rejected.expected": b"REJECTED line 2: token-buffer-clash\n"},
        ("ok        rejected.py", "1/1 outputs match their .expected files"),
        0,
    ),
    (
        "proposal-run-for-W",
        ("B.py", "W.py"),
        {"W.expected": PROPOSAL_W_LINE.encode("ascii") + b"\n"},
        (
            "ok        B.py",
            "MISMATCH  W.py",
            "          expected: " + PROPOSAL_W_LINE,
            "          actual:   " + W_LINE,
            "1/2 outputs match their .expected files",
        ),
        4,
    ),
    (
        "missing-golden",
        ("W.py",),
        {"W.expected": None},
        (
            "MISMATCH  W.py",
            "          expected: <missing .expected file>",
            "          actual:   " + W_LINE,
            "0/1 outputs match their .expected files",
        ),
        4,
    ),
    (
        "utf-16-golden",
        ("W.py",),
        {"W.expected": (W_LINE + "\n").encode("utf-16")},
        (
            "MISMATCH  W.py",
            "          expected: <unreadable .expected file: not UTF-8>",
            "          actual:   " + W_LINE,
            "0/1 outputs match their .expected files",
        ),
        4,
    ),
    (
        "extra-golden-line",
        ("W.py",),
        {"W.expected": (W_LINE + "\nSAFE\n").encode("ascii")},
        (
            "MISMATCH  W.py",
            "          expected: " + W_LINE,
            "                    SAFE",
            "          actual:   " + W_LINE,
            "0/1 outputs match their .expected files",
        ),
        4,
    ),
)

#: cli.read_expected on golden.py: (id, bytes of golden.expected or None for
#: no file, expected result: the lines, None, or the exception raised).
READ_EXPECTED_CASES: Tuple[Tuple[str, Optional[bytes], ExpectedRead], ...] = (
    ("one-line", b"SAFE\n", ("SAFE",)),
    ("crlf-and-trailing-blank-lines", b"SAFE\r\n\r\n", ("SAFE",)),
    ("byte-order-mark", b"\xef\xbb\xbfSAFE\n", ("SAFE",)),
    ("trailing-whitespace", b"SAFE \t\n", ("SAFE",)),
    ("no-final-newline", b"SAFE", ("SAFE",)),
    ("inner-blank-line-kept", b"SAFE\n\nSAFE\n", ("SAFE", "", "SAFE")),
    ("empty-file", b"", ()),
    ("missing-file", None, None),
    ("utf-16", "SAFE\n".encode("utf-16"), UnicodeDecodeError),
)

#: analyze() on one program: (id, file, expected safe, expected verdict
#: line, expected notes).
REPORT_CASES: Tuple[Tuple[str, str, bool, str, Lines], ...] = (
    ("unsafe", "B.py", False, B_LINE, ()),
    ("safe", "C.py", True, "SAFE", ()),
    (
        "notes",
        "data_false_alarm.py",
        False,
        "UNSAFE (rule 1), run 1, 2, 6, 7",
        ("line 2: 'i < n' is read as maybe()", "line 6: 'i < n' is read as maybe()"),
    ),
)

#: --wp (P2; cli.render_wp), with argv [file, "--wp"] (FileCase rows).
WP_CASES: Tuple[FileCase, ...] = (
    (
        "D",
        "D.py",
        (
            "SAFE",
            "wp(P, S): 2 of 3 states (s0 is in it)",
            "  t=idle",
            "  t=fin(x)",
            "wp before each program point:",
            "  line 1: {t=idle, t=fin(x)}",
            "  line 2: {t=idle, t=fly(x), t=fin(x)}",
            "  line 3: {t=idle, t=fin(x)}",
        ),
        0,
    ),
    (
        "B",
        "B.py",
        (
            B_LINE,
            "wp(P, S): 0 of 3 states (s0 is not in it)",
            "  {}",
            "wp before each program point:",
            "  line 1: {}",
            "  line 2: {t=idle, t=fin(x)}",
        ),
        1,
    ),
    (
        "empty",
        "empty.py",
        ("SAFE", "wp(P, S): 1 of 1 states (s0 is in it)", "  (no tokens)"),
        0,
    ),
)

#: The line of --stats whose number depends on the implementation (the count
#: of wp calls); only this prefix is fixed.
STATS_WP_CALLS_PREFIX = "wp calls: "

#: --stats (P2; cli.render_stats), with argv [file, "--stats"] (FileCase
#: rows). The line equal to STATS_WP_CALLS_PREFIX stands for
#: "wp calls: <positive integer>".
STATS_CASES: Tuple[FileCase, ...] = (
    (
        "L1",
        "L1.py",
        (
            "UNSAFE (rule 1), run 1, 2, 3, 1, 2",
            "|S| = 3 = (1 + 2*1) ** 1 (tokens: t; buffers: x)",
            "program points: 4",
            "loop at line 1: 3 rounds, 2 strict decreases (bounds 4 and 3)",
            STATS_WP_CALLS_PREFIX,
            "configurations: 11 (bound program points * |S| = 12); continuations: 4 (bound 4)",
            "the search for the printed run stopped after 8 configurations",
        ),
        1,
    ),
    (
        "C",
        "C.py",
        (
            "SAFE",
            "|S| = 9 = (1 + 2*1) ** 2 (tokens: t u; buffers: x)",
            "program points: 3",
            "loops: none",
            STATS_WP_CALLS_PREFIX,
            "configurations: 5 (bound program points * |S| = 27); continuations: 3 (bound 3)",
        ),
        0,
    ),
)

#: The entry points in a child process (cwd = the workspace, PYTHONPATH =
#: the repository root, PYTHONIOENCODING = ascii so that any non-ASCII output
#: would crash the child as on a Windows console with an ANSI code page):
#: (id, interpreter arguments, expected stdout lines, exit code). stderr
#: must be empty.
SUBPROCESS_CASES: Tuple[Tuple[str, Lines, Lines, int], ...] = (
    ("cereal.cli", ("-m", "cereal.cli", "B.py"), (B_LINE,), 1),
    ("cereal", ("-m", "cereal", "B.py"), (B_LINE,), 1),
    ("several-files", ("-m", "cereal", "B.py", "C.py"), ("B.py: " + B_LINE, "C.py: SAFE"), 1),
    (
        "ascii-console-trace",
        ("-m", "cereal.cli", "cjk_comment.py", "--trace"),
        EXPECTED_CJK_TRACE,
        1,
    ),
    (
        "check",
        ("-m", "cereal.cli", "B.py", "W.py", "--check"),
        ("ok        B.py", "ok        W.py", "2/2 outputs match their .expected files"),
        0,
    ),
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Create the private working directory of one test and make it the current directory.

    Description:
        A fresh directory with copies of the examples of WORKSPACE_COPIES
        (program and golden, under their base names), the files of
        WORKSPACE_FILES and the empty directories of WORKSPACE_DIRS. Tests
        pass relative paths such as "W.py" or "progs/?.py", so every
        expected output is free of machine-dependent paths.

    Input:
        tmp_path (Path): pytest's temporary directory of this test.
        monkeypatch (pytest.MonkeyPatch): changes the working directory
            (undone after the test).

    Output:
        Path: tmp_path, which is now the current working directory.

    Requires:
        Every example of WORKSPACE_COPIES exists together with its
        .expected file.

    Modifies:
        The file system below tmp_path; the working directory of the
        process (restored by monkeypatch after the test).

    Effects:
        For every "dir/X.py" of WORKSPACE_COPIES, tmp_path/X.py and
        tmp_path/X.expected are byte copies of the example files; every key
        of WORKSPACE_FILES exists below tmp_path with exactly its bytes
        (parent directories created); every entry of WORKSPACE_DIRS is an
        empty directory; os.getcwd() == str(tmp_path).

    Raises:
        OSError: if a file cannot be written (e.g. a file system that
            refuses the non-ASCII name of WORKSPACE_FILES).

    Spec:
        docs/architecture.md section 8 (relative paths with forward slashes
        work on every OS).
    """
    # How to implement:
    #   1. For rel in WORKSPACE_COPIES: src = EXAMPLES_DIR / rel;
    #      shutil.copyfile(src, tmp_path / src.name);
    #      golden = src.with_suffix(".expected");
    #      shutil.copyfile(golden, tmp_path / golden.name).
    #   2. For name, data in WORKSPACE_FILES.items(): target = tmp_path / name;
    #      target.parent.mkdir(parents=True, exist_ok=True);
    #      target.write_bytes(data).
    #   3. For name in WORKSPACE_DIRS: (tmp_path / name).mkdir().
    #   4. monkeypatch.chdir(tmp_path); return tmp_path.
    # Pitfalls:
    #   - Use write_bytes and copyfile, never write_text: text mode turns
    #     "\n" into "\r\n" on Windows and would change crlf.py, bom.py and
    #     every expected output.
    #   - Never name a workspace file like a standard-library module or
    #     "cereal": test_module_entry_points runs "python -m ..." with the
    #     workspace as sys.path[0], so such a file would shadow the module.
    pytest.skip("TODO(CG): test_cli.workspace")


@pytest.fixture
def cli_run(capsys: pytest.CaptureFixture[str]) -> CliRun:
    """Return a function that runs cli.main in-process and captures its output.

    Description:
        run(argv) calls cli.main(list(argv)) and returns what it wrote to
        stdout and stderr together with its return value. Every call also
        asserts that both texts are ASCII (D12), so every CLI test checks
        ASCII-only output for free.

    Input:
        capsys (pytest.CaptureFixture[str]): pytest's capture of sys.stdout
            and sys.stderr.

    Output:
        CliRun: run(argv) -> (stdout text, stderr text, exit code).

    Requires:
        None.

    Modifies:
        Nothing (the returned function only reads capsys).

    Effects:
        Each call of run first discards anything captured before it, so the
        texts it returns belong to that call only.

    Raises:
        None (run raises AssertionError for non-ASCII output, and lets any
        exception escaping cli.main propagate: main must not raise).

    Spec:
        docs/semantics.md sections 10.1, 10.5 and 10.6; decisions D12, D13.
    """
    # How to implement:
    #   1. Define a local function run(argv):
    #        capsys.readouterr()                      (drop earlier output)
    #        code = cli.main(list(argv))
    #        out, err = capsys.readouterr()
    #        assert out.isascii(), out; assert err.isascii(), err
    #        return out, err, code
    #   2. return run.
    # Pitfalls:
    #   - Call cli.main with a fresh list: main must never read sys.argv when
    #     argv is given.
    #   - cli.main writes with sys.stdout.write; capsys sees it because it
    #     replaces sys.stdout. Do not capture with os-level file descriptors.
    pytest.skip("TODO(CG): test_cli.cli_run")


# ---------------------------------------------------------------------------
# Verdict lines and exit codes
# ---------------------------------------------------------------------------


def test_exit_code_constants() -> None:
    """The exit-code constants of cli.py have the values of decision D13.

    Description:
        The names EXIT_SAFE ... EXIT_CHECK_MISMATCH are what the code uses;
        their values are part of the command line's contract.

    Checks:
        getattr(cli, name) == value for every item of EXIT_CODES.

    Setup:
        EXIT_CODES (module constant); no workspace needed.

    Expected:
        0 SAFE, 1 UNSAFE, 2 rejected input or usage/IO error, 3 internal
        error, 4 --check mismatch.

    Spec:
        decision D13; docs/semantics.md section 10.6.
    """
    # How to write:
    #   1. for name, value in EXIT_CODES.items(): assert getattr(cli, name) == value, name
    pytest.skip("TODO(CG): test_cli.test_exit_code_constants")


@pytest.mark.parametrize(
    "case_id, file, stdout, code", VERDICT_CASES, ids=[case[0] for case in VERDICT_CASES]
)
def test_verdict_forms(
    workspace: Path,
    cli_run: CliRun,
    case_id: str,
    file: str,
    stdout: Tuple[str, ...],
    code: int,
) -> None:
    """One file gives exactly one verdict line of the right form, and the right exit code.

    Description:
        In default mode the CLI writes exactly one line per file: SAFE,
        UNSAFE (rule N), run ..., or REJECTED line N: <category>; the exit
        code is 0, 1 or 2 accordingly. For a rejected program the detail of
        the error goes to stderr only. (The fourth form, INTERNAL ERROR, is
        tested by the next two tests.)

    Checks:
        stdout is exactly the lines of the case, each ending with "\\n";
        the exit code is the case's; stderr is empty for SAFE and UNSAFE,
        and for REJECTED it is one line starting with "error: " followed by
        the text after "REJECTED ".

    Setup:
        workspace, cli_run; one row of VERDICT_CASES (id, file, stdout
        lines, exit code).

    Expected:
        As in VERDICT_CASES, e.g. W.py gives W_LINE and exit code 1.

    Spec:
        decisions D12 and D13; docs/semantics.md sections 10.1, 10.2, 10.6
        and 11.
    """
    # How to write:
    #   1. out, err, rc = cli_run([file]).
    #   2. assert out.splitlines() == list(stdout) and out.endswith("\n").
    #   3. assert rc == code.
    #   4. if stdout[0].startswith(cli.REJECTED_TEXT):
    #          lines = err.splitlines(); assert len(lines) == 1
    #          assert lines[0].startswith("error: " + stdout[0][len("REJECTED "):])
    #      else: assert err == "".
    # Pitfalls:
    #   - Compare only line and category on stdout; the detail of a LangError
    #     is free text and must never reach stdout (docs/semantics.md
    #     section 11).
    pytest.skip("TODO(CG): test_cli.test_verdict_forms")


@pytest.mark.parametrize(
    "case_id, tool, expected", DISAGREEMENT_CASES, ids=[case[0] for case in DISAGREEMENT_CASES]
)
def test_internal_error_on_disagreement(
    workspace: Path,
    cli_run: CliRun,
    monkeypatch: pytest.MonkeyPatch,
    case_id: str,
    tool: str,
    expected: str,
) -> None:
    """A disagreement of the checker and the explorer is an INTERNAL ERROR with exit code 3.

    Description:
        Every run of the CLI checks Result 2 on its program: analyze()
        raises Disagreement when s0 in wp(P, S) differs from "the explorer
        finds no error", and the CLI prints INTERNAL ERROR: <what each tool
        said> with exit code 3 and the traceback on stderr. One tool is
        falsified with monkeypatch to provoke it.

    Checks:
        stdout == expected + "\\n"; exit code == 3; stderr contains
        "Traceback (most recent call last)".

    Setup:
        workspace, cli_run, monkeypatch; one row of DISAGREEMENT_CASES:
        "checker" makes Checker.wp return all of S (so the checker says
        SAFE), "explorer" makes explorer.explore drop its error run (so the
        explorer finds no error); the program is B.py.

    Expected:
        The exact INTERNAL ERROR line of the case (cli.Disagreement.__str__).

    Spec:
        proposal Result 2 and Figure 1; docs/semantics.md sections 10.1 and
        10.6; decisions D12, D13; docs/architecture.md section 3.3.
    """
    # How to write:
    #   1. if tool == "checker":
    #          monkeypatch.setattr(checker.Checker, "wp", lambda self, node, q: self.S)
    #      else:
    #          original = explorer.explore
    #          a local def no_error(*args, **kwargs):
    #              r = original(*args, **kwargs)
    #              return explorer.Exploration(None, r.n_configs, r.n_conts, r.finals)
    #          monkeypatch.setattr(explorer, "explore", no_error)
    #   2. out, err, rc = cli_run(["B.py"]).
    #   3. assert out == expected + "\n"; assert rc == cli.EXIT_INTERNAL;
    #      assert "Traceback (most recent call last)" in err.
    # Pitfalls:
    #   - Patch the attribute of the module or class object that cli.py
    #     reaches ("from cereal import checker, explorer"); rebinding a name
    #     imported elsewhere has no effect on cli.py.
    #   - This is the only test that shows analyze() really compares the two
    #     answers; a CLI that trusts one tool passes every other test.
    pytest.skip("TODO(CG): test_cli.test_internal_error_on_disagreement")


@pytest.mark.parametrize(
    "case_id, target, attribute, exc_type, message, expected",
    UNEXPECTED_EXCEPTION_CASES,
    ids=[case[0] for case in UNEXPECTED_EXCEPTION_CASES],
)
def test_internal_error_on_unexpected_exception(
    workspace: Path,
    cli_run: CliRun,
    monkeypatch: pytest.MonkeyPatch,
    case_id: str,
    target: object,
    attribute: str,
    exc_type: Type[Exception],
    message: str,
    expected: str,
) -> None:
    """Any unexpected exception becomes INTERNAL ERROR: <type>: <message> with exit code 3.

    Description:
        A crash in any layer (the parser, the explorer, or a checker
        invariant that breaks Result 3) must not escape the CLI: run_one
        catches it and prints INTERNAL ERROR: <type name>: <message> (ASCII,
        non-ASCII escaped) with the traceback on stderr and exit code 3.
        While the skeleton is unfinished, NotImplementedError takes this
        path too.

    Checks:
        stdout == expected + "\\n"; exit code == 3; stderr contains
        "Traceback (most recent call last)".

    Setup:
        workspace, cli_run, monkeypatch; one row of
        UNEXPECTED_EXCEPTION_CASES: getattr(target, attribute) is replaced
        by a function that raises exc_type(message); the program is B.py.

    Expected:
        The exact INTERNAL ERROR line of the case.

    Spec:
        docs/semantics.md sections 10.1, 10.5 and 10.6; decisions D12, D13;
        cli.run_one and cli.analyze (Raises: checker.InvariantViolation).
    """
    # How to write:
    #   1. Define a local function boom(*args, **kwargs) that raises
    #      exc_type(message) (a new instance on every call).
    #   2. monkeypatch.setattr(target, attribute, boom).
    #   3. out, err, rc = cli_run(["B.py"]).
    #   4. assert out == expected + "\n"; assert rc == cli.EXIT_INTERNAL;
    #      assert "Traceback (most recent call last)" in err.
    # Pitfalls:
    #   - Raise a fresh exception per call: re-raising one stored instance
    #     makes its traceback grow from test to test.
    #   - checker.InvariantViolation is a RuntimeError; run_one must not
    #     treat it differently from other exceptions.
    pytest.skip("TODO(CG): test_cli.test_internal_error_on_unexpected_exception")


@pytest.mark.parametrize(
    "case_id, argv, stderr_prefix", USAGE_ERROR_CASES, ids=[case[0] for case in USAGE_ERROR_CASES]
)
def test_usage_errors(
    workspace: Path,
    cli_run: CliRun,
    case_id: str,
    argv: Tuple[str, ...],
    stderr_prefix: str,
) -> None:
    """A usage error writes a message to stderr, nothing to stdout, and returns 2.

    Description:
        Missing arguments, unknown or abbreviated options, --check combined
        with a report option, and arguments that expand to no program file
        are usage errors (exit code 2). argparse's SystemExit must be caught
        by main(), which returns the code instead of exiting.

    Checks:
        exit code == 2; stdout == ""; the first stderr line starts with the
        case's prefix.

    Setup:
        workspace, cli_run; one row of USAGE_ERROR_CASES.

    Expected:
        As in USAGE_ERROR_CASES.

    Spec:
        decision D13; docs/semantics.md sections 10.4 (--check cannot be
        combined) and 10.6; cli.main and cli.build_arg_parser
        (allow_abbrev=False).
    """
    # How to write:
    #   1. out, err, rc = cli_run(list(argv)).
    #   2. assert rc == cli.EXIT_REJECTED; assert out == "";
    #      assert err.splitlines()[0].startswith(stderr_prefix).
    # Pitfalls:
    #   - If main lets SystemExit escape, cli_run raises it and the test
    #     errors instead of failing: that is the bug to fix in main.
    #   - "--tr" must not be read as "--trace": the parser is built with
    #     allow_abbrev=False.
    pytest.skip("TODO(CG): test_cli.test_usage_errors")


def test_help(cli_run: CliRun) -> None:
    """--help prints the usage on stdout and returns 0.

    Description:
        argparse prints the help and raises SystemExit(0); main() turns it
        into the return value 0. The help names the program "cereal" and
        lists the four options.

    Checks:
        exit code == 0; stdout starts with "usage: cereal"; each of
        "--trace", "--check", "--wp" and "--stats" occurs in stdout.

    Setup:
        cli_run with argv ["--help"] (no workspace needed).

    Expected:
        As described.

    Spec:
        cli.build_arg_parser (prog "cereal"; usage line of its docstring)
        and cli.main (Raises: SystemExit is caught).
    """
    # How to write:
    #   1. out, err, rc = cli_run(["--help"]).
    #   2. assert rc == 0; assert out.startswith("usage: cereal").
    #   3. for option in ("--trace", "--check", "--wp", "--stats"): assert option in out.
    pytest.skip("TODO(CG): test_cli.test_help")


def test_notes_go_to_stderr(workspace: Path, cli_run: CliRun) -> None:
    """Notes for conditions read as maybe() go to stderr; stdout stays one line.

    Description:
        data_false_alarm.py has two data conditions "i < n" (D10). The
        verdict line alone goes to stdout, exactly as in its golden; each
        note goes to stderr as "note: <note>", in source order.

    Checks:
        stdout lines == DATA_FALSE_ALARM_STDOUT; stderr lines ==
        DATA_FALSE_ALARM_STDERR; exit code == 1.

    Setup:
        workspace, cli_run; argv ["data_false_alarm.py"].

    Expected:
        One stdout line, two stderr lines, exit code 1.

    Spec:
        decisions D10 and D12; docs/semantics.md sections 10.1 and 10.2;
        examples/coverage/data_false_alarm.py.
    """
    # How to write:
    #   1. out, err, rc = cli_run(["data_false_alarm.py"]).
    #   2. assert out.splitlines() == list(DATA_FALSE_ALARM_STDOUT).
    #   3. assert err.splitlines() == list(DATA_FALSE_ALARM_STDERR).
    #   4. assert rc == cli.EXIT_UNSAFE.
    # Pitfalls:
    #   - A note on stdout breaks the golden of data_false_alarm and every
    #     script that reads the one-line output.
    pytest.skip("TODO(CG): test_cli.test_notes_go_to_stderr")


# ---------------------------------------------------------------------------
# Several files, paths and file contents
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "case_id, argv, stdout, stderr_prefixes, code",
    MULTI_FILE_CASES,
    ids=[case[0] for case in MULTI_FILE_CASES],
)
def test_several_files(
    workspace: Path,
    cli_run: CliRun,
    case_id: str,
    argv: Tuple[str, ...],
    stdout: Tuple[str, ...],
    stderr_prefixes: Tuple[str, ...],
    code: int,
) -> None:
    """With several files every line is prefixed with "<path>: " and the exit code is the maximum.

    Description:
        When the arguments expand to more than one file, every stdout and
        stderr line of a file (verdict, --trace lines, notes, errors) starts
        with the POSIX form of its path and ": ", files are processed in
        expansion order, and the exit code is the maximum of the per-file
        codes. A file that cannot be read gets no stdout line. A directory
        that holds a single program is one file: no prefix.

    Checks:
        stdout lines == the case's lines; the stderr lines, in order, start
        with the case's prefixes (same number of lines); exit code == the
        case's.

    Setup:
        workspace, cli_run; one row of MULTI_FILE_CASES.

    Expected:
        As in MULTI_FILE_CASES.

    Spec:
        decisions D12 and D13; docs/semantics.md sections 10.1, 10.2 and
        10.6; cli.main.
    """
    # How to write:
    #   1. out, err, rc = cli_run(list(argv)).
    #   2. assert out.splitlines() == list(stdout).
    #   3. err_lines = err.splitlines(); assert len(err_lines) == len(stderr_prefixes)
    #      and every err_lines[i].startswith(stderr_prefixes[i]).
    #   4. assert rc == code.
    # Pitfalls:
    #   - The decision "several files" is made on the EXPANDED list: one
    #     directory with one program prints no prefix, one pattern matching
    #     two files does.
    #   - The rejection detail after "error: line 2: token-buffer-clash" is
    #     free text; compare prefixes only.
    pytest.skip("TODO(CG): test_cli.test_several_files")


@pytest.mark.parametrize(
    "case_id, args, expected", EXPAND_CASES, ids=[case[0] for case in EXPAND_CASES]
)
def test_expand_paths(
    workspace: Path, case_id: str, args: Tuple[str, ...], expected: Tuple[str, ...]
) -> None:
    """expand_paths expands directories and wildcard patterns itself, in a fixed order.

    Description:
        PowerShell and cmd.exe expand neither directories nor wildcards, so
        the CLI does: a directory becomes every *.py file below it
        (recursively), a pattern with "*" or "?" becomes its matches
        ("**" included; a matching directory is expanded too), both sorted
        by POSIX path, case-sensitively, so the order is the same on Windows
        and Linux; a pattern without a match and any other argument are
        kept as given; argument order and duplicates are kept.

    Checks:
        [p.as_posix() for p in cli.expand_paths(list(args))] ==
        list(expected), and every element is a pathlib.Path.

    Setup:
        workspace (its progs/ tree, onefile/, emptydir/); one row of
        EXPAND_CASES.

    Expected:
        As in EXPAND_CASES.

    Spec:
        docs/semantics.md section 10 (usage: PATH); docs/architecture.md
        section 8 (Windows notes); cli.expand_paths.
    """
    # How to write:
    #   1. result = cli.expand_paths(list(args)).
    #   2. assert all(isinstance(p, Path) for p in result).
    #   3. assert [p.as_posix() for p in result] == list(expected).
    # Pitfalls:
    #   - "progs/B.py" must come before "progs/a.py" on every OS: sorted() on
    #     WindowsPath objects is case-insensitive and would put a.py first.
    #   - expand_paths reads the file system only; it must not open files
    #     (progs/notes.txt is kept although it is not a program).
    pytest.skip("TODO(CG): test_cli.test_expand_paths")


@pytest.mark.parametrize(
    "case_id, argv, stdout, stderr_prefixes, code",
    READ_CASES,
    ids=[case[0] for case in READ_CASES],
)
def test_unreadable_and_encoded_files(
    workspace: Path,
    cli_run: CliRun,
    case_id: str,
    argv: Tuple[str, ...],
    stdout: Tuple[str, ...],
    stderr_prefixes: Tuple[str, ...],
    code: int,
) -> None:
    """BOM and CRLF files are accepted; missing and non-UTF-8 files give exit code 2.

    Description:
        Program files are read as UTF-8 with an optional byte-order mark,
        and CRLF line endings do not change any line number. A file that
        does not exist or is not UTF-8 (UTF-16 written by Windows
        PowerShell 5.1's ">") gets no stdout line, the message
        "error: cannot read <path>: <reason>" on stderr and exit code 2. An
        unmatched wildcard pattern is such a missing file.

    Checks:
        stdout lines == the case's; the stderr lines start with the case's
        prefixes (same number of lines); exit code == the case's.

    Setup:
        workspace (bom.py, crlf.py, utf16.py), cli_run; one row of
        READ_CASES.

    Expected:
        As in READ_CASES.

    Spec:
        docs/semantics.md sections 10.2 and 10.6; docs/architecture.md
        section 8 (utf-8-sig, CRLF, UTF-16); cli.run_one; lang.parse_file.
    """
    # How to write:
    #   1. out, err, rc = cli_run(list(argv)).
    #   2. assert out.splitlines() == list(stdout).
    #   3. err_lines = err.splitlines(); assert len(err_lines) == len(stderr_prefixes)
    #      and every err_lines[i].startswith(stderr_prefixes[i]).
    #   4. assert rc == code.
    # Pitfalls:
    #   - UnicodeDecodeError is a ValueError, not an OSError: run_one must
    #     catch it explicitly, or a UTF-16 file becomes an INTERNAL ERROR.
    #   - The OS-specific reason of "nomatch*.py" ("Invalid argument" on
    #     Windows, "No such file or directory" elsewhere) is not compared.
    pytest.skip("TODO(CG): test_cli.test_unreadable_and_encoded_files")


@pytest.mark.parametrize(
    "case_id, argv, stdout, stderr_prefixes, code",
    NON_ASCII_CASES,
    ids=[case[0] for case in NON_ASCII_CASES],
)
def test_ascii_output(
    workspace: Path,
    cli_run: CliRun,
    case_id: str,
    argv: Tuple[str, ...],
    stdout: Tuple[str, ...],
    stderr_prefixes: Tuple[str, ...],
    code: int,
) -> None:
    """Non-ASCII source text and file names reach the output only as backslash escapes.

    Description:
        Non-ASCII text can enter the output only from outside the tool: a
        source line echoed by --trace, a note quoting a data condition, a
        rejection detail quoting a name, and a file name in the "<path>: "
        prefix. Each is written with backslash escapes ("\\u4e2d"), so a
        Windows console with an ANSI code page never crashes.

    Checks:
        stdout lines == the case's; the stderr lines start with the case's
        prefixes (same number of lines); exit code == the case's; stdout and
        stderr are ASCII (asserted by cli_run).

    Setup:
        workspace (cjk_comment.py, cjk_condition.py, cjk_names.py and the
        file named "\\u4e2d.py"), cli_run; one row of NON_ASCII_CASES.

    Expected:
        As in NON_ASCII_CASES.

    Spec:
        decision D12; docs/semantics.md section 10.5; docs/architecture.md
        section 8; cli._ascii.
    """
    # How to write:
    #   1. out, err, rc = cli_run(list(argv))   (cli_run asserts ASCII).
    #   2. assert out.splitlines() == list(stdout).
    #   3. err_lines = err.splitlines(); assert len(err_lines) == len(stderr_prefixes)
    #      and every err_lines[i].startswith(stderr_prefixes[i]).
    #   4. assert rc == code.
    # Pitfalls:
    #   - The escape of U+4E2D is "\u4e2d" (text.encode("ascii",
    #     "backslashreplace")); characters below U+0100 are escaped as
    #     "\xNN" instead, which is why the data uses a CJK character.
    #   - Whether lang.py or cli.py escapes the note does not matter; only
    #     the prefix of the note is compared.
    pytest.skip("TODO(CG): test_cli.test_ascii_output")


# ---------------------------------------------------------------------------
# Goldens: --check, read_expected, golden_rows, check_examples
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "case_id, argv, goldens, stdout, code", CHECK_CASES, ids=[case[0] for case in CHECK_CASES]
)
def test_check_table(
    workspace: Path,
    cli_run: CliRun,
    case_id: str,
    argv: Tuple[str, ...],
    goldens: Dict[str, Optional[bytes]],
    stdout: Tuple[str, ...],
    code: int,
) -> None:
    """--check prints the comparison table and returns 0, or 4 on any mismatch.

    Description:
        --check compares the default-mode line of every file with its
        .expected golden (read with utf-8-sig, trailing whitespace and
        trailing empty lines dropped, exactly one line required) and prints
        one row per file, two explanation lines under each mismatch and a
        summary line. A missing or unreadable golden is a mismatch. The
        per-file verdicts do not matter: UNSAFE and REJECTED programs with
        matching goldens give 0. Notes are not printed.

    Checks:
        stdout lines == the case's table; stderr == ""; exit code == the
        case's.

    Setup:
        workspace, cli_run; one row of CHECK_CASES. Before the run, every
        entry of goldens overwrites (bytes) or deletes (None) that golden in
        the workspace; then cli_run([*argv, "--check"]).

    Expected:
        As in CHECK_CASES; e.g. the proposal's W row as golden gives a
        MISMATCH row with "expected: UNSAFE (rule 1), run 1, 2, 3, 4" and
        exit code 4.

    Spec:
        docs/semantics.md sections 10.4 and 10.6; decision D13;
        cli.format_check_table, cli.golden_rows and cli.read_expected.
    """
    # How to write:
    #   1. for name, data in goldens.items():
    #          path = workspace / name
    #          if data is None: path.unlink()
    #          else: path.write_bytes(data).
    #   2. out, err, rc = cli_run([*argv, "--check"]).
    #   3. assert out.splitlines() == list(stdout); assert err == ""; assert rc == code.
    # Pitfalls:
    #   - The columns are fixed: the status padded to 8 characters, two
    #     spaces, the path; explanation lines start with 10 spaces;
    #     "actual:" has three spaces after the colon to align with
    #     "expected: "; further lines of a multi-line golden start with 20
    #     spaces.
    #   - In --check mode main() prints no per-file stderr text (notes,
    #     rejection details), so stderr is empty even for
    #     data_false_alarm.py.
    pytest.skip("TODO(CG): test_cli.test_check_table")


@pytest.mark.parametrize(
    "case_id, golden, expected",
    READ_EXPECTED_CASES,
    ids=[case[0] for case in READ_EXPECTED_CASES],
)
def test_read_expected(
    workspace: Path,
    case_id: str,
    golden: Optional[bytes],
    expected: Union[Tuple[str, ...], None, Type[Exception]],
) -> None:
    """read_expected normalises a golden file, or reports that it is missing or not UTF-8.

    Description:
        The golden of golden.py is golden.expected, decoded with utf-8-sig,
        split into lines, trailing whitespace removed from every line and
        trailing empty lines dropped (inner empty lines are kept). A missing
        golden gives None; a non-UTF-8 golden raises UnicodeDecodeError.

    Checks:
        cli.read_expected(Path("golden.py")) == list(expected) for a tuple,
        is None for None, and raises the exception type otherwise.

    Setup:
        workspace; one row of READ_EXPECTED_CASES: golden.expected is
        written with the case's bytes (not written for None). golden.py
        itself need not exist.

    Expected:
        As in READ_EXPECTED_CASES; e.g. b"SAFE\\r\\n\\r\\n" gives ["SAFE"]
        (read_expected's own example).

    Spec:
        docs/semantics.md section 10.4; docs/architecture.md section 8;
        cli.read_expected.
    """
    # How to write:
    #   1. if golden is not None: (workspace / "golden.expected").write_bytes(golden).
    #   2. if isinstance(expected, type):
    #          with pytest.raises(expected): cli.read_expected(Path("golden.py"))
    #      elif expected is None: assert cli.read_expected(Path("golden.py")) is None
    #      else: assert cli.read_expected(Path("golden.py")) == list(expected).
    # Pitfalls:
    #   - Path("golden.py").with_suffix(".expected") is the golden; never
    #     append ".expected" to the full name ("golden.py.expected").
    pytest.skip("TODO(CG): test_cli.test_read_expected")


def test_check_examples_lists_mismatches(workspace: Path) -> None:
    """golden_rows reports every file; check_examples keeps only the mismatches.

    Description:
        golden_rows is the single golden comparison of the project (also
        used by tests/test_examples.py through check_examples): one row
        (path, expected, actual, ok) per program in input order.
        check_examples keeps the rows that do not match, without the flag.

    Checks:
        With W.expected replaced by the proposal's W row:
        cli.golden_rows([Path("B.py"), Path("W.py")]) ==
        [(Path("B.py"), B_LINE, B_LINE, True),
         (Path("W.py"), PROPOSAL_W_LINE, W_LINE, False)], and
        cli.check_examples(same paths) ==
        [(Path("W.py"), PROPOSAL_W_LINE, W_LINE)]; with the original golden
        restored, cli.check_examples(same paths) == [].

    Setup:
        workspace (B.py, W.py and their goldens); W.expected overwritten
        with PROPOSAL_W_LINE + "\\n", then restored.

    Expected:
        As described.

    Spec:
        docs/semantics.md section 10.4; cli.golden_rows and
        cli.check_examples; tests/test_examples.py.
    """
    # How to write:
    #   1. paths = [Path("B.py"), Path("W.py")]; original = Path("W.expected").read_bytes().
    #   2. Path("W.expected").write_bytes(PROPOSAL_W_LINE.encode("ascii") + b"\n").
    #   3. assert cli.golden_rows(paths) == [(paths[0], B_LINE, B_LINE, True),
    #                                        (paths[1], PROPOSAL_W_LINE, W_LINE, False)].
    #   4. assert cli.check_examples(paths) == [(paths[1], PROPOSAL_W_LINE, W_LINE)].
    #   5. Path("W.expected").write_bytes(original); assert cli.check_examples(paths) == [].
    # Pitfalls:
    #   - The rows hold the Path objects that were passed in, unchanged (no
    #     resolve(), no as_posix()): test_examples prints them.
    pytest.skip("TODO(CG): test_cli.test_check_examples_lists_mismatches")


# ---------------------------------------------------------------------------
# --trace
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "case_id, file, stdout, code", TRACE_CASES, ids=[case[0] for case in TRACE_CASES]
)
def test_trace(
    workspace: Path,
    cli_run: CliRun,
    case_id: str,
    file: str,
    stdout: Tuple[str, ...],
    code: int,
) -> None:
    """--trace prints the printed run step by step, in the exact format of docs/semantics.md 10.3.

    Description:
        For an UNSAFE program the verdict line is followed by "0. start ->
        <s0>" and one numbered line per step with the state after it; a NIC
        step is a numbered step (D1); a test step shows its outcome,
        "[true]" or "[false]"; the last line is the error edge with the rule
        and the reason. A SAFE program gets one line with the number of
        configurations explored. A rejected or unreadable file gets no
        trace.

    Checks:
        stdout lines == the case's lines; exit code == the case's.

    Setup:
        workspace, cli_run; one row of TRACE_CASES; argv [file, "--trace"].

    Expected:
        As in TRACE_CASES; for W exactly EXPECTED_W_TRACE.

    Spec:
        docs/semantics.md sections 5.6 (reasons), 9.3 (labels) and 10.3;
        decisions D1, D2, D3, D12; proposal Section 1 ("one concrete run to
        follow by hand"); cli.render_trace.
    """
    # How to write:
    #   1. out, err, rc = cli_run([file, "--trace"]).
    #   2. assert out.splitlines() == list(stdout); assert rc == code.
    # Pitfalls:
    #   - The state shown after step i is ErrorRun.states[i] (the state
    #     BEFORE step i + 1); the last line shows the error, not a state.
    #   - The last step number equals the length of the printed run (W: 5).
    pytest.skip("TODO(CG): test_cli.test_trace")


# ---------------------------------------------------------------------------
# analyze() and the Report
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "case_id, file, safe, verdict, notes", REPORT_CASES, ids=[case[0] for case in REPORT_CASES]
)
def test_analyze_report(
    workspace: Path,
    case_id: str,
    file: str,
    safe: bool,
    verdict: str,
    notes: Tuple[str, ...],
) -> None:
    """analyze() returns a consistent Report; verdict_line and render agree with it.

    Description:
        The verdict comes from the checker and the run from the explorer;
        the Report keeps the path, the program, the ONE universe, the
        checker's statistics and the program's notes. Without options,
        render() is exactly the verdict line (D12).

    Checks:
        For r = cli.analyze(p, path=file) with p = lang.parse_file(Path(file)):
        r.safe is safe; r.safe == (r.exploration.error is None);
        cli.verdict_line(r) == verdict; cli.render(r) == verdict;
        r.notes == p.notes == notes; r.path == file; r.program == p;
        r.universe == model.Universe.of(p); and for a universe u given by
        the caller, cli.analyze(p, u=u).universe is u.

    Setup:
        workspace; one row of REPORT_CASES.

    Expected:
        All hold.

    Spec:
        docs/architecture.md section 3.3 (data flow); decisions D3 and D12;
        cli.analyze, cli.Report, cli.verdict_line, cli.render.
    """
    # How to write:
    #   1. p = lang.parse_file(Path(file)); r = cli.analyze(p, path=file).
    #   2. Assert every equality of Checks (use "is" for r.safe and for the
    #      given universe).
    # Pitfalls:
    #   - render(r) has no trailing newline; run_one adds it.
    pytest.skip("TODO(CG): test_cli.test_analyze_report")


def test_analyze_gives_both_tools_one_universe(
    workspace: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """analyze() hands the very same Universe object to the checker and to the explorer.

    Description:
        Result 2 compares the two tools on one state space, and the order of
        tokens inside a State (sorted by name, D2) must be identical on both
        sides; so analyze() builds ONE Universe and passes that object to
        both tools, and the Report keeps it.

    Checks:
        Every Universe received by checker.Checker.__init__ and by
        explorer.explore during cli.analyze(p) is the object r.universe
        ("is", not "=="), and both tools received one.

    Setup:
        workspace; p = lang.parse_file(Path("W.py")); monkeypatch wraps
        checker.Checker.__init__ and explorer.explore with spies that record
        their universe argument and call the originals.

    Expected:
        At least one recorded universe per tool, all identical to
        r.universe.

    Spec:
        docs/architecture.md section 3.3 ("ONE Universe, given to both
        tools"); cli.analyze (Pitfalls); decision D2.
    """
    # How to write:
    #   1. seen = {"checker": [], "explorer": []}
    #      original_init = checker.Checker.__init__; original_explore = explorer.explore
    #   2. Local spies: spy_init(self, u) records u in seen["checker"] and calls
    #      original_init(self, u); spy_explore(p, u=None, start=None, *, full=False)
    #      records u in seen["explorer"] and returns original_explore(p, u, start,
    #      full=full). monkeypatch.setattr both.
    #   3. r = cli.analyze(lang.parse_file(Path("W.py"))).
    #   4. assert seen["checker"] and seen["explorer"];
    #      assert all(u is r.universe for u in seen["checker"] + seen["explorer"]).
    # Pitfalls:
    #   - If analyze passes u=None to explore, explore builds its own
    #     Universe: equal, but not the same object. The spy records None and
    #     the test fails, as it should.
    pytest.skip("TODO(CG): test_cli.test_analyze_gives_both_tools_one_universe")


# ---------------------------------------------------------------------------
# P2 reports: --wp and --stats
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "case_id, file, stdout, code", WP_CASES, ids=[case[0] for case in WP_CASES]
)
def test_wp_report(
    workspace: Path,
    cli_run: CliRun,
    case_id: str,
    file: str,
    stdout: Tuple[str, ...],
    code: int,
) -> None:
    """--wp (P2) prints wp(P, S) and the wp before each program point, in a fixed order.

    Description:
        After the verdict line: the header "wp(P, S): K of N states (s0 is
        in it | s0 is not in it)", the states of wp(P, S) one per line in
        Universe.all_states() order (or "  {}"), then, unless the program
        has no program point, "wp before each program point:" and one line
        per point, sorted by line. These reproduce the hand computations of
        the proposal: wp(x = 1, S) = {idle, fin(x)}, wp(B, S) = {} and
        wp(D, S) = {idle, fin(x)} (not S).

    Checks:
        stdout lines == the case's lines; exit code == the case's.

    Setup:
        workspace, cli_run; one row of WP_CASES; argv [file, "--wp"].

    Expected:
        As in WP_CASES (the examples of cli.render_wp's docstring).

    Spec:
        proposal Section 3 ("Checker"); docs/semantics.md sections 8.4 and
        13 (item 5); cli.render_wp; checker.annotate (P2).
    """
    # How to write:
    #   1. out, err, rc = cli_run([file, "--wp"]).
    #   2. assert out.splitlines() == list(stdout); assert rc == code.
    # Pitfalls:
    #   - Never print a frozenset in its iteration order: it changes with
    #     PYTHONHASHSEED. The expected order is all_states() order (idle,
    #     fly, fin).
    pytest.skip("TODO(CG): test_cli.test_wp_report")


@pytest.mark.parametrize(
    "case_id, file, stdout, code", STATS_CASES, ids=[case[0] for case in STATS_CASES]
)
def test_stats_report(
    workspace: Path,
    cli_run: CliRun,
    case_id: str,
    file: str,
    stdout: Tuple[str, ...],
    code: int,
) -> None:
    """--stats (P2) prints the measured sizes next to the bounds of Result 3.

    Description:
        After the verdict line: |S| with its formula, the number of program
        points, one line per loop fixpoint (rounds and strict decreases
        against |S| + 1 and |S|) or "loops: none", the number of wp calls,
        the configurations and continuations of a FULL exploration against
        their bounds, and for an UNSAFE program the size of the search that
        stopped at the printed run.

    Checks:
        stdout has as many lines as the case; every line equals the case's
        line, except the line STATS_WP_CALLS_PREFIX, which must be that
        prefix followed by a positive decimal integer; exit code == the
        case's.

    Setup:
        workspace, cli_run; one row of STATS_CASES; argv [file, "--stats"].

    Expected:
        As in STATS_CASES (L1 is the example of cli.render_stats's
        docstring).

    Spec:
        proposal Result 3; docs/semantics.md sections 8.5 and 13 (item 2:
        at most |S| + 1 rounds); cli.render_stats.
    """
    # How to write:
    #   1. out, err, rc = cli_run([file, "--stats"]); lines = out.splitlines().
    #   2. assert len(lines) == len(stdout); assert rc == code.
    #   3. for got, want in zip(lines, stdout):
    #          if want == STATS_WP_CALLS_PREFIX:
    #              assert got.startswith(want) and got[len(want):].isdigit()
    #                     and int(got[len(want):]) > 0
    #          else: assert got == want.
    # Pitfalls:
    #   - The configuration count of an UNSAFE program comes from a full
    #     exploration (full=True); the stopped search is the last line.
    pytest.skip("TODO(CG): test_cli.test_stats_report")


def test_report_order(workspace: Path, cli_run: CliRun) -> None:
    """--trace, --wp and --stats can be combined; their reports follow the verdict in this order.

    Description:
        Whatever the order of the options on the command line, the output
        is the verdict line, then the --trace report, then the --wp report,
        then the --stats report.

    Checks:
        For B.py: the lines of cli_run(["B.py", "--stats", "--wp", "--trace"])
        equal the lines of the --trace run, followed by the --wp run's lines
        without its verdict line, followed by the --stats run's lines
        without its verdict line; the exit code is 1.

    Setup:
        workspace, cli_run; four runs on B.py (one per option, one with all
        three).

    Expected:
        As described.

    Spec:
        cli.render and cli.build_arg_parser ("their reports follow the
        verdict line in this order"); docs/semantics.md section 10.
    """
    # How to write:
    #   1. trace = cli_run(["B.py", "--trace"])[0].splitlines()
    #      wp = cli_run(["B.py", "--wp"])[0].splitlines()
    #      stats = cli_run(["B.py", "--stats"])[0].splitlines()
    #   2. out, _err, rc = cli_run(["B.py", "--stats", "--wp", "--trace"])
    #   3. assert out.splitlines() == trace + wp[1:] + stats[1:]; assert rc == 1.
    # Pitfalls:
    #   - render_wp computes with Checker objects of its own and must not
    #     touch r.checker_stats; otherwise the "wp calls" line of the
    #     combined run differs from the one of the --stats run.
    pytest.skip("TODO(CG): test_cli.test_report_order")


# ---------------------------------------------------------------------------
# The entry points in a subprocess
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "case_id, args, stdout, code", SUBPROCESS_CASES, ids=[case[0] for case in SUBPROCESS_CASES]
)
def test_module_entry_points(
    workspace: Path, case_id: str, args: Tuple[str, ...], stdout: Tuple[str, ...], code: int
) -> None:
    """Both module entry points work in a real process whose stdio is ASCII.

    Description:
        "python -m cereal.cli" and "python -m cereal" both run the same
        main() and exit with its code. The child runs with
        PYTHONIOENCODING=ascii, so any non-ASCII character on stdout or
        stderr would crash it, as on a Windows console whose stdout is piped
        with an ANSI code page. stderr stays empty: no notes for these
        programs and no runpy RuntimeWarning (which would appear if
        cereal/__init__.py imported cereal.cli).

    Checks:
        The child's stdout, decoded as ASCII with "\\r\\n" turned into
        "\\n", has exactly the case's lines; its stderr is empty; its exit
        status is the case's code.

    Setup:
        workspace; one row of SUBPROCESS_CASES; the child is
        [sys.executable, *args] with cwd = workspace and an environment
        that adds REPO_ROOT to PYTHONPATH and sets PYTHONIOENCODING=ascii.

    Expected:
        As in SUBPROCESS_CASES.

    Spec:
        decisions D12, D13; docs/semantics.md section 10 (usage: python -m
        cereal.cli and python -m cereal); cereal/__main__.py;
        cereal/__init__.py (imports no submodule); docs/architecture.md
        section 8.
    """
    # How to write:
    #   1. env = dict(os.environ)
    #      env["PYTHONPATH"] = os.pathsep.join(
    #          [str(REPO_ROOT)] + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else []))
    #      env["PYTHONIOENCODING"] = "ascii"
    #   2. proc = subprocess.run([sys.executable, *args], cwd=workspace, env=env,
    #                            capture_output=True, timeout=120)
    #   3. out = proc.stdout.decode("ascii").replace("\r\n", "\n")
    #      (a UnicodeDecodeError is a failure: the output must be ASCII).
    #   4. assert out.splitlines() == list(stdout); assert proc.stderr == b"";
    #      assert proc.returncode == code.
    # Pitfalls:
    #   - Use sys.executable, never "python" or "py": the child must be the
    #     interpreter (and virtual environment) that runs pytest.
    #   - On Windows a child writes "\r\n" to a pipe; normalise before
    #     comparing.
    #   - Keep the timeout finite but generous: starting Python on a Windows
    #     CI runner can take seconds.
    pytest.skip("TODO(CG): test_cli.test_module_entry_points")
