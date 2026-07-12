"""Tests for auth path resolution."""

from pathlib import Path

from yt_music_mcp.auth import resolve_auth_file


def test_resolve_auth_file_explicit(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("YTMUSIC_AUTH_FILE", raising=False)
    target = tmp_path / "browser.json"
    assert resolve_auth_file(target) == target.resolve()


def test_resolve_auth_file_env(tmp_path: Path, monkeypatch) -> None:
    target = tmp_path / "from-env.json"
    monkeypatch.setenv("YTMUSIC_AUTH_FILE", str(target))
    assert resolve_auth_file() == target.resolve()
