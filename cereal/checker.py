"""Checker: weakest preconditions, computed backwards over sets of states.

wp(block, post, m) holds the states from which block cannot go wrong and every finished run ends
in post. pre_nic(good, m) holds the states from which the NIC can only reach states in good. A loop
takes the greatest fixpoint: it shrinks from all states until nothing changes.
"""

from cereal.lang import If, While
from cereal.model import RuleError


def wp(block, post, model):
    for stmt in reversed(block):
        if isinstance(stmt, If):
            post = _test(stmt.cond, wp(stmt.then, post, model), wp(stmt.orelse, post, model), model)
        elif isinstance(stmt, While):
            post = _loop(stmt, post, model)
        else:
            post = pre_nic(frozenset(state for state in model.states if _fine(stmt, state, post, model)), model)
    return post


def pre_nic(good, model):
    while True:
        kept = frozenset(state for state in good if all(next in good for _, next in model.nic_steps(state)))
        if kept == good:
            return good
        good = kept


def _fine(stmt, state, post, model):
    try:
        return all(next in post for next in model.action(stmt, state))
    except RuleError:
        return False


def _test(cond, if_true, if_false, model):
    after = {True: if_true, False: if_false}
    good = frozenset(state for state in model.states if all(state in after[val] for val in model.values(cond, state)))
    return pre_nic(good, model)


def _loop(stmt, post, model):


    inv, old = model.states, None
    while inv != old:
        old = inv
        inv = _test(stmt.cond, wp(stmt.body, old, model), post, model)
    return inv