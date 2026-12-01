"""conftest.py -- shared pytest fixtures for every test file (no tests of its own).

Role:
    Defines, once, the values that several test files need: the repository
    root and the examples directory, a helper that parses inline program text,
    the two small universes of the Table 3 and wp tests, and a random
    generator with a fixed seed. pytest loads this file automatically before
    it collects tests/; test files never import it, they request a fixture by
    naming it as a parameter.

    Every fixture is a skeleton: until it is implemented it calls pytest.skip,
    so every test that requests it is reported as skipped with the reason
    "TODO(YX): conftest.<fixture>" (python -m pytest -rs lists them). Each
    docstring states the exact value the fixture must return.

    conftest.py holds NO specification data: expected outcomes are module-level
    constants of the test file that checks them. Values needed at collection
    time (for example the list of example files used by
    pytest.mark.parametrize) cannot come from fixtures either; those test
    files compute them at module level.

Depends on:
    pytest; cereal.lang (parse, Program); cereal.model (Universe); Python
    standard library (pathlib, random, textwrap, typing).

Must not import:
    cereal.checker, cereal.explorer, cereal.cli, cereal.compare: a shared
    fixture must never make every test file depend on one of the tools.

Public API:
    - RANDOM_SEED: the seed of the rng fixture.
    - EXAMPLE_SUBDIRS: the three example directories, in report order.
    - repo_root() -> Path: the repository root (the directory of pyproject.toml).
    - examples_dir(repo_root) -> Path: repo_root / "examples".
    - parse_src() -> Callable[[str], Program]: f(source) ==
      lang.parse(textwrap.dedent(source)).
    - u_1t1b() -> Universe: Universe(("t",), ("x",)); |S| = 3.
    - u_2t2b() -> Universe: Universe(("t", "u"), ("x", "y")); |S| = 25.
    - rng() -> random.Random: random.Random(RANDOM_SEED), a fresh one per test.

Spec:
    docs/architecture.md sections 6.2 (tests/conftest.py) and 7 (testing
    strategy); docs/spec-style.md section 5 (tests); docs/semantics.md
    section 4 (universes and state spaces).
"""

from __future__ import annotations

import random
import textwrap  # noqa: F401  (used by parse_src once implemented)
from pathlib import Path
from typing import Callable, Tuple

import pytest

from cereal import lang  # noqa: F401  (parse_src wraps lang.parse)
from cereal.lang import Program
from cereal.model import Universe

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

#: Seed of the rng fixture. Any fixed value works; changing it changes every
#: random draw of every test that uses rng, so change it only on purpose.
RANDOM_SEED = 521

#: The example directories below examples/, in the order of docs/architecture.md
#: section 7.3 (table: P0, extra: P1, coverage: P2).
EXAMPLE_SUBDIRS: Tuple[str, ...] = ("table", "extra", "coverage")


# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def repo_root() -> Path:
    """Return the root directory of the repository.

    Description:
        The directory that contains pyproject.toml, cereal/, tests/ and
        examples/, as an absolute path, independent of the current working
        directory.

    Input:
        None.

    Output:
        Path: the absolute, resolved path of the repository root, i.e. the
        parent of the directory of this file (tests/).

    Requires:
        This file lives at <repo>/tests/conftest.py.

    Modifies:
        Nothing.

    Effects:
        None (pure). (repo_root / "pyproject.toml").is_file() is True.

    Raises:
        None.

    Spec:
        docs/architecture.md sections 2 (repository layout) and 7.1 (the one
        command runs from the repository root).
    """
    # How to implement:
    #   1. return Path(__file__).resolve().parent.parent
    # Pitfalls:
    #   - Never use Path.cwd() or a relative path: pytest may be started from
    #     another directory (for example by an IDE), and the result must not
    #     depend on it.
    #   - resolve() also normalises Windows drive-letter case and symlinks, so
    #     paths built from it compare equal on every machine.
    pytest.skip("TODO(YX): conftest.repo_root")


@pytest.fixture(scope="session")
def examples_dir(repo_root: Path) -> Path:
    """Return the examples directory of the repository.

    Description:
        The directory that holds the example programs and their hand-computed
        goldens, in the subdirectories EXAMPLE_SUBDIRS (table/, extra/,
        coverage/).

    Input:
        repo_root (Path): the repo_root fixture.

    Output:
        Path: repo_root / "examples" (absolute).

    Requires:
        repo_root is the repository root.

    Modifies:
        Nothing.

    Effects:
        None (pure). For every name in EXAMPLE_SUBDIRS,
        (result / name).is_dir() is True.

    Raises:
        None.

    Spec:
        docs/architecture.md sections 2 and 7.3 (the examples and their
        rules).
    """
    # How to implement:
    #   1. return repo_root / "examples"
    # Pitfalls:
    #   - Do not glob here: tests that parametrize over the example files need
    #     the list at collection time, before any fixture runs, and compute it
    #     themselves at module level (sorted by POSIX path).
    pytest.skip("TODO(YX): conftest.examples_dir")


