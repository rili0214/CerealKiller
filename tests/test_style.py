"""test_style.py -- the project's style rules as tests (the proposal's "style checks", P1).

Role:
    Enforces the checkable parts of docs/spec-style.md and the import graph
    of docs/architecture.md section 3.1 on every module under cereal/ and
    tests/, with the standard library only:
      - every module has the module docstring of spec-style section 1;
      - every class, function and method has a docstring, with the sections
        of spec-style section 2 (functions and methods, including test
        fixtures and helpers), section 3 (classes) or section 5 (test
        functions), in order;
      - "from __future__ import annotations" is the first statement after
        the module docstring (spec-style section 7, Python 3.9);
      - every .py and .expected file is ASCII with LF line endings (D12,
        spec-style section 6), and lines have at most 100 characters;
      - the import graph holds ({cli, compare} -> {checker, explorer} ->
        model -> lang, where A -> B means "A may import B and everything
        below B"; checker and explorer never import each other, nor do cli
        and compare; __main__ imports cli only; __init__ imports nothing),
        imports inside cereal/ are absolute, and cereal/ imports nothing but
        the standard library;
      - every module of cereal/ imports cleanly (no unimplemented function
        runs at import time).
    Together with ruff (pyproject.toml) this is YX's "style checks" of the
    proposal's work allocation.

    The checks read source files with ast instead of importing them (except
    test_module_imports_cleanly), so they also work while modules are
    unfinished; they judge form only, never behaviour.

Depends on:
    Python standard library (ast, importlib, re, sys, pathlib, typing);
    pytest.

Must not import:
    Any cereal module at import time: the checks parse the files with ast,
    so this file keeps working while a module is broken.
    test_module_imports_cleanly imports the modules by name, at test time.

Public API:
    None (pytest collects the test_* functions). Module constants:
    REPO_ROOT and the file lists (CEREAL_MODULES, TEST_MODULES, PY_MODULES,
    ASCII_FILES and their ids); the rule data MAX_LINE_LENGTH,
    REQUIRED_MODULE_SECTIONS, REQUIRED_FUNCTION_SECTIONS,
    OPTIONAL_FUNCTION_SECTIONS, FUNCTION_SECTION_ORDER,
    REQUIRED_CLASS_SECTIONS, REQUIRED_TEST_SECTIONS, TEST_FUNCTION_PREFIX,
    SECTION_HEADER_RE, ALLOWED_IMPORTS, STDLIB_FALLBACK, STDLIB_MODULES.

Spec:
    docs/spec-style.md sections 1, 2, 3 and 5 (docstrings), 6 (ASCII, LF)
    and 7 (future import, Python 3.9); docs/architecture.md sections 3.1
    (layers, import graph, standard library only, absolute imports, clean
    imports), 6.2 and 7.2; pyproject.toml ([tool.ruff] line-length = 100);
    decision D12 (ASCII only).
"""

from __future__ import annotations

import ast
import importlib  # noqa: F401  (used by test_module_imports_cleanly)
import re
import sys
from pathlib import Path
from typing import Dict, FrozenSet, List, Tuple, Union

import pytest

# ---------------------------------------------------------------------------
# Files (simple globbing at import time only)
# ---------------------------------------------------------------------------

#: The repository root (tests/ is one level below it).
REPO_ROOT: Path = Path(__file__).resolve().parent.parent

#: The modules of the package, sorted by POSIX path (same order on every OS).
CEREAL_MODULES: List[Path] = sorted((REPO_ROOT / "cereal").glob("*.py"), key=Path.as_posix)

#: The test modules, conftest.py included.
TEST_MODULES: List[Path] = sorted((REPO_ROOT / "tests").glob("*.py"), key=Path.as_posix)

#: Every Python module the docstring, future-import and line-length rules apply to.
PY_MODULES: List[Path] = CEREAL_MODULES + TEST_MODULES

#: Every file that must be ASCII with LF line endings: the Python files of
#: cereal/ and tests/, and the programs and goldens of examples/.
ASCII_FILES: List[Path] = sorted(
    list((REPO_ROOT / "cereal").glob("*.py"))
    + list((REPO_ROOT / "tests").glob("*.py"))
    + list((REPO_ROOT / "examples").glob("**/*.py"))
    + list((REPO_ROOT / "examples").glob("**/*.expected")),
    key=Path.as_posix,
)

#: pytest ids: paths relative to the repository root, e.g. "cereal/model.py".
CEREAL_IDS: List[str] = [path.relative_to(REPO_ROOT).as_posix() for path in CEREAL_MODULES]
TEST_IDS: List[str] = [path.relative_to(REPO_ROOT).as_posix() for path in TEST_MODULES]
PY_MODULE_IDS: List[str] = CEREAL_IDS + TEST_IDS
ASCII_FILE_IDS: List[str] = [path.relative_to(REPO_ROOT).as_posix() for path in ASCII_FILES]

