"""test_lang.py -- tests of the parser: exact ASTs, names, notes, rejections, file reading.

Role:
    Checks cereal/lang.py, the first stage of Figure 1, on its own:
      - the exact AST (nodes and line numbers) of every accepted construct,
        including pass dropped (D5), a missing else and elif (D6), one-line
        forms that hold a single program point (D9);
      - the condition grammar: literals, done, maybe(), not, and/or folded to
        the left, and every other condition read as Maybe(text) with one note
        (D10);
      - the name classification and its sorted order (D11, D2);
      - every rejection category of docs/semantics.md section 11, as
        (source, expected line, expected category), at least one case per
        category, plus the staged rule that decides between several errors;
      - lang.parse_file: UTF-8 with or without a byte-order mark, CRLF and CR
        line endings, UTF-16 rejected with UnicodeDecodeError, missing files;
      - program_points, cond_tokens and iter_stmts;
      - every example program of examples/ parses, with its hand-derived
        tokens, buffers and program points.
    The planned examples/rejected/ directory was merged into this file
    (docs/architecture.md section 6.2). It does NOT test the semantics of
    programs (model, checker, explorer).

Depends on:
    pytest; cereal.lang; Python standard library (pathlib, typing). pytest's
    built-in tmp_path fixture for the file-reading tests.

Must not import:
    cereal.model, cereal.checker, cereal.explorer, cereal.cli, cereal.compare:
    the parser is layer L0 and is tested on its own.

Public API:
    - Sources: SOURCE_B, SOURCE_E, SOURCE_G, SOURCE_L1, SOURCE_ELIF_CHAIN,
      SOURCE_DATA_FALSE_ALARM, SOURCE_DONE_IDLE, SOURCE_NIC_ORDER.
    - Specification data: CATEGORY_STRINGS, RESERVED, LANG_ERROR_FORMAT,
      EXPECTED_PROGRAM_B, ACCEPTED, CONDITIONS, MAYBE_CASES, NON_ASCII_SOURCE,
      NAMES_CASES, ERROR_CASES, STAGED_ERROR_CASES, READABLE_FILES, UTF16_FILE,
      PROGRAM_POINTS_CASES, COND_TOKENS_CASES, NON_CONDITIONS, ITER_CASES,
      EXAMPLE_FACTS, EXAMPLE_NOTES; collected at import: EXAMPLE_FILES,
      EXAMPLE_KEYS.
    - Tests: test_constants, test_lang_error_format, test_parse_program_value,
      test_accepted_program, test_condition_lowering,
      test_condition_read_as_maybe, test_notes_are_ascii,
      test_name_classification, test_lines_field, test_rejected_program,
      test_error_cases_cover_every_category, test_rejection_stage_order,
      test_parse_file_reads_utf8_variants, test_parse_file_rejects_utf16,
      test_parse_file_missing_file, test_parse_file_propagates_lang_error,
      test_example_facts_cover_every_example, test_parse_file_every_example,
      test_program_points, test_cond_tokens, test_cond_tokens_rejects_non_conditions,
      test_iter_stmts_preorder, test_iter_stmts_rejects_non_statements,
      test_program_is_a_frozen_value.

Spec:
    docs/semantics.md sections 2 (syntax, lowering, conditions, line numbers),
    3 (names) and 11 (rejected programs); decisions D2, D5, D6, D9, D10, D11;
    docs/architecture.md section 8 (Windows notes: BOM, CRLF, UTF-16).
"""

from __future__ import annotations

from pathlib import Path
from typing import Tuple

import pytest

from cereal import lang  # noqa: F401  (functions under test: lang.parse, lang.parse_file, ...)
from cereal.lang import (
    ERR_BARE_SEND,
    ERR_MALFORMED_CALL,
    ERR_RESERVED,
    ERR_SEND_WAIT_IN_EXPR,
    ERR_SYNTAX,
    ERR_TOKEN_BUFFER_CLASH,
    ERR_TOKEN_TWICE,
    ERR_TWO_POINTS,
    ERR_UNSUPPORTED,
    And,
    Block,
    Cond,
    Const,
    Done,
    If,
    Maybe,
    Not,
    Or,
    Program,
    Send,
    Wait,
    While,
    Write,
)

# ---------------------------------------------------------------------------
# Sources of examples used by several tables (identical to examples/**/*.py
# without their trailing "# Why:" comment)
# ---------------------------------------------------------------------------

SOURCE_B = "t = send(x)\nx = 1\n"
SOURCE_E = "t = send(x)\nx = 1\nwhile True:\n    pass\n"
SOURCE_G = "t = send(x)\nif done(t):\n    pass\nelse:\n    x = 1\n"
SOURCE_L1 = "while maybe():\n    x = 1\n    t = send(x)\n"
SOURCE_ELIF_CHAIN = (
    "t = send(x)\n"
    "if done(t):\n"
    "    x = 1\n"
    "elif maybe():\n"
    "    wait(t)\n"
    "    x = 2\n"
    "else:\n"
    "    x = 3\n"
)
SOURCE_DATA_FALSE_ALARM = (
    "t = send(x)\n"
    "if i < n:\n"
    "    wait(t)\n"
    "else:\n"
    "    pass\n"
    "if i < n:\n"
    "    x = 1\n"
)
SOURCE_DONE_IDLE = "u = send(x)\nif done(t):\n    wait(u)\nelse:\n    pass\nx = 1\n"
SOURCE_NIC_ORDER = "u = send(x)\nt = send(y)\nwait(t)\nwait(u)\nu = send(x)\nx = 1\n"

# ---------------------------------------------------------------------------
# Constants of lang.py and LangError
# ---------------------------------------------------------------------------

#: The nine error categories, as printed after "REJECTED line N: ", in the
#: order of docs/semantics.md section 11.
CATEGORY_STRINGS: Tuple[str, ...] = (
    "syntax",
    "unsupported-statement",
    "token-buffer-clash",
    "token-twice-in-condition",
    "send-wait-in-expression",
    "bare-send",
    "malformed-call",
    "two-points-on-one-line",
    "reserved-name",
)

#: The reserved names of decision D11.
RESERVED: Tuple[str, ...] = ("done", "maybe", "send", "wait")

#: (case id, line, category, detail, expected str(LangError(line, category, detail))).
LANG_ERROR_FORMAT: Tuple[Tuple[str, int, str, str, str], ...] = (
    ("no_detail", 2, ERR_SYNTAX, "", "line 2: syntax"),
    (
        "with_detail",
        3,
        ERR_TOKEN_BUFFER_CLASH,
        "t: token at line 1, buffer at line 3",
        "line 3: token-buffer-clash: t: token at line 1, buffer at line 3",
    ),
)

# ---------------------------------------------------------------------------
# Accepted programs: exact ASTs (docs/semantics.md sections 2.2 to 2.4)
# ---------------------------------------------------------------------------

#: The complete value of lang.parse(SOURCE_B), every field included.
EXPECTED_PROGRAM_B = Program(
    (Send(1, "t", "x"), Write(2, "x")),
    ("t",),
    ("x",),
    ("t = send(x)", "x = 1"),
    (),
)

