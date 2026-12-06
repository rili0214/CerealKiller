"""Tests for the parser: statements, conditions, names and rejected programs."""

import pytest

from cereal.lang import Cond, If, LangError, Write, parse

DONE, MAYBE = Cond("done", ("t",)), Cond("maybe")
UNSUPPORTED = "line 1: unsupported statement"
HIDDEN = "line 1: send, wait, done or := inside an expression"


def test_statements():
    prog = parse("t = send(x)\nwait(t)\npass\ny = x + 1\n")
    assert repr(prog.body) == ("(Send(line=1, token='t', buf='x'), Wait(line=2, token='t'), "
                               "Write(line=4, buf='y'))")
    assert prog.tokens == ("t",)
    assert prog.buffers == ("x", "y")


def test_blocks():
    branch, loop = parse("if maybe():\n  x = 1\nelif done(t):\n  x = 2\nwhile True:\n  x = 3").body
    assert [branch.line, branch.then[0].line, branch.orelse[0].line] == [1, 2, 3]
    assert isinstance(branch.orelse[0], If) and branch.orelse[0].orelse == ()
    assert loop.line == 5 and isinstance(loop.body[0], Write)


@pytest.mark.parametrize("text, cond", [
    ("maybe()", MAYBE),
    ("1", MAYBE),
    ("not done(t)", Cond("not", (DONE,))),
    ("done(t) and False", Cond("and", (DONE, Cond("const", (False,))))),
    ("done(t) or i < n or j", Cond("or", (DONE, MAYBE, MAYBE))),
])
def test_conditions(text, cond):
    assert parse(f"while {text}:\n    pass").body[0].cond == cond


@pytest.mark.parametrize("source, message", [
    ("x = 1\nx = = 2", "line 2: syntax error"),
    ("x[0] = 1", "line 1: expected a buffer name"),
    ("wait(1)", "line 1: expected a token name"),
    ("t = send(x)\nt = 1", "line 2: t is both a token and a buffer"),
    ("if done(t) or not done(t):\n    pass", "line 1: t is tested twice in one condition"),
    ("send(x)", UNSUPPORTED),
    ("x = y = 1", UNSUPPORTED),
    ("wait(t, timeout=1)", UNSUPPORTED),
    ("while True:\n    pass\nelse:\n    pass", UNSUPPORTED),
    ("t = send(x, y)", HIDDEN),
    ("t = sock.send(x)", HIDDEN),
    ("y = [send(x)]", HIDDEN),
    ("x = done(t)", HIDDEN),
    ("while wait(t):\n    pass", HIDDEN),
    ("if (x := 1):\n    pass", HIDDEN),
])
def test_rejected(source, message):
    with pytest.raises(LangError) as err:
        parse(source)
    assert str(err.value) == message
