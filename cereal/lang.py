"""Parser: a small subset of Python syntax, turned into an AST with line numbers.

s ::= x = e | t = send(x) | wait(t) | pass | if b: s else: s | while b: s
b ::= True | False | done(t) | maybe() | not b | b and b | b or b

Any other condition is read as maybe(). Statements are compared by identity, so that each one is
its own program point.
"""

import ast
from dataclasses import dataclass


class LangError(Exception):
    """Raised when the source code is invalid.

    Error message starts with the line number, e.g. "line 3: unsupported statement"
    """

    def __init__(self, line, message):
        """Initializes the exception.

        Args:
            line: The line number of the offending statement.
            message: The error message.
        """
        super().__init__(f"line {line}: {message}")


@dataclass(frozen=True, eq=False)
class Write:
    """Represents an assignment to a buffer. The assigned value is ignored.

    Attributes:
        line: 1-based line number of the assignment statement.
        buf: Name of the buffer being written to.
    """

    line: int
    buf: str


@dataclass(frozen=True, eq=False)
class Send:
    """Represents the statement `t = send(x)`.

    Attributes:
        line: 1-based line number of the statement.
        token: Name of the token that tracks this send operation.
        buf: Name of the buffer being sent.
    """

    line: int
    token: str
    buf: str


@dataclass(frozen=True, eq=False)
class Wait:
    """Represents the statement `wait(t)`, which blocks until the NIC has finished sending `t`.

    Attributes:
        line: 1-based line number of the statement.
        token: Name of the token being waited on.
    """

    line: int
    token: str


@dataclass(frozen=True)
class Cond:
    """Represents a condition.

    ``op`` names the kind of condition and ``args`` holds its arguments:
    ("const", (True,)), ("done", ("t",)), ("maybe", ()), ("not", (c,)),
    ("and", (c1, c2, ...)) or ("or", (c1, c2, ...)), where each c is a Cond.

    Attributes:
        op: The kind of condition.
        args: The arguments of the condition.
    """

    op: str
    args: tuple = ()


@dataclass(frozen=True, eq=False)
class If:
    """Represents the statement `if b: P else: Q`.

    Can handle if statements without `else` and `elif`.

    Attributes:
        line: 1-based line number of the statement.
        cond: The condition being tested.
        then: The statements executed if the condition is true.
        orelse: The statements executed if the condition is false.
    """

    line: int
    cond: Cond
    then: tuple
    orelse: tuple


@dataclass(frozen=True, eq=False)
class While:
    """Represents the statement `while b: P`.

    Attributes:
        line: 1-based line number of the statement.
        cond: The loop's guard condition.
        body: The statements executed in the loop body.
    """

    line: int
    cond: Cond
    body: tuple


@dataclass(frozen=True)
class Program:
    """A parsed program, consisting of a sequence of statements
    and the sorted names of all tokens and buffers.

    Attributes:
        body: The top-level statements of the program, in order.
        tokens: Every token name, sorted alphabetically.
        buffers: Every buffer name, sorted alphabetically.
    """

    body: tuple
    tokens: tuple
    buffers: tuple


def parse(source):
    """Parses a string of source code into a Program.

    Args:
        source: A string of source code.

    Returns:
        Program: The parsed program, containing its statements and sorted token and buffer names.

    Raises:
        LangError: If the text is not valid Python syntax,
            or if the source code uses a statement or condition outside
            the language, or if a name is used both as a token and as a buffer.
    """
    try:
        tree = ast.parse(source)
    except SyntaxError as err:
        raise LangError(err.lineno, "syntax error") from None
    parser = _Parser()
    body = parser.block(tree.body)
    names = sorted(parser.kinds)
    return Program(
        body,
        tuple(n for n in names if parser.kinds[n] == "token"),
        tuple(n for n in names if parser.kinds[n] == "buffer"),
    )


