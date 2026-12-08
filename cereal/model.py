"""Table 3 of the proposal: states, actions, tests and NIC steps, shared by both tools.

A state has one status per token: "idle", "fly(x)" or "fin(x)". An action gives its next states,
none if it blocks, or raises RuleError.
"""

from itertools import product

from cereal.lang import Send, Write


class RuleError(Exception):
    """Raised when one of two safety rules is violated.

    Rule 1: Never write a buffer while a send of it may still be in flight.

    Rule 2: Never start a send with a token whose previous send may still be in flight,
    since that send could then no longer be waited for.

    Attributes:
        rule: The number of the rule that was broken (1 or 2).
    """

    def __init__(self, rule_num, why):
        """Initializes the exception.

        Args:
            rule_num: The number of the broken rule, 1 or 2.
            why: An explanation for the violation, e.g. "t0 is reused while t0=fly(x0)".
        """
        super().__init__(why)
        self.rule_num = rule_num


class Model:
    """The states and transitions of a program.

    A state is a tuple of statuses, one per token.

    A status is "idle", "fly(x)" or "fin(x)" for some buffer x.

    Attributes:
        tokens: Every token name, sorted alphabetically.
        states: Every possible state.
        start: The initial state, with all tokens idle.
    """

    def __init__(self, prog):
        """Builds every possible state from the program's tokens and buffers.

        Args:
            prog: A parsed Program.
        """
        statuses = ["idle"] + [f"{kind}({x})" for kind in ("fly", "fin") for x in prog.buffers]
        self.tokens = prog.tokens
        self.states = frozenset(product(statuses, repeat=len(self.tokens)))
        self.start = ("idle",) * len(self.tokens)

    def update(self, state, token, new_status):
        """Returns a copy of a state with one token's status changed.

        Args:
            state: The original state.
            token: The token whose status will be changed.
            new_status: The token's new status.

        Returns:
            tuple: New state with the token's new status. `s` itself is not changed.
        """
        return tuple(new_status if t == token else old for t, old in zip(self.tokens, state))

    def nic_steps(self, state):
        """Lists the states the NIC can reach from s in one step.

        Args:
            state: The current state.

        Returns:
            list: One (token, new state) pair for each token in flight.
                Empty if no send is in flight.
        """
        return [
            (token, self.update(state, token, "fin" + status[3:]))
            for token, status in zip(self.tokens, state)
            if status.startswith("fly")
        ]

    def action(self, stmt, state):
        """Returns the states that can be reached from s by executing stmt.

        Write leaves the state unchanged.
        Send changes the token's status to fly(x); a token already in flight breaks rule 2.
        Wait changes the token's status to idle. Blocks while token is in flight.

        Args:
            stmt: A Write, Send, or Wait statement.
            state: The current state.

        Returns:
            list: The states after the action: one state, or an empty list
            if the action blocks (a wait while flying).

        Raises:
            RuleError: Rule 1 if a Write hits a buffer that some token is still
                sending. Rule 2 if a Send uses a token that is still in flight.
        """
        if isinstance(stmt, Write):
            for t, status in zip(self.tokens, state):
                if status == f"fly({stmt.buf})":
                    raise RuleError(1, f"{stmt.buf} is written while {t}={status}")
            return [state]
        status = state[self.tokens.index(stmt.token)]
        flying = status.startswith("fly")
        if isinstance(stmt, Send):
            if flying:
                raise RuleError(2, f"{stmt.token} is reused while {stmt.token}={status}")
            return [self.update(state, stmt.token, f"fly({stmt.buf})")]
        return [] if flying else [self.update(state, stmt.token, "idle")]

    def values(self, condition, state):
        """Returns every value a condition can take in state s.

        Args:
            cond: The Cond to evaluate.
            s: The state in which to evaluate the condition.

        Returns:
            set: Every value the condition can take in state s: `{True}`, `{False}`,
            or `{True, False}`.
        """
        if condition.op == "const":
            return {condition.args[0]}
        if condition.op == "maybe":
            return {True, False}
        if condition.op == "done":
            return {not state[self.tokens.index(condition.args[0])].startswith("fly")}
        parts = [self.values(arg, state) for arg in condition.args]
        if condition.op == "not":
            return {not value for value in parts[0]}
        combine = all if condition.op == "and" else any
        return {combine(choice) for choice in product(*parts)}