#: Dotted names of the modules of cereal/ for importlib ("cereal" for __init__.py).
CEREAL_MODULE_NAMES: List[str] = [
    "cereal" if path.stem == "__init__" else f"cereal.{path.stem}" for path in CEREAL_MODULES
]

# ---------------------------------------------------------------------------
# Rule data (the specification of the style)
# ---------------------------------------------------------------------------

#: Maximum line length in characters (the same as [tool.ruff] line-length).
MAX_LINE_LENGTH = 100

#: Sections of a module docstring, in this order (docs/spec-style.md section 1).
REQUIRED_MODULE_SECTIONS: Tuple[str, ...] = (
    "Role",
    "Depends on",
    "Must not import",
    "Public API",
    "Spec",
)

#: Mandatory sections of a function or method docstring, in this order
#: (docs/spec-style.md section 2). Applies to every function and method of
#: cereal/ and to the fixtures and helpers of tests/.
REQUIRED_FUNCTION_SECTIONS: Tuple[str, ...] = (
    "Description",
    "Input",
    "Output",
    "Requires",
    "Modifies",
    "Effects",
    "Raises",
    "Spec",
)

#: Optional sections of a function docstring; each may appear at most once,
#: between Raises and Spec, in this order (docs/spec-style.md section 2).
OPTIONAL_FUNCTION_SECTIONS: Tuple[str, ...] = ("Example", "Complexity", "Notes")

#: The complete order of function sections: the headers of a function
#: docstring must be a subsequence of this tuple that contains every entry of
#: REQUIRED_FUNCTION_SECTIONS.
FUNCTION_SECTION_ORDER: Tuple[str, ...] = (
    REQUIRED_FUNCTION_SECTIONS[:7] + OPTIONAL_FUNCTION_SECTIONS + REQUIRED_FUNCTION_SECTIONS[7:]
)

#: Sections of a class docstring, exactly these in this order
#: (docs/spec-style.md section 3).
REQUIRED_CLASS_SECTIONS: Tuple[str, ...] = (
    "Description",
    "Attributes",
    "Representation invariant",
    "Abstraction function",
    "Mutability",
)

#: Sections of a test function docstring, exactly these in this order
#: (docs/spec-style.md section 5).
REQUIRED_TEST_SECTIONS: Tuple[str, ...] = (
    "Description",
    "Checks",
    "Setup",
    "Expected",
    "Spec",
)

#: A function of tests/ whose name starts with this prefix is a test function
#: (pytest's default python_functions); every other function there (fixtures,
#: helpers) follows the function rule of spec-style section 2.
TEST_FUNCTION_PREFIX = "test"

#: A section header: a line of a cleaned docstring (ast.get_docstring) that
#: starts in column 0 with a capital letter, holds only letters and spaces,
#: and ends with a colon, e.g. "Representation invariant:". Body lines are
#: indented, so they never match.
SECTION_HEADER_RE = re.compile(r"^([A-Z][A-Za-z ]*):[ \t]*$", re.MULTILINE)

#: The import graph of docs/architecture.md section 3.1, as data: for every
#: module of cereal/ (by file stem), the cereal modules it may import.
#:     L3 cli, compare  ->  L2 checker, explorer  ->  L1 model  ->  L0 lang
#: (A -> B: a module of layer A may import layer B and every layer below B).
#: checker and explorer never import each other; cli and compare never
#: import each other; nothing imports cli or compare, except __main__, which
#: imports cli only; __init__ imports no submodule. Tests may import any
#: cereal module and are not listed.
ALLOWED_IMPORTS: Dict[str, FrozenSet[str]] = {
    "__init__": frozenset(),
    "lang": frozenset(),
    "model": frozenset({"lang"}),
    "checker": frozenset({"lang", "model"}),
    "explorer": frozenset({"lang", "model"}),
    "cli": frozenset({"lang", "model", "checker", "explorer"}),
    "compare": frozenset({"lang", "model", "checker", "explorer"}),
    "__main__": frozenset({"cli"}),
}

#: The package's own top-level name; every other import of cereal/ must be a
#: standard-library module.
FIRST_PARTY = "cereal"