#: (case id, source, expected Program.body). Nodes carry their 1-based
#: source line, which takes part in equality.
ACCEPTED: Tuple[Tuple[str, str, Block], ...] = (
    ("send_then_write_B", SOURCE_B, (Send(1, "t", "x"), Write(2, "x"))),
    ("wait", "wait(t)\n", (Wait(1, "t"),)),
    ("write_value_ignored_H", "x = x\n", (Write(1, "x"),)),
    ("write_any_expression", "x = y + i * 2\n", (Write(1, "x"),)),
    # done()/maybe() inside a written value are harmless: the value is ignored.
    ("done_in_written_value", "y = done(t) + 1\n", (Write(1, "y"),)),
    ("maybe_in_written_value", "y = maybe()\n", (Write(1, "y"),)),
    ("empty_source", "", ()),
    ("comments_and_blank_lines", "# header\n\nx = 1  # trailing\n\n", (Write(3, "x"),)),
    # pass is skip: no node at all (D5).
    ("pass_alone", "pass\n", ()),
    ("pass_between", "x = 1\npass\nwait(t)\n", (Write(1, "x"), Wait(3, "t"))),
    (
        "pass_in_block",
        "if maybe():\n    pass\n    x = 1\n",
        (If(1, Maybe(), (Write(3, "x"),), ()),),
    ),
    ("branches_only_pass", "if done(t):\n    pass\nelse:\n    pass\n", (If(1, Done("t"), (), ()),)),
    ("if_else_G", SOURCE_G, (Send(1, "t", "x"), If(2, Done("t"), (), (Write(5, "x"),)))),
    # A missing else is the empty block (D6).
    (
        "if_without_else",
        "t = send(x)\nif maybe():\n    wait(t)\nx = 1\n",
        (Send(1, "t", "x"), If(2, Maybe(), (Wait(3, "t"),), ()), Write(4, "x")),
    ),
    # elif is an If nested as the only statement of orelse, with its own line (D6).
    (
        "elif_chain",
        SOURCE_ELIF_CHAIN,
        (
            Send(1, "t", "x"),
            If(
                2,
                Done("t"),
                (Write(3, "x"),),
                (If(4, Maybe(), (Wait(5, "t"), Write(6, "x")), (Write(8, "x"),)),),
            ),
        ),
    ),
    (
        "elif_without_else",
        "if done(t):\n    pass\nelif maybe():\n    wait(t)\n",
        (If(1, Done("t"), (), (If(3, Maybe(), (Wait(4, "t"),), ()),)),),
    ),
    # "else:" + nested "if" gives the same shape as elif; the nested line is the if line.
    (
        "else_then_nested_if",
        "if maybe():\n    x = 1\nelse:\n    if maybe():\n        x = 2\n",
        (If(1, Maybe(), (Write(2, "x"),), (If(4, Maybe(), (Write(5, "x"),), ()),)),),
    ),
    # An elif condition is a separate condition: the same token may appear again.
    (
        "same_token_in_if_and_elif",
        "if done(t):\n    pass\nelif done(t):\n    pass\n",
        (If(1, Done("t"), (), (If(3, Done("t"), (), ()),)),),
    ),
    (
        "while_true_pass_E",
        SOURCE_E,
        (Send(1, "t", "x"), Write(2, "x"), While(3, Const(True), ())),
    ),
    ("while_L1", SOURCE_L1, (While(1, Maybe(), (Write(2, "x"), Send(3, "t", "x"))),)),
    (
        "polling_loop",
        "t = send(x)\nwhile not done(t):\n    pass\nx = 1\n",
        (Send(1, "t", "x"), While(2, Not(Done("t")), ()), Write(4, "x")),
    ),
    (
        "while_with_if",
        "while maybe():\n    if done(t):\n        x = 1\n    else:\n        wait(t)\n    y = 1\n",
        (
            While(
                1,
                Maybe(),
                (If(2, Done("t"), (Write(3, "x"),), (Wait(5, "t"),)), Write(6, "y")),
            ),
        ),
    ),
    # One-line forms with a single program point stay legal (D9).
    ("one_line_while_pass", "while True: pass\n", (While(1, Const(True), ()),)),
    ("one_line_if_pass", "if done(t): pass\n", (If(1, Done("t"), (), ()),)),
    (
        "one_line_else_body",
        "if maybe():\n    x = 1\nelse: y = 2\n",
        (If(1, Maybe(), (Write(2, "x"),), (Write(3, "y"),)),),
    ),
    # The line of a statement that spans several lines is its first line.
    (
        "multi_line_statement",
        "x = (1 +\n     2)\nt = send(x)\n",
        (Write(1, "x"), Send(3, "t", "x")),
    ),
    (
        "multi_line_condition",
        "while (maybe()\n       and not done(t)):\n    x = 1\n",
        (While(1, And(Maybe(), Not(Done("t"))), (Write(3, "x"),)),),
    ),
)

#: (case id, condition text, expected Cond). The text is placed in the
#: template "if <text>:\n    pass\n", whose body must be (If(1, cond, (), ()),)
#: with no note.
CONDITIONS: Tuple[Tuple[str, str, Cond], ...] = (
    ("true", "True", Const(True)),
    ("false", "False", Const(False)),
    ("parenthesised_true", "(True)", Const(True)),
    ("done", "done(t)", Done("t")),
    ("maybe", "maybe()", Maybe()),
    ("not", "not done(t)", Not(Done("t"))),
    ("not_not", "not not done(t)", Not(Not(Done("t")))),
    ("and", "done(t) and done(u)", And(Done("t"), Done("u"))),
    ("or", "done(t) or maybe()", Or(Done("t"), Maybe())),
    (
        "and_of_three_folds_left",
        "done(t) and done(u) and maybe()",
        And(And(Done("t"), Done("u")), Maybe()),
    ),
    (
        "or_of_three_folds_left",
        "done(t) or done(u) or done(v)",
        Or(Or(Done("t"), Done("u")), Done("v")),
    ),
    (
        "and_of_four_folds_left",
        "True and done(t) and maybe() and done(u)",
        And(And(And(Const(True), Done("t")), Maybe()), Done("u")),
    ),
    (
        "parentheses_keep_their_shape",
        "done(t) and (done(u) and maybe())",
        And(Done("t"), And(Done("u"), Maybe())),
    ),
    (
        "precedence_not_and_or",
        "not done(t) and done(u) or maybe()",
        Or(And(Not(Done("t")), Done("u")), Maybe()),
    ),
    ("not_of_or", "not (done(t) or done(u))", Not(Or(Done("t"), Done("u")))),
    (
        "literals_inside_and",
        "maybe() and True and False",
        And(And(Maybe(), Const(True)), Const(False)),
    ),
)

#: (case id, source, expected body, expected Program.notes): conditions outside
#: the grammar become Maybe(<source text>) plus one note
#: "line N: '<text>' is read as maybe()" per maximal sub-expression, in source
#: order (D10). N is the line of the if, elif or while.
MAYBE_CASES: Tuple[Tuple[str, str, Block, Tuple[str, ...]], ...] = (
    (
        "comparison",
        "while i < n:\n    pass\n",
        (While(1, Maybe("i < n"), ()),),
        ("line 1: 'i < n' is read as maybe()",),
    ),
    (
        "source_text_is_kept",
        "while i<n:\n    pass\n",
        (While(1, Maybe("i<n"), ()),),
        ("line 1: 'i<n' is read as maybe()",),
    ),
    # Only the literals True and False are constants: while 1 may exit.
    (
        "while_1_is_not_true",
        "while 1:\n    pass\n",
        (While(1, Maybe("1"), ()),),
        ("line 1: '1' is read as maybe()",),
    ),
    (
        "zero",
        "if 0:\n    pass\n",
        (If(1, Maybe("0"), (), ()),),
        ("line 1: '0' is read as maybe()",),
    ),
    (
        "done_compared_with_true",
        "if done(t) == True:\n    pass\n",
        (If(1, Maybe("done(t) == True"), (), ()),),
        ("line 1: 'done(t) == True' is read as maybe()",),
    ),
    (
        "plain_name",
        "while flag:\n    pass\n",
        (While(1, Maybe("flag"), ()),),
        ("line 1: 'flag' is read as maybe()",),
    ),
    (
        "call",
        "if f(x):\n    pass\n",
        (If(1, Maybe("f(x)"), (), ()),),
        ("line 1: 'f(x)' is read as maybe()",),
    ),
    (
        "chained_comparison",
        "while 0 < i < n:\n    pass\n",
        (While(1, Maybe("0 < i < n"), ()),),
        ("line 1: '0 < i < n' is read as maybe()",),
    ),
    (
        "inside_and",
        "if done(t) and i < n:\n    pass\n",
        (If(1, And(Done("t"), Maybe("i < n")), (), ()),),
        ("line 1: 'i < n' is read as maybe()",),
    ),
    (
        "inside_not",
        "if not flag:\n    pass\n",
        (If(1, Not(Maybe("flag")), (), ()),),
        ("line 1: 'flag' is read as maybe()",),
    ),
    (
        "two_in_one_condition",
        "if i < n or flag:\n    pass\n",
        (If(1, Or(Maybe("i < n"), Maybe("flag")), (), ()),),
        ("line 1: 'i < n' is read as maybe()", "line 1: 'flag' is read as maybe()"),
    ),
    (
        "elif_line",
        "if maybe():\n    pass\nelif i < n:\n    x = 1\n",
        (If(1, Maybe(), (), (If(3, Maybe("i < n"), (Write(4, "x"),), ()),)),),
        ("line 3: 'i < n' is read as maybe()",),
    ),
    (
        "two_notes_in_source_order",
        SOURCE_DATA_FALSE_ALARM,
        (
            Send(1, "t", "x"),
            If(2, Maybe("i < n"), (Wait(3, "t"),), ()),
            If(6, Maybe("i < n"), (Write(7, "x"),), ()),
        ),
        ("line 2: 'i < n' is read as maybe()", "line 6: 'i < n' is read as maybe()"),
    ),
)

