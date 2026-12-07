"""
capabilities — the registry plus each injection-safe executor.

Split by domain (apps, media, messaging, system) behind one import surface, so
`from node.capabilities import CAPABILITIES, execute` reads exactly as it did
when this was a single module.
"""

from .media import PLAYLISTS_PATH, playlist_names
from .registry import (
    CAPABILITIES,
    choices_for,
    describe,
    execute,
    is_sensitive,
    parse_command,
)
from .runner import CapabilityError

__all__ = [
    "CAPABILITIES",
    "CapabilityError",
    "PLAYLISTS_PATH",
    "choices_for",
    "describe",
    "execute",
    "is_sensitive",
    "parse_command",
    "playlist_names",
]
