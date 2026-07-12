"""Authentication helpers for YouTube Music (browser headers via ytmusicapi)."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from ytmusicapi import setup

DEFAULT_AUTH_PATH = Path(
    os.environ.get(
        "YTMUSIC_AUTH_FILE",
        Path.home() / ".config" / "yt-music-mcp" / "browser.json",
    )
)


def resolve_auth_file(explicit: str | Path | None = None) -> Path:
    """Return the auth file path, preferring an explicit override."""
    if explicit:
        return Path(explicit).expanduser().resolve()

    env_path = os.environ.get("YTMUSIC_AUTH_FILE")
    if env_path:
        return Path(env_path).expanduser().resolve()

    # Local project config takes precedence when present.
    local = Path.cwd() / "config" / "browser.json"
    if local.exists():
        return local.resolve()

    package_local = Path(__file__).resolve().parents[2] / "config" / "browser.json"
    if package_local.exists():
        return package_local.resolve()

    return DEFAULT_AUTH_PATH.expanduser().resolve()


def ensure_auth_file(auth_file: Path | None = None) -> Path:
    """Raise a clear error if credentials are missing."""
    path = resolve_auth_file(auth_file)
    if not path.exists():
        raise FileNotFoundError(
            f"YouTube Music auth file not found at {path}.\n"
            "Run: python -m yt_music_mcp.auth\n"
            "Or set YTMUSIC_AUTH_FILE to an existing browser.json."
        )
    return path


def setup_browser_auth(
    output: Path | None = None,
    headers_raw: str | None = None,
) -> Path:
    """Create a browser.json auth file from request headers."""
    path = resolve_auth_file(output)
    path.parent.mkdir(parents=True, exist_ok=True)
    setup(filepath=str(path), headers_raw=headers_raw)
    return path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Set up YouTube Music browser authentication for yt-music-mcp"
    )
    parser.add_argument(
        "-o",
        "--output",
        type=Path,
        default=None,
        help=f"Where to write browser.json (default: {DEFAULT_AUTH_PATH})",
    )
    parser.add_argument(
        "--headers-file",
        type=Path,
        default=None,
        help="Optional file containing raw request headers copied from the browser",
    )
    args = parser.parse_args()

    headers_raw = None
    if args.headers_file:
        headers_raw = args.headers_file.read_text(encoding="utf-8")

    print("YouTube Music browser auth setup")
    print("=" * 40)
    if headers_raw is None:
        print(
            "1. Open https://music.youtube.com and sign in\n"
            "2. Open DevTools → Network, refresh the page\n"
            "3. Click any music.youtube.com request\n"
            "4. Copy Request Headers (including Cookie)\n"
            "5. Paste them below, then press Enter twice\n"
        )

    path = setup_browser_auth(output=args.output, headers_raw=headers_raw)
    print(f"\nSaved credentials to: {path}")
    print("You can now start the MCP server.")


if __name__ == "__main__":
    main()
