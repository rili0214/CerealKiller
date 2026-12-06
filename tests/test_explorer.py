"""Tests for the explorer: a shortest failing run and the final states of safe programs."""

import pytest

from cereal.explorer import explore
from cereal.lang import parse
from cereal.model import Model


def search(source):
    prog = parse(source)
    m = Model(prog)
    return explore(prog.body, m.start, m)


def test_failing_run():
    failure, _ = search("t = send(x)\nu = send(x)\nwait(t)\nx = 1")
    assert failure == (1, "x is written while u=fly(x)", [
        (1, ("fly(x)", "idle")),
        (2, ("fly(x)", "fly(x)")),
        ("NIC t", ("fin(x)", "fly(x)")),
        (3, ("idle", "fly(x)")),
        (4, None),
    ])


@pytest.mark.parametrize("source, finals", [
    ("t = send(x)", {("fly(x)",)}),
    ("t = send(x)\nif done(t):\n    x = 1", {("fly(x)",), ("fin(x)",)}),
    ("t = send(x)\nwhile not done(t):\n    pass\nx = 1", {("fin(x)",)}),
    ("t = send(x)\nwhile True:\n    pass\nx = 1", set()),
])
def test_safe(source, finals):
    assert search(source) == (None, finals)