#: The public top-level modules of the Python 3.9 standard library, for Python
#: 3.9, which lacks sys.stdlib_module_names (new in 3.10). It is the 3.12 list
#: without tomllib (new in 3.11), plus the modules that 3.9 has and later
#: versions removed (asynchat, asyncore, binhex, distutils, formatter, imp,
#: parser, smtpd, symbol), plus __future__.
STDLIB_FALLBACK: FrozenSet[str] = frozenset(
    {
        "abc", "aifc", "antigravity", "argparse", "array", "ast", "asynchat", "asyncio",
        "asyncore", "atexit", "audioop", "base64", "bdb", "binascii", "binhex", "bisect",
        "builtins", "bz2", "calendar", "cgi", "cgitb", "chunk", "cmath", "cmd", "code", "codecs",
        "codeop", "collections", "colorsys", "compileall", "concurrent", "configparser",
        "contextlib", "contextvars", "copy", "copyreg", "cProfile", "crypt", "csv", "ctypes",
        "curses", "dataclasses", "datetime", "dbm", "decimal", "difflib", "dis", "distutils",
        "doctest", "email", "encodings", "ensurepip", "enum", "errno", "faulthandler", "fcntl",
        "filecmp", "fileinput", "fnmatch", "formatter", "fractions", "ftplib", "functools",
        "__future__", "gc", "genericpath", "getopt", "getpass", "gettext", "glob", "graphlib",
        "grp", "gzip", "hashlib", "heapq", "hmac", "html", "http", "idlelib", "imaplib", "imghdr",
        "imp", "importlib", "inspect", "io", "ipaddress", "itertools", "json", "keyword",
        "lib2to3", "linecache", "locale", "logging", "lzma", "mailbox", "mailcap", "marshal",
        "math", "mimetypes", "mmap", "modulefinder", "msilib", "msvcrt", "multiprocessing",
        "netrc", "nis", "nntplib", "nt", "ntpath", "nturl2path", "numbers", "opcode", "operator",
        "optparse", "os", "ossaudiodev", "parser", "pathlib", "pdb", "pickle", "pickletools",
        "pipes", "pkgutil", "platform", "plistlib", "poplib", "posix", "posixpath", "pprint",
        "profile", "pstats", "pty", "pwd", "py_compile", "pyclbr", "pydoc", "pydoc_data",
        "pyexpat", "queue", "quopri", "random", "re", "readline", "reprlib", "resource",
        "rlcompleter", "runpy", "sched", "secrets", "select", "selectors", "shelve", "shlex",
        "shutil", "signal", "site", "smtpd", "smtplib", "sndhdr", "socket", "socketserver",
        "spwd", "sqlite3", "sre_compile", "sre_constants", "sre_parse", "ssl", "stat",
        "statistics", "string", "stringprep", "struct", "subprocess", "sunau", "symbol",
        "symtable", "sys", "sysconfig", "syslog", "tabnanny", "tarfile", "telnetlib", "tempfile",
        "termios", "textwrap", "this", "threading", "time", "timeit", "tkinter", "token",
        "tokenize", "trace", "traceback", "tracemalloc", "tty", "turtle", "turtledemo", "types",
        "typing", "unicodedata", "unittest", "urllib", "uu", "uuid", "venv", "warnings", "wave",
        "weakref", "webbrowser", "winreg", "winsound", "wsgiref", "xdrlib", "xml", "xmlrpc",
        "zipapp", "zipfile", "zipimport", "zlib", "zoneinfo",
    }
)

#: The standard-library module names of the running interpreter:
#: sys.stdlib_module_names on Python 3.10 and later, STDLIB_FALLBACK on 3.9.
STDLIB_MODULES: FrozenSet[str] = frozenset(getattr(sys, "stdlib_module_names", STDLIB_FALLBACK))

