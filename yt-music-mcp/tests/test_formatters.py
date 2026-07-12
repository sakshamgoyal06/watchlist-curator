"""Unit tests for response formatting helpers."""

from yt_music_mcp.client import format_album, format_artist, format_playlist, format_track


def test_format_track() -> None:
    item = {
        "title": "Time",
        "artists": [{"name": "Hans Zimmer"}, {"name": "Lisa Gerrard"}],
        "album": {"name": "Inception"},
        "videoId": "abc123",
        "duration": "4:35",
        "resultType": "song",
    }
    out = format_track(item)
    assert out["title"] == "Time"
    assert out["artists"] == ["Hans Zimmer", "Lisa Gerrard"]
    assert out["album"] == "Inception"
    assert out["videoId"] == "abc123"
    assert out["url"] == "https://music.youtube.com/watch?v=abc123"


def test_format_playlist() -> None:
    item = {
        "title": "Focus",
        "playlistId": "PLtest",
        "count": "42",
        "author": {"name": "Me"},
    }
    out = format_playlist(item)
    assert out["playlistId"] == "PLtest"
    assert out["url"].endswith("PLtest")


def test_format_artist() -> None:
    out = format_artist({"artist": "A.R. Rahman", "browseId": "UCxyz"})
    assert out["name"] == "A.R. Rahman"
    assert "UCxyz" in out["url"]


def test_format_album() -> None:
    out = format_album(
        {
            "title": "Random Access Memories",
            "artists": [{"name": "Daft Punk"}],
            "browseId": "MPREb_1",
            "year": "2013",
        }
    )
    assert out["title"] == "Random Access Memories"
    assert out["artists"] == ["Daft Punk"]