#: A data condition with a non-ASCII name (an e with an acute accent). Its
#: note must still be ASCII (docs/semantics.md section 10.5).
NON_ASCII_SOURCE = "while caf\u00e9 < n:\n    pass\n"

# ---------------------------------------------------------------------------
# Names (docs/semantics.md section 3; decision D11)
# ---------------------------------------------------------------------------

#: (case id, source, expected Program.tokens, expected Program.buffers).
NAMES_CASES: Tuple[Tuple[str, str, Tuple[str, ...], Tuple[str, ...]], ...] = (
    ("W", "t = send(x)\nu = send(x)\nwait(t)\nx = 1\n", ("t", "u"), ("x",)),
    # Sorted by name, NOT by first appearance (D2; mutant S3 of docs/evaluation.md).
    ("tokens_sorted_by_name_nic_order", SOURCE_NIC_ORDER, ("t", "u"), ("x", "y")),
    ("buffers_sorted_by_name", "y = 1\nx = 2\n", (), ("x", "y")),
    ("token_only_tested_done_idle", SOURCE_DONE_IDLE, ("t", "u"), ("x",)),
    ("token_only_waited", "wait(t)\n", ("t",), ()),
    ("buffer_only_written", "x = 1\n", (), ("x",)),
    ("buffer_only_sent", "t = send(x)\n", ("t",), ("x",)),
    ("names_read_on_right_hand_side", "x = t + i\n", (), ("x",)),
    ("names_inside_maybe_text", "while i < n:\n    x = 1\n", (), ("x",)),
    ("done_inside_maybe_text", "if done(t) == True:\n    pass\n", (), ()),
    ("done_inside_written_value", "y = done(t) + 1\n", (), ("y",)),
    ("duplicates_removed", "t = send(x)\nt = send(x)\nx = 1\n", ("t",), ("x",)),
    ("empty_program", "", (), ()),
)

# ---------------------------------------------------------------------------
# Rejected programs (docs/semantics.md section 11): (case id, source,
# expected LangError.line, expected LangError.category). Tests compare only
# (line, category), never the detail text.
# ---------------------------------------------------------------------------

ERROR_CASES: Tuple[Tuple[str, str, int, str], ...] = (
    # 1. syntax: Python cannot parse the text; the line is the one Python reports.
    ("syntax-row1", "t = send(x)\nx = = 1\n", 2, ERR_SYNTAX),
    ("syntax-first-line", "x = = 1\n", 1, ERR_SYNTAX),
    ("syntax-unexpected-indent", "x = 1\n    y = 2\n", 2, ERR_SYNTAX),
    # 2. unsupported-statement: every construct outside the grammar (section 2.5).
    ("unsupported-row2-augassign", "t = send(x)\nx += 1\n", 2, ERR_UNSUPPORTED),
    ("unsupported-for", "for i in r:\n    pass\n", 1, ERR_UNSUPPORTED),
    ("unsupported-break", "while maybe():\n    break\n", 2, ERR_UNSUPPORTED),
    ("unsupported-continue", "while maybe():\n    continue\n", 2, ERR_UNSUPPORTED),
    ("unsupported-while-else", "while maybe():\n    pass\nelse:\n    pass\n", 1, ERR_UNSUPPORTED),
    ("unsupported-subscript-target", "x[0] = 1\n", 1, ERR_UNSUPPORTED),
    ("unsupported-attribute-target", "a.b = 1\n", 1, ERR_UNSUPPORTED),
    ("unsupported-two-targets", "a = b = 1\n", 1, ERR_UNSUPPORTED),
    ("unsupported-tuple-target", "a, b = 1, 2\n", 1, ERR_UNSUPPORTED),
    ("unsupported-annotated-assignment", "x: int = 1\n", 1, ERR_UNSUPPORTED),
    ("unsupported-def", "def f():\n    pass\n", 1, ERR_UNSUPPORTED),
    ("unsupported-class", "class C:\n    pass\n", 1, ERR_UNSUPPORTED),
    ("unsupported-import", "import os\n", 1, ERR_UNSUPPORTED),
    ("unsupported-global", "global x\n", 1, ERR_UNSUPPORTED),
    ("unsupported-del", "del x\n", 1, ERR_UNSUPPORTED),
    ("unsupported-assert", "assert True\n", 1, ERR_UNSUPPORTED),
    ("unsupported-raise", "raise E\n", 1, ERR_UNSUPPORTED),
    ("unsupported-with", "with f:\n    pass\n", 1, ERR_UNSUPPORTED),
    ("unsupported-try", "try:\n    pass\nexcept E:\n    pass\n", 1, ERR_UNSUPPORTED),
    ("unsupported-docstring", '"""doc"""\nx = 1\n', 1, ERR_UNSUPPORTED),
    ("unsupported-bare-done", "t = send(x)\ndone(t)\n", 2, ERR_UNSUPPORTED),
    ("unsupported-call-statement", "f(x)\n", 1, ERR_UNSUPPORTED),
    ("unsupported-name-statement", "x\n", 1, ERR_UNSUPPORTED),
    ("unsupported-inside-else", "if maybe():\n    x = 1\nelse:\n    x -= 1\n", 4, ERR_UNSUPPORTED),
    # 3. token-buffer-clash: the later of the first use as a token and the first
    #    use as a buffer; with several names, the smallest such line (section 3).
    ("clash-row3", "t = send(x)\nt = 1\n", 2, ERR_TOKEN_BUFFER_CLASH),
    ("clash-send-of-own-token", "t = send(t)\n", 1, ERR_TOKEN_BUFFER_CLASH),
    ("clash-written-then-tested", "x = 1\nif done(x):\n    pass\n", 2, ERR_TOKEN_BUFFER_CLASH),
    ("clash-tested-then-written", "if done(x):\n    pass\nx = 1\n", 3, ERR_TOKEN_BUFFER_CLASH),
    ("clash-sent-then-waited", "t = send(x)\nwait(x)\n", 2, ERR_TOKEN_BUFFER_CLASH),
    ("clash-later-of-first-uses", "x = 1\nt = send(x)\nwait(x)\n", 3, ERR_TOKEN_BUFFER_CLASH),
    (
        "clash-smallest-line-wins",
        "t = send(x)\nu = send(y)\nu = 1\nt = 1\n",
        3,
        ERR_TOKEN_BUFFER_CLASH,
    ),
    # 4. token-twice-in-condition: the line of the offending if, elif or while.
    (
        "twice-row4",
        "t = send(x)\nif done(t) or not done(t):\n    x = 1\n",
        2,
        ERR_TOKEN_TWICE,
    ),
    ("twice-proposal-example", "if not done(t) and done(t):\n    pass\n", 1, ERR_TOKEN_TWICE),
    ("twice-while", "t = send(x)\nwhile not done(t) or done(t):\n    pass\n", 2, ERR_TOKEN_TWICE),
    (
        "twice-elif-line",
        "if maybe():\n    pass\nelif done(u) or done(u):\n    pass\n",
        3,
        ERR_TOKEN_TWICE,
    ),
    ("twice-nested", "if done(t) and (maybe() or not done(t)):\n    pass\n", 1, ERR_TOKEN_TWICE),
    # 5. send-wait-in-expression: a send or wait call inside an expression or condition.
    ("expr-row5", "t = send(x)\ny = wait(t)\n", 2, ERR_SEND_WAIT_IN_EXPR),
    ("expr-wait-as-value", "x = wait(t)\n", 1, ERR_SEND_WAIT_IN_EXPR),
    ("expr-send-inside-call", "y = f(send(x))\n", 1, ERR_SEND_WAIT_IN_EXPR),
    ("expr-send-inside-arithmetic", "y = send(x) + 1\n", 1, ERR_SEND_WAIT_IN_EXPR),
    ("expr-send-as-condition", "if send(x):\n    pass\n", 1, ERR_SEND_WAIT_IN_EXPR),
    ("expr-wait-under-not", "while not wait(t):\n    pass\n", 1, ERR_SEND_WAIT_IN_EXPR),
    ("expr-send-inside-and", "if done(t) and send(x):\n    pass\n", 1, ERR_SEND_WAIT_IN_EXPR),
    ("expr-send-inside-comparison", "if send(x) == 1:\n    pass\n", 1, ERR_SEND_WAIT_IN_EXPR),
    # 6. bare-send: send(x) used as a statement, without a token.
    ("bare-send-row6", "send(x)\n", 1, ERR_BARE_SEND),
    ("bare-send-later-line", "t = send(x)\nsend(y)\n", 2, ERR_BARE_SEND),
    ("bare-send-two-arguments", "send(x, y)\n", 1, ERR_BARE_SEND),
    # 7. malformed-call: send/wait/done take one positional plain name, maybe none.
    ("malformed-row7-send-two-arguments", "t = send(x, y)\n", 1, ERR_MALFORMED_CALL),
    ("malformed-send-no-argument", "t = send()\n", 1, ERR_MALFORMED_CALL),
    ("malformed-send-keyword", "t = send(buf=x)\n", 1, ERR_MALFORMED_CALL),
    ("malformed-send-subscript", "t = send(b[0])\n", 1, ERR_MALFORMED_CALL),
    ("malformed-wait-no-argument", "wait()\n", 1, ERR_MALFORMED_CALL),
    ("malformed-wait-two-arguments", "wait(t, u)\n", 1, ERR_MALFORMED_CALL),
    ("malformed-wait-literal", "wait(1)\n", 1, ERR_MALFORMED_CALL),
    ("malformed-done-literal", "if done(1):\n    pass\n", 1, ERR_MALFORMED_CALL),
    ("malformed-done-no-argument", "if done():\n    pass\n", 1, ERR_MALFORMED_CALL),
    ("malformed-done-keyword", "while done(t=t):\n    pass\n", 1, ERR_MALFORMED_CALL),
    ("malformed-maybe-argument", "if maybe(t):\n    pass\n", 1, ERR_MALFORMED_CALL),
    # A malformed done/maybe call is rejected wherever it appears (docs/semantics.md
    # 2.5), also inside a written value or an unknown condition; well-formed ones
    # there are harmless (see "done_in_written_value" among the accepted programs).
    ("malformed-done-in-written-value", "y = done(1)\n", 1, ERR_MALFORMED_CALL),
    ("malformed-maybe-in-written-value", "y = maybe(t) + 1\n", 1, ERR_MALFORMED_CALL),
    ("malformed-done-in-unknown-cond", "if done(1) == True:\n    pass\n", 1, ERR_MALFORMED_CALL),
    # 8. two-points-on-one-line: each action and each test needs its own line (D9).
    ("two-points-row8", "t = send(x); x = 1\n", 1, ERR_TWO_POINTS),
    ("two-points-if-and-body", "if maybe(): x = 1\n", 1, ERR_TWO_POINTS),
    ("two-points-while-and-body", "while maybe(): x = 1\n", 1, ERR_TWO_POINTS),
    ("two-points-elif-and-body", "if maybe():\n    pass\nelif maybe(): x = 1\n", 3, ERR_TWO_POINTS),
    ("two-points-second-line", "x = 1\nt = send(x); wait(t)\n", 2, ERR_TWO_POINTS),
    # 9. reserved-name: send, wait, done, maybe are never tokens or buffers (D11).
    ("reserved-row9", "done = 1\n", 1, ERR_RESERVED),
    ("reserved-send-as-buffer", "send = 1\n", 1, ERR_RESERVED),
    ("reserved-maybe-as-buffer", "maybe = 2\n", 1, ERR_RESERVED),
    ("reserved-send-target", "done = send(x)\n", 1, ERR_RESERVED),
    ("reserved-send-argument", "t = send(maybe)\n", 1, ERR_RESERVED),
    ("reserved-wait-argument", "wait(done)\n", 1, ERR_RESERVED),
    ("reserved-done-argument", "if done(send):\n    pass\n", 1, ERR_RESERVED),
)

