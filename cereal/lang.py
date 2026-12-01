"""lang.py -- parser: program text -> AST of frozen dataclasses (Figure 1).

Role:
    First stage of the pipeline in Figure 1 of the proposal:
        program text -> lang.py -> model.py -> checker.py / explorer.py
    lang.py is the ONLY module that touches Python's ``ast`` module. It turns
    a program written in the Python subset of proposal Section 3 into an
    immutable AST whose statements carry line numbers, and it enforces every
    syntactic restriction of the language (docs/semantics.md sections 2, 3
    and 11). It does NOT know anything about states, Table 3, wp or runs.

Depends on:
    Python standard library only (ast, dataclasses, pathlib, typing).

Must not import:
    Any other cereal module. lang.py is layer L0 of the import graph in
    docs/architecture.md; tests/test_style.py enforces this.

Public API:
    - Condition nodes: Const, Done, Maybe, Not, And, Or; alias Cond.
    - Statement nodes: Write, Send, Wait, If, While; aliases Action, Stmt, Block.
    - Program: the parsed program plus its token/buffer names and notes.
    - LangError and the error-category constants ERR_*.
    - parse(source) -> Program: lower and validate a program text.
    - parse_file(path) -> Program: read a file (BOM-safe) and parse it.
    - program_points(p) -> int: number of program points (Result 3).
    - cond_tokens(c) -> tuple[str, ...]: tokens tested by a condition.
    - iter_stmts(block) -> Iterator[Stmt]: all statements in preorder.

Notes:
    Performance (P2, optional): the explorer hashes whole continuations, and
    a frozen dataclass recomputes its hash on every call. Caching each node's
    hash (store it in the instance __dict__ on first use with
    object.__setattr__, and drop it in __getstate__, because str hashes
    differ between processes) made the prototype about 3x faster in
    compare.py. Do this only if tests/test_compare.py is too slow.

Spec:
    docs/semantics.md section 2 (syntax), section 3 (names), section 11
    (rejected programs); decisions D5 (pass = skip), D6 (missing else, elif),
    D9 (one program point per line), D10 (unknown conditions read as
    maybe(); send/wait only in their own statements), D11 (names).
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
from typing import FrozenSet, Iterator, List, Optional, Tuple, Union

__all__ = [
    "RESERVED_NAMES",
    "ERR_SYNTAX",
    "ERR_UNSUPPORTED",
    "ERR_TOKEN_BUFFER_CLASH",
    "ERR_TOKEN_TWICE",
    "ERR_SEND_WAIT_IN_EXPR",
    "ERR_BARE_SEND",
    "ERR_MALFORMED_CALL",
    "ERR_TWO_POINTS",
    "ERR_RESERVED",
    "ERROR_CATEGORIES",
    "Const",
    "Done",
    "Maybe",
    "Not",
    "And",
    "Or",
    "Cond",
    "Write",
    "Send",
    "Wait",
    "If",
    "While",
    "Action",
    "Stmt",
    "Block",
    "Program",
    "LangError",
    "parse",
    "parse_file",
    "program_points",
    "cond_tokens",
    "iter_stmts",
]

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: Names that may only appear as the callee of their own construct
#: (``t = send(x)``, ``wait(t)``, ``done(t)``, ``maybe()``); they can never be
#: used as a token or buffer name (decision D11).
RESERVED_NAMES: FrozenSet[str] = frozenset({"send", "wait", "done", "maybe"})

# Error categories of LangError (docs/semantics.md section 11). Tests compare
# only (line, category); the human-readable detail text may change freely.
ERR_SYNTAX = "syntax"  # Python itself cannot parse the text
ERR_UNSUPPORTED = "unsupported-statement"  # for, break, def, +=, x[i] = e, while-else, ...
ERR_TOKEN_BUFFER_CLASH = "token-buffer-clash"  # one name used as token and as buffer
ERR_TOKEN_TWICE = "token-twice-in-condition"  # done(t) twice in one condition
ERR_SEND_WAIT_IN_EXPR = "send-wait-in-expression"  # x = wait(t), if send(x): ..., y = f(send(x))
ERR_BARE_SEND = "bare-send"  # send(x) used as a statement without a token
ERR_MALFORMED_CALL = "malformed-call"  # send(x, y), wait(), done(1), maybe(t), keywords
ERR_TWO_POINTS = "two-points-on-one-line"  # a; b   or   if c: x = 1   on one line
ERR_RESERVED = "reserved-name"  # send = 1, done = send(x), ...

#: All categories, in the order of docs/semantics.md section 11.
ERROR_CATEGORIES: Tuple[str, ...] = (
    ERR_SYNTAX,
    ERR_UNSUPPORTED,
    ERR_TOKEN_BUFFER_CLASH,
    ERR_TOKEN_TWICE,
    ERR_SEND_WAIT_IN_EXPR,
    ERR_BARE_SEND,
    ERR_MALFORMED_CALL,
    ERR_TWO_POINTS,
    ERR_RESERVED,
)


# ---------------------------------------------------------------------------
# Condition nodes (grammar: b ::= True | False | done(t) | maybe() | not b
#                                | b and b | b or b)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Const:
    """A literal condition ``True`` or ``False``.

    Description:
        A test whose value does not depend on the state.

    Attributes:
        value (bool): the literal value.

    Representation invariant:
        type(value) is bool (the integer 1 is NOT a Const; it is read as
        Maybe, decision D10).

    Abstraction function:
        Const(v) represents the test that is v in every state.

    Mutability:
        Immutable (frozen dataclass).
    """

    value: bool


@dataclass(frozen=True)
class Done:
    """The test ``done(t)``: has the NIC finished the send of token t.

    Description:
        True when token t is idle or fin(x), false when t is fly(x)
        (Table 3, row done(t)). The value is computed by model.test_values.

    Attributes:
        token (str): the token name t.

    Representation invariant:
        token is a valid identifier, not in RESERVED_NAMES, and classified
        as a token (never as a buffer) in the enclosing Program.

    Abstraction function:
        Done(t) represents the test done_t of the KAT encoding.

    Mutability:
        Immutable (frozen dataclass).
    """

    token: str


@dataclass(frozen=True)
class Maybe:
    """The test ``maybe()``, or any other condition read as maybe() (D10).

    Description:
        A test whose value is unknown: it may be true or false in every
        state. Conditions outside the grammar (``i < n``, ``while 1:``,
        ``done(t) == True``) are also represented by Maybe; ``text`` keeps the
        original source so that the CLI can print a note.

    Attributes:
        text (str): the source text of the condition, "maybe()" for a
            literal maybe() call.

    Representation invariant:
        text is non-empty.

    Abstraction function:
        Maybe(text) represents the nondeterministic test that can take both
        values in every state.

    Mutability:
        Immutable (frozen dataclass).
    """

    text: str = "maybe()"


@dataclass(frozen=True)
class Not:
    """Negation ``not b``.

    Description:
        True exactly when the operand is false.

    Attributes:
        arg (Cond): the operand.

    Representation invariant:
        arg is a Cond node.

    Abstraction function:
        Not(b) represents the test "not b" evaluated in a single state.

    Mutability:
        Immutable (frozen dataclass).
    """

    arg: Cond


@dataclass(frozen=True)
class And:
    """Conjunction ``b1 and b2`` (Python's n-ary ``and`` is folded left).

    Description:
        True exactly when both operands are true in the same state. The whole
        condition is evaluated atomically in one state (decision D4), so
        Python's short-circuit order does not matter.

    Attributes:
        left (Cond): first operand.
        right (Cond): second operand.

    Representation invariant:
        Both operands are Cond nodes; together with every other subterm of
        the same condition they test each token at most once.

    Abstraction function:
        And(b1, b2) represents the test "b1 and b2" in a single state.

    Mutability:
        Immutable (frozen dataclass).
    """

    left: Cond
    right: Cond


@dataclass(frozen=True)
class Or:
    """Disjunction ``b1 or b2`` (Python's n-ary ``or`` is folded left).

    Description:
        True exactly when at least one operand is true in the same state.

    Attributes:
        left (Cond): first operand.
        right (Cond): second operand.

    Representation invariant:
        Same as And.

    Abstraction function:
        Or(b1, b2) represents the test "b1 or b2" in a single state.

    Mutability:
        Immutable (frozen dataclass).
    """

    left: Cond
    right: Cond


#: Any condition node.
Cond = Union[Const, Done, Maybe, Not, And, Or]


# ---------------------------------------------------------------------------
# Statement nodes (grammar of proposal Section 3; pass is desugared away)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Write:
    """The statement ``x = e``: a write to buffer x (the value of e is ignored).

    Description:
        An action that changes the contents of buffer x. It breaks rule 1
        when some token is fly(x) (Table 3, row x = e).

    Attributes:
        line (int): 1-based source line of the statement.
        buf (str): the buffer name x.

    Representation invariant:
        line >= 1; buf is not in RESERVED_NAMES and is classified as a
        buffer in the enclosing Program.

    Abstraction function:
        Write(l, x) represents the KAT action write(x) at program point l.

    Mutability:
        Immutable (frozen dataclass). The line takes part in equality, so two
        writes of x on different lines are different program points.
    """

    line: int
    buf: str


@dataclass(frozen=True)
class Send:
    """The statement ``t = send(x)``: a zero-copy send of buffer x with token t.

    Description:
        An action that starts a send. It breaks rule 2 when t is already
        fly(_) (Table 3, row t = send(x)).

    Attributes:
        line (int): 1-based source line of the statement.
        token (str): the token name t.
        buf (str): the buffer name x.

    Representation invariant:
        line >= 1; token != buf; neither is in RESERVED_NAMES; token is
        classified as a token and buf as a buffer.

    Abstraction function:
        Send(l, t, x) represents the KAT action send_t(x) at program point l.

    Mutability:
        Immutable (frozen dataclass).
    """

    line: int
    token: str
    buf: str


@dataclass(frozen=True)
class Wait:
    """The statement ``wait(t)``: block until the NIC has finished send t.

    Description:
        An action that is blocked while t is fly(x), turns fin(x) into idle,
        and does nothing when t is idle (Table 3, row wait(t)).

    Attributes:
        line (int): 1-based source line of the statement.
        token (str): the token name t.

    Representation invariant:
        line >= 1; token is not in RESERVED_NAMES and is classified as a
        token.

    Abstraction function:
        Wait(l, t) represents the KAT action wait_t at program point l.

    Mutability:
        Immutable (frozen dataclass).
    """

    line: int
    token: str


@dataclass(frozen=True)
class If:
    """The statement ``if b: P else: Q`` (also ``if`` without ``else`` and ``elif``).

    Description:
        A branch whose test is one program point (the line of the ``if`` or
        ``elif`` keyword). A missing else is the empty block (); an elif is
        an If nested as the only statement of ``orelse`` (decision D6).

    Attributes:
        line (int): line of the ``if``/``elif`` keyword; the label of the test
            step in a run.
        cond (Cond): the condition.
        then (Block): statements of the true branch (may be empty only if
            the source branch contained nothing but ``pass``).
        orelse (Block): statements of the false branch; () when there is no
            else.

    Representation invariant:
        line >= 1; every statement of then/orelse has a line > line; the
        condition tests each token at most once.

    Abstraction function:
        If(l, b, P, Q) represents N*; (b+; P + b-; Q) (docs/semantics.md
        section 7).

    Mutability:
        Immutable (frozen dataclass).
    """

    line: int
    cond: Cond
    then: Block
    orelse: Block


@dataclass(frozen=True)
class While:
    """The statement ``while b: P``.

    Description:
        A loop whose test is a program point evaluated before every
        iteration and once more when the loop exits.

    Attributes:
        line (int): line of the ``while`` keyword; the label of every test
            step of this loop in a run.
        cond (Cond): the loop condition.
        body (Block): the loop body (may be empty, e.g. ``while True: pass``).

    Representation invariant:
        line >= 1; every statement of body has a line > line (except a body
        that was only ``pass``, which is empty); the condition tests each
        token at most once.

    Abstraction function:
        While(l, b, P) represents (N*; b+; P)*; N*; b- (docs/semantics.md
        section 7).

    Mutability:
        Immutable (frozen dataclass).
    """

    line: int
    cond: Cond
    body: Block


#: An action of Table 3 (a statement that is not a test).
Action = Union[Write, Send, Wait]

#: Any statement node. There is no Pass node: pass is skip (decision D5).
Stmt = Union[Write, Send, Wait, If, While]

#: A sequence of statements; () is skip (KAT 1).
Block = Tuple[Stmt, ...]


@dataclass(frozen=True)
class Program:
    """A parsed and validated program.

    Description:
        The output of parse(): the statement sequence plus the names the
        semantics needs. Everything downstream (model, checker, explorer,
        cli, compare) consumes Program values only.

    Attributes:
        body (Block): the top-level statements.
        tokens (tuple[str, ...]): every token name, sorted by name (D2, D11).
        buffers (tuple[str, ...]): every buffer name, sorted by name.
        lines (tuple[str, ...]): the source lines (index 0 = line 1), used by
            --trace to print the statement text.
        notes (tuple[str, ...]): human-readable notes, one per condition
            read as maybe() (D10), e.g. "line 2: 'i < n' is read as maybe()".

    Representation invariant:
        tokens and buffers are sorted, duplicate-free and disjoint; neither
        contains a RESERVED_NAMES member; every name used by a node of body
        appears in the right tuple; no two program points share a line;
        every condition tests each token at most once.

    Abstraction function:
        Program(body, ...) represents the KAT expression of body over the
        actions send_t(x), wait_t, write(x) and the tests of its conditions.

    Mutability:
        Immutable (frozen dataclass); hashable, so it can key caches.
    """

    body: Block
    tokens: Tuple[str, ...]
    buffers: Tuple[str, ...]
    lines: Tuple[str, ...]
    notes: Tuple[str, ...] = ()


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class LangError(Exception):
    """A program that is not in the language (docs/semantics.md section 11).

    Description:
        Raised by parse() and parse_file() for every input they reject. The
        CLI turns it into the output line "REJECTED line N: <category>" and
        exit code 2 (decisions D12, D13).

    Attributes:
        line (int): the 1-based line the error refers to (1 if unknown).
        category (str): one of ERROR_CATEGORIES.
        detail (str): free text for humans (may change; tests ignore it).

    Representation invariant:
        line >= 1 and category in ERROR_CATEGORIES.

    Abstraction function:
        LangError(l, c, d) represents "the program breaks rule c at line l".

    Mutability:
        Immutable after construction (by convention).
    """

    line: int
    category: str
    detail: str

    def __init__(self, line: int, category: str, detail: str = "") -> None:
        """Create the error.

        Description:
            Store the location, category and detail of a rejected program.

        Input:
            line (int): 1-based line number of the offending construct.
            category (str): one of ERROR_CATEGORIES.
            detail (str): optional human-readable explanation.

        Output:
            None.

        Requires:
            line >= 1 and category in ERROR_CATEGORIES.

        Modifies:
            self.

        Effects:
            self.line, self.category and self.detail are set; the exception
            message (args[0]) equals str(self).

        Raises:
            None.

        Spec:
            docs/semantics.md section 11.
        """
        # How to implement:
        #   1. Assign the three attributes.
        #   2. Call super().__init__(<message>) with the same text that
        #      __str__ returns, so that tracebacks show it too.
        # Pitfalls:
        #   - Do not put the file path in the message: it is not known here
        #     and it would make golden outputs machine-dependent.
        raise NotImplementedError("TODO(BK): lang.LangError.__init__")

    def __str__(self) -> str:
        """Return the canonical one-line message.

        Description:
            Format the error the way the CLI prints it after "REJECTED ".

        Input:
            None.

        Output:
            str: "line N: <category>" or "line N: <category>: <detail>".

        Requires:
            None.

        Modifies:
            Nothing.

        Effects:
            None (pure).

        Raises:
            None.

        Spec:
            docs/semantics.md sections 10 (output format) and 11.
        """
        # How to implement:
        #   1. Start from f"line {self.line}: {self.category}".
        #   2. Append f": {self.detail}" only when detail is non-empty.
        # Pitfalls:
        #   - Keep the output ASCII-only (style rule): sanitize the detail if it
        #     quotes user source.
        raise NotImplementedError("TODO(BK): lang.LangError.__str__")


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------


def parse(source: str) -> Program:
    """Parse and validate a program text.

    Description:
        Lower the Python-subset program to the AST of this module and check
        every restriction of the language: the statement grammar, the
        condition grammar (other conditions become Maybe plus a note), the
        name classification, at most one test of each token per condition,
        and at most one program point per line.

    Input:
        source (str): the program text; may contain comments and blank
            lines; may be empty (the empty program is SAFE).

    Output:
        Program: the validated program (see Program's representation
        invariant).

    Requires:
        source contains no byte-order mark (parse_file strips it).

    Modifies:
        Nothing.

    Effects:
        Returns a Program whose statement line numbers are the physical
        lines of source (1-based). pass statements produce no node (D5);
        an if without else gets orelse == () and an elif becomes a nested
        If (D6). Every condition outside the grammar becomes Maybe(text) and
        adds one note "line N: '<text>' is read as maybe()" (D10).

    Raises:
        LangError: with category
            ERR_SYNTAX if Python cannot parse the text;
            ERR_UNSUPPORTED for any statement outside the grammar;
            ERR_BARE_SEND, ERR_MALFORMED_CALL, ERR_SEND_WAIT_IN_EXPR for
            misused send/wait/done/maybe calls;
            ERR_RESERVED, ERR_TOKEN_BUFFER_CLASH for name violations;
            ERR_TOKEN_TWICE if a condition tests a token twice;
            ERR_TWO_POINTS if two program points start on one line.
        When several errors exist, the first failing stage decides, not the
        smallest line (docs/semantics.md section 11, "Several errors"):
        (1) ERR_SYNTAX; (2) the errors found while lowering (ERR_UNSUPPORTED,
        ERR_BARE_SEND, ERR_MALFORMED_CALL, ERR_SEND_WAIT_IN_EXPR,
        ERR_RESERVED), in one walk over the statements in source order, so
        the first failing statement decides (within one statement, the
        order of the checks in _Lowerer); (3) ERR_TOKEN_BUFFER_CLASH (the
        smallest clash line of docs/semantics.md section 3); (4)
        ERR_TOKEN_TWICE; (5) ERR_TWO_POINTS.

    Example:
        parse("t = send(x)\\nx = 1\\n").body == (Send(1, "t", "x"), Write(2, "x"))

    Spec:
        docs/semantics.md sections 2, 3 and 11; decisions D5, D6, D9, D10,
        D11.
    """
    # How to implement:
    #   1. tree = ast.parse(source). Catch SyntaxError and re-raise
    #      LangError(err.lineno or 1, ERR_SYNTAX, err.msg). Also catch
    #      ValueError: Python 3.9-3.11 raise it (not SyntaxError) for source
    #      that contains a NUL byte; re-raise LangError(1, ERR_SYNTAX,
    #      "source contains a NUL byte").
    #   2. lowerer = _Lowerer(source.splitlines()); body = lowerer.lower_block(tree.body).
    #   3. tokens, buffers = _classify_names(body)          (D11, clash check)
    #   4. _check_condition_tokens(body)                     (each token once)
    #   5. _check_one_point_per_line(body)                   (D9)
    #   6. Return Program(body, tokens, buffers,
    #                     tuple(source.splitlines()), tuple(lowerer.notes)).
    # Pitfalls:
    #   - Reserved-name misuse must be detected while lowering (step 2),
    #     because after lowering a call like send(...) no longer exists.
    #   - Keep the order of the checks fixed so that the reported error is
    #     deterministic (tests compare line + category). Steps 1 to 5 are the
    #     stages of docs/semantics.md section 11: the first failing stage
    #     decides, even if a later stage would report a smaller line.
    raise NotImplementedError("TODO(BK): lang.parse")


def parse_file(path: Union[str, Path]) -> Program:
    """Read a program file and parse it.

    Description:
        Read the file as UTF-8 (tolerating a byte-order mark), normalise line
        endings and delegate to parse().

    Input:
        path (str | Path): path of a program file (usually examples/**/*.py).

    Output:
        Program: the parsed program.

    Requires:
        The file exists and is readable.

    Modifies:
        Nothing (reads the file system only).

    Effects:
        Equivalent to parse(text) where text is the file content decoded
        with encoding "utf-8-sig" and with "\\r\\n" and "\\r" replaced by
        "\\n".

    Raises:
        OSError: if the file cannot be read (the CLI maps it to exit 2).
        UnicodeDecodeError: if the file is not UTF-8 (e.g. UTF-16 written by
            PowerShell's ">" redirection); the CLI maps it to exit 2.
        LangError: as parse().

    Spec:
        docs/semantics.md section 2; docs/architecture.md "Windows notes".
    """
    # How to implement:
    #   1. text = Path(path).read_text(encoding="utf-8-sig").
    #   2. text = text.replace("\r\n", "\n").replace("\r", "\n").
    #   3. return parse(text).
    # Pitfalls:
    #   - Do NOT use encoding="utf-8": a BOM would survive and ast.parse
    #     rejects U+FEFF with "invalid non-printable character".
    #   - Do not catch the exceptions here; the CLI decides the exit code.
    raise NotImplementedError("TODO(BK): lang.parse_file")


def program_points(p: Program) -> int:
    """Count the program points of a program (the factor in Result 3).

    Description:
        A program point is an action (Write, Send, Wait) or a test (the
        condition of an If or While), plus one extra point for the end of
        the program. Every non-empty continuation of the explorer starts at
        exactly one program point, so
        configurations <= program_points(p) * |S|.

    Input:
        p (Program): a parsed program.

    Output:
        int: (#actions) + (#If nodes) + (#While nodes) + 1.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Example:
        For L1 (while / write / send) the result is 3 + 1 = 4.

    Spec:
        docs/semantics.md section 8 (bounds), proposal Result 3.
    """
    # How to implement:
    #   1. Count the nodes yielded by iter_stmts(p.body) (every node is an
    #      action or a test, because pass produces no node).
    #   2. Add 1 for the end of the program.
    raise NotImplementedError("TODO(BK): lang.program_points")


def cond_tokens(c: Cond) -> Tuple[str, ...]:
    """List the tokens a condition tests, with repetitions.

    Description:
        Collect the token of every Done node in c, left to right. Used to
        enforce "a condition can use each token at most once".

    Input:
        c (Cond): a condition node.

    Output:
        tuple[str, ...]: the tokens in left-to-right order, duplicates kept.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        TypeError: if c is not a Cond node.

    Example:
        cond_tokens(And(Done("t"), Not(Done("u")))) == ("t", "u")

    Spec:
        docs/semantics.md section 2 (restriction on conditions).
    """
    # How to implement:
    #   1. Recurse with isinstance: Done -> (token,); Const/Maybe -> ();
    #      Not -> cond_tokens(arg); And/Or -> left tokens + right tokens.
    #   2. Raise TypeError for anything else.
    raise NotImplementedError("TODO(BK): lang.cond_tokens")


def iter_stmts(block: Block) -> Iterator[Stmt]:
    """Yield every statement of a block, recursively, in preorder.

    Description:
        Visit each statement before its children: an If, then its then
        block, then its orelse block; a While, then its body.

    Input:
        block (Block): a statement sequence.

    Output:
        Iterator[Stmt]: all statements, including nested ones, in source
        order.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure generator).

    Raises:
        TypeError: if the block contains a non-statement.

    Spec:
        Helper; used by program_points, the name checks and tests.
    """
    # How to implement:
    #   1. for stmt in block:
    #        a. if not isinstance(stmt, (Write, Send, Wait, If, While)):
    #           raise TypeError(f"not a statement: {stmt!r}")
    #        b. yield stmt
    #        c. if it is an If: yield from iter_stmts(stmt.then), then
    #           yield from iter_stmts(stmt.orelse); if it is a While:
    #           yield from iter_stmts(stmt.body).
    # Pitfalls:
    #   - This is a generator, so the TypeError surfaces while iterating, not
    #     when iter_stmts() is called (tests/test_lang.py relies on that).
    raise NotImplementedError("TODO(BK): lang.iter_stmts")


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


class _Lowerer:
    """Translator from Python ``ast`` nodes to the AST of this module.

    Description:
        A small, whitelist-based visitor. Anything it does not explicitly
        accept is rejected with a LangError. It also collects the notes for
        conditions read as maybe().

    Attributes:
        lines (list[str]): source lines, used to quote condition text.
        notes (list[str]): notes collected so far, in source order.

    Representation invariant:
        notes only contains strings of the form "line N: '<text>' is read as
        maybe()".

    Abstraction function:
        A _Lowerer with notes n represents the translation state after the
        conditions behind n have been visited.

    Mutability:
        Mutable: lower_* methods append to notes.
    """

    def __init__(self, lines: List[str]) -> None:
        """Create a lowerer for one program.

        Description:
            Remember the source lines and start with no notes.

        Input:
            lines (list[str]): the source split into lines.

        Output:
            None.

        Requires:
            None.

        Modifies:
            self.

        Effects:
            self.lines == lines and self.notes == [].

        Raises:
            None.

        Spec:
            Helper of parse().
        """
        # How to implement:
        #   1. self.lines = lines; self.notes = [].
        raise NotImplementedError("TODO(BK): lang._Lowerer.__init__")

    def lower_block(self, nodes: List[ast.stmt]) -> Block:
        """Lower a list of Python statements to a Block.

        Description:
            Lower each statement in order and drop the ones that produce no
            node (pass).

        Input:
            nodes (list[ast.stmt]): a Python statement list (module body,
                branch or loop body).

        Output:
            Block: the lowered statements, in order.

        Requires:
            None.

        Modifies:
            self.notes.

        Effects:
            Returns tuple(s for s in map(lower_stmt, nodes) if s is not None).

        Raises:
            LangError: propagated from lower_stmt.

        Spec:
            docs/semantics.md section 2; D5.
        """
        # How to implement:
        #   1. Build a list; for each node call self.lower_stmt(node) and
        #      append the result unless it is None.
        #   2. Return tuple(list).
        raise NotImplementedError("TODO(BK): lang._Lowerer.lower_block")

    def lower_stmt(self, node: ast.stmt) -> Optional[Stmt]:
        """Lower one Python statement.

        Description:
            Dispatch on the statement kind. Accepted: Assign (write or send),
            Expr (wait), Pass, If, While. Everything else is rejected.

        Input:
            node (ast.stmt): one Python statement.

        Output:
            Stmt | None: the lowered node, or None for pass.

        Requires:
            None.

        Modifies:
            self.notes.

        Effects:
            See the per-kind helpers.

        Raises:
            LangError: ERR_UNSUPPORTED for For, AsyncFor, With, Break,
                Continue, Return, FunctionDef, ClassDef, Import, Global,
                AugAssign, AnnAssign, Delete, Raise, Try, Assert, Match, ...;
                others as raised by the helpers.

        Spec:
            docs/semantics.md sections 2 and 11.
        """
        # How to implement:
        #   1. isinstance(node, ast.Pass)   -> return None.
        #   2. isinstance(node, ast.Assign) -> return self.lower_assign(node).
        #   3. isinstance(node, ast.Expr)   -> return self.lower_expr_stmt(node).
        #   4. isinstance(node, ast.If)     -> return self.lower_if(node).
        #   5. isinstance(node, ast.While)  -> return self.lower_while(node).
        #   6. Otherwise raise LangError(node.lineno, ERR_UNSUPPORTED,
        #      type(node).__name__).
        raise NotImplementedError("TODO(BK): lang._Lowerer.lower_stmt")

    def lower_assign(self, node: ast.Assign) -> Stmt:
        """Lower ``x = e`` (a write) or ``t = send(x)`` (a send).

        Description:
            A single plain-name target is required. If the value is exactly
            a call send(Name) the result is a Send; otherwise it is a Write
            and the value is ignored, except that send/wait calls anywhere
            inside it are rejected (D10).

        Input:
            node (ast.Assign): the assignment.

        Output:
            Stmt: Send(line, target, buffer) or Write(line, target).

        Requires:
            None.

        Modifies:
            Nothing.

        Effects:
            line = node.lineno.

        Raises:
            LangError: ERR_UNSUPPORTED for several targets (a = b = 1) or a
                non-Name target (x[i] = 1, a.b = 1, (a, b) = ...);
                ERR_RESERVED if the target is a reserved name;
                ERR_MALFORMED_CALL for send with arguments other than one
                plain name, or with keywords;
                ERR_SEND_WAIT_IN_EXPR if a send/wait call appears inside a
                larger value expression (x = f(send(y)), x = wait(t)).

        Spec:
            docs/semantics.md sections 2 and 11; D10, D11.
        """
        # How to implement:
        #   1. Check len(node.targets) == 1 and isinstance(target, ast.Name);
        #      otherwise ERR_UNSUPPORTED.
        #   2. If target.id in RESERVED_NAMES -> ERR_RESERVED.
        #   3. If node.value is a Call whose func is Name("send"):
        #        - exactly one positional arg that is an ast.Name and no
        #          keywords, else ERR_MALFORMED_CALL;
        #        - the argument must not be reserved (ERR_RESERVED);
        #        - return Send(node.lineno, target.id, arg.id).
        #   4. Otherwise walk node.value with ast.walk:
        #        - any Call with func Name("send") or Name("wait")
        #          -> ERR_SEND_WAIT_IN_EXPR;
        #        - a malformed call of done (not exactly one plain Name
        #          argument, or keywords) or of maybe (any argument or
        #          keyword) -> ERR_MALFORMED_CALL (docs/semantics.md 2.5: a
        #          malformed call is rejected wherever it appears).
        #      Well-formed done(t)/maybe() calls inside a written value are
        #      harmless (the value is ignored, and t is not classified, D11):
        #      "y = done(t) + 1" is accepted, "y = done(1)" is rejected.
        #   5. return Write(node.lineno, target.id).
        # Pitfalls:
        #   - "t = send(x)" where x is itself a token is caught later by the
        #     name classification (ERR_TOKEN_BUFFER_CLASH), not here.
        raise NotImplementedError("TODO(BK): lang._Lowerer.lower_assign")

    def lower_expr_stmt(self, node: ast.Expr) -> Stmt:
        """Lower an expression statement; only ``wait(t)`` is allowed.

        Description:
            Python represents a call used as a statement as ast.Expr. The
            only accepted form is wait(Name).

        Input:
            node (ast.Expr): the expression statement.

        Output:
            Stmt: Wait(line, token).

        Requires:
            None.

        Modifies:
            Nothing.

        Effects:
            line = node.lineno.

        Raises:
            LangError: ERR_BARE_SEND for send(x) used as a statement;
                ERR_MALFORMED_CALL for wait() with arguments other than one
                plain name; ERR_RESERVED if the argument is reserved;
                ERR_UNSUPPORTED for any other expression statement
                (including a docstring or a bare done(t)).

        Spec:
            docs/semantics.md sections 2 and 11.
        """
        # How to implement:
        #   1. value = node.value. If it is a Call with func Name("wait"):
        #      validate exactly one ast.Name argument and no keywords, check
        #      the name is not reserved, return Wait(node.lineno, arg.id).
        #   2. If it is a Call with func Name("send") -> ERR_BARE_SEND.
        #   3. Otherwise -> ERR_UNSUPPORTED (detail: "expression statement").
        raise NotImplementedError("TODO(BK): lang._Lowerer.lower_expr_stmt")

    def lower_if(self, node: ast.If) -> If:
        """Lower ``if``/``elif``/``else``.

        Description:
            The test becomes a Cond; both branches become Blocks. Python
            already represents elif as an If inside orelse, which is exactly
            decision D6; a missing else is an empty orelse.

        Input:
            node (ast.If): the if statement.

        Output:
            If: If(node.lineno, cond, then, orelse).

        Requires:
            None.

        Modifies:
            self.notes (via lower_cond).

        Effects:
            The If's line is the line of its own keyword (for an elif, the
            elif line).

        Raises:
            LangError: propagated from lower_cond and lower_block.

        Spec:
            docs/semantics.md section 2; D6.
        """
        # How to implement:
        #   1. cond = self.lower_cond(node.test, node.lineno).
        #   2. then = self.lower_block(node.body).
        #   3. orelse = self.lower_block(node.orelse)   (empty list -> ()).
        #   4. return If(node.lineno, cond, then, orelse).
        raise NotImplementedError("TODO(BK): lang._Lowerer.lower_if")

    def lower_while(self, node: ast.While) -> While:
        """Lower ``while b: P``.

        Description:
            The test becomes a Cond and the body a Block. ``while ... else``
            is not in the language.

        Input:
            node (ast.While): the while statement.

        Output:
            While: While(node.lineno, cond, body).

        Requires:
            None.

        Modifies:
            self.notes (via lower_cond).

        Effects:
            None beyond the returned node.

        Raises:
            LangError: ERR_UNSUPPORTED if node.orelse is non-empty; others
                propagated from lower_cond and lower_block.

        Spec:
            docs/semantics.md sections 2 and 11.
        """
        # How to implement:
        #   1. If node.orelse -> raise LangError(node.lineno, ERR_UNSUPPORTED,
        #      "while-else").
        #   2. cond = self.lower_cond(node.test, node.lineno).
        #   3. return While(node.lineno, cond, self.lower_block(node.body)).
        raise NotImplementedError("TODO(BK): lang._Lowerer.lower_while")

    def lower_cond(self, node: ast.expr, line: int) -> Cond:
        """Lower a condition; anything outside the grammar becomes Maybe.

        Description:
            Accepted exactly: the literals True/False, done(Name), maybe(),
            not, and, or. Any other expression is read as maybe() and a note
            is recorded (D10). A send/wait call anywhere in the condition is
            rejected, because reading it as maybe() would silently drop a
            send (unsound) or a wait (almost surely a mistake).

        Input:
            node (ast.expr): the test expression.
            line (int): line of the enclosing if/while, used for notes and
                errors.

        Output:
            Cond: the lowered condition.

        Requires:
            None.

        Modifies:
            self.notes: one note per maximal sub-expression read as maybe().

        Effects:
            And/Or with more than two operands are folded to the left:
            a and b and c -> And(And(a, b), c).

        Raises:
            LangError: ERR_SEND_WAIT_IN_EXPR for send/wait calls inside the
                condition; ERR_MALFORMED_CALL for done() without exactly one
                Name argument or maybe() with arguments; ERR_RESERVED if
                done's argument is reserved.

        Spec:
            docs/semantics.md section 2; D10.
        """
        # How to implement:
        #   1. ast.Constant whose value has type bool (use `type(v) is bool`,
        #      so 1 and 0 are NOT accepted) -> Const(v).
        #   2. Call to done -> validate one Name arg, no keywords -> Done(id).
        #   3. Call to maybe -> validate no args, no keywords -> Maybe().
        #   4. ast.UnaryOp with ast.Not -> Not(lower_cond(operand)).
        #   5. ast.BoolOp: lower every value, fold with And/Or from the left.
        #   6. Otherwise: first walk the subtree; a send/wait call there ->
        #      ERR_SEND_WAIT_IN_EXPR, a malformed done/maybe call there ->
        #      ERR_MALFORMED_CALL (a well-formed done(t) inside an unknown
        #      condition is fine and is not counted as a test of t, so
        #      "done(t) and done(t) == True" is legal). Then text = ast.get_source_segment or
        #      ast.unparse(node), with every run of whitespace (including the
        #      newlines of a condition that spans several lines) collapsed to
        #      one space: " ".join(text.split()). Append the note
        #      f"line {line}: '{text}' is read as maybe()"; return Maybe(text).
        # Pitfalls:
        #   - done(t) == True must become Maybe (the proposal's rule), not an
        #     error; it is sound because Maybe allows both values.
        #   - Keep note text ASCII-only and on ONE line (notes are printed one
        #     per line on stderr).
        raise NotImplementedError("TODO(BK): lang._Lowerer.lower_cond")


def _classify_names(body: Block) -> Tuple[Tuple[str, ...], Tuple[str, ...]]:
    """Split the names of a program into tokens and buffers (decision D11).

    Description:
        Tokens are send targets and the arguments of wait and done. Buffers
        are write targets and send arguments. Names only read inside a
        written value are not classified.

    Input:
        body (Block): the lowered program body.

    Output:
        tuple[tuple[str, ...], tuple[str, ...]]: (tokens, buffers), each
        sorted by name and duplicate-free.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        LangError: ERR_TOKEN_BUFFER_CLASH if some name is both; the error
            line is the first line where the name is used in its second
            role, and the detail names both lines.

    Spec:
        docs/semantics.md section 3; D11.
    """
    # How to implement:
    #   1. Walk iter_stmts(body). Record, for each name, the first line it is
    #      used as a token and the first line it is used as a buffer
    #      (conditions: walk each Cond and record Done tokens).
    #   2. For every name in both maps, raise ERR_TOKEN_BUFFER_CLASH at the
    #      larger of the two first-use lines (report the smallest such line
    #      over all clashing names).
    #   3. Return (tuple(sorted(tokens)), tuple(sorted(buffers))).
    raise NotImplementedError("TODO(BK): lang._classify_names")


def _check_condition_tokens(body: Block) -> None:
    """Reject a condition that tests the same token twice.

    Description:
        Enforce the proposal's restriction "a condition can use each token
        at most once" for every If and While (an elif is a separate
        condition).

    Input:
        body (Block): the lowered program body.

    Output:
        None.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Returns normally iff every condition passes.

    Raises:
        LangError: ERR_TOKEN_TWICE at the line of the first offending
            if/elif/while.

    Spec:
        docs/semantics.md section 2; proposal Section 3 (Syntax).
    """
    # How to implement:
    #   1. For every If/While from iter_stmts(body), toks = cond_tokens(cond).
    #   2. If len(toks) != len(set(toks)) -> raise LangError(stmt.line,
    #      ERR_TOKEN_TWICE, <the repeated token>).
    raise NotImplementedError("TODO(BK): lang._check_condition_tokens")


def _check_one_point_per_line(body: Block) -> None:
    """Reject two program points that start on the same line (decision D9).

    Description:
        A run is a list of line numbers, so each action and each test must
        have its own line. ``while True: pass`` stays legal because pass is
        not a program point.

    Input:
        body (Block): the lowered program body.

    Output:
        None.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Returns normally iff all program points have distinct lines.

    Raises:
        LangError: ERR_TWO_POINTS at the first line that holds two points
            (e.g. "t = send(x); x = 1" or "if c: x = 1").

    Spec:
        docs/semantics.md section 2; D9.
    """
    # How to implement:
    #   1. Collect stmt.line for every stmt in iter_stmts(body).
    #   2. The smallest line that occurs twice -> raise
    #      LangError(line, ERR_TWO_POINTS).
    raise NotImplementedError("TODO(BK): lang._check_one_point_per_line")
