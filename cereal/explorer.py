"""explorer.py -- forwards breadth-first search over runs (Figure 1).

Role:
    The second tool of Figure 1 (proposal "Explorer"). It runs the
    operational semantics directly. A configuration (k, s) is the rest of the
    program k (a continuation) together with a state s. A step is either the
    next program step from Table 3 (an action, or a test that may give two
    successors) or one NIC step. Breadth-first search with parent links finds
    a run with the fewest steps that goes wrong and, among those, the least
    one in the order of decision D2. The CLI prints that run ("The printed
    run always comes from the explorer"); the checker only says yes or no.

    explorer.py knows nothing about wp, pre_N or fixpoints and never imports
    the checker: the two tools share only model.py, so that compare.py can
    test one against the other (Result 2).

    Warning: a bug that only changes WHICH shortest run is printed (the
    successor order, a parent link overwritten, tokens not in name order)
    changes neither the verdict nor the final states nor the run length, so
    compare.py cannot see it. Only the goldens extra/hidden_branch,
    extra/nic_order, extra/two_nic_steps and extra/tie_rule and the
    exhaustive check of tests/test_explorer.py catch such bugs
    (docs/architecture.md section 3).

Depends on:
    cereal.lang (AST node types), cereal.model (Universe, State,
    action_step, test_values, nic_steps, Ok, Blocked, Err); Python standard
    library (collections, dataclasses, typing).

Must not import:
    cereal.checker, cereal.cli, cereal.compare. explorer.py is layer L2 of
    the import graph in docs/architecture.md section 3; tests/test_style.py
    enforces this.

Public API:
    - Cont, Config: continuations and configurations (hashable tuples).
    - STEP_ACT, STEP_TEST, STEP_NIC: the kinds of a Step.
    - Step: one step of a run; label() -> "3" or "NIC t"; order_key() -> its
      place in the D2 order among the successors of one configuration.
    - ErrorRun: a run that goes wrong (rule, culprit, reason, steps, states).
    - Exploration: the result of explore() (error, n_configs, n_conts,
      finals).
    - successors(u, cfg) -> list[(Step, Config | Err)]: in D2 order.
    - explore(p, u=None, start=None, *, full=False) -> Exploration: the BFS.
    - format_run(run) -> str: "1, 2, NIC t, 3, 4".

Spec:
    docs/semantics.md sections 5 (one-step relation), 6 (NIC points and
    atomic conditions) and 9 (runs, the explorer and the tie-break);
    decisions D1 (NIC steps are printed and counted), D2 (tie-break), D3
    (the reported rule), D4 (NIC points), D5 (pass is skip), D6 (missing
    else, elif), D7 (a blocked wait has NIC successors only); proposal
    "Explorer", Results 2 and 3.
"""

from __future__ import annotations

from collections import deque  # noqa: F401  (the FIFO queue of explore())
from dataclasses import dataclass
from typing import Dict, FrozenSet, List, Optional, Tuple, Union

from cereal.lang import (  # noqa: F401  (node classes are needed by the isinstance dispatch)
    If,
    Program,
    Send,
    Stmt,
    Wait,
    While,
    Write,
)
from cereal.model import (  # noqa: F401  (the shared one-step relation of both tools)
    Blocked,
    Err,
    Ok,
    State,
    Universe,
    action_step,
    nic_steps,
    test_values,
)

__all__ = [
    "Cont",
    "Config",
    "STEP_ACT",
    "STEP_TEST",
    "STEP_NIC",
    "Step",
    "ErrorRun",
    "Exploration",
    "successors",
    "explore",
    "format_run",
]

# ---------------------------------------------------------------------------
# Configurations and step kinds
# ---------------------------------------------------------------------------

#: A continuation: the rest of the program as a tuple of statements. Its head,
#: if any, is the next program point, always an action or a test, because
#: there is no Pass node (decision D5). () means the program has finished.
#: After a true loop test the continuation is body + (the While node,) + rest.
Cont = Tuple[Stmt, ...]

