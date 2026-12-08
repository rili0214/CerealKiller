"""Explorer: breadth-first search over all runs, which finds a shortest failing run.

A configuration is the rest of the program and a state. explore() returns a failing run,
or None, and the final states it has seen.

Uses a FIFO queue and parent links so the first error found is shortest and least in D2
order (program steps before NIC steps, True before False, NIC steps by token name).
"""

from collections import deque
from typing import NamedTuple

from cereal.lang import If, While
from cereal.model import RuleError


class Failure(NamedTuple):
    """A shortest failing run reconstructed from the first error edge found.

    Attributes:
        rule: The broken rule number.
        why: The error message.
        steps: Forward-ordered `(label, after_state)` pairs from start to failure,
            where `label` is a 1-based line number or `"NIC <token>"` and the final
            `after_state` is `None`.
    """
    rule: int
    why: str
    steps: list


def explore(block, start, model):
    """Breadth-first searches the configuration graph of `block` for a shortest failing run.

    A finished configuration `((), state)` has no successors (no NIC steps after the end)
    and adds `state` to `finals`.

    Args:
        block: A tuple of AST statements representing the program.
        start: The initial state.
        model: The model fixing the state space and one-step semantics.

    Returns:
        tuple[Failure | None, set]: A `(failure, finals)` pair where `failure` is the
            D2-least shortest `Failure` (or `None` if no run from `(block, start)` goes
            wrong) and `finals` is the set of discovered finished states (complete only
            when `failure` is `None`).
    """
    first = (block, start)
    parent = {first: None}
    queue = deque([first])
    finals = set()
    while queue:
        config = queue.popleft()
        rest, state = config
        if not rest:
            finals.add(state)
            continue
        try:
            steps = _steps(rest, state, model)
        except RuleError as err:
            path = _path(parent, config) + [(rest[0].line, None)]
            return Failure(err.rule_num, str(err), path), finals
        for label, after in steps:
            if after not in parent:
                parent[after] = (config, label)
                queue.append(after)
    return None, finals


def _steps(rest, state, model):
    """Returns all successor transitions from a non-empty continuation `rest` in state `state`.

    Emits program successors before NIC successors: `If` and `While` yield one successor
    per outcome in `model.values(stmt.cond, state)` => (`True` before `False`) with `state`
    unchanged; atomic actions step via `model.action(stmt, state)` => (a blocked `Wait` has
    no program successors); NIC steps follow in token name order with `rest` unchanged.

    Args:
        rest: A non-empty tuple of remaining AST statements.
        state: The current state.
        model: The model fixing the state space and one-step semantics.

    Returns:
        list[tuple[int | str, tuple]]: Successor `(label, next_config)` pairs in strictly
            increasing D2 order, where `label` is a 1-based line number or `"NIC <token>"`.

    Raises:
        RuleError: Raised by `model.action(stmt, state)` if an atomic action violates a rule.
    """
    stmt, later = rest[0], rest[1:]
    if isinstance(stmt, (If, While)):
        if isinstance(stmt, If):
            branch = {True: stmt.then + later, False: stmt.orelse + later}
        else:
            branch = {True: stmt.body + rest, False: later}
        values = model.values(stmt.cond, state)
        steps = [
            (stmt.line, (branch[value], state)) for value in (True, False) if value in values
        ]
    else:
        steps = [(stmt.line, (later, next_action)) for next_action in model.action(stmt, state)]
    return steps + [
        (f"NIC {token}", (rest, next_step)) for token, next_step in model.nic_steps(state)
    ]


def _path(parent, config):
    """Rebuild the path from the start configuration to `config` from the parent links.

    Args:
        parent: The breadth-first search parent map (`None` for the start configuration).
        config: A configuration key in `parent`.

    Returns:
        list[tuple[int | str, object]]: Forward-ordered `(label, after_state)` pairs
            leading to `config` (`[]` when `config` is the start configuration).
    """
    steps = []
    while parent[config]:
        before, label = parent[config]
        steps.append((label, config[1]))
        config = before
    return steps[::-1]
