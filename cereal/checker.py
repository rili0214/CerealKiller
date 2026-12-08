"""Checker: weakest preconditions, computed backwards over sets of states.

wp(block, post, model) holds the states from which block cannot go wrong and every finished run
ends in post. pre_nic(good, model) holds the states from which the NIC can only reach states in
good. A loop takes the greatest fixpoint: it shrinks from all states until nothing changes.

Strictly, wp is the weakest liberal precondition made strict about errors: runs that block
forever or never end are not errors, which is why loops take the greatest fixpoint.
"""

from cereal.lang import If, While
from cereal.model import RuleError


def wp(block, post, model):
    """Computes the weakest precondition of a statement block over the states of `model`.

    Walks `block` backwards by structural recursion, one case per construct (`If`, `While`,
    and atomic actions).

    Args:
        block: A tuple of AST statements to analyze.
        post: A frozenset of target postcondition states.
        model: The model fixing the state space and one-step semantics.

    Returns:
        frozenset: The set of states from which `block` cannot go wrong and every finished
            run ends in `post`.
    """
    for stmt in reversed(block):
        if isinstance(stmt, If):
            post = _test(stmt.cond, wp(stmt.then, post, model), wp(stmt.orelse, post, model), model)
        elif isinstance(stmt, While):
            post = _loop(stmt, post, model)
        else:
            post = pre_nic(
                frozenset(state for state in model.states if _fine(stmt, state, post, model)),
                model,
            )
    return post


def pre_nic(good, model):
    """Computes the largest subset of `good` closed under asynchronous NIC steps.

    Represents the `N*` operator before every action and condition test.

    Args:
        good: A frozenset of acceptable states.
        model: The model fixing the state space and one-step semantics.

    Returns:
        frozenset: The greatest subset of `good` from which the NIC can only reach states
            within `good`.
    """
    while True:
        kept = frozenset(
            state
            for state in good
            if all(next_state in good for _, next_state in model.nic_steps(state))
        )
        if kept == good:
            return good
        good = kept


def _fine(stmt, state, post, model):
    """Checks whether an atomic statement executes safely into `post` from state `state`.

    Args:
        stmt: An atomic AST statement.
        state: A single state from `model.states`.
        post: A frozenset of target postcondition states.
        model: The model fixing the state space and one-step semantics.

    Returns:
        bool: `True` if executing `stmt` in `state` does not raise `RuleError` and every
            successor state is in `post`; `False` otherwise.
    """
    try:
        return all(next_state in post for next_state in model.action(stmt, state))
    except RuleError:
        return False


def _test(cond, if_true, if_false, model):
    """Computes the weakest precondition for branching on a condition `cond`.

    Selects states where every possible evaluation outcome of `cond` routes to the
    corresponding branch precondition (`if_true` or `if_false`), then closes under `pre_nic`.

    Args:
        cond: The condition AST node being tested.
        if_true: A frozenset of weakest precondition states for the true branch.
        if_false: A frozenset of weakest precondition states for the false branch.
        model: The model fixing the state space and one-step semantics.

    Returns:
        frozenset: The NIC-closed weakest precondition before evaluating `cond`.
    """
    after = {True: if_true, False: if_false}
    good = frozenset(
        state
        for state in model.states
        if all(state in after[val] for val in model.values(cond, state))
    )
    return pre_nic(good, model)


def _loop(stmt, post, model):
    """Computes the greatest fixpoint weakest precondition for a `While` loop.

    Starts from all states and shrinks iteratively until nothing changes,
    so runs that block forever or never terminate are not treated as errors.

    Args:
        stmt: The `While` AST node being tested.
        post: A frozenset of weakest precondition states holding after loop exit.
        model: The model fixing the state space and one-step semantics.

    Returns:
        frozenset: The greatest fixpoint loop invariant state set before `stmt`.
    """
    invariant, previous = model.states, None
    while invariant != previous:
        previous = invariant
        invariant = _test(stmt.cond, wp(stmt.body, previous, model), post, model)
    return invariant