#: Programs with SEVERAL errors: the first failing stage decides (syntax;
#: lowering in source order; token-buffer-clash; token-twice-in-condition;
#: two-points-on-one-line), not the smallest line (docs/semantics.md section 11,
#: "Several errors"). Within one statement, the order of the checks in lang.py
#: decides. Same format as ERROR_CASES.
STAGED_ERROR_CASES: Tuple[Tuple[str, str, int, str], ...] = (
    ("syntax-beats-earlier-unsupported", "for i in r:\n    pass\nx = = 1\n", 3, ERR_SYNTAX),
    (
        "lowering-beats-earlier-clash",
        "t = send(x)\nt = 1\nfor i in r:\n    pass\n",
        3,
        ERR_UNSUPPORTED,
    ),
    ("reserved-beats-earlier-clash", "t = send(x)\nt = 1\ndone = 2\n", 3, ERR_RESERVED),
    ("lowering-in-source-order-1", "x += 1\nsend(y)\n", 1, ERR_UNSUPPORTED),
    ("lowering-in-source-order-2", "send(y)\nx += 1\n", 1, ERR_BARE_SEND),
    (
        "clash-beats-earlier-twice",
        "if done(u) or done(u):\n    pass\nt = send(x)\nt = 1\n",
        4,
        ERR_TOKEN_BUFFER_CLASH,
    ),
    (
        "twice-beats-earlier-two-points",
        "x = 1; y = 2\nif done(t) or done(t):\n    pass\n",
        2,
        ERR_TOKEN_TWICE,
    ),
    (
        "clash-beats-earlier-two-points",
        "x = 1; y = 2\nt = send(x)\nt = 1\n",
        3,
        ERR_TOKEN_BUFFER_CLASH,
    ),
    ("within-statement-reserved-target-first", "send = send(x)\n", 1, ERR_RESERVED),
    ("within-statement-target-shape-first", "x[0] = wait(t)\n", 1, ERR_UNSUPPORTED),
)

# ---------------------------------------------------------------------------
# Reading files (docs/architecture.md section 8, Windows notes)
# ---------------------------------------------------------------------------

#: (case id, raw file content) that lang.parse_file must read exactly like
#: lang.parse(SOURCE_B): plain UTF-8, UTF-8 with a byte-order mark (what
#: encoding="utf-8-sig" and Set-Content -Encoding UTF8 write), CRLF, CR alone,
#: and BOM plus CRLF.
READABLE_FILES: Tuple[Tuple[str, bytes], ...] = (
    ("utf8", b"t = send(x)\nx = 1\n"),
    ("utf8_bom", b"\xef\xbb\xbft = send(x)\nx = 1\n"),
    ("crlf", b"t = send(x)\r\nx = 1\r\n"),
    ("cr_only", b"t = send(x)\rx = 1\r"),
    ("bom_and_crlf", b"\xef\xbb\xbft = send(x)\r\nx = 1\r\n"),
)

#: SOURCE_B in UTF-16 little endian with its byte-order mark, as written by
#: Windows PowerShell 5.1's ">" redirection; lang.parse_file must raise
#: UnicodeDecodeError.
UTF16_FILE: bytes = b"\xff\xfe" + SOURCE_B.encode("utf-16-le")

# ---------------------------------------------------------------------------
# program_points, cond_tokens, iter_stmts
# ---------------------------------------------------------------------------

#: (case id, source, expected lang.program_points): actions + tests + 1.
PROGRAM_POINTS_CASES: Tuple[Tuple[str, str, int], ...] = (
    ("B", SOURCE_B, 3),
    ("L1", SOURCE_L1, 4),
    ("empty", "", 1),
    ("pass_is_not_a_point", "pass\nwhile True:\n    pass\n", 2),
    ("G_else_and_pass_are_not_points", SOURCE_G, 4),
    ("elif_is_a_test", SOURCE_ELIF_CHAIN, 8),
)

#: (case id, condition, expected lang.cond_tokens): Done tokens left to
#: right, duplicates kept, nothing for literals and Maybe.
COND_TOKENS_CASES: Tuple[Tuple[str, Cond, Tuple[str, ...]], ...] = (
    ("docstring_example", And(Done("t"), Not(Done("u"))), ("t", "u")),
    ("left_to_right_not_sorted", Or(Done("u"), Done("t")), ("u", "t")),
    ("duplicates_kept", And(Done("t"), Or(Maybe(), Not(Done("t")))), ("t", "t")),
    ("literal", Const(True), ()),
    ("maybe_text_is_not_a_test", Maybe("done(t) == True"), ()),
    ("nested_not", Not(Not(Done("t"))), ("t",)),
    ("three_tokens", Or(Or(Done("t"), Done("u")), Done("v")), ("t", "u", "v")),
)

