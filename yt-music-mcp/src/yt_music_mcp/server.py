"""YouTube Music MCP server — stdio transport for Cursor / Claude / other hosts."""

from __future__ import annotations

import json
from typing import Any, Literal

from mcp.server.fastmcp import FastMCP

from . import __version__
from .auth import resolve_auth_file
from .client import YTMusicClient, get_client, reset_client_cache

mcp = FastMCP(
    "yt-music-mcp",
    instructions=(
        "YouTube Music MCP server. Search music, manage playlists, browse "
        "library/liked songs, charts, moods, radio, lyrics, and listening history. "
        "Prefer search_music to obtain videoIds before adding tracks to playlists."
    ),
)


def _client() -> YTMusicClient:
    return get_client()


def _dump(data: Any) -> str:
    return json.dumps(data, indent=2, ensure_ascii=False, default=str)


@mcp.tool()
def get_server_info() -> str:
    """Return server version, auth path, and capability summary."""
    auth = resolve_auth_file()
    return _dump(
        {
            "name": "yt-music-mcp",
            "version": __version__,
            "authFile": str(auth),
            "authPresent": auth.exists(),
            "transport": "stdio",
            "capabilities": [
                "search",
                "playlists",
                "library",
                "liked_songs",
                "charts",
                "moods",
                "radio",
                "lyrics",
                "history",
                "home",
            ],
        }
    )


@mcp.tool()
def search_music(
    query: str,
    filter: Literal["songs", "videos", "albums", "artists", "playlists", "community_playlists"]
    | None = "songs",
    limit: int = 10,
) -> str:
    """Search YouTube Music for songs, albums, artists, or playlists.

    Args:
        query: Search text (song, artist, album, mood, etc.).
        filter: Optional result type filter. Use None for mixed results.
        limit: Max results (1-50).
    """
    limit = max(1, min(limit, 50))
    results = _client().search(query=query, filter=filter, limit=limit)
    return _dump({"query": query, "filter": filter, "results": results})


@mcp.tool()
def list_playlists(limit: int = 50) -> str:
    """List playlists in the authenticated user's YouTube Music library."""
    limit = max(1, min(limit, 100))
    return _dump({"playlists": _client().list_playlists(limit=limit)})


@mcp.tool()
def get_playlist(playlist_id: str, limit: int = 100) -> str:
    """Get playlist metadata and tracks.

    Args:
        playlist_id: YouTube Music playlist ID (e.g. PLxxxx or VLPL...).
        limit: Max tracks to return.
    """
    limit = max(1, min(limit, 500))
    return _dump(_client().get_playlist(playlist_id=playlist_id, limit=limit))


@mcp.tool()
def create_playlist(
    title: str,
    description: str = "",
    privacy_status: Literal["PUBLIC", "PRIVATE", "UNLISTED"] = "PRIVATE",
    video_ids: list[str] | None = None,
) -> str:
    """Create a new playlist, optionally seeding it with video IDs.

    Args:
        title: Playlist name.
        description: Optional description.
        privacy_status: PUBLIC, PRIVATE, or UNLISTED.
        video_ids: Optional list of YouTube video IDs to add immediately.
    """
    return _dump(
        _client().create_playlist(
            title=title,
            description=description,
            privacy_status=privacy_status,
            video_ids=video_ids,
        )
    )


@mcp.tool()
def add_songs_to_playlist(playlist_id: str, video_ids: list[str]) -> str:
    """Add songs to an existing playlist by video ID.

    Args:
        playlist_id: Target playlist ID.
        video_ids: One or more YouTube video IDs from search_music / get_song.
    """
    if not video_ids:
        return _dump({"error": "video_ids must not be empty"})
    return _dump(_client().add_songs_to_playlist(playlist_id, video_ids))


@mcp.tool()
def remove_songs_from_playlist(playlist_id: str, video_ids: list[str]) -> str:
    """Remove songs from a playlist by video ID.

    Args:
        playlist_id: Target playlist ID.
        video_ids: Video IDs to remove.
    """
    if not video_ids:
        return _dump({"error": "video_ids must not be empty"})
    return _dump(_client().remove_songs_from_playlist(playlist_id, video_ids))


@mcp.tool()
def delete_playlist(playlist_id: str) -> str:
    """Delete a playlist. This cannot be undone."""
    return _dump(_client().delete_playlist(playlist_id))


