"""__main__.py -- entry point of "python -m cereal": the command line of cli.py.

Role:
    Makes "python -m cereal FILE ..." behave exactly like
    "python -m cereal.cli FILE ..." and like the "cereal" console script of
    pyproject.toml: it calls cereal.cli.main() and exits with its return
    code (decision D13). It contains no logic of its own; output format,
    options and exit codes are all defined in cereal/cli.py.

    Importing this module (e.g. "import cereal.__main__" in a style test)
    only imports cereal.cli; main() runs only when the module is executed.

Depends on:
    cereal.cli (main only).

Must not import:
    Any other cereal module directly (everything goes through cereal.cli).

Public API:
    None (an entry point).

Spec:
    docs/semantics.md section 10 (output format and exit codes; decisions
    D12, D13); docs/architecture.md section 2 (repository layout, P2 file).
"""

from __future__ import annotations

from cereal.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