#: (case id, value): values that are not conditions; cond_tokens raises TypeError.
NON_CONDITIONS: Tuple[Tuple[str, object], ...] = (
    ("source_text", "done(t)"),
    ("statement", Write(1, "x")),
    ("none", None),
)

#: (case id, block, expected lines of iter_stmts(block)): preorder, an If
#: before its then block before its orelse block, a While before its body.
ITER_CASES: Tuple[Tuple[str, Block, Tuple[int, ...]], ...] = (
    ("empty", (), ()),
    ("flat", (Send(1, "t", "x"), Wait(2, "t"), Write(3, "x")), (1, 2, 3)),
    (
        "then_before_orelse",
        (If(1, Maybe(), (Write(2, "x"),), (Write(4, "y"),)), Wait(5, "t")),
        (1, 2, 4, 5),
    ),
    (
        "elif_chain",
        (
            Send(1, "t", "x"),
            If(
                2,
                Done("t"),
                (Write(3, "x"),),
                (If(4, Maybe(), (Wait(5, "t"), Write(6, "x")), (Write(8, "x"),)),),
            ),
        ),
        (1, 2, 3, 4, 5, 6, 8),
    ),
    (
        "while_with_if",
        (While(1, Maybe(), (If(2, Done("t"), (Write(3, "x"),), (Wait(5, "t"),)), Write(6, "y"))),),
        (1, 2, 3, 5, 6),
    ),
)

# ---------------------------------------------------------------------------
# The example programs (examples/**/*.py)
# ---------------------------------------------------------------------------

#: For every example "<directory>/<name>": (tokens, buffers, program points),
#: derived by hand from the source (docs/semantics.md sections 3 and 8.5).
EXAMPLE_FACTS = {
    "coverage/data_false_alarm": (("t",), ("x",), 6),
    "coverage/elif_chain": (("t",), ("x",), 8),
    "coverage/empty": ((), (), 1),
    "coverage/if_without_else": (("t",), ("x",), 5),
    "coverage/or_condition": (("t", "u"), ("x", "y"), 5),
    "coverage/poll_then_write": (("t",), ("x",), 4),
    "coverage/rule2_loop": (("t",), ("x",), 3),
    "coverage/server_loop_safe": (("t",), ("x",), 5),
    "coverage/unreachable_after_loop": (("t",), ("x",), 4),
    "extra/done_idle": (("t", "u"), ("x",), 5),
    "extra/double_buffer_bug": (("t", "u"), ("x", "y"), 8),
    "extra/double_buffer_safe": (("t", "u"), ("x", "y"), 9),
    "extra/double_nic": (("t", "u"), ("x", "y"), 7),
    "extra/hidden_branch": (("t", "u"), ("x", "y"), 9),
    "extra/nic_before_test": (("t", "u"), ("x", "y"), 5),
    "extra/nic_order": (("t", "u"), ("x", "y"), 7),
    "extra/poll_then_reuse": (("t",), ("x", "y"), 5),
    "extra/shortest_rule_wins": (("t", "u"), ("x", "y"), 5),
    "extra/tie_rule": (("t",), ("x", "y"), 5),
    "extra/two_nic_steps": (("t", "u"), ("x", "y"), 7),
    "extra/wait_idle": (("t",), ("x",), 4),
    "table/B": (("t",), ("x",), 3),
    "table/C": (("t", "u"), ("x",), 3),
    "table/D": (("t",), ("x",), 4),
    "table/E": (("t",), ("x",), 4),
    "table/G": (("t",), ("x",), 4),
    "table/G_safe": (("t",), ("x",), 4),
    "table/H": (("t",), ("x",), 4),
    "table/L1": (("t",), ("x",), 4),
    "table/L1_safe": (("t",), ("x",), 5),
    "table/R": (("t",), ("x", "y"), 3),
    "table/W": (("t", "u"), ("x",), 5),
}

#: Program.notes of the examples that have notes; every other example has ().
EXAMPLE_NOTES = {
    "coverage/data_false_alarm": (
        "line 2: 'i < n' is read as maybe()",
        "line 6: 'i < n' is read as maybe()",
    ),
}

#: The repository root (this file is <repo>/tests/test_lang.py).
REPO_ROOT = Path(__file__).resolve().parent.parent

#: Every example program, sorted by POSIX path; collected at import time
#: because pytest.mark.parametrize needs the list before fixtures run.
EXAMPLE_FILES: Tuple[Path, ...] = tuple(
    sorted((REPO_ROOT / "examples").glob("*/*.py"), key=lambda p: p.as_posix())
)

#: "<directory>/<name>" of every example file: the parametrize ids and the
#: keys of EXAMPLE_FACTS.
EXAMPLE_KEYS: Tuple[str, ...] = tuple(f"{p.parent.name}/{p.stem}" for p in EXAMPLE_FILES)


# ---------------------------------------------------------------------------
# Constants and LangError
# ---------------------------------------------------------------------------


def test_constants() -> None:
    """Check the exact error-category strings and the reserved names.

    Description:
        The category strings are printed in "REJECTED line N: <category>" and
        appear in docs/semantics.md section 11, so they are part of the output
        format; the reserved names are fixed by decision D11.

    Checks:
        lang.ERROR_CATEGORIES == CATEGORY_STRINGS (same strings, same order);
        each ERR_* constant equals its string; lang.RESERVED_NAMES ==
        frozenset(RESERVED).

    Setup:
        CATEGORY_STRINGS; RESERVED.

    Expected:
        Nine categories in the order syntax, unsupported-statement,
        token-buffer-clash, token-twice-in-condition, send-wait-in-expression,
        bare-send, malformed-call, two-points-on-one-line, reserved-name; four
        reserved names.

    Spec:
        docs/semantics.md sections 10.1 and 11; decision D11.
    """
    # How to write:
    #   1. assert lang.ERROR_CATEGORIES == CATEGORY_STRINGS
    #   2. assert (ERR_SYNTAX, ERR_UNSUPPORTED, ERR_TOKEN_BUFFER_CLASH, ERR_TOKEN_TWICE,
    #              ERR_SEND_WAIT_IN_EXPR, ERR_BARE_SEND, ERR_MALFORMED_CALL,
    #              ERR_TWO_POINTS, ERR_RESERVED) == CATEGORY_STRINGS
    #   3. assert lang.RESERVED_NAMES == frozenset(RESERVED)
    pytest.skip("TODO(BK): test_lang.test_constants")


@pytest.mark.parametrize(
    "line, category, detail, expected",
    [c[1:] for c in LANG_ERROR_FORMAT],
    ids=[c[0] for c in LANG_ERROR_FORMAT],
)
def test_lang_error_format(line: int, category: str, detail: str, expected: str) -> None:
    """Check the attributes and the one-line message of LangError.

    Description:
        The CLI prints "REJECTED line N: <category>" from the attributes and
        the full message (with the detail) on stderr.

    Checks:
        err = lang.LangError(line, category, detail): err.line, err.category
        and err.detail are the arguments; str(err) == expected; err.args[0] ==
        str(err); LangError(line, category) has detail "" and the same str as
        the no-detail case.

    Setup:
        One LANG_ERROR_FORMAT entry per case.

    Expected:
        "line N: <category>" without a detail, "line N: <category>: <detail>"
        with one.

    Spec:
        lang.LangError docstrings; docs/semantics.md sections 10 and 11.
    """
    # How to write:
    #   1. err = lang.LangError(line, category, detail)
    #   2. assert (err.line, err.category, err.detail) == (line, category, detail)
    #   3. assert str(err) == expected and err.args[0] == expected
    #   4. assert isinstance(err, Exception)
    #   5. if detail == "": assert lang.LangError(line, category).detail == ""
    pytest.skip("TODO(BK): test_lang.test_lang_error_format")


# ---------------------------------------------------------------------------
# Accepted programs
# ---------------------------------------------------------------------------