#: A definition that needs a docstring.
Definition = Union[ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _parse(path: Path) -> ast.Module:
    """Parse one Python file of the repository without importing it.

    Description:
        Read the file as UTF-8 and parse it with ast, so that a module whose
        functions are unfinished (or would fail at import) can be inspected.

    Input:
        path (Path): a .py file below cereal/ or tests/.

    Output:
        ast.Module: the syntax tree of the file.

    Requires:
        The file exists.

    Modifies:
        Nothing (reads the file system only).

    Effects:
        None observable.

    Raises:
        UnicodeDecodeError: if the file is not UTF-8 (test_files_are_ascii_with_lf
            then shows the offending bytes).
        SyntaxError: if the file is not valid Python for the running
            interpreter.

    Spec:
        docs/spec-style.md section 7.
    """
    # How to implement:
    #   1. text = path.read_text(encoding="utf-8")
    #   2. return ast.parse(text, filename=path.as_posix())
    # Pitfalls:
    #   - Never import the module to inspect it: an unfinished module may
    #     raise at import, and importing runs code with side effects.
    raise NotImplementedError("TODO(YX): test_style._parse")


def _sections(doc: str) -> List[str]:
    """Return the section headers of a docstring, in order.

    Description:
        A section header is a line of the cleaned docstring that matches
        SECTION_HEADER_RE: it starts in column 0 with a capital letter,
        holds only letters and spaces, and ends with a colon. The summary
        line and the indented body lines are not headers.

    Input:
        doc (str): a docstring as returned by ast.get_docstring (cleaned:
            the common indentation removed).

    Output:
        list[str]: the header names without the colon, in order of
        appearance, duplicates kept.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Example:
        _sections("Sum.\\n\\nDescription:\\n    Text.\\n\\nSpec:\\n    S1")
        == ["Description", "Spec"].

    Spec:
        docs/spec-style.md sections 1, 2, 3 and 5.
    """
    # How to implement:
    #   1. return SECTION_HEADER_RE.findall(doc)
    # Pitfalls:
    #   - Use the cleaned docstring (ast.get_docstring(node), clean=True is
    #     the default): the raw string of a method has its headers indented
    #     by 8 spaces, which the column-0 rule would not see.
    raise NotImplementedError("TODO(YX): test_style._sections")


def _definitions(tree: ast.Module) -> List[Tuple[str, Definition]]:
    """List the classes, functions and methods of a module that need a docstring.

    Description:
        Every class, function and method, with its qualified name (e.g.
        "Checker.wp", "_Lowerer.lower_cond"), found by walking the module
        body and class bodies recursively, including definitions inside
        if/try/with blocks at those levels. Functions defined inside a
        function body (closures, the local function of
        compare.check_program, monkeypatch replacements in tests) are not
        listed: they are details of the function that contains them.

    Input:
        tree (ast.Module): a parsed module.

    Output:
        list[tuple[str, Definition]]: (qualified name, node) pairs in source
        order.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Example:
        For cereal/model.py the result starts with ("fly", <FunctionDef>),
        ("fin", <FunctionDef>), ("Universe", <ClassDef>),
        ("Universe.of", <FunctionDef>).

    Spec:
        docs/spec-style.md sections 2 and 3.
    """
    # How to implement:
    #   1. result = []; define a local walk(body, prefix):
    #        for node in body:
    #            ClassDef -> append (prefix + node.name, node); walk(node.body,
    #                        prefix + node.name + ".")
    #            FunctionDef / AsyncFunctionDef -> append (prefix + node.name,
    #                        node); do NOT descend into its body
    #            If / Try / With (and their else/finally/handler bodies) ->
    #                        walk each body with the same prefix
    #   2. walk(tree.body, ""); return result.
    # Pitfalls:
    #   - ast.walk would also visit nested functions; use the explicit walk.
    raise NotImplementedError("TODO(YX): test_style._definitions")


def _cereal_imports(tree: ast.Module) -> List[Tuple[int, str]]:
    """List the cereal modules a module imports, with the line of each import.

    Description:
        Every import statement anywhere in the tree (also inside functions,
        if blocks and "if TYPE_CHECKING:") is resolved to the cereal
        submodules it names:
          - "import cereal.model" and "from cereal.model import Universe"
            name model;
          - "from cereal import checker, explorer" names checker and
            explorer; a name that is not a key of ALLOWED_IMPORTS (such as
            __version__) names the package itself and is ignored;
          - "import cereal" names no submodule;
          - a relative import ("from . import model", "from .model import
            Universe") gives the name "." so that test_import_graph rejects
            it (imports inside cereal/ are absolute).

    Input:
        tree (ast.Module): a parsed module.

    Output:
        list[tuple[int, str]]: (line, module stem or ".") pairs, in source
        order, e.g. [(50, "lang")] for cereal/model.py.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Spec:
        docs/architecture.md section 3.1.
    """
    # How to implement:
    #   1. For node in ast.walk(tree):
    #        ast.Import: for alias in node.names: parts = alias.name.split(".");
    #            if parts[0] == FIRST_PARTY and len(parts) > 1:
    #                append (node.lineno, parts[1]).
    #        ast.ImportFrom with node.level > 0: append (node.lineno, ".").
    #        ast.ImportFrom with level 0: parts = (node.module or "").split(".");
    #            if parts[0] != FIRST_PARTY: skip;
    #            if len(parts) > 1: append (node.lineno, parts[1]);
    #            else: for alias in node.names: if alias.name in ALLOWED_IMPORTS:
    #                append (node.lineno, alias.name).
    #   2. Sort the pairs by line (ast.walk is breadth-first) and return them.
    raise NotImplementedError("TODO(YX): test_style._cereal_imports")


def _top_level_imports(tree: ast.Module) -> List[Tuple[int, str]]:
    """List the top-level package of every absolute import of a module.

    Description:
        "import os.path" gives "os"; "from collections import deque" gives
        "collections"; "from cereal.lang import Program" gives "cereal";
        "from __future__ import annotations" gives "__future__". Relative
        imports are skipped (test_import_graph reports them).

    Input:
        tree (ast.Module): a parsed module.

    Output:
        list[tuple[int, str]]: (line, top-level name) pairs in source order.

    Requires:
        None.

    Modifies:
        Nothing.

    Effects:
        None (pure).

    Raises:
        None.

    Spec:
        docs/architecture.md section 3.1 (standard library only).
    """
    # How to implement:
    #   1. For node in ast.walk(tree):
    #        ast.Import: append (node.lineno, alias.name.split(".")[0]) for
    #            every alias.
    #        ast.ImportFrom with level 0: append
    #            (node.lineno, node.module.split(".")[0]).
    #   2. Sort by line and return.
    raise NotImplementedError("TODO(YX): test_style._top_level_imports")


# ---------------------------------------------------------------------------
# Docstrings and the future import
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", PY_MODULES, ids=PY_MODULE_IDS)
def test_module_docstring(path: Path) -> None:
    """Every module has the module docstring of docs/spec-style.md section 1.

    Description:
        A module starts with a docstring: a one-line summary, then the
        sections Role, Depends on, Must not import, Public API and Spec, in
        this order.

    Checks:
        ast.get_docstring(tree) is non-empty; _sections(doc) ==
        list(REQUIRED_MODULE_SECTIONS).

    Setup:
        path: one module of PY_MODULES (cereal/ and tests/; parametrized,
        the id is the path relative to the repository root).

    Expected:
        Both hold.

    Spec:
        docs/spec-style.md section 1; docs/architecture.md section 6.2
        ("Every test file has a module docstring like the code").
    """
    # How to write:
    #   1. tree = _parse(path); doc = ast.get_docstring(tree).
    #   2. assert doc, f"{rel}: no module docstring".
    #   3. assert _sections(doc) == list(REQUIRED_MODULE_SECTIONS), showing
    #      both lists in the message.
    # Pitfalls:
    #   - The summary line of a module docstring ends with a period, never
    #     with a colon, or _sections would take it for a header.
    pytest.skip("TODO(YX): test_style.test_module_docstring")


@pytest.mark.parametrize("path", PY_MODULES, ids=PY_MODULE_IDS)
def test_future_import_is_first(path: Path) -> None:
    """The first statement after the module docstring is the future import.

    Description:
        "from __future__ import annotations" directly follows the module
        docstring in every module, so that annotations are never evaluated
        and the code runs on Python 3.9.

    Checks:
        tree.body[0] is the docstring (an ast.Expr holding a str constant)
        and tree.body[1] is an ast.ImportFrom with module "__future__",
        level 0 and exactly one name, "annotations".

    Setup:
        path: one module of PY_MODULES (parametrized).

    Expected:
        Both hold.

    Spec:
        docs/spec-style.md section 7.
    """
    # How to write:
    #   1. body = _parse(path).body; assert len(body) >= 2.
    #   2. assert isinstance(body[0], ast.Expr) and
    #      isinstance(body[0].value, ast.Constant) and
    #      isinstance(body[0].value.value, str).
    #   3. node = body[1]; assert isinstance(node, ast.ImportFrom) and
    #      node.module == "__future__" and node.level == 0 and
    #      [alias.name for alias in node.names] == ["annotations"].
    # Pitfalls:
    #   - Python itself requires future imports before any other statement,
    #     but it allows comments and other future imports in between; this
    #     rule is stricter on purpose (one fixed shape for every file).
    pytest.skip("TODO(YX): test_style.test_future_import_is_first")


@pytest.mark.parametrize("path", PY_MODULES, ids=PY_MODULE_IDS)
def test_every_definition_has_a_docstring(path: Path) -> None:
    """Every class, function and method has a docstring.

    Description:
        The proposal's "everyone writes docstrings": every class, function,
        method, pytest fixture, helper and test of cereal/ and tests/ has a
        docstring. Functions defined inside a function body are exempt (see
        _definitions).

    Checks:
        For every (name, node) of _definitions(_parse(path)):
        ast.get_docstring(node) is non-empty.

    Setup:
        path: one module of PY_MODULES (parametrized).

    Expected:
        No definition without a docstring; the message lists all of them.

    Spec:
        docs/spec-style.md sections 2, 3 and 5; proposal Section 4 ("everyone
        writes docstrings").
    """
    # How to write:
    #   1. missing = [name for name, node in _definitions(_parse(path))
    #                 if not ast.get_docstring(node)]
    #   2. assert missing == [], f"{rel}: no docstring: {missing}"
    pytest.skip("TODO(YX): test_style.test_every_definition_has_a_docstring")


@pytest.mark.parametrize("path", CEREAL_MODULES, ids=CEREAL_IDS)
def test_function_docstring_sections(path: Path) -> None:
    """Every function and method of cereal/ has the sections of spec-style section 2.

    Description:
        A function docstring has the sections Description, Input, Output,
        Requires, Modifies, Effects, Raises and Spec in this order,
        optionally Example, Complexity and Notes (in this order) between
        Raises and Spec, no other section, none twice.

    Checks:
        For every function and method of _definitions(tree) with headers
        found = _sections(doc): every header is in FUNCTION_SECTION_ORDER,
        found == [s for s in FUNCTION_SECTION_ORDER if s in found] (order,
        no duplicates), and set(REQUIRED_FUNCTION_SECTIONS) is a subset of
        set(found).

    Setup:
        path: one module of CEREAL_MODULES (parametrized).

    Expected:
        No offending function; the message lists each one with its headers.

    Spec:
        docs/spec-style.md section 2; docs/architecture.md section 6.
    """
    # How to write:
    #   1. bad = []
    #      for name, node in _definitions(_parse(path)):
    #          if isinstance(node, ast.ClassDef): continue
    #          doc = ast.get_docstring(node) or ""; found = _sections(doc)
    #          ok = (all(s in FUNCTION_SECTION_ORDER for s in found)
    #                and found == [s for s in FUNCTION_SECTION_ORDER if s in found]
    #                and set(REQUIRED_FUNCTION_SECTIONS) <= set(found))
    #          if not ok: bad.append(f"{name}: {found}")
    #   2. assert bad == [], "\n".join(bad).
    # Pitfalls:
    #   - Write "None." or "Nothing." instead of deleting a section: an empty
    #     Raises is still a section (spec-style section 2).
    #   - Methods count too, __init__ and __str__ included.
    pytest.skip("TODO(YX): test_style.test_function_docstring_sections")


@pytest.mark.parametrize("path", PY_MODULES, ids=PY_MODULE_IDS)
def test_class_docstring_sections(path: Path) -> None:
    """Every class has the sections of docs/spec-style.md section 3.

    Description:
        A class docstring has exactly the sections Description, Attributes,
        Representation invariant, Abstraction function and Mutability, in
        this order. This holds for
        dataclasses, exception classes and private classes alike.

    Checks:
        For every class of _definitions(tree):
        _sections(doc) == list(REQUIRED_CLASS_SECTIONS).

    Setup:
        path: one module of PY_MODULES (parametrized).

    Expected:
        No offending class; the message lists each one with its headers.

    Spec:
        docs/spec-style.md section 3.
    """
    # How to write:
    #   1. bad = []
    #      for name, node in _definitions(_parse(path)):
    #          if not isinstance(node, ast.ClassDef): continue
    #          doc = ast.get_docstring(node) or ""
    #          if _sections(doc) != list(REQUIRED_CLASS_SECTIONS):
    #              bad.append(f"{name}: {_sections(doc)}")
    #   2. assert bad == [], "\n".join(bad).
    # Pitfalls:
    #   - A class with nothing to say still writes "None." under Attributes
    #     or Representation invariant (model.Blocked does).
    pytest.skip("TODO(YX): test_style.test_class_docstring_sections")


@pytest.mark.parametrize("path", TEST_MODULES, ids=TEST_IDS)
def test_test_module_function_sections(path: Path) -> None:
    """Tests have the sections of spec-style section 5; fixtures and helpers those of section 2.

    Description:
        In tests/, a test function (name starting with TEST_FUNCTION_PREFIX)
        has exactly the sections Description, Checks, Setup, Expected and
        Spec, in this order. Every other function there (pytest
        fixtures, helpers) is ordinary code and follows the function rule
        of test_function_docstring_sections.

    Checks:
        For every function of _definitions(tree): if its name starts with
        TEST_FUNCTION_PREFIX, _sections(doc) == list(REQUIRED_TEST_SECTIONS);
        otherwise its headers satisfy the rule of
        test_function_docstring_sections.

    Setup:
        path: one module of TEST_MODULES (parametrized; conftest.py
        included).

    Expected:
        No offending function; the message lists each one with its headers.

    Spec:
        docs/spec-style.md sections 2 and 5; docs/architecture.md section
        6.2.
    """
    # How to write:
    #   1. Loop over the functions of _definitions(_parse(path)) as in
    #      test_function_docstring_sections, choosing the rule by name:
    #      name.split(".")[-1].startswith(TEST_FUNCTION_PREFIX) -> the test
    #      rule (exact tuple equality); otherwise -> the function rule.
    #   2. assert the list of offenders is empty.
    # Pitfalls:
    #   - Methods of a test class (if anyone writes one) are tests when their
    #     own name starts with "test"; use the last part of the qualified
    #     name.
    pytest.skip("TODO(YX): test_style.test_test_module_function_sections")


# ---------------------------------------------------------------------------
# Characters and lines
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("path", ASCII_FILES, ids=ASCII_FILE_IDS)
def test_files_are_ascii_with_lf(path: Path) -> None:
    """Every .py and .expected file is ASCII with LF line endings.

    Description:
        Windows consoles crash on non-ASCII output when stdout is piped, and
        BOMs, GBK or UTF-16 files break the tools, so every Python file of
        cereal/ and tests/ and every program and golden of examples/ is pure
        ASCII (hence no BOM) with LF line endings: write "s0", "{}", "in",
        "subset of" and "->", never Greek letters or set symbols.

    Checks:
        data = path.read_bytes(): data.isascii() and b"\\r" not in data.

    Setup:
        path: one file of ASCII_FILES (parametrized).

    Expected:
        Both hold; the message gives the line and column of the first
        offending byte.

    Spec:
        docs/spec-style.md section 6; decision D12; docs/architecture.md
        section 8 (Windows notes); .gitattributes (eol=lf).
    """
    # How to write:
    #   1. data = path.read_bytes()
    #   2. For the first byte b > 127 (if any): line = data.count(b"\n", 0, i) + 1,
    #      column = i - (data.rfind(b"\n", 0, i) + 1) + 1; fail with
    #      f"{rel}:{line}:{column}: non-ASCII byte 0x{b:02x}".
    #   3. assert b"\r" not in data, f"{rel}: CR line endings".
    # Pitfalls:
    #   - Read bytes: decoding with "utf-8" would accept exactly the
    #     characters this test must reject, and a BOM would be hidden by
    #     "utf-8-sig".
    #   - Text that must contain a non-ASCII character (tests of the CLI's
    #     escaping) uses escapes such as "\u4e2d" in the source, which is
    #     ASCII.
    pytest.skip("TODO(YX): test_style.test_files_are_ascii_with_lf")


@pytest.mark.parametrize("path", PY_MODULES, ids=PY_MODULE_IDS)
def test_line_length(path: Path) -> None:
    """No line of cereal/ or tests/ is longer than MAX_LINE_LENGTH characters.

    Description:
        The same limit as ruff's line-length in pyproject.toml, checked here
        as well so that the one command (python -m pytest) enforces it even
        where ruff is not installed. Examples are exempt: their "# Why:"
        comments may be long.

    Checks:
        Every line of path.read_text(encoding="utf-8").splitlines() has
        len(line) <= MAX_LINE_LENGTH.

    Setup:
        path: one module of PY_MODULES (parametrized).

    Expected:
        No long line; the message lists "line N: length" for each.

    Spec:
        pyproject.toml ([tool.ruff] line-length = 100); docs/spec-style.md.
    """
    # How to write:
    #   1. long = [f"line {i}: {len(line)}" for i, line in
    #              enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
    #              if len(line) > MAX_LINE_LENGTH]
    #   2. assert long == [], f"{rel}: {long}".
    # Pitfalls:
    #   - Count characters of the line without its newline; splitlines()
    #     already drops it.
    pytest.skip("TODO(YX): test_style.test_line_length")


# ---------------------------------------------------------------------------
# Imports
# ---------------------------------------------------------------------------


def test_import_table_covers_every_module() -> None:
    """ALLOWED_IMPORTS lists exactly the modules of cereal/.

    Description:
        A new module must be placed in the import graph explicitly (and
        documented in docs/architecture.md section 3.1) before it can pass
        test_import_graph; a removed module must leave the table.

    Checks:
        sorted(path.stem for path in CEREAL_MODULES) == sorted(ALLOWED_IMPORTS).

    Setup:
        CEREAL_MODULES and ALLOWED_IMPORTS (module constants).

    Expected:
        Equality (the 8 files __init__, __main__, lang, model, checker,
        explorer, cli, compare).

    Spec:
        docs/architecture.md sections 2 and 3.1.
    """
    # How to write:
    #   1. assert sorted(path.stem for path in CEREAL_MODULES) == sorted(ALLOWED_IMPORTS)
    pytest.skip("TODO(YX): test_style.test_import_table_covers_every_module")


@pytest.mark.parametrize("path", CEREAL_MODULES, ids=CEREAL_IDS)
def test_import_graph(path: Path) -> None:
    """Every module of cereal/ imports only the cereal modules the layer graph allows.

    Description:
        lang imports no cereal module; model imports only lang; checker and
        explorer import only lang and model (never each other); cli and
        compare import only lang, model, checker and explorer (never each
        other); nothing imports cli or compare, except __main__, which
        imports cli only; __init__ imports no submodule. Imports inside
        cereal/ are absolute. Every import counts, also one inside a
        function.

    Checks:
        For every (line, name) of _cereal_imports(_parse(path)):
        name != "." and name in ALLOWED_IMPORTS[path.stem].

    Setup:
        path: one module of CEREAL_MODULES (parametrized).

    Expected:
        No forbidden import; the message gives "line N: name" for each.

    Spec:
        docs/architecture.md section 3.1 (the import graph; acyclic);
        docs/semantics.md section 1 and proposal Result 2 (the two tools
        share only model.py); the "Must not import" section of every module
        docstring.
    """
    # How to write:
    #   1. allowed = ALLOWED_IMPORTS[path.stem]
    #   2. bad = [f"line {line}: {name}" for line, name in _cereal_imports(_parse(path))
    #             if name == "." or name not in allowed]
    #   3. assert bad == [], f"{rel} may import only {sorted(allowed)}: {bad}".
    # Pitfalls:
    #   - A lazy import inside a function is still an edge of the graph: a
    #     checker that imports the explorer "only in one function" breaks the
    #     independence that compare.py relies on (Result 2).
    pytest.skip("TODO(YX): test_style.test_import_graph")


@pytest.mark.parametrize("path", CEREAL_MODULES, ids=CEREAL_IDS)
def test_standard_library_only(path: Path) -> None:
    """cereal/ imports nothing but the standard library and itself.

    Description:
        The tool has no runtime dependencies (pyproject.toml lists
        dependencies = []): every import of cereal/ is either the package
        itself or a standard-library module of the running interpreter.

    Checks:
        For every (line, name) of _top_level_imports(_parse(path)):
        name == FIRST_PARTY or name in STDLIB_MODULES.

    Setup:
        path: one module of CEREAL_MODULES (parametrized).

    Expected:
        No other import; the message gives "line N: name" for each.

    Spec:
        docs/architecture.md section 3.1 ("cereal/ uses the Python standard
        library only"); pyproject.toml (dependencies = []).
    """
    # How to write:
    #   1. bad = [f"line {line}: {name}" for line, name in
    #             _top_level_imports(_parse(path))
    #             if name != FIRST_PARTY and name not in STDLIB_MODULES]
    #   2. assert bad == [], f"{rel}: not in the standard library: {bad}".
    # Pitfalls:
    #   - On Python 3.9, STDLIB_MODULES is the hand-written STDLIB_FALLBACK;
    #     if a genuine standard-library module fails only there, add it to
    #     the fallback list instead of weakening the test.
    #   - typing_extensions, attrs, numpy and the like are NOT standard
    #     library, even when installed.
    pytest.skip("TODO(YX): test_style.test_standard_library_only")


@pytest.mark.parametrize("name", CEREAL_MODULE_NAMES, ids=CEREAL_MODULE_NAMES)
def test_module_imports_cleanly(name: str) -> None:
    """Every module of cereal/ imports without error, even while unfinished.

    Description:
        No module calls an unimplemented function (or does any other work
        that can fail) at import time, so every module of the skeleton
        imports cleanly and the other tests can collect it. Importing
        cereal.__main__ must not run the command line.

    Checks:
        importlib.import_module(name) returns a module object without
        raising.

    Setup:
        name: one of CEREAL_MODULE_NAMES ("cereal", "cereal.lang", ...,
        "cereal.__main__"; parametrized).

    Expected:
        No exception. Importing cereal.__main__ only imports cereal.cli:
        main() runs only under if __name__ == "__main__".

    Spec:
        docs/architecture.md section 3.1 ("No module calls an unimplemented
        function at import time"); cereal/__main__.py module docstring.
    """
    # How to write:
    #   1. module = importlib.import_module(name)
    #   2. assert module.__name__ == name.
    # Pitfalls:
    #   - pyproject.toml sets pythonpath = ["."], so the repository's own
    #     cereal package is imported, not an installed copy; check
    #     Path(module.__file__).resolve() is below REPO_ROOT if in doubt.
    pytest.skip("TODO(YX): test_style.test_module_imports_cleanly")
