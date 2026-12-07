"""apps.py — open applications, URLs, Maps, and Shortcuts."""

import os
import tempfile
from urllib.parse import quote

from .runner import CapabilityError, _osa, _sh


def open_app(app_name):
    _osa('on run argv\ntell application (item 1 of argv) to activate\nend run', app_name)
    return f"Opened {app_name}."


def open_url(url):
    _osa('on run argv\nopen location (item 1 of argv)\nend run', url)
    return f"Opened {url}."


def get_directions(destination, origin=None):
    daddr = quote(destination)
    maps_url = f"maps://?daddr={daddr}"
    if origin:
        maps_url += f"&saddr={quote(origin)}"
    _osa('on run argv\nopen location (item 1 of argv)\nend run', maps_url)
    web = f"https://www.google.com/maps/dir/?api=1&destination={daddr}"
    if origin:
        web += f"&origin={quote(origin)}"
    return f"Opened Maps to {destination}. Shareable link: {web}"


def run_shortcut(name, input=None):
    with tempfile.NamedTemporaryFile("w", suffix=".out", delete=False) as out:
        out_path = out.name
    cmd = ["shortcuts", "run", name, "--output-path", out_path]
    in_path = None
    try:
        if input:
            with tempfile.NamedTemporaryFile("w", suffix=".in", delete=False) as inf:
                inf.write(input)
                in_path = inf.name
            cmd += ["--input-path", in_path]
        _sh(cmd, timeout=120)
        try:
            with open(out_path) as f:
                result = f.read().strip()
        except OSError:
            result = ""
        return result or f"Ran shortcut '{name}'."
    finally:
        for p in (out_path, in_path):
            if p and os.path.exists(p):
                os.unlink(p)


# ---------------------------------------------------------------------------
# Registry — this is what the kernel and the LLM see.
# Parameter keys ending in "?" are optional.
# ---------------------------------------------------------------------------