#: A configuration (k, s): a continuation and a state. Hashable (tuples of
#: frozen nodes and of status tuples), so it can key the BFS parent map.
Config = Tuple[Cont, State]

#: Step kind: an action (Write, Send or Wait) runs.
STEP_ACT = "act"
#: Step kind: the condition of an if, elif or while is evaluated (one outcome).
STEP_TEST = "test"
#: Step kind: the NIC finishes one send in flight (fly(x) -> fin(x)).
STEP_NIC = "nic"


# ---------------------------------------------------------------------------
# Steps, runs and the result of a search
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Step:
    """One step of a run: a program step (action or test) or a NIC step.

    Description:
        The label of one edge of the configuration graph. Given the
        configuration it leaves, a Step determines the next configuration
        uniquely: actions and NIC steps are deterministic and a test step
        names the outcome taken. So a run is determined by its start
        configuration and its sequence of Steps, and two runs can be compared
        step by step (decision D2).

    Attributes:
        kind (str): STEP_ACT, STEP_TEST or STEP_NIC.
        line (int | None): the source line of the action, or of the if,
            elif or while keyword for a test; None for a NIC step.
        token (str | None): for a NIC step, the token whose send the NIC
            finishes; None for program steps.
        branch (bool | None): for a test, the outcome taken (True or False);
            None for actions and NIC steps.

    Representation invariant:
        kind == STEP_ACT: line >= 1, token is None, branch is None.
        kind == STEP_TEST: line >= 1, token is None, branch is True or False.
        kind == STEP_NIC: line is None, token is a token name, branch is None.

    Abstraction function:
        Step(STEP_ACT, l, None, None) is "the action on line l runs";
        Step(STEP_TEST, l, None, b) is "the test on line l evaluates to b";
        Step(STEP_NIC, None, t, None) is "NIC t": the NIC finishes the send
        of token t, whose status goes from fly(x) to fin(x).

    Mutability:
        Immutable (frozen dataclass); hashable.
    """

    kind: str
    line: Optional[int]
    token: Optional[str]
    branch: Optional[bool]

    def label(self) -> str:
        """Return the text of this step in a printed run.

        Description:
            A program step (action or test) prints its line number; a NIC
            step prints "NIC " followed by its token (decision D1). The
            outcome of a test is not printed.

        Input:
            None.

        Output:
            str: e.g. "3" or "NIC t" (ASCII only).

        Requires:
            self satisfies the representation invariant of Step.

        Modifies:
            Nothing.

        Effects:
            None (pure).

        Raises:
            None.

        Spec:
            docs/semantics.md sections 9 and 10; decisions D1, D12.
        """
        # How to implement:
        #   1. if self.kind == STEP_NIC: return f"NIC {self.token}"
        #   2. return str(self.line)
        raise NotImplementedError("TODO(GG): explorer.Step.label")

    def order_key(self) -> Tuple[int, int, str]:
        """Return the position of this step in the D2 order of one configuration's successors.

        Description:
            Decision D2 orders the successors of ONE configuration: program
            steps before NIC steps; for one test, the True outcome before the
            False outcome; NIC steps by token name. successors() returns its
            list in strictly increasing order_key, and comparing two runs of
            the same length from the same start configuration by the tuples
            of their order_keys (lexicographically) is exactly the D2 order
            on step sequences.

        Input:
            None.

        Output:
            tuple[int, int, str]:
              (0, 0, "") for an action and for a test with outcome True;
              (0, 1, "") for a test with outcome False;
              (1, 0, token) for a NIC step.

        Requires:
            self satisfies the representation invariant of Step.

        Modifies:
            Nothing.

        Effects:
            None (pure).

        Raises:
            None.

        Notes:
            The line is deliberately NOT part of the key: comparing printed
            line numbers selects the wrong run (example extra/hidden_branch
            prints 1, 2, 3, NIC t, 4, 5 although 1, 2, 3, 7, 8, 9 has smaller
            lines). One configuration never has both an action step and a
            test step, so (0, 0, "") never has to separate the two. Because a
            Step determines the next configuration, two runs from the same
            start first differ at two successors of one configuration, where
            the keys are distinct. tests/test_explorer.py uses this key in
            its exhaustive check of D2.

        Spec:
            docs/semantics.md section 9; decision D2.
        """
        # How to implement:
        #   1. if self.kind == STEP_NIC: return (1, 0, self.token)
        #   2. if self.kind == STEP_TEST and self.branch is False: return (0, 1, "")
        #   3. return (0, 0, "")
        # Pitfalls:
        #   - Test "self.branch is False", not "not self.branch": an action has
        #     branch None, which must sort like a True outcome.
        raise NotImplementedError("TODO(GG): explorer.Step.order_key")


