"""Thin YouTube Music client with response shaping for MCP tools."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

from ytmusicapi import YTMusic

from .auth import ensure_auth_file, resolve_auth_file


def _artists(item: dict[str, Any]) -> list[str]:
    artists = item.get("artists") or []
    names: list[str] = []
    for artist in artists:
        if isinstance(artist, dict) and artist.get("name"):
            names.append(str(artist["name"]))
        elif isinstance(artist, str):
            names.append(artist)
    return names


def format_track(item: dict[str, Any]) -> dict[str, Any]:
    """Normalize a song/video result into a compact dict."""
    album = item.get("album")
    album_name = album.get("name") if isinstance(album, dict) else album
    video_id = item.get("videoId") or item.get("video_id")
    return {
        "title": item.get("title"),
        "artists": _artists(item),
        "album": album_name,
        "videoId": video_id,
        "duration": item.get("duration") or item.get("length"),
        "url": f"https://music.youtube.com/watch?v={video_id}" if video_id else None,
        "likeStatus": item.get("likeStatus"),
        "isExplicit": item.get("isExplicit"),
        "resultType": item.get("resultType") or item.get("type"),
    }


def format_playlist(item: dict[str, Any]) -> dict[str, Any]:
    playlist_id = item.get("playlistId") or item.get("browseId")
    return {
        "title": item.get("title"),
        "playlistId": playlist_id,
        "description": item.get("description"),
        "count": item.get("count") or item.get("trackCount"),
        "author": (item.get("author") or {}).get("name")
        if isinstance(item.get("author"), dict)
        else item.get("author"),
        "url": (
            f"https://music.youtube.com/playlist?list={playlist_id}"
            if playlist_id
            else None
        ),
    }


def format_artist(item: dict[str, Any]) -> dict[str, Any]:
    browse_id = item.get("browseId") or item.get("channelId")
    return {
        "name": item.get("artist") or item.get("name") or item.get("title"),
        "browseId": browse_id,
        "subscribers": item.get("subscribers"),
        "url": (
            f"https://music.youtube.com/channel/{browse_id}" if browse_id else None
        ),
    }


def format_album(item: dict[str, Any]) -> dict[str, Any]:
    browse_id = item.get("browseId")
    return {
        "title": item.get("title"),
        "artists": _artists(item),
        "browseId": browse_id,
        "type": item.get("type") or item.get("resultType"),
        "year": item.get("year"),
        "url": (
            f"https://music.youtube.com/browse/{browse_id}" if browse_id else None
        ),
    }


class YTMusicClient:
    """Wrapper around ytmusicapi.YTMusic used by MCP tools."""

    def __init__(self, auth_file: str | Path | None = None) -> None:
        self.auth_file = ensure_auth_file(auth_file)
        self.yt = YTMusic(str(self.auth_file))

    def search(
        self,
        query: str,
        filter: str | None = None,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        results = self.yt.search(query, filter=filter, limit=limit)
        formatted: list[dict[str, Any]] = []
        for item in results:
            result_type = (item.get("resultType") or item.get("category") or "").lower()
            if result_type in {"song", "video"} or item.get("videoId"):
                formatted.append(format_track(item))
            elif result_type == "album" or item.get("browseId", "").startswith("MPREb_"):
                formatted.append(format_album(item))
            elif result_type == "artist":
                formatted.append(format_artist(item))
            elif result_type == "playlist" or item.get("playlistId"):
                formatted.append(format_playlist(item))
            else:
                formatted.append(item)
        return formatted

    def list_playlists(self, limit: int = 50) -> list[dict[str, Any]]:
        playlists = self.yt.get_library_playlists(limit=limit)
        return [format_playlist(p) for p in playlists]

    def get_playlist(self, playlist_id: str, limit: int = 100) -> dict[str, Any]:
        data = self.yt.get_playlist(playlist_id, limit=limit)
        tracks = [format_track(t) for t in data.get("tracks") or []]
        return {
            "title": data.get("title"),
            "playlistId": data.get("id") or playlist_id,
            "description": data.get("description"),
            "author": (data.get("author") or {}).get("name")
            if isinstance(data.get("author"), dict)
            else data.get("author"),
            "trackCount": data.get("trackCount") or len(tracks),
            "duration": data.get("duration"),
            "tracks": tracks,
        }

    def create_playlist(
        self,
        title: str,
        description: str = "",
        privacy_status: str = "PRIVATE",
        video_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        playlist_id = self.yt.create_playlist(
            title=title,
            description=description,
            privacy_status=privacy_status,
            video_ids=video_ids or None,
        )
        return {
            "playlistId": playlist_id,
            "title": title,
            "description": description,
            "privacyStatus": privacy_status,
            "addedVideoIds": video_ids or [],
            "url": f"https://music.youtube.com/playlist?list={playlist_id}",
        }

    def add_songs_to_playlist(
        self,
        playlist_id: str,
        video_ids: list[str],
    ) -> dict[str, Any]:
        result = self.yt.add_playlist_items(playlist_id, video_ids, duplicates=False)
        return {
            "playlistId": playlist_id,
            "requestedVideoIds": video_ids,
            "status": result.get("status") if isinstance(result, dict) else result,
            "result": result,
        }

    def remove_songs_from_playlist(
        self,
        playlist_id: str,
        video_ids: list[str],
    ) -> dict[str, Any]:
        playlist = self.yt.get_playlist(playlist_id, limit=None)
        tracks = playlist.get("tracks") or []
        to_remove = [t for t in tracks if t.get("videoId") in set(video_ids)]
        if not to_remove:
            return {
                "playlistId": playlist_id,
                "removed": [],
                "message": "No matching tracks found in playlist",
            }
        result = self.yt.remove_playlist_items(playlist_id, to_remove)
        return {
            "playlistId": playlist_id,
            "removed": [format_track(t) for t in to_remove],
            "status": result.get("status") if isinstance(result, dict) else result,
        }

    def delete_playlist(self, playlist_id: str) -> dict[str, Any]:
        result = self.yt.delete_playlist(playlist_id)
        return {"playlistId": playlist_id, "status": result or "deleted"}

    def get_liked_songs(self, limit: int = 50) -> dict[str, Any]:
        data = self.yt.get_liked_songs(limit=limit)
        tracks = [format_track(t) for t in data.get("tracks") or []]
        return {
            "trackCount": data.get("trackCount") or len(tracks),
            "tracks": tracks,
        }

    def get_library_songs(self, limit: int = 50) -> list[dict[str, Any]]:
        songs = self.yt.get_library_songs(limit=limit)
        return [format_track(s) for s in songs]

    def get_library_artists(self, limit: int = 25) -> list[dict[str, Any]]:
        artists = self.yt.get_library_artists(limit=limit)
        return [format_artist(a) for a in artists]

    def get_artist(self, channel_id: str) -> dict[str, Any]:
        data = self.yt.get_artist(channel_id)
        songs = [
            format_track(t)
            for t in (data.get("songs") or {}).get("results") or []
        ]
        albums = [
            format_album(a)
            for a in (data.get("albums") or {}).get("results") or []
        ]
        return {
            "name": data.get("name"),
            "description": data.get("description"),
            "channelId": data.get("channelId") or channel_id,
            "subscribers": data.get("subscribers"),
            "songs": songs[:20],
            "albums": albums[:10],
            "url": f"https://music.youtube.com/channel/{channel_id}",
        }

    def get_album(self, browse_id: str) -> dict[str, Any]:
        data = self.yt.get_album(browse_id)
        tracks = [format_track(t) for t in data.get("tracks") or []]
        return {
            "title": data.get("title"),
            "artists": _artists(data),
            "year": data.get("year"),
            "trackCount": data.get("trackCount") or len(tracks),
            "duration": data.get("duration"),
            "tracks": tracks,
            "audioPlaylistId": data.get("audioPlaylistId"),
            "browseId": browse_id,
        }

    def get_song(self, video_id: str) -> dict[str, Any]:
        data = self.yt.get_song(video_id)
        video_details = data.get("videoDetails") or {}
        return {
            "title": video_details.get("title"),
            "artists": [video_details.get("author")] if video_details.get("author") else [],
            "videoId": video_details.get("videoId") or video_id,
            "lengthSeconds": video_details.get("lengthSeconds"),
            "viewCount": video_details.get("viewCount"),
            "url": f"https://music.youtube.com/watch?v={video_id}",
            "rawKeys": sorted(data.keys()),
        }

    def get_lyrics(self, video_id: str) -> dict[str, Any]:
        watch = self.yt.get_watch_playlist(videoId=video_id)
        lyrics_id = watch.get("lyrics")
        if not lyrics_id:
            return {"videoId": video_id, "lyrics": None, "message": "No lyrics available"}
        lyrics = self.yt.get_lyrics(lyrics_id)
        return {
            "videoId": video_id,
            "lyrics": lyrics.get("lyrics") if isinstance(lyrics, dict) else lyrics,
            "source": lyrics.get("source") if isinstance(lyrics, dict) else None,
        }

    def get_radio(self, video_id: str, limit: int = 25) -> dict[str, Any]:
        data = self.yt.get_watch_playlist(videoId=video_id, radio=True, limit=limit)
        tracks = [format_track(t) for t in data.get("tracks") or []]
        return {
            "seedVideoId": video_id,
            "playlistId": data.get("playlistId"),
            "tracks": tracks,
        }

    def get_charts(self, country: str = "US") -> dict[str, Any]:
        data = self.yt.get_charts(country=country)
        return {
            "country": country,
            "songs": [format_track(t) for t in (data.get("songs") or {}).get("items") or data.get("songs") or []],
            "artists": [
                format_artist(a)
                for a in (data.get("artists") or {}).get("items") or data.get("artists") or []
            ],
            "genres": data.get("genres") or [],
        }

    def get_mood_categories(self) -> dict[str, Any]:
        return self.yt.get_mood_categories()

    def get_mood_playlists(self, params: str) -> list[dict[str, Any]]:
        playlists = self.yt.get_mood_playlists(params)
        return [format_playlist(p) for p in playlists]

    def get_home(self, limit: int = 3) -> list[dict[str, Any]]:
        home = self.yt.get_home(limit=limit)
        sections: list[dict[str, Any]] = []
        for section in home:
            contents = []
            for item in section.get("contents") or []:
                if item.get("videoId"):
                    contents.append(format_track(item))
                elif item.get("playlistId") or item.get("browseId"):
                    contents.append(format_playlist(item))
                else:
                    contents.append(item)
            sections.append(
                {
                    "title": section.get("title"),
                    "contents": contents,
                }
            )
        return sections

    def get_history(self, limit: int = 30) -> list[dict[str, Any]]:
        history = self.yt.get_history()
        return [format_track(t) for t in history[:limit]]

    def get_account_info(self) -> dict[str, Any]:
        return self.yt.get_account_info()


@lru_cache(maxsize=1)
def get_client(auth_file: str | None = None) -> YTMusicClient:
    """Cached client factory. Pass auth_file=None to use defaults."""
    path = str(resolve_auth_file(auth_file)) if auth_file else None
    return YTMusicClient(auth_file=path)


def reset_client_cache() -> None:
    get_client.cache_clear()
