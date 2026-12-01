"""model.py -- the one-step semantics shared by checker.py and explorer.py (Figure 1).

Role:
    Second stage of Figure 1 ("states, NIC, tests"). This module is the ONLY
    place where Table 3 of the proposal lives. It defines the state space,
    the effect of one action on one state, the values a test can take in one
    state, and one NIC step. Both tools are built from exactly these
    functions; that shared one-step relation is what Result 2 relies on.

    model.py reads only the token and buffer names of a Program. It knows
    nothing about continuations, runs, wp, fixpoints or BFS.

    A bug here fools BOTH tools at once, and compare.py cannot see it.
    Therefore tests/test_model.py checks every cell of Table 3, and it is
    written by someone other than this module's author.

Depends on:
    cereal.lang (AST node types only); Python standard library.

Must not import:
    cereal.checker, cereal.explorer, cereal.cli, cereal.compare.

Public API:
    - Status constants IDLE, FLY, FIN; IDLE_STATUS; fly(buf), fin(buf).
    - RULE_WRITE_IN_FLIGHT (rule 1), RULE_TOKEN_IN_FLIGHT (rule 2).
    - Universe: token/buffer names; sigma0(), all_states(), state_count(),
      index(), fmt_status(), fmt_state().
    - Outcome = Ok | Blocked | Err: the result of one action.
    - action_step(u, a, s) -> Outcome: Table 3 rows send / wait / write.
    - test_values(u, c, s) -> frozenset[bool]: Table 3 row done(t), plus
      maybe/not/and/or.
    - nic_steps(u, s) -> tuple[(token, state), ...]: Table 3 row "NIC step".
    - nic_closure(u, s) -> frozenset[State]: states the NIC can reach (used
      only by the checker's pre_N).

Spec:
    docs/semantics.md section 4 (states) and section 5 (generalized Table 3);
    decisions D2 (token order), D7 (blocked wait), D8 (several tokens and
    buffers), D11 (B holds every buffer name).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import FrozenSet, Optional, Tuple, Union

from cereal.lang import (  # noqa: F401  (node classes are needed by the isinstance dispatch)
    Action,
    And,
    Cond,
    Const,
    Done,
    Maybe,
    Not,
    Or,
    Program,
    Send,
    Wait,
    Write,
)

__all__ = [
    "IDLE",
    "FLY",
    "FIN",
    "IDLE_STATUS",
    "RULE_WRITE_IN_FLIGHT",
    "RULE_TOKEN_IN_FLIGHT",
    "Status",
    "State",
    "fly",
    "fin",
    "Universe",
    "Ok",
    "Blocked",
    "Err",
    "Outcome",
    "action_step",
    "test_values",
    "nic_steps",
    "nic_closure",
]

# ---------------------------------------------------------------------------
# Statuses and states
# ---------------------------------------------------------------------------

#: Kind of a token status: no send.
IDLE = "idle"
#: Kind of a token status: a send of the buffer is in flight (it may still be read).
FLY = "fly"
#: Kind of a token status: the NIC is done with the buffer; nobody has waited yet.
FIN = "fin"

#: A token status: (kind, buffer). The buffer is None exactly when kind == IDLE.
#: Examples: ("idle", None), ("fly", "x"), ("fin", "x").
Status = Tuple[str, Optional[str]]

#: The status of an idle token.
IDLE_STATUS: Status = (IDLE, None)

#: A state: one Status per token, in Universe.tokens order. A state with no
#: tokens is the empty tuple (the only state when |T| = 0).
State = Tuple[Status, ...]

#: Rule numbers as printed in "UNSAFE (rule N)".
RULE_WRITE_IN_FLIGHT = 1  # rule 1: never write a buffer while a send of it may be in flight
RULE_TOKEN_IN_FLIGHT = 2  # rule 2: never reuse a token whose send may be in flight


def fly(buf: str) -> Status:
    """Return the status fly(buf).

    Description:
        Constructor for the status "a send of buffer buf is in flight".

    Input:
        buf (str): a buffer name.

    Output:
        Status: (FLY, buf).

    Requires:
        buf is a buffer name of the universe the status will be used in.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Spec:
        docs/semantics.md section 4.
    """
    # How to implement:
    #   1. return (FLY, buf)
    raise NotImplementedError("TODO(BK): model.fly")


def fin(buf: str) -> Status:
    """Return the status fin(buf).

    Description:
        Constructor for the status "the NIC is done with buf, the program
        has not waited yet".

    Input:
        buf (str): a buffer name.

    Output:
        Status: (FIN, buf).

    Requires:
        buf is a buffer name of the universe the status will be used in.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Spec:
        docs/semantics.md section 4.
    """
    # How to implement:
    #   1. return (FIN, buf)
    raise NotImplementedError("TODO(BK): model.fin")


# ---------------------------------------------------------------------------
# The universe of one program
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Universe:
    """The token and buffer names of one program, and its state space S.

    Description:
        Fixes the order of tokens inside a State and enumerates S. Both tools
        must receive the SAME Universe object for a program (cli.analyze and
        compare build it once and pass it to both).

    Attributes:
        tokens (tuple[str, ...]): token names, sorted by name (decision D2:
            NIC steps are ordered by token name, not by first appearance).
        buffers (tuple[str, ...]): buffer names, sorted by name; every buffer
            of the program counts, even if it is never sent (D11).

    Representation invariant:
        tokens and buffers are each sorted and duplicate-free, and they are
        disjoint.

    Abstraction function:
        Universe(T, B) represents the set
        S = {s | s[i] in {idle} U {fly(b), fin(b) | b in B} for i < |T|},
        so |S| = (1 + 2|B|) ** |T| (proposal Result 3).

    Mutability:
        Immutable (frozen dataclass) and hashable, so it can key caches.
        Derived lookup tables may be cached with functools.cached_property
        (allowed on frozen dataclasses without slots).
    """

    tokens: Tuple[str, ...]
    buffers: Tuple[str, ...]

    @classmethod
    def of(cls, p: Program) -> Universe:
        """Build the universe of a parsed program.

        Description:
            Take the (already sorted) token and buffer names of p.

        Input:
            p (Program): a parsed program.

        Output:
            Universe: Universe(p.tokens, p.buffers).

        Requires:
            p satisfies Program's representation invariant.

        Modifies:
            Nothing.

        Effects:
            None (pure).

        Raises:
            None.

        Spec:
            docs/semantics.md section 4.
        """
        # How to implement:
        #   1. return cls(p.tokens, p.buffers)
        # Pitfalls:
        #   - Do not re-sort or re-order here; lang.parse already sorted.
        raise NotImplementedError("TODO(BK): model.Universe.of")

    def index(self, token: str) -> int:
        """Return the position of a token inside a State.

        Description:
            Map a token name to its index in self.tokens.

        Input:
            token (str): a token name.

        Output:
            int: i such that self.tokens[i] == token.

        Requires:
            token in self.tokens.

        Modifies:
            Nothing (a cached lookup table may be created on first use).

        Effects:
            None observable.

        Raises:
            KeyError: if token is not a token of this universe.

        Spec:
            docs/semantics.md section 4.
        """
        # How to implement:
        #   1. Build once a dict {name: i for i, name in enumerate(self.tokens)},
        #      e.g. as a functools.cached_property, and look the token up.
        # Pitfalls:
        #   - self.tokens.index(token) is O(|T|); fine for 1-2 tokens, but a
        #     dict keeps the explorer fast in compare.py.
        raise NotImplementedError("TODO(BK): model.Universe.index")

    def sigma0(self) -> State:
        """Return the initial state s0, in which every token is idle.

        Description:
            The start state of every run checked by the CLI.

        Input:
            None.

        Output:
            State: (IDLE_STATUS,) * len(self.tokens).

        Requires:
            None.

        Modifies:
            Nothing.

        Effects:
            None (pure).

        Raises:
            None.

        Spec:
            docs/semantics.md section 4; proposal Section 3 ("sigma0").
        """
        # How to implement:
        #   1. return (IDLE_STATUS,) * len(self.tokens)
        raise NotImplementedError("TODO(BK): model.Universe.sigma0")

    def all_states(self) -> Tuple[State, ...]:
        """Enumerate the state space S in a fixed, reproducible order.

        Description:
            Every assignment of a status (idle, fly(b) or fin(b) for each
            buffer b) to every token.

        Input:
            None.

        Output:
            tuple[State, ...]: all (1 + 2|B|) ** |T| states, without
            duplicates, in itertools.product order over the per-token status
            list [IDLE_STATUS, fly(b1), ..., fly(bk), fin(b1), ..., fin(bk)].

        Requires:
            None.

        Modifies:
            Nothing.

        Effects:
            None (pure). With no tokens the result is ((),), one empty state.

        Raises:
            None.

        Spec:
            docs/semantics.md section 4; proposal Result 3.
        """
        # How to implement:
        #   1. statuses = [IDLE_STATUS] + [fly(b) for b in buffers] + [fin(b) for b in buffers].
        #   2. return tuple(itertools.product(statuses, repeat=len(self.tokens))).
        # Pitfalls:
        #   - Return a tuple, never a set: outputs that depend on set iteration
        #     order change between processes (string hashing is randomized).
        raise NotImplementedError("TODO(BK): model.Universe.all_states")

    def state_count(self) -> int:
        """Return |S| by the formula of Result 3.

        Description:
            (1 + 2|B|) ** |T|; tests compare it with len(all_states()).

        Input:
            None.

        Output:
            int: the number of states.

        Requires:
            None.

        Modifies:
            Nothing.

        Effects:
            None (pure).

        Raises:
            None.

        Spec:
            proposal Result 3; docs/semantics.md section 8.
        """
        # How to implement:
        #   1. return (1 + 2 * len(self.buffers)) ** len(self.tokens)
        raise NotImplementedError("TODO(BK): model.Universe.state_count")

    def fmt_status(self, st: Status) -> str:
        """Format one status as ASCII text.

        Description:
            "idle", "fly(x)" or "fin(x)".

        Input:
            st (Status): a status of this universe.

        Output:
            str: the text.

        Requires:
            st is a valid status of this universe.

        Modifies:
            Nothing.

        Effects:
            None (pure).

        Raises:
            None.

        Spec:
            docs/semantics.md section 10 (trace format).
        """
        # How to implement:
        #   1. kind, buf = st; return "idle" if kind == IDLE else f"{kind}({buf})".
        raise NotImplementedError("TODO(BK): model.Universe.fmt_status")

    def fmt_state(self, s: State) -> str:
        """Format a state as ASCII text, one "token=status" per token.

        Description:
            Used by --trace and in error messages, e.g. "t=fly(x) u=idle".

        Input:
            s (State): a state of this universe.

        Output:
            str: "t=fly(x) u=idle"; "(no tokens)" when there are no tokens.

        Requires:
            len(s) == len(self.tokens).

        Modifies:
            Nothing.

        Effects:
            None (pure).

        Raises:
            None.

        Spec:
            docs/semantics.md section 10 (trace format).
        """
        # How to implement:
        #   1. Join f"{t}={self.fmt_status(st)}" for t, st in zip(tokens, s)
        #      with single spaces.
        #   2. Return "(no tokens)" when the universe has no tokens.
        raise NotImplementedError("TODO(BK): model.Universe.fmt_state")


# ---------------------------------------------------------------------------
# Outcome of one action
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Ok:
    """The action finished normally and produced a new state.

    Description:
        Result of action_step when the action neither breaks a rule nor
        blocks.

    Attributes:
        state (State): the state after the action.

    Representation invariant:
        state belongs to the universe of the action.

    Abstraction function:
        Ok(s2) represents the pair (s, s2) in ok(a).

    Mutability:
        Immutable (frozen dataclass).
    """

    state: State


@dataclass(frozen=True)
class Blocked:
    """The action cannot run in this state (only wait(t) with t in flight).

    Description:
        Not an error: a blocked wait has no program step, but the NIC can
        still finish the send, after which the wait can run (decision D7).

    Attributes:
        None.

    Representation invariant:
        None.

    Abstraction function:
        Blocked() represents "no pair (s, _) in ok(a) or er(a)".

    Mutability:
        Immutable (frozen dataclass).
    """


@dataclass(frozen=True)
class Err:
    """The action breaks rule 1 or rule 2 in this state.

    Description:
        Result of action_step when the action goes wrong.

    Attributes:
        rule (int): RULE_WRITE_IN_FLIGHT (1) or RULE_TOKEN_IN_FLIGHT (2).
        token (str): the flying token responsible. For rule 1, the first
            token in Universe order whose status is fly(x). For rule 2, the
            sending token itself.
        reason (str): ASCII explanation for --trace, e.g.
            "x is written while u=fly(x)".

    Representation invariant:
        rule in {1, 2}; token is a token of the universe.

    Abstraction function:
        Err(r, t, _) represents a pair in er(a) that breaks rule r because
        of token t.

    Mutability:
        Immutable (frozen dataclass).
    """

    rule: int
    token: str
    reason: str


#: The result of action_step.
Outcome = Union[Ok, Blocked, Err]


# ---------------------------------------------------------------------------
# The one-step relation (Table 3, generalized to several tokens and buffers)
# ---------------------------------------------------------------------------


def action_step(u: Universe, a: Action, s: State) -> Outcome:
    """Run one action in one state (Table 3, rows t = send(x), wait(t), x = e).

    Description:
        The generalized Table 3 (decision D8):
          * t = send(x): Err(rule 2) if t is fly(_) of ANY buffer; otherwise
            (t idle or fin(_)) t becomes fly(x).
          * wait(t): Blocked if t is fly(_); fin(_) becomes idle; idle stays
            idle (no change).
          * x = e: Err(rule 1) if SOME token is fly(x); otherwise no change.
            Statuses of other buffers (fly(y), fin(x)) do not matter.
        Actions are deterministic; nondeterminism comes only from NIC steps
        and from tests.

    Input:
        u (Universe): the universe of the program.
        a (Action): a Write, Send or Wait node.
        s (State): the current state.

    Output:
        Outcome: Ok(new_state), Blocked() or Err(rule, token, reason).

    Requires:
        s belongs to u (len(s) == len(u.tokens), statuses use u.buffers);
        the names in a belong to u.

    Modifies:
        Nothing.

    Effects:
        None (pure). The NIC does not act inside this function; NIC steps
        before the action are the callers' business (pre_N in the checker,
        NIC successors in the explorer).

    Raises:
        TypeError: if a is not a Write, Send or Wait.

    Example:
        With u = Universe(("t",), ("x",)):
        action_step(u, Write(2, "x"), (fly("x"),)) == Err(1, "t", ...)
        action_step(u, Wait(3, "t"), (fin("x"),)) == Ok((IDLE_STATUS,))

    Spec:
        proposal Table 3; docs/semantics.md section 5; decisions D7, D8.
    """
    # How to implement:
    #   1. Send: i = u.index(a.token); kind = s[i][0].
    #        kind == FLY -> Err(RULE_TOKEN_IN_FLIGHT, a.token,
    #                          f"{a.token} is reused while {a.token}={u.fmt_status(s[i])}")
    #        else        -> Ok(s[:i] + (fly(a.buf),) + s[i+1:])
    #   2. Wait: i = u.index(a.token); kind = s[i][0].
    #        FLY -> Blocked();  FIN -> Ok(s with s[i] = IDLE_STATUS);  IDLE -> Ok(s)
    #   3. Write: scan tokens in Universe order; the first i with
    #      s[i] == (FLY, a.buf) -> Err(RULE_WRITE_IN_FLIGHT, u.tokens[i],
    #      f"{a.buf} is written while {u.tokens[i]}={u.fmt_status(s[i])}");
    #      if none -> Ok(s).
    #   4. Anything else -> raise TypeError.
    # Pitfalls:
    #   - Rule 2 fires for fly of ANY buffer (example R: t = send(y) while
    #     t is fly(x)), not only of the buffer being sent.
    #   - Rule 1 is about ANY token flying with x (example W: u, not t).
    #   - A send from fin(y) is allowed and gives fly(x) (example
    #     poll_then_reuse); a completion that nobody waited for is dropped.
    raise NotImplementedError("TODO(BK): model.action_step")


def test_values(u: Universe, c: Cond, s: State) -> FrozenSet[bool]:
    """Return the set of booleans a condition can take in one state.

    Description:
        The whole condition is evaluated atomically in the single state s
        (decision D4):
          * Const(v) -> {v}
          * Done(t)  -> {False} if t is fly(_), else {True}   (Table 3, row done(t))
          * Maybe    -> {True, False}
          * Not(b)   -> {not v | v in vals(b)}
          * And/Or   -> {l and r | l in vals(left), r in vals(right)}, resp. or.
        Each Maybe occurrence is independent. The result is never empty.

    Input:
        u (Universe): the universe of the program.
        c (Cond): the condition.
        s (State): the state in which the test is evaluated.

    Output:
        frozenset[bool]: {True}, {False} or {True, False}.

    Requires:
        s belongs to u; c tests each token at most once (guaranteed by
        lang.parse).

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        TypeError: if c is not a Cond node.

    Example:
        With t fly(x) and u fin(y):
        test_values(u, Or(Done("t"), Done("u")), s) == frozenset({True}).

    Spec:
        proposal Table 3 (row done(t)) and Section 3 (conditions);
        docs/semantics.md sections 5 and 6; decision D4.
    """
    # How to implement:
    #   1. Recurse on c with isinstance as described above, using u.index
    #      for Done.
    #   2. Build results with frozenset comprehensions.
    # Pitfalls:
    #   - done(t) is TRUE when t is idle (a send that never started is
    #     "done"); test example done_idle pins this cell.
    #   - Never evaluate sub-conditions in different states: atomicity is
    #     part of the semantics (see docs/semantics.md section 6 for why it
    #     is exact for errors but not for final states).
    raise NotImplementedError("TODO(BK): model.test_values")


# The name starts with "test", so pytest would collect this function as a test
# in any test module that imports it by name; tell pytest it is not a test.
test_values.__test__ = False  # type: ignore[attr-defined]


def nic_steps(u: Universe, s: State) -> Tuple[Tuple[str, State], ...]:
    """Return every state reachable by ONE NIC step, labelled by token.

    Description:
        One NIC step finishes one send in flight: some token's fly(x)
        becomes fin(x) (Table 3, row "NIC step"). Idle and fin tokens have
        no NIC step.

    Input:
        u (Universe): the universe of the program.
        s (State): the current state.

    Output:
        tuple[tuple[str, State], ...]: one pair (token, successor) per token
        whose status is fly(_), in Universe token order (sorted by name,
        decision D2). Empty when no token is in flight.

    Requires:
        s belongs to u.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Example:
        With tokens (t, u) and s = (fly("x"), fly("y")):
        nic_steps(u, s) == (("t", (fin("x"), fly("y"))), ("u", (fly("x"), fin("y")))).

    Spec:
        proposal Table 3 (row "NIC step"); docs/semantics.md sections 5
        and 9; decision D2.
    """
    # How to implement:
    #   1. For i, (kind, buf) in enumerate(s): if kind == FLY, yield
    #      (u.tokens[i], s[:i] + (fin(buf),) + s[i+1:]).
    #   2. Return the results as a tuple, in index order.
    # Pitfalls:
    #   - The order of this tuple IS the tie-break among NIC steps in the
    #     explorer (decision D2); do not build it from a set or dict of
    #     unspecified order.
    raise NotImplementedError("TODO(BK): model.nic_steps")


def nic_closure(u: Universe, s: State) -> FrozenSet[State]:
    """Return every state the NIC can reach from s in zero or more steps.

    Description:
        The reflexive-transitive closure of nic_steps. Since NIC steps only
        turn fly into fin, the closure has exactly 2 ** k states, where k is
        the number of tokens in flight in s. Only the checker uses this
        function (for pre_N); the explorer takes NIC steps one at a time.

    Input:
        u (Universe): the universe of the program.
        s (State): the start state.

    Output:
        frozenset[State]: the closure, including s itself.

    Requires:
        s belongs to u.

    Modifies:
        Nothing observable (results may be memoized, e.g. with
        functools.lru_cache keyed by (u, s)).

    Effects:
        None observable.

    Raises:
        None.

    Example:
        nic_closure(u, (fly("x"),)) == frozenset({(fly("x"),), (fin("x"),)}).

    Spec:
        proposal Section 3 ("every state the NIC can reach"); docs/semantics.md
        section 8 (pre_N).
    """
    # How to implement:
    #   1. Worklist search: seen = {s}; todo = [s]; while todo: pop a state
    #      and push every successor from nic_steps(u, state) not yet seen.
    #   2. Return frozenset(seen).
    #   3. Optional: memoize with functools.lru_cache(maxsize=None) on a
    #      private helper taking (u, s); both are hashable.
    # Pitfalls:
    #   - Derive the closure from nic_steps, not from a separate formula, so
    #     that a bug cannot hide in two different encodings of the NIC.
    #   - A "one NIC step" closure is a classic bug: it is almost invisible
    #     to random testing; example extra/double_nic catches it.
    raise NotImplementedError("TODO(BK): model.nic_closure")