@dataclass(frozen=True)
class ErrorRun:
    """A run that goes wrong: the steps from the start configuration to a broken rule.

    Description:
        The witness the CLI prints after "UNSAFE (rule N), run ". It comes
        from the first error edge found by explore(), so it is a shortest run
        that goes wrong (counting program steps and NIC steps, decision D1)
        and the least such run in the order of decision D2. Its rule is the
        rule reported (decision D3).

    Attributes:
        rule (int): the broken rule, model.RULE_WRITE_IN_FLIGHT (1) or
            model.RULE_TOKEN_IN_FLIGHT (2) (Err.rule of the last step).
        culprit (str): the token responsible (Err.token): for rule 1 the
            first token in Universe order that is fly(x) of the written
            buffer x; for rule 2 the sending token.
        reason (str): an ASCII explanation for --trace (Err.reason), e.g.
            "x is written while u=fly(x)".
        steps (tuple[Step, ...]): the run; the last step is the offending
            write or send (kind STEP_ACT).
        states (tuple[State, ...]): states[i] is the state BEFORE steps[i]:
            states[0] is the start state and states[-1] the state in which
            the offending action goes wrong.

    Representation invariant:
        len(steps) == len(states) >= 1; steps[-1].kind == STEP_ACT; rule in
        {1, 2}. The run replays through successors(): from the start
        configuration (p.body, states[0]), taking steps[i] in a
        configuration with state states[i] leads to a configuration with
        state states[i + 1] (for i < len(steps) - 1), and steps[-1] leads to
        Err(rule, culprit, reason).

    Abstraction function:
        ErrorRun(r, t, _, steps, states) represents the pair of er(P) that
        starts at states[0] and is witnessed by the step sequence steps,
        breaking rule r because of token t.

    Mutability:
        Immutable (frozen dataclass).
    """

    rule: int
    culprit: str
    reason: str
    steps: Tuple[Step, ...]
    states: Tuple[State, ...]


@dataclass
class Exploration:
    """The result of one breadth-first search (explore()).

    Description:
        What the explorer found from one start configuration: the run the
        CLI prints (if any), the states in which runs finish, and the counts
        used for Result 3 and by compare.py.

    Attributes:
        error (ErrorRun | None): the D2-least shortest run that goes wrong;
            None iff no run from the start configuration goes wrong.
        n_configs (int): number of distinct configurations discovered when
            the search stopped, the start configuration included (all
            reachable configurations when error is None or full=True).
        n_conts (int): number of distinct continuations among those
            configurations (Result 3: n_conts <= lang.program_points(p),
            because each continuation starts at its own program point).
        finals (frozenset[State]): the states s such that the finished
            configuration ((), s) was discovered. It equals the set of states
            in which some run from the start finishes normally only when
            error is None or the search ran with full=True; otherwise it may
            miss states and must not be used.

    Representation invariant:
        1 <= n_conts <= n_configs <= n_conts * |S|; if error is not None,
        error satisfies the invariant of ErrorRun and error.states[0] is the
        start state.

    Abstraction function:
        Exploration(e, n, m, F) represents the outcome of one search: the
        witness e of er(P) from the start state (or none), the explored part
        of the configuration graph (n configurations over m continuations)
        and the finished states F.

    Mutability:
        Mutable dataclass, but used as a value: explore() creates it and
        nobody changes it afterwards.
    """

    error: Optional[ErrorRun]
    n_configs: int
    n_conts: int
    finals: FrozenSet[State]


