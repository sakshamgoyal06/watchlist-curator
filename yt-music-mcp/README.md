# YouTube Music MCP

Model Context Protocol (MCP) server that lets Cursor, Claude, and other MCP hosts search YouTube Music, manage playlists, and browse your library through natural language.

## Features

| Tool | Description |
| --- | --- |
| `search_music` | Search songs, videos, albums, artists, playlists |
| `list_playlists` / `get_playlist` | Browse library playlists |
| `create_playlist` / `delete_playlist` | Create or delete playlists |
| `add_songs_to_playlist` / `remove_songs_from_playlist` | Edit playlist tracks |
| `get_liked_songs` / `get_library_songs` / `get_library_artists` | Library access |
| `get_artist` / `get_album` / `get_song` | Catalog details |
| `get_lyrics` | Lyrics when available |
| `get_song_radio` | Similar songs via YT Music radio |
| `get_charts` / `explore_moods` / `get_mood_playlists` | Discovery |
| `get_home` / `get_listening_history` | Personalized feed + history |
| `get_account_info` / `get_server_info` | Auth + capability checks |

Also includes prompts (`weekly_discovery_mix`, `mood_based_playlist`) and a `ytmusic://server/info` resource.

## Requirements

- Python 3.10+
- A YouTube Music account
- Browser access to copy request headers once for auth

## Setup

```bash
cd yt-music-mcp
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

### Authenticate (browser headers)

YouTube's OAuth flow for `ytmusicapi` is unreliable. Use browser headers:

```bash
python -m yt_music_mcp.auth
# or
python scripts/setup_auth.py
```

1. Open [music.youtube.com](https://music.youtube.com) and sign in  
2. DevTools → Network → refresh  
3. Select any `music.youtube.com` request  
4. Copy **Request Headers** (must include `Cookie` and `Authorization` / `x-goog-*` headers as shown by ytmusicapi)  
5. Paste into the terminal, then press Enter twice  

Credentials are saved to `~/.config/yt-music-mcp/browser.json` by default.

You can also write headers to a file and pass them non-interactively:

```bash
python -m yt_music_mcp.auth --headers-file /path/to/headers.txt -o config/browser.json
```

Or set:

```bash
export YTMUSIC_AUTH_FILE=/absolute/path/to/browser.json
```

## Run

```bash
# stdio MCP server
python -m yt_music_mcp

# or after install
yt-music-mcp
```

### Cursor

Add to your Cursor MCP settings (example in `cursor-mcp.example.json`):

```json
{
  "mcpServers": {
    "yt-music": {
      "command": "/absolute/path/to/yt-music-mcp/.venv/bin/python",
      "args": ["-m", "yt_music_mcp"],
      "cwd": "/absolute/path/to/yt-music-mcp",
      "env": {
        "YTMUSIC_AUTH_FILE": "/absolute/path/to/yt-music-mcp/config/browser.json"
      }
    }
  }
}
```

### Claude Desktop

macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "yt-music": {
      "command": "/absolute/path/to/yt-music-mcp/.venv/bin/python",
      "args": ["-m", "yt_music_mcp"],
      "env": {
        "YTMUSIC_AUTH_FILE": "/home/you/.config/yt-music-mcp/browser.json"
      }
    }
  }
}
```

### MCP Inspector

```bash
npx @modelcontextprotocol/inspector .venv/bin/python -m yt_music_mcp
```

## Example prompts

- “Search YouTube Music for late-night jazz and make a private playlist called Midnight Brass.”
- “What’s in my Liked songs? Build a radio from the first track.”
- “Show US charts and create a Top 10 playlist from the song results.”
- “Explore focus moods and pull a few playlists I can sample.”

## Tests

```bash
pytest -q
```

Tests mock `ytmusicapi` — no network or real credentials required.

## Security

- `browser.json` contains session cookies. **Never commit it.**
- `.gitignore` already excludes auth files under `config/` and common names.
- Revoke sessions from your Google account if a machine is compromised.

## Layout

```
yt-music-mcp/
├── src/yt_music_mcp/
│   ├── server.py      # FastMCP tools / prompts / resources
│   ├── client.py      # ytmusicapi wrapper + formatting
│   └── auth.py        # browser.json setup
├── scripts/setup_auth.py
├── tests/
├── cursor-mcp.example.json
└── pyproject.toml
```

## License

MIT