class _Parser:
    """Converts Python's AST nodes into the language's statements and conditions.

    Attributes:
        kinds: A dictionary mapping names to their kind ("token" or "buffer").
    """

    def __init__(self):
        """Initializes the parser with an empty dictionary for name kinds."""
        self.kinds = {}

    def name(self, node, kind):
        """If the node is a Name, stores its kind in the kinds dictionary and returns its name.

        Args:
            node: An AST node representing a name.
            kind: "token" or "buffer", indicating the name's kind.

        Returns:
            str: The name of the node.

        Raises:
            LangError: If the node is not a Name,
                or if the name has already been used as another kind.
        """
        if not isinstance(node, ast.Name):
            raise LangError(node.lineno, f"expected a {kind} name")
        if self.kinds.setdefault(node.id, kind) != kind:
            raise LangError(node.lineno, f"{node.id} is both a token and a buffer")
        return node.id

    def block(self, nodes):
        """Converts a list of AST nodes into a tuple of statements, ignoring Pass nodes.

        Args:
            nodes: A list of AST nodes.

        Returns:
            tuple: A tuple of statements corresponding to the AST nodes, excluding Pass nodes.
        """
        return tuple(self.stmt(n) for n in nodes if not isinstance(n, ast.Pass))

    def stmt(self, n):
        """Converts an AST node into a statement in the language.

        Args:
            n: An AST statement node that isn't Pass.

        Returns:
            The corresponding statement in the language.

        Raises:
            LangError: For unsupported statements or invalid constructs.
        """
        if isinstance(n, ast.If):
            return If(n.lineno, self.cond(n.test, set()), self.block(n.body), self.block(n.orelse))
        if isinstance(n, ast.While) and not n.orelse:
            return While(n.lineno, self.cond(n.test, set()), self.block(n.body))
        if isinstance(n, ast.Expr) and _is_call(n.value, "wait"):
            return Wait(n.lineno, self.name(n.value.args[0], "token"))
        if isinstance(n, ast.Assign) and len(n.targets) == 1:
            if _is_call(n.value, "send"):
                return Send(
                    n.lineno, self.name(n.targets[0], "token"), self.name(n.value.args[0], "buffer")
                )
            _check_plain(n.value)
            return Write(n.lineno, self.name(n.targets[0], "buffer"))
        raise LangError(n.lineno, "unsupported statement")

    def cond(self, n, used):
        """Converts an AST node into a condition in the language.

        `True`, `False`, `done(t)`, `not`, `and`, and `or` are kept.
        All other expressions are read as `maybe()`.

        Args:
            n: An AST expression node.
            used: Tokens already tested by `done()` in this condition.
                Each token can only be tested once in a condition.

        Returns:
            Cond: The corresponding condition in the language.

        Raises:
            LangError: If a token is tested twice in one condition, if the argument
                of done() is not a token name, or if an expression read as maybe()
                contains send, wait, done or :=.

        """
        if isinstance(n, ast.Constant) and isinstance(n.value, bool):
            return Cond("const", (n.value,))
        if _is_call(n, "done"):
            token = self.name(n.args[0], "token")
            if token in used:
                raise LangError(n.lineno, f"{token} is tested twice in one condition")
            used.add(token)
            return Cond("done", (token,))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            return Cond("not", (self.cond(n.operand, used),))
        if isinstance(n, ast.BoolOp):
            op = "and" if isinstance(n.op, ast.And) else "or"
            return Cond(op, tuple(self.cond(v, used) for v in n.values))
        _check_plain(n)
        return Cond("maybe")


def _is_call(node, name):
    """Checks if a node is a call to a function with a specific name, with exactly one argument.

    Args:
        node: Any AST node.
        name: The function name to look for, e.g. "send".

    Returns:
        bool: True if the node is a call to the function with the specified name and has
        exactly one argument, False otherwise.
    """
    return (
        isinstance(node, ast.Call)
        and getattr(node.func, "id", None) == name
        and len(node.args) == 1
        and not node.keywords
    )


def _check_plain(expr):
    """Reject an expression that hides `send`, `wait`, `done`, or `:=` inside it.

    Args:
        expr: An AST expression node.

    Raises:
        LangError: If any part of `expr` mentions `send`, `wait`, or `done`, or `:=`.
    """
    for node in ast.walk(expr):
        name = getattr(node, "id", getattr(node, "attr", None))
        if name in ("send", "wait", "done") or isinstance(node, ast.NamedExpr):
            raise LangError(expr.lineno, "send, wait, done or := inside an expression")