# ---------------------------------------------------------------------------
# Public functions
# ---------------------------------------------------------------------------


def successors(u: Universe, cfg: Config) -> List[Tuple[Step, Union[Config, Err]]]:
    """Return the successors of one configuration, in the order of decision D2.

    Description:
        The one-step relation on configurations. For cfg = (k, s):
          * k == (): the program has finished. There are NO successors, not
            even NIC steps (decision D4: no NIC point after the end).
          * otherwise, first the program successors (_program_successors):
              - the head is an action: Ok(s2) gives (rest, s2); Err gives an
                error edge (Step, Err); Blocked gives no program successor
                (decision D7);
              - the head is an If or a While: one successor per value of
                model.test_values(u, cond, s), True before False, with the
                state unchanged. If: the chosen branch spliced before rest.
                While: True gives body + k (the body, the loop again, rest);
                False gives rest. The step carries the if/elif/while line;
            then the NIC successors (_nic_successors): one per token in
            flight, in token name order (model.nic_steps), with the same
            continuation.
        An Err ends the run: it is not a configuration and has no successors.

    Input:
        u (Universe): the universe of the program.
        cfg (Config): a configuration (k, s).

    Output:
        list[tuple[Step, Config | Err]]: the successors; their steps have
        strictly increasing order_key().

    Requires:
        s belongs to u; every name in k belongs to u.

    Modifies:
        Nothing.

    Effects:
        None (pure). The same cfg always gives the same list in the same
        order, in every process (independent of PYTHONHASHSEED).

    Raises:
        TypeError: if the head of k is not a Write, Send, Wait, If or While.

    Example:
        For examples/table/W.py after lines 1 and 2 (tokens t, u):
        k = (Wait(3, "t"), Write(4, "x")), s = (fly("x"), fly("x")).
        wait(t) is blocked, so only the two NIC steps remain:
        [(Step("nic", None, "t", None), (k, (fin("x"), fly("x")))),
         (Step("nic", None, "u", None), (k, (fly("x"), fin("x"))))].

    Notes:
        This order IS the tie-break of D2. It is pinned by the goldens
        extra/hidden_branch (True before False), extra/tie_rule (the True
        branch decides the reported rule), extra/nic_order (tokens by name)
        and extra/two_nic_steps (least sequence, not "NIC steps as late as
        possible").

    Spec:
        proposal "Explorer" and Table 3; docs/semantics.md sections 5, 6
        and 9; decisions D2, D4, D5, D6, D7.
    """
    # How to implement:
    #   1. k, s = cfg
    #   2. if not k: return []                       (finished: no NIC step, D4)
    #   3. return _program_successors(u, cfg) + _nic_successors(u, cfg)
    # Pitfalls:
    #   - Never build the list from a set, or from a dict filled in an
    #     unspecified order: string hashes vary per process, and this order
    #     IS the tie-break.
    #   - Program successors come BEFORE NIC successors (D2). Swapping them
    #     changes printed runs, and sometimes the reported rule, of random
    #     programs, and compare.py cannot see it.
    raise NotImplementedError("TODO(GG): explorer.successors")


