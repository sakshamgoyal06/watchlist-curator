"""Tests for YTMusicClient with a mocked ytmusicapi backend."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

import pytest

from yt_music_mcp.client import YTMusicClient, reset_client_cache


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    reset_client_cache()
    yield
    reset_client_cache()


@pytest.fixture
def auth_file(tmp_path: Path) -> Path:
    path = tmp_path / "browser.json"
    path.write_text("{}", encoding="utf-8")
    return path


@pytest.fixture
def client(auth_file: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[YTMusicClient, MagicMock]:
    mock_yt = MagicMock()

    def fake_ytmusic(_auth: str) -> MagicMock:
        return mock_yt

    monkeypatch.setattr("yt_music_mcp.client.YTMusic", fake_ytmusic)
    return YTMusicClient(auth_file=auth_file), mock_yt


def test_search_songs(client: tuple[YTMusicClient, MagicMock]) -> None:
    yt_client, mock_yt = client
    mock_yt.search.return_value = [
        {
            "title": "Blinding Lights",
            "artists": [{"name": "The Weeknd"}],
            "videoId": "vid1",
            "resultType": "song",
            "duration": "3:20",
        }
    ]
    results = yt_client.search("blinding lights", filter="songs", limit=5)
    assert results[0]["videoId"] == "vid1"
    mock_yt.search.assert_called_once_with("blinding lights", filter="songs", limit=5)


def test_create_playlist(client: tuple[YTMusicClient, MagicMock]) -> None:
    yt_client, mock_yt = client
    mock_yt.create_playlist.return_value = "PLnew"
    out = yt_client.create_playlist("Road Trip", description="mix", video_ids=["a", "b"])
    assert out["playlistId"] == "PLnew"
    assert out["url"].endswith("PLnew")
    mock_yt.create_playlist.assert_called_once()


def test_get_playlist(client: tuple[YTMusicClient, MagicMock]) -> None:
    yt_client, mock_yt = client
    mock_yt.get_playlist.return_value = {
        "title": "Chill",
        "id": "PLchill",
        "description": "late night",
        "author": {"name": "me"},
        "trackCount": 1,
        "tracks": [
            {
                "title": "Weightless",
                "artists": [{"name": "Marconi Union"}],
                "videoId": "w1",
            }
        ],
    }
    out = yt_client.get_playlist("PLchill", limit=10)
    assert out["title"] == "Chill"
    assert out["tracks"][0]["videoId"] == "w1"


def test_add_songs(client: tuple[YTMusicClient, MagicMock]) -> None:
    yt_client, mock_yt = client
    mock_yt.add_playlist_items.return_value = {"status": "STATUS_SUCCEEDED"}
    out = yt_client.add_songs_to_playlist("PLx", ["v1", "v2"])
    assert out["status"] == "STATUS_SUCCEEDED"
    mock_yt.add_playlist_items.assert_called_once_with("PLx", ["v1", "v2"], duplicates=False)


def test_get_radio(client: tuple[YTMusicClient, MagicMock]) -> None:
    yt_client, mock_yt = client
    mock_yt.get_watch_playlist.return_value = {
        "playlistId": "RDvid",
        "tracks": [
            {"title": "Next", "artists": [{"name": "X"}], "videoId": "n1"},
        ],
    }
    out = yt_client.get_radio("seed", limit=10)
    assert out["seedVideoId"] == "seed"
    assert out["tracks"][0]["videoId"] == "n1"
    mock_yt.get_watch_playlist.assert_called_once_with(videoId="seed", radio=True, limit=10)


def test_remove_songs_none_found(client: tuple[YTMusicClient, MagicMock]) -> None:
    yt_client, mock_yt = client
    mock_yt.get_playlist.return_value = {"tracks": [{"videoId": "other", "title": "x"}]}
    out = yt_client.remove_songs_from_playlist("PLx", ["missing"])
    assert out["removed"] == []
    mock_yt.remove_playlist_items.assert_not_called()


def test_missing_auth_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("YTMUSIC_AUTH_FILE", raising=False)
    missing = tmp_path / "nope.json"
    with pytest.raises(FileNotFoundError):
        YTMusicClient(auth_file=missing)
