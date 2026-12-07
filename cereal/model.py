"""Table 3 of the proposal: states, actions, tests and NIC steps, shared by both tools.

A state has one status per token: "idle", "fly(x)" or "fin(x)". An action gives its next states,
none if it blocks, or raises RuleError.
"""

from itertools import product

from cereal.lang import Send, Write


class RuleError(Exception):
    def __init__(self, rule_num, why):
        super().__init__(why)
        self.rule_num = rule_num


class Model:
    def __init__(self, prog):
        statuses = ["idle"] + [f"{kind}({x})" for kind in ("fly", "fin") for x in prog.buffers]
        self.tokens = prog.tokens
        self.states = frozenset(product(statuses, repeat=len(self.tokens)))
        self.start = ("idle",) * len(self.tokens)

    def update(self, s, token, status):
        return tuple(status if t == token else old for t, old in zip(self.tokens, s))

    def nic_steps(self, s):
        return [
            (t, self.update(s, t, "fin" + status[3:]))
            for t, status in zip(self.tokens, s)
            if status.startswith("fly")
        ]

    def action(self, stmt, s):
        if isinstance(stmt, Write):
            for t, status in zip(self.tokens, s):
                if status == f"fly({stmt.buf})":
                    raise RuleError(1, f"{stmt.buf} is written while {t}={status}")
            return [s]
        status = s[self.tokens.index(stmt.token)]
        flying = status.startswith("fly")
        if isinstance(stmt, Send):
            if flying:
                raise RuleError(2, f"{stmt.token} is reused while {stmt.token}={status}")
            return [self.update(s, stmt.token, f"fly({stmt.buf})")]
        return [] if flying else [self.update(s, stmt.token, "idle")]

    def values(self, cond, s):
        if cond.op == "const":
            return {cond.args[0]}
        if cond.op == "maybe":
            return {True, False}
        if cond.op == "done":
            return {not s[self.tokens.index(cond.args[0])].startswith("fly")}
        parts = [self.values(c, s) for c in cond.args]
        if cond.op == "not":
            return {not v for v in parts[0]}
        combine = all if cond.op == "and" else any
        return {combine(choice) for choice in product(*parts)}
