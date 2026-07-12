"""Tests that MCP tools are registered and callable with a mocked client."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

from yt_music_mcp import server
from yt_music_mcp.client import reset_client_cache


@pytest.fixture(autouse=True)
def _clear_cache() -> None:
    reset_client_cache()
    yield
    reset_client_cache()


@pytest.fixture
def mock_client(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    client = MagicMock()
    monkeypatch.setattr(server, "get_client", lambda: client)
    return client


def test_tools_registered() -> None:
    tool_names = sorted(server.mcp._tool_manager._tools.keys())
    expected = {
        "search_music",
        "list_playlists",
        "get_playlist",
        "create_playlist",
        "add_songs_to_playlist",
        "remove_songs_from_playlist",
        "delete_playlist",
        "get_liked_songs",
        "get_library_songs",
        "get_library_artists",
        "get_artist",
        "get_album",
        "get_song",
        "get_lyrics",
        "get_song_radio",
        "get_charts",
        "explore_moods",
        "get_mood_playlists",
        "get_home",
        "get_listening_history",
        "get_account_info",
        "get_server_info",
    }
    assert expected.issubset(set(tool_names))
    assert len(tool_names) >= len(expected)


def test_search_music_tool(mock_client: MagicMock) -> None:
    mock_client.search.return_value = [
        {"title": "Song", "videoId": "v1", "artists": ["A"]}
    ]
    raw = server.search_music("query", filter="songs", limit=3)
    data = json.loads(raw)
    assert data["results"][0]["videoId"] == "v1"
    mock_client.search.assert_called_once_with(query="query", filter="songs", limit=3)


def test_create_playlist_tool(mock_client: MagicMock) -> None:
    mock_client.create_playlist.return_value = {
        "playlistId": "PLx",
        "title": "Mix",
        "url": "https://music.youtube.com/playlist?list=PLx",
    }
    raw = server.create_playlist("Mix", description="d", video_ids=["a"])
    data = json.loads(raw)
    assert data["playlistId"] == "PLx"


def test_add_songs_empty_rejected(mock_client: MagicMock) -> None:
    raw = server.add_songs_to_playlist("PLx", [])
    data = json.loads(raw)
    assert "error" in data
    mock_client.add_songs_to_playlist.assert_not_called()


def test_get_server_info_json() -> None:
    data = json.loads(server.get_server_info())
    assert data["name"] == "yt-music-mcp"
    assert "capabilities" in data
