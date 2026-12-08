"""Command line: print SAFE, or UNSAFE with the broken rule and a shortest failing run."""

import argparse
import sys
from pathlib import Path

from cereal.checker import wp
from cereal.explorer import explore
from cereal.lang import LangError, parse
from cereal.model import Model


def analyze(path, trace):
    """Checks one program file and returns what to print and the exit code.

    Runs the checker and the explorer and checks that they agree. The file is read as
    UTF-8.

    Args:
        path: The path of the program.
        trace: Whether to add the failing run step by step.

    Returns:
        tuple: (text, code). ``text`` is "SAFE", "UNSAFE (rule N), run ..." or
        "REJECTED <reason>"; ``code`` is 0, 1 or 2 to match.

    Raises:
        RuntimeError: If the checker and the explorer disagree.
    """
    try:
        source = path.read_text(encoding="utf-8-sig")
        prog = parse(source)
    except (OSError, ValueError, LangError) as err:
        return f"REJECTED {err}", 2
    model = Model(prog)
    failure, _ = explore(prog.body, model.start, model)
    if (model.start in wp(prog.body, model.states, model)) != (failure is None):
        raise RuntimeError(f"{path}: the checker and the explorer disagree")
    if failure is None:
        return "\033[32mSAFE\033[0m", 0 # Color SAFE green
    run = ", ".join( # Italicize "NIC x"
        f"\033[3m{s}\033[0m"
        if (s := str(label))[:4] == "NIC " and len(s[4:]) == 1 and s[4:].islower()
        else s
        for label, _ in failure.steps
    )
    lines = [f"\033[31mUNSAFE\033[0m \033[1m(rule {failure.rule})\033[0m, run {run}"] # Color UNSAFE red
    if trace:
        lines += _trace(failure, model, source.split("\n"))
    return "\n".join(lines), 1


def _trace(failure, model, source):
    """Formats a failing run with one line per step, starting from the start state.

    Each line shows the step (its source line, or the NIC step) and the state after it. The
    last line shows the broken rule instead.

    Args:
        failure: The Failure to print.
        model: The Model of the program.
        source: The program's source, as a list of lines.

    Returns:
        list: The lines of the trace, numbered from 0.
    """
    lines = []
    for i, (label, state) in enumerate([("start", model.start)] + failure.steps):
        step = label if isinstance(label, str) else f"line {label}: {source[label - 1].strip()}"
        after = (
            f"ERROR (rule {failure.rule}): {failure.why}"
            if state is None
            else " ".join(f"{token}={status}" for token, status in zip(model.tokens, state))
        )
        lines.append(f"{i}. {step} -> {after}")
    return lines


def main(argv=None):
    """Runs the command line tool on a program, or on every .py file in a folder.

    For a folder, files are searched recursively, and each result is printed after the file's path.

    Args:
        argv: The command line arguments.

    Returns:
        int: The highest exit code: 0 if all are SAFE, 1 if any is UNSAFE, 2 if any is
        REJECTED or missing.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="a program, or a folder of programs")
    parser.add_argument("--trace", action="store_true", help="print the failing run step by step")
    args = parser.parse_args(argv)
    folder = args.path.is_dir()
    worst = 0
    for file in sorted(args.path.rglob("*.py")) if folder else [args.path]:
      if folder and file == min(file.parent.glob("*.py")): # Print the name of the folder
          print(f"\n\033[4m{file.parent.name.replace('_', ' ').title()}:\033[0m")
      text, code = analyze(file, args.trace)
      print(f"{file.stem.replace('_', ' ').title()}: {text}" if folder else text) # Example name
      worst = max(worst, code)

    return worst


if __name__ == "__main__":
    sys.exit(main())
