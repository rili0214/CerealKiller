"""Tests for the command line: every example, the trace, exit codes and the cross-check."""

from pathlib import Path

import pytest

from cereal.cli import main

EXAMPLES = Path(__file__).parents[1] / "examples"

# Remove extraneous bash escape codes that prettify CLI output
def plain(text):
    for code in ("\033[0m", "\033[1m", "\033[3m", "\033[4m", "\033[31m", "\033[32m"):
        text = text.replace(code, "")
    return text

def test_examples(capsys):
    assert main([str(EXAMPLES)]) == 1
    expected = []
    for path in sorted(EXAMPLES.rglob("*.py")):
        if path == min(path.parent.glob("*.py")):
            expected += ["", f"{path.parent.name.replace('_', ' ').title()}:"]
        expected.append(f"{path.stem.replace('_', ' ').title()}: {path.with_suffix('.expected').read_text().strip()}")
    assert plain(capsys.readouterr().out).splitlines() == expected


def test_trace(capsys):
    assert main([str(EXAMPLES / "extra/nic_before_test.py"), "--trace"]) == 1
    assert plain(capsys.readouterr().out).splitlines() == [
        "UNSAFE (rule 2), run 1, NIC t, 2, 3, 4",
        "0. start -> t=idle u=idle",
        "1. line 1: t = send(x) -> t=fly(x) u=idle",
        "2. NIC t -> t=fin(x) u=idle",
        "3. line 2: if done(t): -> t=fin(x) u=idle",
        "4. line 3: u = send(y) -> t=fin(x) u=fly(y)",
        "5. line 4: u = send(y) -> ERROR (rule 2): u is reused while u=fly(y)",
    ]


@pytest.mark.parametrize("content, code, answer", [
    (b"\xef\xbb\xbfx = 1", 0, "SAFE"),
    (b"t = send(x)\nx = 1", 1, "UNSAFE (rule 1), run 1, 2"),
    (b"x += 1", 2, "REJECTED line 1: unsupported statement"),
    (b"\xff", 2, "REJECTED"),
])
def test_exit_codes(tmp_path, capsys, content, code, answer):
    file = tmp_path / "a.py"
    file.write_bytes(content)
    assert main([str(file)]) == code
    assert plain(capsys.readouterr().out).startswith(answer)


def test_missing_file(tmp_path):
    assert main([str(tmp_path / "a.py")]) == 2


def test_disagreement(monkeypatch):
    monkeypatch.setattr("cereal.cli.wp", lambda block, post, m: set())
    with pytest.raises(RuntimeError):
        main([str(EXAMPLES / "table/D.py")])
