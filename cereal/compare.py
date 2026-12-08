"""Random testing: the checker and the explorer must agree on random programs."""

import argparse
import random
import sys
from collections import Counter

from cereal.checker import wp
from cereal.explorer import explore
from cereal.lang import parse
from cereal.model import Model

ACTIONS = ["{x} = 1", "{t} = send({x})", "wait({t})", "pass"]
CONDS = [
    "True",
    "False",
    "maybe()",
    "done({t})",
    "not done({t})",
    "done({t}) and maybe()",
    "done({t}) or done({u})",
    "not done({t}) and done({u})",
]


def random_block(rng, depth=0):
    """Returns the lines of a random block of 1 to 4 statements.

    Statements use the tokens t and u and the buffers x and y. Ifs and loops are only made
    at depths 0 and 1, so blocks nest at most two levels deep.

    Args:
        rng: The random.Random to draw from.
        depth: How deeply this block is nested.

    Returns:
        list: Source lines, with nested blocks indented by four spaces.
    """
    lines = []
    for _ in range(rng.randint(1, 4)):
        t, u = rng.sample("tu", 2)
        kind = rng.choice(["action", "action", "action", "if", "while"]) if depth < 2 else "action"
        if kind == "action":
            lines.append(rng.choice(ACTIONS).format(t=t, x=rng.choice("xy")))
            continue
        lines.append(f"{kind} {rng.choice(CONDS).format(t=t, u=u)}:")
        lines += ["    " + line for line in random_block(rng, depth + 1)]
        if kind == "if":
            lines += ["else:"] + ["    " + line for line in random_block(rng, depth + 1)]
    return lines


def check(source, rng):
    """Checks one program with both tools and tells whether they agree.

    For every start state the explorer is run once. For two postconditions (all states, and a
    random set), wp must be exactly the states from which the explorer finds no failure and
    every final state is in the postcondition.

    Args:
        source: The program's source code.
        rng: The random.Random used to pick the random postcondition.

    Returns:
        tuple: (verdict, agree). ``verdict`` is "SAFE" or "rule N" from the normal start
        state; ``agree`` is True if the tools agree for both postconditions.
    """
    prog = parse(source)
    model = Model(prog)
    runs = {state: explore(prog.body, state, model) for state in sorted(model.states)}
    agree = True
    for post in (model.states, {state for state in runs if rng.random() < 0.5}):
        fine = {
            state for state, (failure, finals) in runs.items() if failure is None and finals <= post
        }
        agree = agree and wp(prog.body, post, model) == fine
    failure, _ = runs[model.start]
    return f"rule {failure.rule}" if failure else "SAFE", agree


def main(argv=None):
    """Compares the tools on random programs and prints the verdicts and mismatches.

    Every program on which the tools disagree is printed.

    Args:
        argv: The command line arguments; None means sys.argv.

    Returns:
        int: 1 if any program had a mismatch, otherwise 0.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--n", type=int, default=2000, help="number of random programs")
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args(argv)
    rng = random.Random(args.seed)
    verdicts, mismatches = Counter(), 0
    for _ in range(args.n):
        source = "\n".join(random_block(rng))
        verdict, agree = check(source, rng)
        verdicts[verdict] += 1
        if not agree:
            mismatches += 1
            print(f"MISMATCH\n{source}\n")
    print(", ".join(f"{verdict}: {count}" for verdict, count in sorted(verdicts.items())))
    print(f"{args.n} programs, {mismatches} mismatches")
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