@mcp.tool()
def get_liked_songs(limit: int = 50) -> str:
    """Return liked/thumbs-up songs from the user's library."""
    limit = max(1, min(limit, 200))
    return _dump(_client().get_liked_songs(limit=limit))


@mcp.tool()
def get_library_songs(limit: int = 50) -> str:
    """Return songs saved in the user's YouTube Music library."""
    limit = max(1, min(limit, 200))
    return _dump({"songs": _client().get_library_songs(limit=limit)})


@mcp.tool()
def get_library_artists(limit: int = 25) -> str:
    """Return artists from the user's library, ranked by listening."""
    limit = max(1, min(limit, 100))
    return _dump({"artists": _client().get_library_artists(limit=limit)})


@mcp.tool()
def get_artist(channel_id: str) -> str:
    """Get artist details, top songs, and albums by channel/browse ID."""
    return _dump(_client().get_artist(channel_id))


@mcp.tool()
def get_album(browse_id: str) -> str:
    """Get album details and track listing by browse ID (usually MPREb_...)."""
    return _dump(_client().get_album(browse_id))


@mcp.tool()
def get_song(video_id: str) -> str:
    """Get detailed metadata for a single song/video ID."""
    return _dump(_client().get_song(video_id))


@mcp.tool()
def get_lyrics(video_id: str) -> str:
    """Fetch lyrics for a song when YouTube Music provides them."""
    return _dump(_client().get_lyrics(video_id))


@mcp.tool()
def get_song_radio(video_id: str, limit: int = 25) -> str:
    """Build a radio/similar-songs playlist seeded from a video ID.

    Uses YouTube Music's watch playlist radio engine.
    """
    limit = max(1, min(limit, 50))
    return _dump(_client().get_radio(video_id=video_id, limit=limit))


@mcp.tool()
def get_charts(country: str = "US") -> str:
    """Get trending charts for a country code (ISO 3166-1 alpha-2)."""
    return _dump(_client().get_charts(country=country.upper()))


@mcp.tool()
def explore_moods() -> str:
    """List YouTube Music mood & genre categories (for smart playlists)."""
    return _dump(_client().get_mood_categories())


@mcp.tool()
def get_mood_playlists(params: str) -> str:
    """List playlists for a mood/genre category params token from explore_moods."""
    return _dump({"playlists": _client().get_mood_playlists(params)})


@mcp.tool()
def get_home(limit: int = 3) -> str:
    """Return personalized YouTube Music home feed sections."""
    limit = max(1, min(limit, 10))
    return _dump({"sections": _client().get_home(limit=limit)})


@mcp.tool()
def get_listening_history(limit: int = 30) -> str:
    """Return recent listening history for the authenticated account."""
    limit = max(1, min(limit, 100))
    return _dump({"history": _client().get_history(limit=limit)})


@mcp.tool()
def get_account_info() -> str:
    """Return basic account info for the authenticated YouTube Music user."""
    return _dump(_client().get_account_info())


@mcp.prompt()
def weekly_discovery_mix() -> str:
    """Guided weekly discovery workflow using library + charts + radio."""
    return (
        "Help me build a weekly discovery mix on YouTube Music.\n"
        "1. Call get_library_artists and get_listening_history to learn my taste.\n"
        "2. Call get_charts for my country and explore_moods for fresh options.\n"
        "3. Propose 12–15 tracks mixing familiar artists and new finds.\n"
        "4. After I approve, create_playlist and add_songs_to_playlist."
    )


@mcp.prompt()
def mood_based_playlist(mood: str = "focus") -> str:
    """Collaborative mood → playlist session."""
    return (
        f"I want a YouTube Music playlist for mood: {mood}.\n"
        "1. Call explore_moods and match the closest category.\n"
        "2. Pull get_mood_playlists for that category and sample tracks.\n"
        "3. Optionally refine with search_music.\n"
        "4. Create a private playlist with a clear title and add the final track list."
    )


@mcp.resource("ytmusic://server/info")
def server_info_resource() -> str:
    """Static-ish server capability document."""
    return get_server_info()


def main() -> None:
    # Fail fast with a clear message if auth is missing when tools are first used;
    # still allow get_server_info to report authPresent=false.
    reset_client_cache()
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