# ---------------------------------------------------------------------------
# Parsing
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def parse_src() -> Callable[[str], Program]:
    """Return a helper that parses inline program text.

    Description:
        Tests write small programs inline, sometimes as indented triple-quoted
        strings. The helper removes the common indentation and parses the text
        with lang.parse, so every test parses inline programs the same way.

    Input:
        None.

    Output:
        Callable[[str], Program]: a function f such that, for every str
        source, f(source) == lang.parse(textwrap.dedent(source)), and f raises
        lang.LangError exactly when that call does.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure). The line numbers of the returned Program are the
        physical lines of the dedented text: dedent never adds or removes a
        line, and a leading "\\n" makes line 1 an empty line.

    Raises:
        None (the returned function raises lang.LangError for a rejected
        program).

    Example:
        parse_src()("t = send(x)\\nx = 1\\n").body ==
        (Send(1, "t", "x"), Write(2, "x")).

    Spec:
        docs/semantics.md section 2 (syntax, line numbers); docs/architecture.md
        section 6.2 ("a helper that parses inline source text").
    """
    # How to implement:
    #   1. Define an inner function
    #          def _parse(source: str) -> Program:
    #              return lang.parse(textwrap.dedent(source))
    #   2. return _parse
    # Pitfalls:
    #   - Do not strip() the text: removing a leading newline would shift every
    #     line number by one, and tests compare exact lines.
    #   - Do not catch lang.LangError: tests of rejected programs rely on it.
    #   - Do not write the text to a file and call parse_file: inline sources
    #     must not depend on the file system or on encodings.
    pytest.skip("TODO(YX): conftest.parse_src")


# ---------------------------------------------------------------------------
# Universes
# ---------------------------------------------------------------------------


@pytest.fixture(scope="session")
def u_1t1b() -> Universe:
    """Return the universe of Table 3: one token t and one buffer x.

    Description:
        The universe of the proposal's Table 3 and of the worked wp examples
        (B, D, E, G, L1, ...). Its state space is S = {idle, fly(x), fin(x)},
        written in code as ((("idle", None),), (("fly", "x"),), (("fin", "x"),)).

    Input:
        None.

    Output:
        Universe: Universe(("t",), ("x",)); |S| = (1 + 2*1) ** 1 = 3.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure). Universe is a frozen dataclass, so one instance can be
        shared by every test of the session.

    Raises:
        None.

    Spec:
        proposal Table 3; docs/semantics.md sections 4 and 8.4 (worked
        examples).
    """
    # How to implement:
    #   1. return Universe(("t",), ("x",))
    # Pitfalls:
    #   - Build it directly, never with Universe.of(lang.parse(...)): the
    #     model and checker tests must not depend on the parser.
    pytest.skip("TODO(YX): conftest.u_1t1b")


@pytest.fixture(scope="session")
def u_2t2b() -> Universe:
    """Return the universe with two tokens (t, u) and two buffers (x, y).

    Description:
        The smallest universe in which every case of the generalized Table 3
        (decision D8) occurs: rule 1 through another token, rule 2 with
        another buffer, a send from fin(y), two NIC steps in token order (D2).
        A state is a pair (status of t, status of u).

    Input:
        None.

    Output:
        Universe: Universe(("t", "u"), ("x", "y")); |S| = (1 + 2*2) ** 2 = 25.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure); tokens and buffers are sorted by name, as lang.parse
        produces them.

    Raises:
        None.

    Spec:
        docs/semantics.md sections 4 and 5.2; decisions D2, D8.
    """
    # How to implement:
    #   1. return Universe(("t", "u"), ("x", "y"))
    # Pitfalls:
    #   - Keep the names sorted: the token order is the order of statuses
    #     inside a state and of NIC steps (D2); ("u", "t") would be a
    #     different universe and break the expected data of the tests.
    pytest.skip("TODO(YX): conftest.u_2t2b")


# ---------------------------------------------------------------------------
# Randomness
# ---------------------------------------------------------------------------


@pytest.fixture
def rng() -> random.Random:
    """Return a random generator with the fixed seed RANDOM_SEED.

    Description:
        The only source of randomness of the tests (random subsets of states,
        random postconditions, random choices among programs), so that every
        run of the one command makes the same draws on every machine.

    Input:
        None.

    Output:
        random.Random: a NEW generator, random.Random(RANDOM_SEED), in its
        initial state.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        Every test that requests rng gets its own generator in the same
        initial state, so its draws do not depend on other tests or on the
        test order.

    Raises:
        None.

    Spec:
        docs/architecture.md sections 6.2 ("fixed random seeds") and 7.1.
    """
    # How to implement:
    #   1. return random.Random(RANDOM_SEED)
    # Pitfalls:
    #   - Keep the default function scope: a session-scoped generator would be
    #     shared, and a test's draws would depend on the tests run before it.
    #   - Tests must never call the module-level functions of random (shared
    #     hidden state); random programs come from compare.program_rng.
    pytest.skip("TODO(YX): conftest.rng")
