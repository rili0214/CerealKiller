"""Command line: print SAFE, or UNSAFE with the broken rule and a shortest failing run."""

import argparse
import sys
from pathlib import Path

from cereal.checker import wp
from cereal.explorer import explore
from cereal.lang import LangError, parse
from cereal.model import Model


def analyze(path, trace):
    try:
        source = path.read_text(encoding="utf-8-sig")
        prog = parse(source)
    except (OSError, ValueError, LangError) as err:
        return f"REJECTED {err}", 2
    m = Model(prog)
    failure, _ = explore(prog.body, m.start, m)
    if (m.start in wp(prog.body, m.states, m)) != (failure is None):
        raise RuntimeError(f"{path}: the checker and the explorer disagree")
    if failure is None:
        return "SAFE", 0
    run = ", ".join(str(label) for label, _ in failure.steps)
    lines = [f"UNSAFE (rule {failure.rule}), run {run}"]
    if trace:
        lines += _trace(failure, m, source.split("\n"))
    return "\n".join(lines), 1


def _trace(failure, m, source):
    lines = []
    for i, (label, s) in enumerate([("start", m.start)] + failure.steps):
        step = label if isinstance(label, str) else f"line {label}: {source[label - 1].strip()}"
        after = (f"ERROR (rule {failure.rule}): {failure.why}" if s is None
                 else " ".join(f"{t}={status}" for t, status in zip(m.tokens, s)))
        lines.append(f"{i}. {step} -> {after}")
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path, help="a program, or a folder of programs")
    parser.add_argument("--trace", action="store_true", help="print the failing run step by step")
    args = parser.parse_args(argv)
    folder = args.path.is_dir()
    worst = 0
    for file in sorted(args.path.rglob("*.py")) if folder else [args.path]:
        text, code = analyze(file, args.trace)
        print(f"{file.as_posix()}: {text}" if folder else text)
        worst = max(worst, code)
    return worst


if __name__ == "__main__":
    sys.exit(main())
