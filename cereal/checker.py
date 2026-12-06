"""Checker: weakest preconditions, computed backwards over sets of states.

wp(block, post, m) holds the states from which block cannot go wrong and every finished run ends
in post. pre_nic(good, m) holds the states from which the NIC can only reach states in good. A loop
takes the greatest fixpoint: it shrinks from all states until nothing changes.
"""

from cereal.lang import If, While
from cereal.model import RuleError


def wp(block, post, m):
    for stmt in reversed(block):
        if isinstance(stmt, If):
            post = _test(stmt.cond, wp(stmt.then, post, m), wp(stmt.orelse, post, m), m)
        elif isinstance(stmt, While):
            post = _loop(stmt, post, m)
        else:
            post = pre_nic(frozenset(s for s in m.states if _fine(stmt, s, post, m)), m)
    return post


def pre_nic(good, m):
    while True:
        kept = frozenset(s for s in good if all(n in good for _, n in m.nic_steps(s)))
        if kept == good:
            return good
        good = kept


def _fine(stmt, s, post, m):
    try:
        return all(n in post for n in m.action(stmt, s))
    except RuleError:
        return False


def _test(cond, if_true, if_false, m):
    after = {True: if_true, False: if_false}
    good = frozenset(s for s in m.states if all(s in after[v] for v in m.values(cond, s)))
    return pre_nic(good, m)


def _loop(stmt, post, m):
    inv, old = m.states, None
    while inv != old:
        old = inv
        inv = _test(stmt.cond, wp(stmt.body, old, m), post, m)
    return inv
