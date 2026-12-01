"""__init__.py -- the cereal package (Cereal Killer): the six modules of Figure 1.

Role:
    Package marker and version of the CS521 final project "Cereal Killer", a
    static checker for writes to in-flight buffers in zero-copy sends. Given
    a program in a small Python subset (t = send(x), wait(t), done(t),
    maybe(), x = e, pass, if/elif/else, while), the tool answers SAFE if no
    run, under any timing of the NIC, writes a buffer that a send may still
    read (rule 1) or starts a send with a token whose previous send may still
    be in flight (rule 2); otherwise it answers UNSAFE with the broken rule
    and a shortest run that breaks it.

    One semantics is implemented twice -- backwards and compositionally in
    checker.py (weakest preconditions), forwards and step by step in
    explorer.py (breadth-first search) -- and each checks the other. The
    modules are the layers of Figure 1 of the proposal; the import graph is
    acyclic and tests/test_style.py enforces it:
        L0  lang.py      program text -> AST (the only user of Python's ast)
        L1  model.py     states, Table 3, test values, NIC steps (shared)
        L2  checker.py   wp(P, Q) with greatest fixpoints -> SAFE?
            explorer.py  BFS with parent links -> shortest error run
                         (checker and explorer never import each other)
        L3  cli.py       SAFE / UNSAFE (rule N), run ...; --trace, --check
            compare.py   random programs on which the two tools must agree
                         (cli and compare never import each other)

    How to run, from the repository root (Windows: "py" instead of "python";
    macOS/Linux: possibly "python3"):
        python -m cereal.cli examples/table/W.py           one program
        python -m cereal.cli examples/table/W.py --trace   the run, step by step
        python -m cereal.cli examples --check              every golden output
        python -m cereal examples/table/B.py               same as cereal.cli
        python -m cereal.compare --n 2000 --seed 0         random agreement
        python -m pytest                                   the one command

    This file deliberately imports none of the submodules: "import cereal"
    stays cheap and free of cycles, and "python -m cereal.cli" does not
    trigger runpy's warning about a module that was imported before being
    run as __main__.

Depends on:
    Nothing (not even the standard library).

Must not import:
    Any cereal submodule (lang, model, checker, explorer, cli, compare).

Public API:
    - __version__: the package version, "0.1.0" (the same as pyproject.toml).
    - __all__: the names of the six modules of Figure 1; import them
      explicitly, e.g. "from cereal import lang" or "import cereal.cli".

Spec:
    proposal Figure 1 and Section 3 ("Software"); docs/architecture.md
    sections 1 (overview), 2 (repository layout) and 3 (layers and import
    graph).
"""

from __future__ import annotations

__version__ = "0.1.0"

# Submodule names; deliberately NOT imported here (see the module docstring).
__all__ = ["lang", "model", "checker", "explorer", "cli", "compare"]  # noqa: F822
