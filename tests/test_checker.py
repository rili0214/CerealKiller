"""Tests for the checker: weakest preconditions of actions, branches and loops."""

import pytest

from cereal.checker import wp
from cereal.lang import parse
from cereal.model import Model

M = Model(parse("t = send(x)"))
IDLE, FLY, FIN = ("idle",), ("fly(x)",), ("fin(x)",)
ALL = {IDLE, FLY, FIN}


@pytest.mark.parametrize("source, post, pre", [
    ("x = 1", ALL, {IDLE, FIN}),
    ("t = send(x)", {FLY}, {IDLE, FIN}),
    ("wait(t)", {IDLE}, ALL),
    ("t = send(x)\nx = 1", ALL, set()),
    ("wait(t)\nx = 1", ALL, ALL),
    ("if maybe():\n    pass", {FLY}, set()),
    ("if done(t):\n    x = 1", ALL, ALL),
    ("if not done(t):\n    x = 1", ALL, {IDLE, FIN}),
    ("while True:\n    pass", set(), ALL),
    ("while not done(t):\n    pass\nx = 1", ALL, ALL),
    ("while maybe():\n    x = 1\n    t = send(x)\n    wait(t)", ALL, {IDLE, FIN}),
])
def test_wp(source, post, pre):
    assert wp(parse(source).body, post, M) == pre