def test_parse_program_value() -> None:
    """Check the complete Program of example B, every field included.

    Description:
        The fields other than body (sorted tokens and buffers, the source
        lines for --trace, the notes) are part of the contract downstream
        modules rely on.

    Checks:
        lang.parse(SOURCE_B) == EXPECTED_PROGRAM_B.

    Setup:
        SOURCE_B ("t = send(x)" / "x = 1").

    Expected:
        Program((Send(1, "t", "x"), Write(2, "x")), ("t",), ("x",),
        ("t = send(x)", "x = 1"), ()).

    Spec:
        lang.Program docstring; docs/semantics.md sections 2 and 3;
        docs/architecture.md section 5 (hand-built ASTs of milestone D1-D3).
    """
    # How to write:
    #   1. assert lang.parse(SOURCE_B) == EXPECTED_PROGRAM_B
    pytest.skip("TODO(BK): test_lang.test_parse_program_value")


@pytest.mark.parametrize(
    "source, expected", [c[1:] for c in ACCEPTED], ids=[c[0] for c in ACCEPTED]
)
def test_accepted_program(source: str, expected: Block) -> None:
    """Check the exact AST, with line numbers, of an accepted program.

    Description:
        Every construct of the grammar lowers to the documented node: pass is
        dropped (D5), a missing else is () and elif is a nested If with its
        own line (D6), a statement's line is its first physical line, comments
        and blank lines count for line numbers, values of writes are ignored
        (done()/maybe() inside them are harmless), and one-line forms with a
        single program point are legal (D9).

    Checks:
        lang.parse(source).body == expected.

    Setup:
        One ACCEPTED entry per case.

    Expected:
        The block in ACCEPTED; no LangError.

    Spec:
        docs/semantics.md sections 2.2, 2.3 and 2.4; decisions D5, D6, D9, D10.
    """
    # How to write:
    #   1. assert lang.parse(source).body == expected
    # Pitfalls:
    #   - The line is part of node equality: Write(1, "x") != Write(2, "x").
    #   - Maybe() means Maybe("maybe()"), the literal maybe() call.
    pytest.skip("TODO(BK): test_lang.test_accepted_program")


@pytest.mark.parametrize(
    "text, expected", [c[1:] for c in CONDITIONS], ids=[c[0] for c in CONDITIONS]
)
def test_condition_lowering(text: str, expected: Cond) -> None:
    """Check the lowering of a condition of the grammar.

    Description:
        True/False (only these literals), done(t), maybe(), not, and n-ary
        and/or folded to the left, with Python's precedence and parentheses.
        A condition of the grammar produces no note.

    Checks:
        p = lang.parse(f"if {text}:\\n    pass\\n"): p.body == (If(1, expected,
        (), ()),) and p.notes == ().

    Setup:
        One CONDITIONS entry per case.

    Expected:
        The Cond in CONDITIONS, e.g. a and b and c -> And(And(a, b), c).

    Spec:
        docs/semantics.md section 2.3; proposal Section 3 (conditions).
    """
    # How to write:
    #   1. p = lang.parse(f"if {text}:\n    pass\n")
    #   2. assert p.body == (If(1, expected, (), ()),)
    #   3. assert p.notes == ()
    pytest.skip("TODO(BK): test_lang.test_condition_lowering")


@pytest.mark.parametrize(
    "source, expected_body, expected_notes",
    [c[1:] for c in MAYBE_CASES],
    ids=[c[0] for c in MAYBE_CASES],
)
def test_condition_read_as_maybe(
    source: str, expected_body: Block, expected_notes: Tuple[str, ...]
) -> None:
    """Check that a condition outside the grammar becomes Maybe(text) plus a note.

    Description:
        Decision D10: every other condition (i < n, while 1, done(t) == True,
        a name, a call) is read as maybe(); Maybe keeps the source text, and
        one note per maximal sub-expression read as maybe() is recorded, in
        source order, naming the line of the if/elif/while.

    Checks:
        p = lang.parse(source): p.body == expected_body and p.notes ==
        expected_notes.

    Setup:
        One MAYBE_CASES entry per case.

    Expected:
        The body and the exact note texts of MAYBE_CASES, e.g.
        "line 1: '1' is read as maybe()" for while 1.

    Spec:
        docs/semantics.md section 2.3; decision D10.
    """
    # How to write:
    #   1. p = lang.parse(source)
    #   2. assert p.body == expected_body
    #   3. assert p.notes == expected_notes
    # Pitfalls:
    #   - The text is the SOURCE text (ast.get_source_segment), so "i<n" stays
    #     "i<n"; ast.unparse would print "i < n".
    pytest.skip("TODO(BK): test_lang.test_condition_read_as_maybe")


def test_notes_are_ascii() -> None:
    """Check that a note is ASCII even when the condition text is not.

    Description:
        Notes are printed on stderr, and the CLI's output is ASCII only;
        lang.py keeps note text ASCII-only (escapes non-ASCII characters).

    Checks:
        p = lang.parse(NON_ASCII_SOURCE): len(p.notes) == 1,
        p.notes[0].isascii(), p.notes[0] starts with "line 1: '" and ends
        with "' is read as maybe()".

    Setup:
        NON_ASCII_SOURCE (a data condition whose name contains an accented
        letter).

    Expected:
        One ASCII note.

    Spec:
        docs/semantics.md section 10.5; decision D12; lang._Lowerer.lower_cond
        (Pitfalls).
    """
    # How to write:
    #   1. p = lang.parse(NON_ASCII_SOURCE)
    #   2. assert len(p.notes) == 1 and p.notes[0].isascii()
    #   3. assert p.notes[0].startswith("line 1: '")
    #      and p.notes[0].endswith("' is read as maybe()")
    # Pitfalls:
    #   - Do not pin the exact escape (for example "\\xe9"); only ASCII-ness and
    #     the frame of the note are specified.
    pytest.skip("TODO(BK): test_lang.test_notes_are_ascii")


@pytest.mark.parametrize(
    "source, tokens, buffers", [c[1:] for c in NAMES_CASES], ids=[c[0] for c in NAMES_CASES]
)
def test_name_classification(
    source: str, tokens: Tuple[str, ...], buffers: Tuple[str, ...]
) -> None:
    """Check the token and buffer names of a program and their sorted order.

    Description:
        Decision D11: tokens are send targets and wait/done arguments, buffers
        are write targets and send arguments; names only read (right-hand
        sides, text of a Maybe) are not classified; every buffer and every
        token counts even if it is never sent. Both tuples are sorted by name
        and duplicate-free (the token order is the order of NIC steps, D2).

    Checks:
        p = lang.parse(source): p.tokens == tokens and p.buffers == buffers.

    Setup:
        One NAMES_CASES entry per case.

    Expected:
        The tuples in NAMES_CASES, e.g. ("t", "u") for nic_order although u is
        sent first.

    Spec:
        docs/semantics.md section 3; decisions D2, D11; docs/evaluation.md
        section 6.3 (mutant S3).
    """
    # How to write:
    #   1. p = lang.parse(source)
    #   2. assert p.tokens == tokens and p.buffers == buffers
    pytest.skip("TODO(BK): test_lang.test_name_classification")


@pytest.mark.parametrize(
    "source",
    [SOURCE_B, SOURCE_ELIF_CHAIN, "# comment\n\nx = 1\n", ""],
    ids=["B", "elif_chain", "comment_and_blank_line", "empty"],
)
def test_lines_field(source: str) -> None:
    """Check that Program.lines holds the source lines (for --trace).

    Description:
        --trace prints the source text of each step's line, taken from
        Program.lines (index 0 is line 1); comments and blank lines are kept so
        that indices match line numbers.

    Checks:
        lang.parse(source).lines == tuple(source.splitlines()).

    Setup:
        A few sources, including one with a comment and a blank line and the
        empty source.

    Expected:
        The lines of the source, without line terminators.

    Spec:
        lang.Program docstring; docs/semantics.md section 10.3.
    """
    # How to write:
    #   1. assert lang.parse(source).lines == tuple(source.splitlines())
    pytest.skip("TODO(BK): test_lang.test_lines_field")


