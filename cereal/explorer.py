"""Explorer: breadth-first search over all runs, which finds a shortest failing run.

A configuration is the rest of the program and a state. explore() returns a failing run, or None,
and the final states it has seen.
"""

from collections import deque
from typing import NamedTuple

from cereal.lang import If, While
from cereal.model import RuleError


class Failure(NamedTuple):
    rule: int
    why: str
    steps: list


def explore(block, start, model):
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
    stmt, later = rest[0], rest[1:]
    if isinstance(stmt, (If, While)):
        if isinstance(stmt, If):
            branch = {True: stmt.then + later, False: stmt.orelse + later}
        else:
            branch = {True: stmt.body + rest, False: later}
        values = model.values(stmt.cond, state)
        steps = [(stmt.line, (branch[value], state)) for value in (True, False) if value in values]
    else:
        steps = [(stmt.line, (later, next_action)) for next_action in model.action(stmt, state)]
    return steps + [(f"NIC {t}", (rest, next_step)) for t, next_step in model.nic_steps(state)]


def _path(parent, config):
    steps = []
    while parent[config]:
        before, label = parent[config]
        steps.append((label, config[1]))
        config = before
    return steps[::-1]
