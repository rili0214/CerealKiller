"""Tests for Table 3: every action, test and NIC step in every token status."""

import pytest

from cereal.lang import parse
from cereal.model import Model, RuleError

ONE = Model(parse("t = send(x)"))
TWO = Model(parse("t = send(x)\nu = send(y)"))


def act(m, line, *state):
    try:
        return m.action(parse(line).body[0], state)
    except RuleError as err:
        return f"rule {err.rule_num}"


@pytest.mark.parametrize(
    "line, idle, fly, fin",
    [
        ("t = send(x)", [("fly(x)",)], "rule 2", [("fly(x)",)]),
        ("wait(t)", [("idle",)], [], [("idle",)]),
        ("x = 1", [("idle",)], "rule 1", [("fin(x)",)]),
    ],
)
def test_actions(line, idle, fly, fin):
    assert act(ONE, line, "idle") == idle
    assert act(ONE, line, "fly(x)") == fly
    assert act(ONE, line, "fin(x)") == fin


@pytest.mark.parametrize(
    "status, done, nic",
    [
        ("idle", True, []),
        ("fly(x)", False, [("t", ("fin(x)",))]),
        ("fin(x)", True, []),
    ],
)
def test_done_and_nic(status, done, nic):
    cond = parse("while done(t):\n    pass").body[0].cond
    assert ONE.values(cond, (status,)) == {done}
    assert ONE.nic_steps((status,)) == nic


def test_two_tokens():
    assert act(TWO, "x = 1", "fly(y)", "fly(x)") == "rule 1"
    assert act(TWO, "x = 1", "fly(y)", "fin(x)") == [("fly(y)", "fin(x)")]
    assert act(TWO, "t = send(y)", "fly(x)", "idle") == "rule 2"
    assert act(TWO, "t = send(y)", "fin(x)", "fly(y)") == [("fly(y)", "fly(y)")]
    assert act(TWO, "wait(t)", "fin(x)", "fly(y)") == [("idle", "fly(y)")]
    assert TWO.nic_steps(("fly(x)", "fly(y)")) == [
        ("t", ("fin(x)", "fly(y)")),
        ("u", ("fly(x)", "fin(y)")),
    ]


@pytest.mark.parametrize(
    "text, values",
    [
        ("False", {False}),
        ("not done(t)", {True}),
        ("done(t) and done(u)", {False}),
        ("done(t) or done(u)", {True}),
        ("done(u) and maybe()", {True, False}),
        ("done(u) or maybe()", {True}),
        ("done(u) and maybe() and done(t)", {False}),
    ],
)
def test_conditions(text, values):
    cond = parse(f"while {text}:\n    pass").body[0].cond
    assert TWO.values(cond, ("fly(x)", "fin(y)")) == values


def test_states():
    assert ONE.states == {("idle",), ("fly(x)",), ("fin(x)",)}
    assert len(TWO.states) == (1 + 2 * 2) ** 2
    assert TWO.start == ("idle", "idle")