def explore(
    p: Program,
    u: Optional[Universe] = None,
    start: Optional[State] = None,
    *,
    full: bool = False,
) -> Exploration:
    """Search the configuration graph of p breadth-first for a shortest run that goes wrong.

    Description:
        Breadth-first search from the configuration (p.body, start) over
        successors(). The first error edge generated ends the D2-least
        shortest run that goes wrong ("shortest" counts program steps and
        NIC steps, decision D1); its rule is the rule reported (decision D3).
        Without an error the search visits every reachable configuration, so
        finals is the set of states in which runs finish normally. With
        full=True the search does not stop at the first error: it keeps that
        error and visits the whole reachable graph, so that finals is
        complete and n_configs and n_conts count every reachable
        configuration (the Result-3 counts of compare.py and --stats).

    Input:
        p (Program): a parsed program.
        u (Universe | None): the universe; None means Universe.of(p). The
            CLI and compare.py pass the same Universe object to both tools.
        start (State | None): the start state; None means u.sigma0().
            compare.py passes every state of S (checks (b) and (c)).
        full (bool): keyword-only; True to explore the whole reachable
            graph even after an error was found.

    Output:
        Exploration: error (the D2-least shortest ErrorRun, or None),
        n_configs, n_conts and finals (see Exploration).

    Requires:
        u, if given, contains every token and buffer name of p; start, if
        given, is a state of u (one status per token of u).

    Modifies:
        Nothing.

    Effects:
        error is None iff no run of p from start goes wrong; neither this
        nor error itself depends on full. When error is None or full=True,
        finals is exactly the set of states in which some run from start
        finishes normally, and n_configs is the number of reachable
        configurations. The result does not depend on PYTHONHASHSEED.

    Raises:
        TypeError: propagated from successors() for a non-statement node.

    Example:
        format_run(explore(lang.parse_file("examples/table/W.py")).error)
        == "1, 2, NIC t, 3, 4" with rule 1; for examples/table/D.py the
        error is None and finals == frozenset({(IDLE_STATUS,)}).

    Complexity:
        n_configs <= lang.program_points(p) * |S| (Result 3); each
        configuration has at most 2 + |T| successors.

    Notes:
        Why BFS realises D2: the configurations of each depth are dequeued
        in the D2 order of their least shortest paths (induction on the
        depth: a configuration's parent is the first configuration of the
        previous depth that reaches it, and siblings are generated in
        order_key order), so the first error edge generated ends the least
        shortest error run (docs/semantics.md section 9).
        Exploration does not expose the configurations themselves. The P2
        Result-2 invariant check (e) of compare.py enumerates the reachable
        configurations with its own BFS over successors(), and starts a
        search from each configuration (k, s) with
        explore(dataclasses.replace(p, body=k), u, s).

    Spec:
        proposal "Explorer", Results 2 and 3; docs/semantics.md section 9;
        decisions D1, D2, D3, D4.
    """
    # How to implement:
    #   1. if u is None: u = Universe.of(p)
    #      s0 = u.sigma0() if start is None else start
    #   2. c0 = (p.body, s0); parent = {c0: None}; queue = deque([c0]); error = None
    #   3. while queue:
    #        c = queue.popleft()
    #        for step, nxt in successors(u, c):
    #            a. if isinstance(nxt, Err):
    #                 - if error is None:
    #                       steps, states = _rebuild(parent, c)
    #                       error = ErrorRun(nxt.rule, nxt.token, nxt.reason,
    #                                        steps + (step,), states + (c[1],))
    #                 - if not full: stop the whole search now (leave both loops,
    #                   e.g. with a flag, or build and return the result here).
    #                 - otherwise continue with the next successor.
    #            b. elif nxt not in parent:
    #                 parent[nxt] = (c, step); queue.append(nxt)
    #   4. finals = frozenset(s for (k, s) in parent if not k)
    #   5. return Exploration(error, len(parent), len({k for (k, _) in parent}), finals)
    # Pitfalls:
    #   - FIFO: queue.popleft(). pop() turns BFS into DFS; the runs are then no
    #     longer shortest (7 of the 32 goldens change, W among them).
    #   - Set a parent at FIRST discovery and never overwrite it. The parent
    #     dict is also the visited set; no separate set is needed.
    #   - Detect an error when its edge is generated and stop at once; never
    #     enqueue errors.
    #   - With full=True keep the FIRST error; never replace it by a later one.
    #   - Never drive the search by iterating a set: string hashes vary per
    #     process (PYTHONHASHSEED). dict and deque keep insertion order.
    #   - Configurations must be hashable: build continuations as tuples
    #     (head.body + k), never lists; states are tuples already.
    #   - Hashing a configuration hashes its whole continuation, because
    #     frozen dataclasses do not cache their hash. Caching node hashes is
    #     an optional P2 speed-up for compare.py; it belongs in lang.py,
    #     not here.
    raise NotImplementedError("TODO(GG): explorer.explore")


