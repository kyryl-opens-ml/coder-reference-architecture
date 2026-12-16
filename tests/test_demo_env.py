"""The local environment file: read, merged and written with care."""

import stat

import demo_env
import pytest


def test_a_written_file_reads_back_and_only_its_owner_can_read_it(tmp_path):
    path = tmp_path / "work" / "demo.env"
    demo_env.write_env(str(path), {"CODER_URL": "https://coder.example.com", "KEY": "a=b=c"})
    assert demo_env.read_env(str(path)) == {"CODER_URL": "https://coder.example.com", "KEY": "a=b=c"}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_comments_and_blank_lines_are_not_values(tmp_path):
    path = tmp_path / "demo.env"
    path.write_text("# a comment\n\nA=1\n  B = two \nnot a pair\n")
    assert demo_env.read_env(str(path)) == {"A": "1", "B": "two"}


def test_a_missing_file_is_an_empty_environment(tmp_path):
    assert demo_env.read_env(str(tmp_path / "nothing.env")) == {}


def test_a_value_the_shell_would_misread_survives_both_readers(tmp_path):
    """The Makefile sources the file with a shell and this script reads it itself:
    both must get the same value back."""
    import subprocess

    path = tmp_path / "demo.env"
    hard = {"PASSWORD": "it's $HOME & more #1", "SPACED": "two words", "PLAIN": "https://coder.example.com"}
    demo_env.write_env(str(path), hard)
    assert demo_env.read_env(str(path)) == hard
    for key, value in hard.items():
        seen = subprocess.run(["sh", "-c", f'. "{path}"; printf %s "${key}"'], capture_output=True, text=True).stdout
        assert seen == value


def test_a_hand_written_quoted_value_is_read_without_its_quotes(tmp_path):
    path = tmp_path / "demo.env"
    path.write_text("A='one two'\nB=\"three\"\nC=plain\nD='unfinished\n")
    assert demo_env.read_env(str(path)) == {"A": "one two", "B": "three", "C": "plain", "D": "'unfinished"}


def test_a_write_that_fails_leaves_the_old_file_whole(tmp_path, monkeypatch):
    path = str(tmp_path / "demo.env")
    demo_env.write_env(path, {"A": "old"})

    def no_room(src, dst):
        raise OSError("no space left on device")

    monkeypatch.setattr(demo_env.os, "replace", no_room)
    with pytest.raises(OSError):
        demo_env.write_env(path, {"A": "new"})
    assert demo_env.read_env(path) == {"A": "old"}
    assert [p.name for p in tmp_path.iterdir()] == ["demo.env"]  # no half-written copy left beside it
