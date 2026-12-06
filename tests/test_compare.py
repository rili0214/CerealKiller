"""Tests for random testing: the tools agree, and a broken checker is noticed."""

from cereal.compare import main


def test_tools_agree(capsys):
    assert main(["--n", "2000", "--seed", "0"]) == 0
    assert capsys.readouterr().out == ("SAFE: 1352, rule 1: 275, rule 2: 373\n"
                                       "2000 programs, 0 mismatches\n")


def test_broken_checker_is_noticed(monkeypatch):
    monkeypatch.setattr("cereal.checker.pre_nic", lambda good, m: good)
    assert main(["--n", "100"]) == 1