def format_run(run: ErrorRun) -> str:
    """Format the steps of a run the way the CLI prints them after "run ".

    Description:
        Join the labels of the steps with ", ": a program step prints its
        line number, a NIC step prints "NIC t" (decision D1). Test outcomes
        are not printed.

    Input:
        run (ErrorRun): a run.

    Output:
        str: e.g. "1, 2, NIC t, 3, 4" (ASCII only).

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Example:
        For example W the result is "1, 2, NIC t, 3, 4", and the CLI prints
        "UNSAFE (rule 1), run 1, 2, NIC t, 3, 4".

    Spec:
        docs/semantics.md sections 9 and 10 (output format); decisions D1,
        D12.
    """
    # How to implement:
    #   1. return ", ".join(step.label() for step in run.steps)
    raise NotImplementedError("TODO(GG): explorer.format_run")


# ---------------------------------------------------------------------------
# Private helpers
# ---------------------------------------------------------------------------


def _program_successors(u: Universe, cfg: Config) -> List[Tuple[Step, Union[Config, Err]]]:
    """Return the successors of a configuration by one program step (no NIC steps).

    Description:
        For cfg = (k, s) with head = k[0] and rest = k[1:]:
          * an action: out = model.action_step(u, head, s) with the step
            Step(STEP_ACT, head.line, None, None); Ok(s2) gives one
            successor (rest, s2), Err gives one error edge, Blocked gives
            none (decision D7);
          * an If: for each b in (True, False) with b in
            model.test_values(u, head.cond, s), the step
            Step(STEP_TEST, head.line, None, b) leads to
            (head.then + rest, s) for True and (head.orelse + rest, s) for
            False; an elif is simply the If heading orelse (decision D6);
          * a While: likewise, leading to (head.body + k, s) for True and
            (rest, s) for False.
        A finished configuration (k == ()) has none.

    Input:
        u (Universe): the universe of the program.
        cfg (Config): the configuration (k, s).

    Output:
        list[tuple[Step, Config | Err]]: zero, one or two successors, the
        True outcome before the False outcome.

    Requires:
        s belongs to u; every name in k belongs to u.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        TypeError: if k[0] is not a Write, Send, Wait, If or While.

    Spec:
        proposal "Explorer" and Table 3; docs/semantics.md sections 5, 6
        and 9; decisions D2, D6, D7.
    """
    # How to implement:
    #   1. k, s = cfg; if not k: return []
    #   2. head, rest = k[0], k[1:]
    #   3. if isinstance(head, (Write, Send, Wait)):
    #        out = action_step(u, head, s); step = Step(STEP_ACT, head.line, None, None)
    #        Ok -> return [(step, (rest, out.state))]
    #        Err -> return [(step, out)]
    #        Blocked -> return []
    #   4. if isinstance(head, (If, While)):
    #        vals = test_values(u, head.cond, s); result = []
    #        for b in (True, False):                 (this tuple fixes the D2 order)
    #            if b not in vals: continue
    #            If:    nk = (head.then if b else head.orelse) + rest
    #            While: nk = (head.body + k) if b else rest
    #            result.append((Step(STEP_TEST, head.line, None, b), (nk, s)))
    #        return result
    #   5. raise TypeError(f"not a statement: {head!r}")
    # Pitfalls:
    #   - Never iterate vals (a frozenset); loop over the tuple (True, False).
    #   - While True gives head.body + k (k still starts with the While node),
    #     not head.body + rest. An empty body gives back cfg itself, which the
    #     BFS ignores, so "while True: pass" ends the search.
    #   - A test leaves the state unchanged. The NIC steps before a test are
    #     the NIC successors of the SAME configuration (D4), not part of it.
    raise NotImplementedError("TODO(GG): explorer._program_successors")


