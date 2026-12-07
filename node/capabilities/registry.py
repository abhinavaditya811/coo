"""
registry.py — the capability registry and the functions that read it.

This dict is the whole execution surface: the LLM chooses a name from it and
fills parameters, and nothing else can run (invariant 1). Parameter keys
ending in "?" are optional.

To add a capability: write the executor in the fitting module beside this one,
import it here, and register it.
"""

import shlex

from .apps import get_directions, open_app, open_url, run_shortcut
from .media import music_control, playlist_names, spotify_control
from .messaging import send_imessage
from .runner import CapabilityError
from .system import get_clipboard, set_clipboard, speak, system_status


CAPABILITIES = {
    "open_app": {
        "description": "Open or activate a macOS application by name.",
        "parameters": {"app_name": "Application name, e.g. 'Safari' or 'Notes'."},
        "execute": lambda p: open_app(p["app_name"]),
    },
    "open_url": {
        "description": "Open a web URL in the default browser.",
        "parameters": {"url": "A full URL including https://."},
        "execute": lambda p: open_url(p["url"]),
    },
    "get_clipboard": {
        "description": "Read the current contents of the Mac clipboard and return the text.",
        "parameters": {},
        "execute": lambda p: get_clipboard(),
    },
    "set_clipboard": {
        "description": "Replace the Mac clipboard contents with the given text.",
        "parameters": {"text": "The text to copy to the clipboard."},
        "execute": lambda p: set_clipboard(p["text"]),
    },
    "send_imessage": {
        "description": "Send an iMessage to a phone number or Apple ID email.",
        "parameters": {
            "recipient": "Phone number (with country code) or Apple ID email.",
            "body": "The message text to send.",
        },
        "execute": lambda p: send_imessage(p["recipient"], p["body"]),
        # Contacts another person as you — never fires from a single message.
        "sensitive": True,
        "confirm": lambda p: f'iMessage {p.get("recipient")}: "{p.get("body")}"',
    },
    "speak": {
        "description": "Speak the given text aloud on the Mac using text-to-speech.",
        "parameters": {"text": "The text to speak."},
        "execute": lambda p: speak(p["text"]),
    },
    "music_control": {
        "description": "Control the Apple Music app (Apple's Music.app, NOT Spotify): play/pause, next, previous, or report the now-playing track.",
        "parameters": {"action": "One of: playpause, next, previous, now_playing."},
        "choices": {"action": ["playpause", "next", "previous", "now_playing"]},
        "execute": lambda p: music_control(p["action"]),
    },
    "spotify_control": {
        "description": (
            "Control the Spotify app: start one of the user's saved playlists by name, "
            "play/pause, next, previous, or report the now-playing track. Use this for "
            "any request that mentions Spotify."
        ),
        "parameters": {
            "action": "One of: play_playlist, playpause, next, previous, now_playing.",
            "playlist?": "Playlist name; required when action is play_playlist.",
        },
        # Constrains the model to real values instead of invented placeholders.
        "choices": {
            "action": ["play_playlist", "playpause", "next", "previous", "now_playing"],
            "playlist": playlist_names,
        },
        "execute": lambda p: spotify_control(p["action"], p.get("playlist")),
    },
    "get_directions": {
        "description": "Open Maps with directions to a destination and return a shareable maps link.",
        "parameters": {
            "destination": "Where to go (address or place name).",
            "origin?": "Optional starting point; defaults to current location.",
        },
        "execute": lambda p: get_directions(p["destination"], p.get("origin")),
    },
    "system_status": {
        "description": "Report the Mac's status: front app, volume, battery, and Wi-Fi network.",
        "parameters": {},
        "execute": lambda p: system_status(),
    },
    "run_shortcut": {
        "description": "Run a macOS Shortcut by name, optionally passing text input, and return its output.",
        "parameters": {
            "name": "The exact name of the Shortcut.",
            "input?": "Optional text input to pass to the shortcut.",
        },
        "execute": lambda p: run_shortcut(p["name"], p.get("input")),
    },
}


def execute(capability, params):
    """Run a capability by name with a params dict. Returns a result string."""
    spec = CAPABILITIES.get(capability)
    if not spec:
        raise CapabilityError(f"Unknown capability: {capability!r}")
    return spec["execute"](params or {})


def choices_for(capability, param):
    """Allowed values for a parameter, or None if it is free-form. A value may
    be a callable so the list can reflect current state (e.g. playlists)."""
    opts = (CAPABILITIES.get(capability) or {}).get("choices", {}).get(param)
    if callable(opts):
        opts = opts()
    return list(opts) if opts else None


def is_sensitive(capability):
    """Sensitive capabilities need a confirmation step before they execute."""
    return bool(CAPABILITIES.get(capability, {}).get("sensitive"))


def describe(capability, params, limit=90):
    """One short line echoing exactly what is about to happen, so the user sees
    the real parameters before approving. Kept short for SMS."""
    spec = CAPABILITIES.get(capability) or {}
    params = params or {}
    try:
        text = spec["confirm"](params)
    except (KeyError, TypeError):
        args = ", ".join(f"{k}={v}" for k, v in params.items())
        text = f"{capability}" + (f" ({args})" if args else "")
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1] + "\u2026"


# ---------------------------------------------------------------------------
# Fallback parser (used when no LLM key is configured) so you can test the
# executor directly, e.g.:  open_app app_name=Safari
#                           send_imessage recipient=+15551234567 body="on my way"
# ---------------------------------------------------------------------------

def parse_command(text):
    """Parse `capability key=value key="two words"` into (name, params). Returns
    (None, None) if the first token isn't a known capability."""
    try:
        tokens = shlex.split(text)
    except ValueError:
        return None, None
    if not tokens or tokens[0] not in CAPABILITIES:
        return None, None
    name, params = tokens[0], {}
    for tok in tokens[1:]:
        if "=" in tok:
            k, v = tok.split("=", 1)
            params[k] = v
    return name, params