# ---------------------------------------------------------------------------
# Rejected programs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "source, line, category", [c[1:] for c in ERROR_CASES], ids=[c[0] for c in ERROR_CASES]
)
def test_rejected_program(source: str, line: int, category: str) -> None:
    """Check that a program outside the language is rejected with the right line and category.

    Description:
        Every row of docs/semantics.md section 11, at least one case per
        category: the proposal's own example "if not done(t) and done(t):"
        (token twice), "t = send(x); x = 1" (two points), "send(x)" (bare
        send), "x = wait(t)" (wait inside an expression), "t = send(x)" /
        "t = 1" (clash at line 2), "send = 1" (reserved), "t = send(x, y)"
        (malformed), "for i in r:" (unsupported) and "x = = 1" (syntax).

    Checks:
        lang.parse(source) raises lang.LangError with (err.line,
        err.category) == (line, category).

    Setup:
        One ERROR_CASES entry per case.

    Expected:
        LangError at the given line with the given category; the detail text
        is not compared.

    Spec:
        docs/semantics.md sections 2.5, 3 and 11; decisions D9, D10, D11.
    """
    # How to write:
    #   1. with pytest.raises(lang.LangError) as info:
    #          lang.parse(source)
    #   2. assert (info.value.line, info.value.category) == (line, category)
    #   3. assert str(info.value).isascii()
    # Pitfalls:
    #   - Compare only (line, category), never the detail or str(err): the
    #     detail text may change freely (docs/semantics.md section 11).
    pytest.skip("TODO(BK): test_lang.test_rejected_program")


def test_error_cases_cover_every_category() -> None:
    """Check that ERROR_CASES has at least one case for every error category.

    Description:
        A guard on the data of this file (docs/semantics.md section 11: "at
        least one parametrized case per row of the table").

    Checks:
        {case[3] for case in ERROR_CASES} == set(lang.ERROR_CATEGORIES), and
        every case id is unique.

    Setup:
        ERROR_CASES.

    Expected:
        All nine categories covered; no duplicate ids.

    Spec:
        docs/semantics.md section 11; docs/architecture.md section 7.2.
    """
    # How to write:
    #   1. assert {case[3] for case in ERROR_CASES} == set(lang.ERROR_CATEGORIES)
    #   2. ids = [case[0] for case in ERROR_CASES]; assert len(ids) == len(set(ids))
    pytest.skip("TODO(BK): test_lang.test_error_cases_cover_every_category")


@pytest.mark.parametrize(
    "source, line, category",
    [c[1:] for c in STAGED_ERROR_CASES],
    ids=[c[0] for c in STAGED_ERROR_CASES],
)
def test_rejection_stage_order(source: str, line: int, category: str) -> None:
    """Check which error is reported when a program has several.

    Description:
        The checks run in stages and the first stage that finds an error
        decides: syntax; the lowering walk in source order (unsupported,
        bare-send, malformed-call, send-wait-in-expression, reserved-name;
        within one statement the order of the checks in lang.py);
        token-buffer-clash; token-twice-in-condition; two-points-on-one-line.
        So the rule is "first failing stage", not "smallest line".

    Checks:
        lang.parse(source) raises lang.LangError with (err.line,
        err.category) == (line, category).

    Setup:
        One STAGED_ERROR_CASES entry per case, each with two or more errors.

    Expected:
        The error of the first failing stage, e.g. line 3
        unsupported-statement for "t = send(x)" / "t = 1" / "for i in r:"
        although the clash is on line 2.

    Spec:
        docs/semantics.md section 11 ("Several errors").
    """
    # How to write:
    #   1. with pytest.raises(lang.LangError) as info: lang.parse(source)
    #   2. assert (info.value.line, info.value.category) == (line, category)
    # Pitfalls:
    #   - The docstring of lang.parse states this staged rule too
    #     (docs/semantics.md section 11 requires it); if the two ever differ,
    #     fix the docstring, not this data.
    pytest.skip("TODO(BK): test_lang.test_rejection_stage_order")


# ---------------------------------------------------------------------------
# Reading files
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw", [c[1] for c in READABLE_FILES], ids=[c[0] for c in READABLE_FILES]
)
def test_parse_file_reads_utf8_variants(raw: bytes, tmp_path: Path) -> None:
    """Check that parse_file tolerates a byte-order mark and CRLF or CR line endings.

    Description:
        Files written on Windows may start with a BOM (encoding="utf-8-sig",
        Set-Content -Encoding UTF8) or use CRLF; ast.parse rejects a BOM, so
        parse_file must decode with "utf-8-sig" and normalise line endings.

    Checks:
        For a file holding raw: lang.parse_file(path) == lang.parse(SOURCE_B)
        (the whole Program, so lines holds no "\\r" and no BOM); parse_file
        accepts both a str and a Path.

    Setup:
        tmp_path / "prog.py" written with path.write_bytes(raw); one
        READABLE_FILES entry per case (the "utf8_bom" bytes are exactly what
        path.write_text(SOURCE_B, encoding="utf-8-sig") writes).

    Expected:
        The same Program as lang.parse(SOURCE_B).

    Spec:
        lang.parse_file docstring; docs/architecture.md section 8 (Windows
        notes).
    """
    # How to write:
    #   1. path = tmp_path / "prog.py"; path.write_bytes(raw)
    #   2. expected = lang.parse(SOURCE_B)
    #   3. assert lang.parse_file(path) == expected
    #   4. assert lang.parse_file(str(path)) == expected
    # Pitfalls:
    #   - Write bytes, never text with the platform default: on Windows
    #     write_text would turn "\n" into "\r\n" and hide the "utf8" case.
    pytest.skip("TODO(BK): test_lang.test_parse_file_reads_utf8_variants")


def test_parse_file_rejects_utf16(tmp_path: Path) -> None:
    """Check that a UTF-16 file raises UnicodeDecodeError.

    Description:
        Windows PowerShell 5.1's ">" writes UTF-16; such a file is not UTF-8
        and parse_file must not guess. The CLI maps the error to exit code 2.

    Checks:
        lang.parse_file(path) raises UnicodeDecodeError for a file holding
        UTF16_FILE.

    Setup:
        tmp_path / "prog.py" written with path.write_bytes(UTF16_FILE).

    Expected:
        UnicodeDecodeError (not LangError, not a garbled Program).

    Spec:
        lang.parse_file docstring (Raises); docs/architecture.md section 8.
    """
    # How to write:
    #   1. path = tmp_path / "prog.py"; path.write_bytes(UTF16_FILE)
    #   2. with pytest.raises(UnicodeDecodeError): lang.parse_file(path)
    pytest.skip("TODO(BK): test_lang.test_parse_file_rejects_utf16")


def test_parse_file_missing_file(tmp_path: Path) -> None:
    """Check that a missing file raises OSError.

    Description:
        parse_file does not catch I/O errors; the CLI turns them into
        "error: cannot read ..." and exit code 2.

    Checks:
        lang.parse_file(tmp_path / "missing.py") raises OSError
        (FileNotFoundError is a subclass).

    Setup:
        A path in tmp_path that does not exist.

    Expected:
        OSError.

    Spec:
        lang.parse_file docstring (Raises); decision D13.
    """
    # How to write:
    #   1. with pytest.raises(OSError): lang.parse_file(tmp_path / "missing.py")
    pytest.skip("TODO(BK): test_lang.test_parse_file_missing_file")


def test_parse_file_propagates_lang_error(tmp_path: Path) -> None:
    """Check that parse_file raises the same LangError as parse.

    Description:
        parse_file only reads the file; validation errors come from parse
        unchanged.

    Checks:
        For a file holding "send(x)\\n", lang.parse_file raises lang.LangError
        with (line, category) == (1, "bare-send").

    Setup:
        tmp_path / "prog.py" written with path.write_bytes(b"send(x)\\n").

    Expected:
        LangError(1, ERR_BARE_SEND, ...).

    Spec:
        lang.parse_file docstring (Raises); docs/semantics.md section 11.
    """
    # How to write:
    #   1. path = tmp_path / "prog.py"; path.write_bytes(b"send(x)\n")
    #   2. with pytest.raises(lang.LangError) as info: lang.parse_file(path)
    #   3. assert (info.value.line, info.value.category) == (1, ERR_BARE_SEND)
    pytest.skip("TODO(BK): test_lang.test_parse_file_propagates_lang_error")


# ---------------------------------------------------------------------------
# The example programs
# ---------------------------------------------------------------------------


