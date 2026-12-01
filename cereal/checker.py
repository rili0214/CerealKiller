"""checker.py -- backwards, compositional weakest preconditions (Figure 1).

Role:
    One of the two tools of Figure 1 (proposal "Checker"). It computes
    wp(P, Q), the set of states from which P cannot go wrong and every
    finished run ends in Q, by structural recursion on the AST with the four
    rules of the proposal (sequence, action, if, while), and decides SAFE as
    s0 in wp(P, S). The NIC may take any number of steps before every action
    and every test (N* in KAT terms); that is the operator pre_n.

    checker.py only answers yes or no (plus statistics): the printed run
    always comes from explorer.py. It knows nothing about runs,
    configurations or BFS, and it never imports the explorer: the two tools
    share only model.py, so that compare.py can test one against the other
    (Result 2).

    Strictly, the wp computed here is the weakest LIBERAL precondition made
    strict about errors: runs that block forever or never end are not
    errors. That is why the loop rule takes the GREATEST fixpoint
    (docs/semantics.md sections 8 and 13).

Depends on:
    cereal.lang (AST node types), cereal.model (Universe, State,
    action_step, test_values, nic_closure, Ok, Blocked, Err); Python
    standard library (dataclasses, typing).

Must not import:
    cereal.explorer, cereal.cli, cereal.compare. checker.py is layer L2 of
    the import graph in docs/architecture.md section 3; tests/test_style.py
    enforces this.

Public API:
    - StateSet: a frozenset of states (every pre- and postcondition).
    - InvariantViolation: a bound of Result 3 failed at run time (a bug).
    - CheckerStats: fixpoint rounds per loop and the number of wp calls.
    - Checker(u): pre_n(a), wp(node, q), wp_seq(k, q) over the states of u.
    - wp(p, q=None, u=None) -> StateSet: wp(p.body, q); q defaults to S.
    - is_safe(p, u=None) -> bool: s0 in wp(p.body, S).
    - annotate(p, u=None) -> list[(line, StateSet)]: the wp before each
      program point (P2: --wp and the report).

Spec:
    docs/semantics.md sections 6 (NIC points and atomic conditions), 7 (KAT
    encoding, SAFE) and 8 (weakest preconditions and bounds); decisions D4
    (NIC points), D5 (pass is skip), D6 (missing else, elif), D7 (a blocked
    wait is vacuously fine); proposal "Checker", Results 1 and 3.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import FrozenSet, List, Optional, Tuple, Union

from cereal.lang import (  # noqa: F401  (node classes are needed by the isinstance dispatch)
    Action,
    Block,
    Cond,
    If,
    Program,
    Send,
    Stmt,
    Wait,
    While,
    Write,
)
from cereal.model import (  # noqa: F401  (the shared one-step semantics used by the wp rules)
    Blocked,
    Err,
    Ok,
    State,
    Universe,
    action_step,
    nic_closure,
    test_values,
)

__all__ = [
    "StateSet",
    "InvariantViolation",
    "CheckerStats",
    "Checker",
    "wp",
    "is_safe",
    "annotate",
]

#: A set of states: the type of every precondition and postcondition. Always
#: a frozenset (comparable with == and <=, and hashable, so it can key the
#: optional (node, q) memo), never a mutable set.
StateSet = FrozenSet[State]


# ---------------------------------------------------------------------------
# Errors and statistics
# ---------------------------------------------------------------------------


class InvariantViolation(RuntimeError):
    """A bound of Result 3 (or the monotonicity it relies on) failed at run time.

    Description:
        Raised by Checker._wp_while when a fixpoint iteration breaks the
        argument of Result 3: an iterate that is not a subset of the previous
        one, or more than |S| + 1 rounds. It always signals a bug in the
        checker or in model.py, never a property of the input program. The
        CLI reports it as "INTERNAL ERROR: <message>" with exit code 3
        (decisions D12, D13). It replaces assert statements, which python -O
        removes.

    Attributes:
        args[0] (str): an ASCII message naming the loop line and the broken
            bound, e.g. "line 3: more than |S| + 1 = 4 rounds".

    Representation invariant:
        args[0] is a non-empty ASCII string that starts with "line N: ".

    Abstraction function:
        InvariantViolation(m) represents "the checker broke the invariant
        described by m".

    Mutability:
        Immutable after construction (by convention).
    """


@dataclass
class CheckerStats:
    """Counters of one Checker, for Result 3 and for the CLI option --stats.

    Description:
        A log of every greatest-fixpoint computation and the number of wp
        calls one Checker has made since it was created.

    Attributes:
        loop_rounds (list[tuple[int, int, int, int]]): one entry
            (while line, rounds, strict decreases, |S|) per fixpoint
            computation, appended when that fixpoint is reached. Entries of
            inner loops come before the entry of the enclosing loop, and an
            inner loop has one entry per round of the enclosing loop.
        wp_calls (int): number of calls of Checker.wp so far, recursive
            calls included (a machine-independent cost measure).

    Representation invariant:
        For every entry (line, rounds, decreases, n): line >= 1, n >= 1,
        rounds == decreases + 1 and 1 <= rounds <= n + 1 (Result 3);
        wp_calls >= 0.

    Abstraction function:
        CheckerStats(L, c) represents the history L of the fixpoint
        computations of one Checker and its work count c.

    Mutability:
        Mutable: Checker._wp_while appends to loop_rounds and Checker.wp
        increments wp_calls. Nobody else writes it.
    """

    loop_rounds: List[Tuple[int, int, int, int]] = field(default_factory=list)
    wp_calls: int = 0


# ---------------------------------------------------------------------------
# The checker
# ---------------------------------------------------------------------------


class Checker:
    """The weakest-precondition transformer over the states of one universe.

    Description:
        Computes wp(P, Q) over frozensets of states of one Universe, with one
        private method per syntactic case; these are exactly the four cases
        of the structural induction of Result 1 (sequence, action, if,
        while). Typical use, as in is_safe() and cli.analyze:
            ck = Checker(u)
            safe = u.sigma0() in ck.wp(p.body, ck.S)
        One Checker may serve many programs and postconditions over the same
        universe (compare.py computes wp(P, Q) for several Q).

    Attributes:
        u (Universe): the token and buffer names; fixes the state space.
        S (frozenset[State]): every state of u, frozenset(u.all_states()).
        stats (CheckerStats): fixpoint rounds and wp calls so far.

    Representation invariant:
        S == frozenset(u.all_states()); every StateSet a method returns is a
        subset of S; len(stats.loop_rounds) and stats.wp_calls never
        decrease.

    Abstraction function:
        Checker(u) represents the function (P, Q) -> wp(P, Q) for programs
        over the names of u, together with a log of the work done so far.

    Mutability:
        Mutable: wp, wp_seq and the private _wp_* methods update stats (and
        the optional P2 memo). u and S never change after __init__.
    """

    u: Universe
    S: StateSet
    stats: CheckerStats

    def __init__(self, u: Universe) -> None:
        """Create a checker for one universe.

        Description:
            Fix the universe and enumerate its state space S once.

        Input:
            u (Universe): the universe of the program(s) to check.

        Output:
            None.

        Requires:
            None.

        Modifies:
            self.

        Effects:
            self.u is u, self.S == frozenset(u.all_states()) and self.stats
            == CheckerStats() (no loops, no wp calls).

        Raises:
            None.

        Spec:
            proposal "Checker" ("Let S be the set of all states");
            docs/semantics.md sections 4 and 8.
        """
        # How to implement:
        #   1. self.u = u
        #   2. self.S = frozenset(u.all_states())
        #   3. self.stats = CheckerStats()
        #   4. (P2, optional) self._memo = {} for the (node, q) memo described
        #      in wp(); its keys are (node, q) and its values StateSets.
        # Pitfalls:
        #   - Build S once here. Calling u.all_states() inside pre_n or inside
        #     the fixpoint loop costs |S| on every call.
        raise NotImplementedError("TODO(CG): checker.Checker.__init__")

    def pre_n(self, a: StateSet) -> StateSet:
        """Return pre_N(a): the states from which every state the NIC can reach is in a.

        Description:
            pre_N(a) = {s in S | nic_closure(u, s) subset of a}. A state s is
            in pre_N(a) when, wherever the NIC stops after zero or more
            steps from s, the state is in a. This is the N* that precedes
            every action and every test (decision D4).

        Input:
            a (StateSet): a set of states of self.u.

        Output:
            StateSet: pre_N(a).

        Requires:
            a is a subset of self.S.

        Modifies:
            Nothing (model.nic_closure may fill its own cache).

        Effects:
            Returns pre_N(a). Properties checked by tests/test_checker.py:
            pre_n(a) subset of a (zero NIC steps are allowed);
            pre_n(self.S) == self.S; pre_n(frozenset()) == frozenset();
            pre_n is monotone (a1 subset of a2 implies pre_n(a1) subset of
            pre_n(a2)) and idempotent (pre_n(pre_n(a)) == pre_n(a)).

        Raises:
            None.

        Example:
            With u = Universe(("t",), ("x",)):
            pre_n(frozenset({(fin("x"),)})) == frozenset({(fin("x"),)});
            pre_n(frozenset({(fly("x"),)})) == frozenset(), because the NIC
            can move fly(x) to fin(x), which is not in a.

        Complexity:
            O(|S| * 2 ** |T|) membership tests: a closure has at most
            2 ** |T| states.

        Spec:
            proposal "Checker" (definition of pre_N); docs/semantics.md
            sections 6 and 8; decision D4.
        """
        # How to implement:
        #   1. return frozenset(s for s in self.S if nic_closure(self.u, s) <= a)
        # Pitfalls:
        #   - Use the closure (zero or MORE NIC steps), not the one-step
        #     successors from model.nic_steps. A one-step pre_N is almost
        #     invisible to random testing (in the prototype, compare.py's checks
        #     caught it in at most 13 of 20000 random programs); the golden
        #     extra/double_nic catches it every time.
        #   - Iterating the frozenset self.S is fine here: the result is a set
        #     and nothing printed depends on the iteration order.
        raise NotImplementedError("TODO(CG): checker.Checker.pre_n")

    def wp(self, node: Union[Stmt, Block], q: StateSet) -> StateSet:
        """Return wp(node, q) by structural recursion, one case per construct.

        Description:
            The weakest precondition of a statement or a block for the
            postcondition q: the set of states s such that no run of node
            from s goes wrong (breaks rule 1 or rule 2) and every run of node
            from s that finishes ends in a state of q (Result 1). Runs follow
            docs/semantics.md section 6: the NIC may take any number of steps
            before every action and every test, never after the end, and a
            condition is evaluated atomically in one state. Runs that block
            forever or never end are not errors.
            Dispatch: a tuple is a block (_wp_block); Write, Send and Wait
            are actions (_wp_action); If (_wp_if); While (_wp_while).

        Input:
            node (Stmt | Block): a statement node of cereal.lang, or a tuple
                of them (the empty tuple is skip).
            q (StateSet): the postcondition.

        Output:
            StateSet: wp(node, q), a subset of self.S.

        Requires:
            q is a subset of self.S; every token and buffer named in node
            belongs to self.u.

        Modifies:
            self.stats: wp_calls grows by at least 1, and one loop_rounds
            entry is appended per While fixpoint computed during the call.

        Effects:
            Returns wp(node, q). Properties checked by tests/test_checker.py
            on random programs: monotone in q; conjunctive,
            wp(node, q1 & q2) == wp(node, q1) & wp(node, q2) (but NOT
            disjunctive in general); wp(node, q) subset of wp(node, self.S);
            for blocks, wp(b1 + b2, q) == wp(b1, wp(b2, q)).

        Raises:
            TypeError: if node is neither a statement node nor a tuple.
            InvariantViolation: propagated from _wp_while.

        Example:
            With u = Universe(("t",), ("x",)) and S = self.S (three states):
            wp(Write(1, "x"), S) == {(IDLE_STATUS,), (fin("x"),)};
            wp((Send(1, "t", "x"), Write(2, "x")), S) == frozenset()
            (example B); wp((Wait(2, "t"), Write(3, "x")), S) == S (the
            suffix of example D). The wp of example D itself is
            {(IDLE_STATUS,), (fin("x"),)}, not S: from fly(x) its send on
            line 1 breaks rule 2.

        Notes:
            P2, optional memo: store results in self._memo keyed by
            (node, q). Both parts are hashable (frozen nodes, whose lines
            make each program point unique, and frozensets). Without the
            memo an inner loop's fixpoint is recomputed in every round of
            the outer loop, about (|S| + 1) ** depth rounds in total for
            loops nested depth deep; the examples do not need it. With it,
            stats.loop_rounds lists only the fixpoints actually computed.

        Spec:
            proposal "Checker" (the four rules) and Result 1;
            docs/semantics.md section 8; decisions D4, D5, D6, D7.
        """
        # How to implement:
        #   1. self.stats.wp_calls += 1
        #   2. (P2, optional) if (node, q) in self._memo: return the stored value.
        #   3. Dispatch with isinstance:
        #        tuple                 -> result = self._wp_block(node, q)
        #        (Write, Send, Wait)   -> result = self._wp_action(node, q)
        #        If                    -> result = self._wp_if(node, q)
        #        While                 -> result = self._wp_while(node, q)
        #        anything else         -> raise TypeError(f"not a statement: {node!r}")
        #   4. (P2) self._memo[(node, q)] = result
        #   5. return result
        # Pitfalls:
        #   - There is no Pass node (pass is skip, D5) and no special case for
        #     a missing else (it is the empty tuple, D6): do not add either.
        #   - Return frozensets only (never set): results are compared with ==
        #     and <=, and may key the memo.
        raise NotImplementedError("TODO(CG): checker.Checker.wp")

    def wp_seq(self, k: Tuple[Stmt, ...], q: StateSet) -> StateSet:
        """Return the wp of an explorer continuation (P2: Result-2 invariant check).

        Description:
            A continuation of explorer.py is "the rest of the program": a
            tuple of statements whose head is the next action or test, for
            example body + (while_node,) + rest after a true loop test.
            Because it is just a statement sequence, its wp is the sequence
            rule folded over it. The proof of Result 2 uses the invariant:
            for every configuration (k, s) the explorer reaches,
            s in wp_seq(k, S) iff no error is reachable from (k, s).
            compare.py checks this invariant (P2, check (e)).

        Input:
            k (tuple[Stmt, ...]): a continuation; () when the program has
                finished.
            q (StateSet): the postcondition (S for the Result-2 invariant).

        Output:
            StateSet: wp(k[0]; k[1]; ...; k[-1], q); q itself when k == ().

        Requires:
            q is a subset of self.S; every name in k belongs to self.u.

        Modifies:
            self.stats (as wp).

        Effects:
            wp_seq(k, q) == self.wp(k, q) for every continuation k; in
            particular wp_seq(p.body, q) == self.wp(p.body, q) and
            wp_seq((), q) == q (no NIC step after the end, decision D4).

        Raises:
            TypeError: if k is not a tuple or contains a non-statement.
            InvariantViolation: propagated from _wp_while.

        Notes:
            The parameter is a plain tuple of statements, not explorer.Cont:
            checker.py must not import explorer.py.

        Spec:
            proposal Result 2; docs/semantics.md sections 8 and 9;
            decision D4.
        """
        # How to implement:
        #   1. if not isinstance(k, tuple): raise TypeError(f"not a continuation: {k!r}")
        #   2. return self._wp_block(k, q)          (a continuation is a block)
        # Pitfalls:
        #   - No pre_n for the empty continuation: a finished program has no
        #     NIC point (D4), so wp_seq((), q) is q itself.
        raise NotImplementedError("TODO(CG): checker.Checker.wp_seq")

    def _wp_block(self, block: Block, q: StateSet) -> StateSet:
        """Return wp of a statement sequence (Result 1, induction case "sequence").

        Description:
            wp(P1; P2, Q) = wp(P1, wp(P2, Q)), folded from the last statement
            to the first. The empty block is skip (KAT 1): wp((), Q) = Q. A
            branch or loop body that contained only pass is such an empty
            block (decision D5).

        Input:
            block (Block): a tuple of statements.
            q (StateSet): the postcondition.

        Output:
            StateSet: wp(block, q).

        Requires:
            q is a subset of self.S.

        Modifies:
            self.stats (through the recursive wp calls).

        Effects:
            Returns q when block == (); otherwise
            self.wp(block[0], self.wp(block[1], ... self.wp(block[-1], q))).

        Raises:
            TypeError, InvariantViolation: propagated from wp.

        Spec:
            proposal "Checker" (Sequence rule); docs/semantics.md section 8;
            decision D5.
        """
        # How to implement:
        #   1. for stmt in reversed(block): q = self.wp(stmt, q)
        #   2. return q
        # Pitfalls:
        #   - Fold from the RIGHT. A left-to-right fold computes
        #     wp(P2, wp(P1, Q)), which is wrong for every sequence.
        #   - No pre_n here: a block boundary is not a program point. The N*
        #     before each statement is added by the action, if and while cases.
        raise NotImplementedError("TODO(CG): checker.Checker._wp_block")

    def _wp_action(self, node: Action, q: StateSet) -> StateSet:
        """Return wp of one action (Result 1, induction case "action").

        Description:
            wp(a, Q) = pre_N(A), where A is the set of states at which a does
            not go wrong and every result of a is in Q (proposal "Checker").
            With model.action_step: s in A iff action_step(u, a, s) is Ok(s2)
            with s2 in Q, or Blocked. A blocked wait is vacuously fine
            (decision D7): the program cannot move, and the states in which
            the NIC has unblocked it are constrained by pre_N.

        Input:
            node (Action): a Write, Send or Wait node.
            q (StateSet): the postcondition.

        Output:
            StateSet: wp(node, q).

        Requires:
            q is a subset of self.S; the names of node belong to self.u.

        Modifies:
            Nothing (wp_calls is counted by wp, not here).

        Effects:
            Returns pre_n({s in S | action_step(u, node, s) is Blocked, or
            is Ok(s2) with s2 in q}). A state at which action_step returns
            Err is never in the result.

        Raises:
            TypeError: propagated from model.action_step for a non-action.

        Example:
            With u = Universe(("t",), ("x",)) and S = self.S:
            _wp_action(Write(1, "x"), S) == {(IDLE_STATUS,), (fin("x"),)};
            _wp_action(Wait(1, "t"), {(IDLE_STATUS,)}) == S;
            _wp_action(Wait(1, "t"), {(fly("x"),)}) == frozenset(): fly(x)
            is blocked, but the NIC can move it to fin(x), whose wait gives
            idle, which is not in q.

        Spec:
            proposal "Checker" (Action rule) and Table 3; docs/semantics.md
            sections 5 and 8; decisions D4, D7, D8.
        """
        # How to implement:
        #   1. good = []
        #   2. For each s in self.S:
        #        out = action_step(self.u, node, s)
        #        isinstance(out, Err)     -> skip s (the action goes wrong at s)
        #        isinstance(out, Blocked) -> good.append(s)            (D7)
        #        isinstance(out, Ok)      -> good.append(s) iff out.state in q
        #   3. return self.pre_n(frozenset(good))
        # Pitfalls:
        #   - Treating Blocked as an error makes example D UNSAFE.
        #   - Never re-implement Table 3 here: model.action_step is the only
        #     copy, and Result 2 relies on both tools sharing it.
        #   - Keep pre_n even where it changes nothing (writes, sends): it is
        #     needed for a blocked wait (third example above), and every case
        #     keeps the N*-first shape of the proof.
        raise NotImplementedError("TODO(CG): checker.Checker._wp_action")

    def _wp_if(self, node: If, q: StateSet) -> StateSet:
        """Return wp of an if statement (Result 1, induction case "if").

        Description:
            wp(if b: P1 else: P2, Q) = pre_N(A), where s in A means: if b can
            be true at s then s in wp(P1, Q), and if b can be false at s then
            s in wp(P2, Q) (proposal "Checker"). A missing else is the empty
            block, so wp(P2, Q) = Q; an elif is an If inside orelse and gets
            its own pre_N through the recursion (decision D6).

        Input:
            node (If): the if statement.
            q (StateSet): the postcondition.

        Output:
            StateSet: wp(node, q).

        Requires:
            q is a subset of self.S.

        Modifies:
            self.stats (through the recursive wp calls on the branches).

        Effects:
            Returns pre_n(_test_split(node.cond, wp(node.then, q),
            wp(node.orelse, q))).

        Raises:
            TypeError, InvariantViolation: propagated from wp.

        Spec:
            proposal "Checker" (If rule); docs/semantics.md sections 6, 7
            and 8; decisions D4, D6.
        """
        # How to implement:
        #   1. w_true = self.wp(node.then, q)
        #   2. w_false = self.wp(node.orelse, q)          (orelse == () gives q)
        #   3. return self.pre_n(self._test_split(node.cond, w_true, w_false))
        # Pitfalls:
        #   - The pre_n is the NIC point right before the test (D4). Leaving it
        #     out in BOTH tools is invisible to compare.py; the goldens
        #     extra/nic_before_test and extra/double_nic catch it.
        #   - Never evaluate the operands of and/or as separate tests with NIC
        #     steps in between: the condition is atomic (D4, docs/semantics.md
        #     section 6); _test_split already does the right thing.
        raise NotImplementedError("TODO(CG): checker.Checker._wp_if")

    def _wp_while(self, node: While, q: StateSet) -> StateSet:
        """Return wp of a while loop as a greatest fixpoint (Result 1, induction case "while").

        Description:
            wp(while b: P, Q) is the greatest X with X = pre_N(A_X), where
            s in A_X means: if b can be true at s then s in wp(P, X), and if
            b can be false at s then s in Q (proposal "Checker"). It is
            computed by Kleene iteration downwards from S: X0 = S and
            X(i + 1) = F(X(i)) with F(X) = pre_n(_test_split(b, wp(P, X), Q)),
            until X(i + 1) == X(i). F is monotone, so the iterates shrink;
            there are at most |S| strict decreases and hence at most |S| + 1
            rounds (Result 3 with the corrected count, docs/semantics.md
            section 13). Runs that never leave the loop are not errors, which
            is why the fixpoint is the greatest one (example
            coverage/unreachable_after_loop). The pre_n is the NIC point
            before every re-test and before the exit test (decision D4). A
            blocked wait in the body is vacuously fine (decision D7, handled
            by _wp_action).

        Input:
            node (While): the loop.
            q (StateSet): the postcondition (what must hold when the loop
                exits).

        Output:
            StateSet: the greatest fixpoint X, i.e. wp(node, q).

        Requires:
            q is a subset of self.S.

        Modifies:
            self.stats: appends (node.line, rounds, decreases, len(self.S))
            to loop_rounds once the fixpoint is reached, after the entries of
            any inner loops; plus the effects of the recursive wp calls.

        Effects:
            Returns the greatest X subset of S with X == F(X). The recorded
            entry satisfies rounds == decreases + 1 <= len(self.S) + 1.

        Raises:
            InvariantViolation: if an iterate is not a subset of the previous
                one (F is not monotone: a bug in the wp of the body or in
                model.py), or if more than len(self.S) + 1 rounds would be
                needed.

        Example:
            wp(While(1, Const(True), ()), q) == S for every q (the loop of
            example E). For L1 with one token and one buffer the rounds
            compute {idle, fin(x)}, then {}, then {} again: 3 rounds, 2 strict
            decreases, result {} (L1 is UNSAFE).

        Complexity:
            At most |S| + 1 rounds, each costing one wp of the body plus
            O(|S| * 2 ** |T|) for pre_n. An inner loop is recomputed in every
            round of the outer loop: about (|S| + 1) ** depth rounds in total
            for loops nested depth deep (the optional P2 memo of wp removes
            the repetition).

        Spec:
            proposal "Checker" (While rule), Results 1 and 3;
            docs/semantics.md sections 8 and 13; decisions D4, D7.
        """
        # How to implement:
        #   1. n = len(self.S); x = self.S; rounds = 0; decreases = 0
        #   2. Loop:
        #        a. rounds += 1; if rounds > n + 1: raise InvariantViolation(
        #           f"line {node.line}: more than |S| + 1 = {n + 1} rounds")
        #        b. w_body = self.wp(node.body, x)
        #           (after the body the test comes again, so the body's
        #           postcondition is the current guess x)
        #        c. x2 = self.pre_n(self._test_split(node.cond, w_body, q))
        #           (the exit branch's postcondition is q)
        #        d. if not x2 <= x: raise InvariantViolation(
        #           f"line {node.line}: round {rounds} is not a subset of round {rounds - 1}")
        #        e. if x2 == x: break
        #        f. decreases += 1; x = x2
        #   3. self.stats.loop_rounds.append((node.line, rounds, decreases, n))
        #   4. return x
        # Pitfalls:
        #   - Start from S (greatest fixpoint), never from the empty set. The
        #     least fixpoint makes "t = send(x); while True: pass; x = 1"
        #     UNSAFE; compare.py check (a) catches it on hundreds of programs.
        #   - Raise exceptions, never use assert: python -O removes asserts.
        #   - Compare frozensets with == and <=; never compare only their sizes.
        #   - An empty body (while True: pass) gives w_body == x; that is fine.
        raise NotImplementedError("TODO(CG): checker.Checker._wp_while")

    def _test_split(self, cond: Cond, w_true: StateSet, w_false: StateSet) -> StateSet:
        """Return the states whose possible test outcomes all lead into the right set.

        Description:
            A = {s in S | (True in vals(s) implies s in w_true) and
                          (False in vals(s) implies s in w_false)},
            where vals(s) = model.test_values(u, cond, s), evaluated
            atomically in the single state s (decision D4). In KAT terms,
            with b+ = {s | True in vals(s)} and b- = {s | False in vals(s)},
            A is (b+ implies w_true) and (b- implies w_false); for maybe(),
            b+ and b- both hold everywhere, so A == w_true & w_false. Shared
            by the if case (w_true = wp(then, Q), w_false = wp(orelse, Q))
            and the while case (w_true = wp(body, X), w_false = Q).

        Input:
            cond (Cond): the condition of the if, elif or while.
            w_true (StateSet): where s must be when the test can be true.
            w_false (StateSet): where s must be when the test can be false.

        Output:
            StateSet: the set A, WITHOUT pre_n (the callers add it).

        Requires:
            w_true and w_false are subsets of self.S; cond tests each token
            at most once (guaranteed by lang.parse).

        Modifies:
            Nothing.

        Effects:
            None (pure).

        Raises:
            TypeError: propagated from model.test_values for a non-condition.

        Spec:
            proposal "Checker" (If and While rules); docs/semantics.md
            sections 6 and 7 (b+ and b-); decisions D4, D10.
        """
        # How to implement:
        #   1. keep = []
        #   2. For each s in self.S:
        #        vals = test_values(self.u, cond, s)
        #        if (True not in vals or s in w_true) and (False not in vals or s in w_false):
        #            keep.append(s)
        #   3. return frozenset(keep)
        # Pitfalls:
        #   - Never compute the false side as S minus b+: for maybe() and for
        #     data conditions read as maybe() (D10) the sets b+ and b- overlap.
        #   - Never re-implement done(t): test_values is the only copy of the
        #     row done(t) of Table 3 (idle counts as done; extra/done_idle).
        raise NotImplementedError("TODO(CG): checker.Checker._test_split")

    def _annotate_block(
        self, block: Block, q: StateSet, out: List[Tuple[int, StateSet]]
    ) -> StateSet:
        """Return wp(block, q) and record the wp before every program point inside it.

        Description:
            Helper of annotate(). It mirrors _wp_block, and for every
            statement (recursively, also inside branches and loop bodies) it
            records the pair (line, W), where W is the wp at that program
            point for the postcondition that flows into the statement in the
            final wp computation: for a statement of a branch, the
            postcondition of the whole if; for a statement of a loop body,
            the loop's fixpoint X (after the body the loop test comes again).

        Input:
            block (Block): the statements to annotate.
            q (StateSet): the postcondition of the block.
            out (list[tuple[int, StateSet]]): the list to append to.

        Output:
            StateSet: wp(block, q), the same value as self.wp(block, q).

        Requires:
            q is a subset of self.S.

        Modifies:
            out (one entry appended per statement node in block, nested ones
            included); self.stats.

        Effects:
            For every statement st in block (and inside it) out gains
            (st.line, wp(st, post)), where post is the postcondition flowing
            into st as described above; for a while this value is its
            fixpoint, the loop invariant.

        Raises:
            TypeError, InvariantViolation: propagated from wp.

        Spec:
            docs/semantics.md section 8; helper of annotate (P2).
        """
        # How to implement:
        #   1. For stmt in reversed(block):
        #        a. pre = self.wp(stmt, q)
        #        b. If stmt is an If: self._annotate_block(stmt.then, q, out) and
        #           self._annotate_block(stmt.orelse, q, out).
        #        c. If stmt is a While: self._annotate_block(stmt.body, pre, out)
        #           (the body's postcondition is the fixpoint pre, NOT q).
        #        d. out.append((stmt.line, pre)); q = pre
        #   2. return q
        # Pitfalls:
        #   - This recomputes nested wp values several times; that is fine at
        #     example sizes (the P2 memo of wp makes it cheap).
        raise NotImplementedError("TODO(CG): checker.Checker._annotate_block")


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------


def wp(p: Program, q: Optional[StateSet] = None, u: Optional[Universe] = None) -> StateSet:
    """Return wp(p.body, q) for a whole program.

    Description:
        Convenience wrapper: build a fresh Checker for the universe of p and
        compute the weakest precondition of the program body.

    Input:
        p (Program): a parsed program.
        q (StateSet | None): the postcondition; None means S (all states).
        u (Universe | None): the universe; None means Universe.of(p). The
            CLI and compare.py pass the same Universe object to both tools.

    Output:
        StateSet: wp(p.body, q).

    Requires:
        u, if given, contains every token and buffer name of p (normally
        u == Universe.of(p)).

    Modifies:
        Nothing (the Checker it creates is discarded).

    Effects:
        Returns Checker(u).wp(p.body, q). By Result 1, a state s is in the
        result iff no run of p from s goes wrong and every finished run of p
        from s ends in q.

    Raises:
        ValueError: if q contains a state that is not a state of u.
        InvariantViolation: propagated from the fixpoint computation.

    Example:
        wp(lang.parse("t = send(x)\\nx = 1\\n")) == frozenset()   (example B);
        wp(lang.parse("while True:\\n    pass\\n"), frozenset()) == S.

    Spec:
        proposal "Checker" and Result 1; docs/semantics.md section 8.
    """
    # How to implement:
    #   1. if u is None: u = Universe.of(p)
    #   2. ck = Checker(u)
    #   3. q = ck.S if q is None else frozenset(q)
    #   4. if not q <= ck.S: raise ValueError("postcondition contains a state outside S")
    #   5. return ck.wp(p.body, q)
    # Pitfalls:
    #   - Test "q is None", never "not q": the empty set is a valid
    #     postcondition (see the second example).
    raise NotImplementedError("TODO(CG): checker.wp")


def is_safe(p: Program, u: Optional[Universe] = None) -> bool:
    """Decide whether p is SAFE, i.e. whether s0 is in wp(p.body, S).

    Description:
        p is SAFE iff no run of p from the initial state s0 (every token
        idle) goes wrong, under any timing of the NIC. In Hoare-logic terms
        this is the triple {s = s0} P {true}, where a valid triple also rules
        out errors (proposal Section 3).

    Input:
        p (Program): a parsed program.
        u (Universe | None): the universe; None means Universe.of(p).

    Output:
        bool: True iff u.sigma0() in wp(p.body, S).

    Requires:
        u, if given, contains every token and buffer name of p.

    Modifies:
        Nothing.

    Effects:
        Returns the verdict the CLI prints (SAFE / UNSAFE). By Result 2 it
        equals (explorer.explore(p, u).error is None); cli.analyze checks
        this on every run and reports a disagreement as an internal error.

    Raises:
        InvariantViolation: propagated from the fixpoint computation.

    Example:
        True for examples/table/D.py and examples/table/C.py; False for
        examples/table/B.py and examples/table/W.py.

    Notes:
        cli.analyze also needs the CheckerStats, so it uses the class
        directly: ck = Checker(u); safe = u.sigma0() in ck.wp(p.body, ck.S).

    Spec:
        proposal Sections 3 (definition of Safe) and "Checker";
        docs/semantics.md sections 7 and 8.
    """
    # How to implement:
    #   1. if u is None: u = Universe.of(p)
    #   2. ck = Checker(u)
    #   3. return u.sigma0() in ck.wp(p.body, ck.S)
    raise NotImplementedError("TODO(CG): checker.is_safe")


def annotate(p: Program, u: Optional[Universe] = None) -> List[Tuple[int, StateSet]]:
    """Return the wp before each program point of p, for the postcondition S (P2).

    Description:
        For every action and every test of p, the set of states in which
        control may arrive at that program point (before the NIC steps that
        precede it) such that no run from there goes wrong. For a while test
        this is the loop invariant found by the greatest fixpoint. Used by
        the CLI option --wp and by the report.

    Input:
        p (Program): a parsed program.
        u (Universe | None): the universe; None means Universe.of(p).

    Output:
        list[tuple[int, StateSet]]: one pair (line, W) per program point,
        sorted by line (lines are unique, decision D9). The end of the
        program is not listed (its wp is S).

    Requires:
        u, if given, contains every token and buffer name of p.

    Modifies:
        Nothing.

    Effects:
        len(result) == lang.program_points(p) - 1. When p.body is not empty,
        the entry of its first statement has W == wp(p) (the program's wp
        for S); when p.body is empty the result is [].

    Raises:
        InvariantViolation: propagated from the fixpoint computation.

    Notes:
        When printing, list the states of each set in u.all_states() order,
        never in set iteration order, which changes between processes.

    Spec:
        docs/semantics.md section 8; docs/architecture.md section 6
        (cli.py --wp, P2).
    """
    # How to implement:
    #   1. if u is None: u = Universe.of(p)
    #   2. ck = Checker(u); out = []
    #   3. ck._annotate_block(p.body, ck.S, out)
    #   4. out.sort(key=lambda entry: entry[0])
    #   5. return out
    raise NotImplementedError("TODO(CG): checker.annotate")