def _nic_successors(u: Universe, cfg: Config) -> List[Tuple[Step, Config]]:
    """Return the successors of a configuration by one NIC step.

    Description:
        One successor per token in flight: Step(STEP_NIC, None, t, None)
        leading to (k, s2), for each (t, s2) of model.nic_steps(u, s) in its
        order (token name order, decision D2). The continuation does not
        change. A finished configuration (k == ()) has no NIC successors
        (decision D4).

    Input:
        u (Universe): the universe of the program.
        cfg (Config): the configuration (k, s).

    Output:
        list[tuple[Step, Config]]: one entry per token whose status in s is
        fly(_), sorted by token name; [] when k == () or no token is in
        flight.

    Requires:
        s belongs to u.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Spec:
        proposal Table 3 (row "NIC step"); docs/semantics.md sections 6
        and 9; decisions D2, D4.
    """
    # How to implement:
    #   1. k, s = cfg; if not k: return []
    #   2. return [(Step(STEP_NIC, None, t, None), (k, s2)) for t, s2 in nic_steps(u, s)]
    # Pitfalls:
    #   - NIC steps after the end change no verdict from s0, but finals would
    #     then contain states reached after the end, and compare.py's
    #     Result-1 check (c) fails on many random programs.
    #   - Never re-sort: model.nic_steps already gives Universe (name) order.
    #     Order by first appearance in the program is wrong (extra/nic_order).
    raise NotImplementedError("TODO(GG): explorer._nic_successors")


def _rebuild(
    parent: Dict[Config, Optional[Tuple[Config, Step]]], cfg: Config
) -> Tuple[Tuple[Step, ...], Tuple[State, ...]]:
    """Rebuild the path from the start configuration to cfg from the parent links.

    Description:
        Follow the parent links back from cfg to the start configuration
        (whose entry is None) and return the steps of that path in forward
        order, together with the state before each step.

    Input:
        parent (dict[Config, tuple[Config, Step] | None]): the BFS parent
            map: parent[c] == (previous configuration, step taken), and None
            for the start configuration.
        cfg (Config): a key of parent.

    Output:
        tuple[tuple[Step, ...], tuple[State, ...]]: (steps, states) with
        len(steps) == len(states); states[i] is the state of the
        configuration that steps[i] leaves. Both are () when cfg is the
        start configuration.

    Requires:
        Following the links from cfg reaches the start configuration (true
        for a map built by explore(): every link points to a configuration
        discovered earlier).

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        KeyError: if cfg, or a configuration on the way, is not in parent.

    Spec:
        proposal "Explorer" (parent links) and Software section;
        docs/semantics.md section 9.
    """
    # How to implement:
    #   1. steps = []; states = []; c = cfg
    #   2. while parent[c] is not None:
    #        prev, step = parent[c]
    #        steps.append(step); states.append(prev[1]); c = prev
    #   3. steps.reverse(); states.reverse()
    #   4. return tuple(steps), tuple(states)
    # Pitfalls:
    #   - Use a loop, not recursion: long runs would hit the recursion limit.
    #   - The state recorded for a step is the state BEFORE it (prev[1]);
    #     explore() appends the state of the configuration where the error
    #     happens.
    raise NotImplementedError("TODO(GG): explorer._rebuild")
