"""test_examples.py -- one command runs every example against its .expected file (P0).

Role:
    The proposal's "every example is an executable file with its expected
    output, worked out by hand, and one command runs them all" (Section 3,
    "Evaluation"). One parametrized case per examples/**/*.py checks,
    through cli.check_examples, that the CLI's default-mode line equals the
    hand-computed golden file next to the program. The golden comparison
    itself exists only once, in cli.golden_rows (docs/semantics.md section
    10.4); this file never reads a golden to compare it with the tool.

    The other tests check the example files themselves, without running the
    tool: the set of examples is the documented one; every program has its
    golden and vice versa; every golden still holds the documented,
    hand-computed line in canonical form; every file is ASCII with a final
    newline; every program starts on line 1 and explains itself in a
    "# Why:" comment after the program; and the table/ programs are the
    programs of the proposal's examples table line by line, so that the
    line numbers of a run are the proposal's.

    This file does not test the CLI's options, exit codes or error paths
    (tests/test_cli.py) and does not call the checker or the explorer
    directly (tests/test_checker.py, tests/test_explorer.py).

Depends on:
    cereal.cli (check_examples only); pytest; Python standard library
    (pathlib, typing).

Must not import:
    Nothing is forbidden by the import graph (tests may import any cereal
    module, docs/architecture.md section 3.1). It must not re-implement the
    golden comparison, which exists once, in cli.golden_rows.

Public API:
    None (pytest collects the test_* functions). Module constants:
    REPO_ROOT, EXAMPLES_DIR; EXAMPLES and EXAMPLE_IDS (one case per
    program); EXAMPLE_FILES and EXAMPLE_FILE_IDS (programs and goldens);
    EXAMPLE_COUNTS, EMPTY_EXAMPLES, WHY_PREFIX; EXPECTED_OUTPUTS (the
    documented line of every example); TABLE_PROGRAMS (the proposal's
    programs).

Spec:
    docs/semantics.md sections 2.4 (example files start on line 1) and 10
    (output format and --check; decision D12); docs/architecture.md
    sections 2, 6.2, 6.3, 7.2 and 7.3 (the examples and their expected
    outputs); docs/spec-style.md sections 5 and 6 (tests; ASCII, LF, no
    BOM); proposal Section 1 (examples table) and Section 3 ("Evaluation").
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, List, Tuple

import pytest

from cereal import cli  # noqa: F401  (cli.check_examples is the golden comparison)

# ---------------------------------------------------------------------------
# Paths and the parametrization (simple globbing at import time only)
# ---------------------------------------------------------------------------

#: The repository root (tests/ is one level below it). Every path in this file
#: is absolute, so the tests do not depend on the working directory.
REPO_ROOT: Path = Path(__file__).resolve().parent.parent

#: The examples directory.
EXAMPLES_DIR: Path = REPO_ROOT / "examples"

#: Every example program, sorted by POSIX path: the same order on Windows and
#: Linux (sorting Path objects is case-insensitive on Windows only).
EXAMPLES: List[Path] = sorted(EXAMPLES_DIR.glob("**/*.py"), key=Path.as_posix)

#: pytest ids of EXAMPLES: the path relative to the repository root, e.g.
#: "examples/table/W.py" (also the form the --check table prints).
EXAMPLE_IDS: List[str] = [path.relative_to(REPO_ROOT).as_posix() for path in EXAMPLES]

#: Every file of the examples: the programs and their .expected goldens.
EXAMPLE_FILES: List[Path] = sorted(
    list(EXAMPLES_DIR.glob("**/*.py")) + list(EXAMPLES_DIR.glob("**/*.expected")),
    key=Path.as_posix,
)

#: pytest ids of EXAMPLE_FILES, e.g. "examples/table/W.expected".
EXAMPLE_FILE_IDS: List[str] = [path.relative_to(REPO_ROOT).as_posix() for path in EXAMPLE_FILES]

# ---------------------------------------------------------------------------
# Specification data
# ---------------------------------------------------------------------------

#: Number of example programs per directory below examples/ (docs/architecture.md
#: section 2): the 11 table examples (P0), the 12 extra examples (P1) and the
#: 9 coverage examples (P2).
EXAMPLE_COUNTS: Dict[str, int] = {"table": 11, "extra": 12, "coverage": 9}

#: The only example files that are empty (0 bytes): the empty program, which
#: is SAFE with |S| = 1. Every other example file ends with a newline.
EMPTY_EXAMPLES: Tuple[str, ...] = ("examples/coverage/empty.py",)

#: Every non-empty example explains itself in a comment after the program
#: that starts with this prefix (docs/architecture.md section 7.3).
WHY_PREFIX = "# Why:"

#: The documented, hand-computed output line of every example
#: (docs/architecture.md section 7.3), keyed by the program's path relative
#: to the repository root. Each .expected file must hold exactly this line.
#: Adding or changing an example means changing this table, the tables of
#: docs/architecture.md section 7.3 and docs/evaluation.md, and the golden
#: file, after a blind re-computation (docs/semantics.md section 1).
EXPECTED_OUTPUTS: Dict[str, str] = {
    # table/ (P0): the proposal's examples table, W corrected (D1).
    "examples/table/B.py": "UNSAFE (rule 1), run 1, 2",
    "examples/table/C.py": "SAFE",
    "examples/table/D.py": "SAFE",
    "examples/table/E.py": "UNSAFE (rule 1), run 1, 2",
    "examples/table/G.py": "UNSAFE (rule 1), run 1, 2, 5",
    "examples/table/G_safe.py": "SAFE",
    "examples/table/H.py": "UNSAFE (rule 1), run 1, 2",
    "examples/table/L1.py": "UNSAFE (rule 1), run 1, 2, 3, 1, 2",
    "examples/table/L1_safe.py": "SAFE",
    "examples/table/R.py": "UNSAFE (rule 2), run 1, 2",
    "examples/table/W.py": "UNSAFE (rule 1), run 1, 2, NIC t, 3, 4",
    # extra/ (P1): bugs compare.py cannot see, and the output rules D1-D3.
    "examples/extra/done_idle.py": "SAFE",
    "examples/extra/double_buffer_bug.py": "UNSAFE (rule 1), run 1, 2, 3, 4, NIC u, 5, 6",
    "examples/extra/double_buffer_safe.py": "SAFE",
    "examples/extra/double_nic.py": "UNSAFE (rule 1), run 1, 2, 3, NIC t, NIC u, 4, 5, 6",
    "examples/extra/hidden_branch.py": "UNSAFE (rule 1), run 1, 2, 3, NIC t, 4, 5",
    "examples/extra/nic_before_test.py": "UNSAFE (rule 2), run 1, NIC t, 2, 3, 4",
    "examples/extra/nic_order.py": "UNSAFE (rule 1), run 1, 2, NIC t, 3, NIC u, 4, 5, 6",
    "examples/extra/poll_then_reuse.py": "SAFE",
    "examples/extra/shortest_rule_wins.py": "UNSAFE (rule 2), run 1, 2, 3, 2, 3",
    "examples/extra/tie_rule.py": "UNSAFE (rule 1), run 1, 2, 3",
    "examples/extra/two_nic_steps.py": "UNSAFE (rule 1), run 1, 2, NIC t, NIC u, 3, 4, 5, 6",
    "examples/extra/wait_idle.py": "UNSAFE (rule 1), run 1, 2, 3",
    # coverage/ (P2): the remaining syntax and corner cases.
    "examples/coverage/data_false_alarm.py": "UNSAFE (rule 1), run 1, 2, 6, 7",
    "examples/coverage/elif_chain.py": "UNSAFE (rule 1), run 1, 2, 4, 8",
    "examples/coverage/empty.py": "SAFE",
    "examples/coverage/if_without_else.py": "UNSAFE (rule 1), run 1, 2, 4",
    "examples/coverage/or_condition.py": "UNSAFE (rule 1), run 1, 2, NIC u, 3, 4",
    "examples/coverage/poll_then_write.py": "SAFE",
    "examples/coverage/rule2_loop.py": "UNSAFE (rule 2), run 1, 2, 1, 2",
    "examples/coverage/server_loop_safe.py": "SAFE",
    "examples/coverage/unreachable_after_loop.py": "SAFE",
}

#: The programs of the proposal's examples table (Section 1), line by line,
#: plus G_safe and L1_safe, which its "Why" column promises ("with the write
#: in the if branch", "with wait(t) at the end of the loop"). Indentation is 4
#: spaces per level. Keyed by the base name of examples/table/<name>.py.
TABLE_PROGRAMS: Dict[str, Tuple[str, ...]] = {
    "B": ("t = send(x)", "x = 1"),
    "C": ("t = send(x)", "u = send(x)"),
    "D": ("t = send(x)", "wait(t)", "x = 1"),
    "E": ("t = send(x)", "x = 1", "while True:", "    pass"),
    "G": ("t = send(x)", "if done(t):", "    pass", "else:", "    x = 1"),
    "G_safe": ("t = send(x)", "if done(t):", "    x = 1", "else:", "    pass"),
    "H": ("t = send(x)", "x = x", "wait(t)"),
    "L1": ("while maybe():", "    x = 1", "    t = send(x)"),
    "L1_safe": ("while maybe():", "    x = 1", "    t = send(x)", "    wait(t)"),
    "R": ("t = send(x)", "t = send(y)"),
    "W": ("t = send(x)", "u = send(x)", "wait(t)", "x = 1"),
}


# ---------------------------------------------------------------------------
# The goldens, through the CLI
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", EXAMPLES, ids=EXAMPLE_IDS)
def test_example_matches_expected(path: Path) -> None:
    """The CLI prints the hand-computed golden line of one example program.

    Description:
        Runs one example through cli.check_examples, the single golden
        comparison of the project (cli.golden_rows): the first stdout line
        of the CLI in default mode must equal the normalised content of the
        .expected file next to the program.

    Checks:
        cli.check_examples([path]) == [].

    Setup:
        path: one program of EXAMPLES (parametrized; the id is its path
        relative to the repository root, e.g. "examples/table/W.py").

    Expected:
        No mismatch. On failure the message shows the expected and the
        actual line.

    Spec:
        docs/semantics.md sections 10.1 and 10.4 (decision D12);
        docs/architecture.md sections 6.2, 7.2 and 7.3; proposal Section 3
        ("Evaluation": one command runs them all).
    """
    # How to write:
    #   1. mismatches = cli.check_examples([path]).
    #   2. assert mismatches == [], with the message
    #      "\n".join(f"{p.as_posix()}: expected {e!r}, actual {a!r}"
    #                for p, e, a in mismatches).
    # Pitfalls:
    #   - Never read or compare the .expected file here: the comparison
    #     exists once, in cli.golden_rows (docs/semantics.md section 10.4).
    #   - Never make a failing case pass by copying the tool's output into
    #     the .expected file: goldens are computed by hand
    #     (docs/architecture.md section 7.3). If
    #     test_golden_file_is_the_documented_line passes, the golden is the
    #     documented one and the tool is what changed.
    #   - While some module is unfinished, the actual text is a line such as
    #     "INTERNAL ERROR: NotImplementedError: TODO(BK): lang.parse_file",
    #     which names the missing function.
    #   - Pass the absolute path as EXAMPLES holds it; the result must not
    #     depend on the working directory.
    pytest.skip("TODO(YX): test_examples.test_example_matches_expected")


# ---------------------------------------------------------------------------
# The example files themselves (no tool involved)
# ---------------------------------------------------------------------------


def test_example_inventory() -> None:
    """The examples directory holds exactly the documented examples.

    Description:
        The module-level glob found every documented example and nothing
        else: 11 programs in table/, 12 in extra/ and 9 in coverage/. This
        test also turns a missing or empty examples/ directory into a
        failure; on its own, an empty parameter list only makes pytest skip
        test_example_matches_expected.

    Checks:
        set(EXAMPLE_IDS) == set(EXPECTED_OUTPUTS), and the number of
        EXAMPLES per first directory below examples/ equals EXAMPLE_COUNTS.

    Setup:
        EXAMPLES, EXAMPLE_IDS, EXPECTED_OUTPUTS and EXAMPLE_COUNTS (module
        constants).

    Expected:
        Both equalities hold; in particular EXAMPLES is not empty.

    Spec:
        docs/architecture.md sections 2 and 7.3.
    """
    # How to write:
    #   1. assert EXAMPLES, f"no example program below {EXAMPLES_DIR}".
    #   2. missing = sorted(set(EXPECTED_OUTPUTS) - set(EXAMPLE_IDS))
    #      unknown = sorted(set(EXAMPLE_IDS) - set(EXPECTED_OUTPUTS))
    #      assert not missing and not unknown (the message lists both).
    #   3. counts = collections.Counter(
    #          path.relative_to(EXAMPLES_DIR).parts[0] for path in EXAMPLES)
    #      assert dict(counts) == EXAMPLE_COUNTS.
    # Pitfalls:
    #   - An example added without an entry in EXPECTED_OUTPUTS fails here on
    #     purpose: its expected line must be documented (docs/architecture.md
    #     section 7.3, docs/evaluation.md) before it counts as an example.
    pytest.skip("TODO(YX): test_examples.test_example_inventory")


def test_programs_and_goldens_are_paired() -> None:
    """Every example program has a .expected file and every .expected file has a program.

    Description:
        A program without a golden would only show up as a MISMATCH row of
        --check; a golden without a program would never be compared at all.
        Both are mistakes in the examples directory.

    Checks:
        The set of paths of examples/**/*.py without their suffix equals the
        set of paths of examples/**/*.expected without their suffix.

    Setup:
        The files below EXAMPLES_DIR.

    Expected:
        Equal sets; the failure message lists the programs without a golden
        and the goldens without a program.

    Spec:
        docs/architecture.md sections 2 and 7.3 ("every X.py comes with its
        hand-computed one-line X.expected"); proposal Section 3
        ("Evaluation").
    """
    # How to write:
    #   1. programs = {p.with_suffix("").relative_to(REPO_ROOT).as_posix()
    #                  for p in EXAMPLES_DIR.glob("**/*.py")}
    #      goldens  = {p.with_suffix("").relative_to(REPO_ROOT).as_posix()
    #                  for p in EXAMPLES_DIR.glob("**/*.expected")}
    #   2. assert programs == goldens, with the message
    #      f"no .expected: {sorted(programs - goldens)}; "
    #      f"no program: {sorted(goldens - programs)}".
    # Pitfalls:
    #   - Compare stems including their directories: table/B.expected does not
    #     pair with extra/B.py.
    pytest.skip("TODO(YX): test_examples.test_programs_and_goldens_are_paired")


@pytest.mark.parametrize("rel, line", list(EXPECTED_OUTPUTS.items()), ids=list(EXPECTED_OUTPUTS))
def test_golden_file_is_the_documented_line(rel: str, line: str) -> None:
    """Each .expected file holds its documented line, in canonical form.

    Description:
        Two independent records of every hand-computed answer must agree:
        the golden file and the documented table (EXPECTED_OUTPUTS, from
        docs/architecture.md section 7.3). The golden must also be in
        canonical form: exactly one line (D12), ASCII, a final LF, no BOM,
        no CR and no trailing whitespace. This needs no tool, so it already
        holds in the skeleton.

    Checks:
        (REPO_ROOT / rel).with_suffix(".expected").read_bytes() ==
        (line + "\\n").encode("ascii").

    Setup:
        rel, line: one item of EXPECTED_OUTPUTS (parametrized; the id is
        rel).

    Expected:
        Byte-for-byte equality.

    Spec:
        docs/architecture.md section 7.3 (hand-computed goldens, never
        generated by the tool); docs/semantics.md sections 1 (changing a
        golden) and 10.1 (one line per file, D12); docs/spec-style.md
        section 6 (ASCII, LF, no BOM).
    """
    # How to write:
    #   1. golden = (REPO_ROOT / rel).with_suffix(".expected")
    #   2. assert golden.is_file(), f"{rel}: no .expected file"
    #   3. assert golden.read_bytes() == (line + "\n").encode("ascii")
    # Pitfalls:
    #   - Compare bytes, never text read in text mode: a CRLF, a BOM or a
    #     trailing space must fail here, although cli.read_expected tolerates
    #     all three (a teammate's editor must not silently rewrite goldens).
    #   - If this test fails, a golden was edited; if only
    #     test_example_matches_expected fails, the tool changed. A golden may
    #     change only by the procedure of docs/semantics.md section 1.
    pytest.skip("TODO(YX): test_examples.test_golden_file_is_the_documented_line")


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=EXAMPLE_FILE_IDS)
def test_example_file_is_ascii_with_final_newline(path: Path) -> None:
    """Every example file is ASCII, uses LF line endings and ends with a newline.

    Description:
        Example files are read by the CLI on Windows and on Linux. They must
        be plain ASCII (no BOM, no GBK or UTF-16 bytes) with LF line endings,
        and each one ends with a newline, except the empty program, which is
        an empty file.

    Checks:
        The bytes of path are ASCII and contain no CR; the file is empty if
        its path is in EMPTY_EXAMPLES, and otherwise it is non-empty and
        ends with b"\\n".

    Setup:
        path: one file of EXAMPLE_FILES, a program or a golden
        (parametrized; the id is its path relative to the repository root).

    Expected:
        All conditions hold.

    Spec:
        docs/spec-style.md section 6 (ASCII, UTF-8 without BOM, LF);
        docs/architecture.md sections 7.3 and 8 (Windows notes);
        .editorconfig (insert_final_newline) and .gitattributes (eol=lf).
    """
    # How to write:
    #   1. data = path.read_bytes(); rel = path.relative_to(REPO_ROOT).as_posix().
    #   2. assert data.isascii(), with the offset of the first non-ASCII byte
    #      in the message (next(i for i, b in enumerate(data) if b > 127)).
    #   3. assert b"\r" not in data.
    #   4. if rel in EMPTY_EXAMPLES: assert data == b""
    #      else: assert data.strip() and data.endswith(b"\n").
    # Pitfalls:
    #   - Never decode with errors="ignore" or "replace": that hides exactly
    #     the bytes this test is about.
    #   - tests/test_style.py checks ASCII and LF for every .py and .expected
    #     file of the repository too; this test adds the final newline and
    #     gives one readable case per example file.
    pytest.skip("TODO(YX): test_examples.test_example_file_is_ascii_with_final_newline")


@pytest.mark.parametrize("path", EXAMPLES, ids=EXAMPLE_IDS)
def test_example_program_starts_on_line_1(path: Path) -> None:
    """The program starts on line 1 and its explanation comes after it.

    Description:
        A comment before the program would shift every line number of every
        run, so an example starts with its first statement on line 1, and
        its "# Why:" explanation comes after the last statement (comments
        after the program change no line number of the program).

    Checks:
        For a file of EMPTY_EXAMPLES: it has no line at all. For every other
        example: line 1 is a statement (neither blank nor a comment); no
        statement follows the first comment line; and some comment line
        after the program starts with WHY_PREFIX.

    Setup:
        path: one program of EXAMPLES (parametrized; the id is its path
        relative to the repository root).

    Expected:
        All conditions hold.

    Spec:
        docs/semantics.md section 2.4 ("Example files start on line 1
        without a header comment"); docs/architecture.md section 7.3
        (rules for examples).
    """
    # How to write:
    #   1. rel = path.relative_to(REPO_ROOT).as_posix()
    #      lines = path.read_text(encoding="ascii").splitlines()
    #   2. if rel in EMPTY_EXAMPLES: assert lines == []; return.
    #   3. A line is a statement line iff line.strip() != "" and not
    #      line.strip().startswith("#"). assert lines[0] is a statement line.
    #   4. first = the index of the first line whose strip() starts with "#"
    #      (assert there is one).
    #      assert no statement line in lines[first:].
    #   5. assert any(line.startswith(WHY_PREFIX) for line in lines[first:]).
    # Pitfalls:
    #   - Judge the text, not the AST: do not call lang.parse here, so the
    #     test works before lang.py exists and cannot be fooled by a parser
    #     that drops comments.
    #   - "#" inside a string literal is not a comment, but no example has
    #     string literals; keep the simple rule and keep the examples simple.
    pytest.skip("TODO(YX): test_examples.test_example_program_starts_on_line_1")


@pytest.mark.parametrize(
    "name, program", list(TABLE_PROGRAMS.items()), ids=list(TABLE_PROGRAMS)
)
def test_table_example_has_proposal_layout(name: str, program: Tuple[str, ...]) -> None:
    """Each table/ example is the proposal's program, line by line.

    Description:
        The runs in the proposal's examples table are lists of line numbers
        of its programs. The table/ examples must therefore be exactly those
        programs, starting on line 1 (G_safe and L1_safe are the variants
        that the table's "Why" column describes), followed only by blank or
        comment lines.

    Checks:
        The first len(program) lines of examples/table/<name>.py equal
        program exactly (indentation included), and every later line is
        blank or a comment.

    Setup:
        name, program: one item of TABLE_PROGRAMS (parametrized; the id is
        name).

    Expected:
        Both conditions hold.

    Spec:
        proposal Section 1 (examples table and its "Why" column);
        docs/architecture.md sections 6.3 and 7.3; docs/semantics.md section
        2.4.
    """
    # How to write:
    #   1. lines = (EXAMPLES_DIR / "table" / f"{name}.py").read_text(
    #          encoding="ascii").splitlines()
    #   2. assert lines[:len(program)] == list(program)
    #   3. assert all(not line.strip() or line.lstrip().startswith("#")
    #                 for line in lines[len(program):])
    # Pitfalls:
    #   - W keeps the proposal's four lines although its expected run was
    #     corrected (docs/semantics.md section 13, item 1): only W.expected
    #     differs from the proposal, never W.py.
    #   - Compare whole lines: "x = 1" on line 5 of G is "    x = 1".
    pytest.skip("TODO(YX): test_examples.test_table_example_has_proposal_layout")