def test_example_facts_cover_every_example() -> None:
    """Check that EXAMPLE_FACTS lists exactly the example files of the repository.

    Description:
        A guard on the data of this file: adding or renaming an example must
        update EXAMPLE_FACTS (and its hand-derived names and points).

    Checks:
        set(EXAMPLE_KEYS) == set(EXAMPLE_FACTS) and len(EXAMPLE_FILES) == 32;
        every key of EXAMPLE_NOTES is a key of EXAMPLE_FACTS.

    Setup:
        EXAMPLE_FILES and EXAMPLE_KEYS (collected at import), EXAMPLE_FACTS,
        EXAMPLE_NOTES.

    Expected:
        The 32 examples of docs/architecture.md section 7.3 (11 table, 12
        extra, 9 coverage).

    Spec:
        docs/architecture.md section 7.3.
    """
    # How to write:
    #   1. assert set(EXAMPLE_KEYS) == set(EXAMPLE_FACTS)
    #   2. assert len(EXAMPLE_FILES) == 32
    #   3. assert set(EXAMPLE_NOTES) <= set(EXAMPLE_FACTS)
    pytest.skip("TODO(BK): test_lang.test_example_facts_cover_every_example")


@pytest.mark.parametrize("path", EXAMPLE_FILES, ids=EXAMPLE_KEYS)
def test_parse_file_every_example(path: Path) -> None:
    """Check that every example parses, with its hand-derived names, points and notes.

    Description:
        Every program under examples/ is in the language (none is rejected),
        and its tokens, buffers, program points and notes match the values
        derived by hand in EXAMPLE_FACTS and EXAMPLE_NOTES. The trailing
        "# Why:" comment of each example changes nothing.

    Checks:
        p = lang.parse_file(path); key = "<dir>/<name>": (p.tokens, p.buffers,
        lang.program_points(p)) == EXAMPLE_FACTS[key]; p.notes ==
        EXAMPLE_NOTES.get(key, ()); the lines of all program points are
        distinct (D9).

    Setup:
        One example file per case (ids like "table/B").

    Expected:
        No LangError; the facts of EXAMPLE_FACTS.

    Spec:
        docs/semantics.md sections 2, 3 and 8.5; docs/architecture.md section
        7.3.
    """
    # How to write:
    #   1. key = f"{path.parent.name}/{path.stem}"; p = lang.parse_file(path)
    #   2. assert (p.tokens, p.buffers, lang.program_points(p)) == EXAMPLE_FACTS[key]
    #   3. assert p.notes == EXAMPLE_NOTES.get(key, ())
    #   4. lines = [s.line for s in lang.iter_stmts(p.body)]
    #      assert len(lines) == len(set(lines))
    pytest.skip("TODO(BK): test_lang.test_parse_file_every_example")


# ---------------------------------------------------------------------------
# program_points, cond_tokens, iter_stmts
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "source, expected",
    [c[1:] for c in PROGRAM_POINTS_CASES],
    ids=[c[0] for c in PROGRAM_POINTS_CASES],
)
def test_program_points(source: str, expected: int) -> None:
    """Check the number of program points (the factor of Result 3).

    Description:
        program points = actions + tests (every if, elif and while) + 1 for
        the end of the program; pass, else: and empty blocks are not points.

    Checks:
        lang.program_points(lang.parse(source)) == expected.

    Setup:
        One PROGRAM_POINTS_CASES entry per case: L1 -> 4, B -> 3, the empty
        program -> 1, ...

    Expected:
        The count in PROGRAM_POINTS_CASES.

    Spec:
        docs/semantics.md section 8.5; proposal Result 3; correction 2 of
        docs/semantics.md section 13.
    """
    # How to write:
    #   1. assert lang.program_points(lang.parse(source)) == expected
    pytest.skip("TODO(BK): test_lang.test_program_points")


@pytest.mark.parametrize(
    "cond, expected", [c[1:] for c in COND_TOKENS_CASES], ids=[c[0] for c in COND_TOKENS_CASES]
)
def test_cond_tokens(cond: Cond, expected: Tuple[str, ...]) -> None:
    """Check the tokens a condition tests, left to right, with repetitions.

    Description:
        cond_tokens collects the token of every Done node; it is the basis of
        the check "each token at most once per condition". The text of a
        Maybe is not a test.

    Checks:
        lang.cond_tokens(cond) == expected (a tuple).

    Setup:
        Hand-built conditions of COND_TOKENS_CASES.

    Expected:
        The tuple in COND_TOKENS_CASES.

    Spec:
        lang.cond_tokens docstring; docs/semantics.md section 2.3.
    """
    # How to write:
    #   1. assert lang.cond_tokens(cond) == expected
    pytest.skip("TODO(BK): test_lang.test_cond_tokens")


@pytest.mark.parametrize(
    "value", [c[1] for c in NON_CONDITIONS], ids=[c[0] for c in NON_CONDITIONS]
)
def test_cond_tokens_rejects_non_conditions(value: object) -> None:
    """Check that cond_tokens raises TypeError for a value that is not a condition.

    Description:
        Only Const, Done, Maybe, Not, And and Or nodes are conditions.

    Checks:
        lang.cond_tokens(value) raises TypeError.

    Setup:
        The values of NON_CONDITIONS (a string, a statement node, None).

    Expected:
        TypeError.

    Spec:
        lang.cond_tokens docstring (Raises).
    """
    # How to write:
    #   1. with pytest.raises(TypeError): lang.cond_tokens(value)
    pytest.skip("TODO(BK): test_lang.test_cond_tokens_rejects_non_conditions")


@pytest.mark.parametrize(
    "block, expected_lines", [c[1:] for c in ITER_CASES], ids=[c[0] for c in ITER_CASES]
)
def test_iter_stmts_preorder(block: Block, expected_lines: Tuple[int, ...]) -> None:
    """Check that iter_stmts yields every statement in preorder.

    Description:
        Each statement before its children: an If, then its then block, then
        its orelse block; a While, then its body. With D9 the lines identify
        the nodes.

    Checks:
        tuple(s.line for s in lang.iter_stmts(block)) == expected_lines, and
        iter_stmts returns an iterator (iter(result) is result).

    Setup:
        Hand-built blocks of ITER_CASES (no parser involved).

    Expected:
        The line sequence in ITER_CASES, e.g. (1, 2, 3, 4, 5, 6, 8) for the
        elif chain.

    Spec:
        lang.iter_stmts docstring.
    """
    # How to write:
    #   1. result = lang.iter_stmts(block); assert iter(result) is result
    #   2. assert tuple(s.line for s in result) == expected_lines
    pytest.skip("TODO(BK): test_lang.test_iter_stmts_preorder")


def test_iter_stmts_rejects_non_statements() -> None:
    """Check that iter_stmts raises TypeError for a block that holds a non-statement.

    Description:
        A block holds only Write, Send, Wait, If and While nodes.

    Checks:
        list(lang.iter_stmts((Write(1, "x"), "x = 2"))) raises TypeError, and
        so does a block holding a condition node (Done("t")).

    Setup:
        Hand-built blocks with a str and a Cond inside.

    Expected:
        TypeError (raised while iterating: iter_stmts is a generator).

    Spec:
        lang.iter_stmts docstring (Raises).
    """
    # How to write:
    #   1. with pytest.raises(TypeError): list(lang.iter_stmts((Write(1, "x"), "x = 2")))
    #   2. with pytest.raises(TypeError): list(lang.iter_stmts((Done("t"),)))
    pytest.skip("TODO(BK): test_lang.test_iter_stmts_rejects_non_statements")


def test_program_is_a_frozen_value() -> None:
    """Check that parsing is deterministic and a Program is an immutable, hashable value.

    Description:
        Programs and nodes key caches (the checker's optional memo, the
        explorer's configurations); the line of a node takes part in equality.

    Checks:
        lang.parse(SOURCE_ELIF_CHAIN) == lang.parse(SOURCE_ELIF_CHAIN) with
        equal hashes; assigning p.body raises dataclasses.FrozenInstanceError;
        Write(1, "x") != Write(2, "x") and Send(1, "t", "x") !=
        Send(1, "u", "x").

    Setup:
        SOURCE_ELIF_CHAIN parsed twice; hand-built nodes.

    Expected:
        As listed under Checks.

    Spec:
        lang.Program and node docstrings (Mutability); docs/semantics.md
        section 8.5 (D9 makes every node distinct).
    """
    # How to write:
    #   1. p1 = lang.parse(SOURCE_ELIF_CHAIN); p2 = lang.parse(SOURCE_ELIF_CHAIN)
    #   2. assert p1 == p2 and hash(p1) == hash(p2)
    #   3. import dataclasses; with pytest.raises(dataclasses.FrozenInstanceError):
    #          p1.body = ()
    #   4. assert Write(1, "x") != Write(2, "x") and Send(1, "t", "x") != Send(1, "u", "x")
    pytest.skip("TODO(BK): test_lang.test_program_is_a_frozen_value")
