"""
media.py — the players. Apple Music and Spotify are deliberately separate
capabilities: the resolver picks by description alone, so one vague combined
"play music" would send "play my Spotify playlist" to Music.app.
"""

import json
import os

from common.paths import REPO_ROOT

from .runner import CapabilityError, _osa


def music_control(action):
    action = (action or "").lower().strip()
    if action in ("play", "pause", "playpause", "toggle"):
        _osa('tell application "Music" to playpause')
        return "Toggled playback."
    if action in ("next", "skip"):
        _osa('tell application "Music" to next track')
        return "Skipped to next track."
    if action in ("previous", "prev", "back"):
        _osa('tell application "Music" to previous track')
        return "Went to previous track."
    if action in ("now_playing", "current", "what"):
        return _osa(
            'tell application "Music"\n'
            '  if player state is playing then\n'
            '    return (name of current track) & " — " & (artist of current track)\n'
            '  else\n'
            '    return "Nothing is playing."\n'
            '  end if\n'
            'end tell'
        )
    raise CapabilityError(f"Unknown music action: {action!r}")


# --- Spotify -----------------------------------------------------------------
# Spotify's AppleScript dictionary can only play a *URI*, not search by name, so
# friendly playlist names are mapped to URIs in a JSON file. Point
# SPOTIFY_PLAYLISTS at your own, or edit spotify_playlists.json at the repo root.
#   {"all": "spotify:playlist:37i9dQZF1DXcBWIGoYBM5M", ...}
# Get a URI from the Spotify app: right-click a playlist -> Share -> Copy Spotify URI.


PLAYLISTS_PATH = os.environ.get(
    "SPOTIFY_PLAYLISTS",
    os.path.join(REPO_ROOT, "spotify_playlists.json"),
)


def _playlists():
    """Load the name -> URI map. Missing file is not an error (no playlists)."""
    try:
        with open(PLAYLISTS_PATH) as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, json.JSONDecodeError) as e:
        raise CapabilityError(f"Could not read {PLAYLISTS_PATH}: {e}")
    if not isinstance(data, dict):
        raise CapabilityError(f"{PLAYLISTS_PATH} must be a JSON object of name -> URI.")
    return {str(k).lower().strip(): str(v) for k, v in data.items()}


def _resolve_playlist(name):
    """Match a spoken playlist name to a URI: exact, then unique substring."""
    playlists = _playlists()
    if not playlists:
        raise CapabilityError(
            f"No playlists configured. Add them to {PLAYLISTS_PATH} as "
            '{"name": "spotify:playlist:..."}.'
        )
    key = (name or "").lower().strip()
    if key in playlists:
        return playlists[key]
    hits = [k for k in playlists if key and key in k]
    if len(hits) == 1:
        return playlists[hits[0]]
    known = ", ".join(sorted(playlists))
    if len(hits) > 1:
        raise CapabilityError(f"{name!r} matches several playlists: {', '.join(sorted(hits))}.")
    raise CapabilityError(f"No playlist named {name!r}. Known: {known}.")


def playlist_names():
    """Known playlist names, for constraining the resolver's choices. A model
    that can only pick from real names cannot invent a placeholder."""
    try:
        return sorted(_playlists())
    except CapabilityError:
        return []


def spotify_control(action, playlist=None):
    action = (action or "").lower().strip()

    if action in ("play_playlist", "playlist"):
        if not playlist:
            raise CapabilityError("Which playlist? Pass playlist=<name>.")
        uri = _resolve_playlist(playlist)
        # `play track <uri>` is how Spotify's dictionary starts a playlist too.
        _osa('on run argv\ntell application "Spotify" to play track (item 1 of argv)\nend run', uri)
        return f"Playing {playlist} on Spotify."
    if action in ("play", "pause", "playpause", "toggle"):
        _osa('tell application "Spotify" to playpause')
        return "Toggled Spotify playback."
    if action in ("next", "skip"):
        _osa('tell application "Spotify" to next track')
        return "Skipped to next track on Spotify."
    if action in ("previous", "prev", "back"):
        _osa('tell application "Spotify" to previous track')
        return "Went to previous track on Spotify."
    if action in ("now_playing", "current", "what"):
        return _osa(
            'tell application "Spotify"\n'
            '  if player state is playing then\n'
            '    return (name of current track) & " \u2014 " & (artist of current track)\n'
            '  else\n'
            '    return "Nothing is playing on Spotify."\n'
            '  end if\n'
            'end tell'
        )
    raise CapabilityError(f"Unknown Spotify action: {action!r}")
