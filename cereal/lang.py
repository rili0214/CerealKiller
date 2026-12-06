"""Parser: a small subset of Python syntax, turned into an AST with line numbers.

s ::= x = e | t = send(x) | wait(t) | pass | if b: s else: s | while b: s
b ::= True | False | done(t) | maybe() | not b | b and b | b or b

Any other condition is read as maybe(). Statements are compared by identity, so that each one is
its own program point.
"""

import ast
from dataclasses import dataclass


class LangError(Exception):
    def __init__(self, line, message):
        super().__init__(f"line {line}: {message}")


@dataclass(frozen=True, eq=False)
class Write:
    line: int
    buf: str


@dataclass(frozen=True, eq=False)
class Send:
    line: int
    token: str
    buf: str


@dataclass(frozen=True, eq=False)
class Wait:
    line: int
    token: str


@dataclass(frozen=True)
class Cond:
    op: str
    args: tuple = ()


@dataclass(frozen=True, eq=False)
class If:
    line: int
    cond: Cond
    then: tuple
    orelse: tuple


@dataclass(frozen=True, eq=False)
class While:
    line: int
    cond: Cond
    body: tuple


@dataclass(frozen=True)
class Program:
    body: tuple
    tokens: tuple
    buffers: tuple


def parse(source):
    try:
        tree = ast.parse(source)
    except SyntaxError as err:
        raise LangError(err.lineno, "syntax error") from None
    parser = _Parser()
    body = parser.block(tree.body)
    names = sorted(parser.kinds)
    return Program(body, tuple(n for n in names if parser.kinds[n] == "token"),
                   tuple(n for n in names if parser.kinds[n] == "buffer"))


class _Parser:
    def __init__(self):
        self.kinds = {}

    def name(self, node, kind):
        if not isinstance(node, ast.Name):
            raise LangError(node.lineno, f"expected a {kind} name")
        if self.kinds.setdefault(node.id, kind) != kind:
            raise LangError(node.lineno, f"{node.id} is both a token and a buffer")
        return node.id

    def block(self, nodes):
        return tuple(self.stmt(n) for n in nodes if not isinstance(n, ast.Pass))

    def stmt(self, n):
        if isinstance(n, ast.If):
            return If(n.lineno, self.cond(n.test, set()), self.block(n.body), self.block(n.orelse))
        if isinstance(n, ast.While) and not n.orelse:
            return While(n.lineno, self.cond(n.test, set()), self.block(n.body))
        if isinstance(n, ast.Expr) and _is_call(n.value, "wait"):
            return Wait(n.lineno, self.name(n.value.args[0], "token"))
        if isinstance(n, ast.Assign) and len(n.targets) == 1:
            if _is_call(n.value, "send"):
                return Send(n.lineno, self.name(n.targets[0], "token"),
                            self.name(n.value.args[0], "buffer"))
            _check_plain(n.value)
            return Write(n.lineno, self.name(n.targets[0], "buffer"))
        raise LangError(n.lineno, "unsupported statement")

    def cond(self, n, used):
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
    return (isinstance(node, ast.Call) and getattr(node.func, "id", None) == name
            and len(node.args) == 1 and not node.keywords)


def _check_plain(expr):
    for node in ast.walk(expr):
        name = getattr(node, "id", getattr(node, "attr", None))
        if name in ("send", "wait", "done") or isinstance(node, ast.NamedExpr):
            raise LangError(expr.lineno, "send, wait, done or := inside an expression")
