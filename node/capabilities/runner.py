"""
runner.py — the only two ways a capability is allowed to touch the system.

Every value reaching osascript goes as an `argv` item (scripts use `on run
argv`), and every shell call is an argv list — never a string, never
shell=True. That is invariant 2, and it lives here so each executor inherits
it by construction rather than by remembering.
"""

import subprocess


class CapabilityError(Exception):
    """Raised when an executor fails in an expected way."""


def _osa(script, *args, timeout=30):
    """Run an AppleScript. If the script uses `on run argv`, values are passed
    as argv items — safe from injection. Returns stdout (stripped)."""
    try:
        proc = subprocess.run(
            ["osascript", "-e", script, *[str(a) for a in args]],
            capture_output=True, text=True, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        raise CapabilityError("Script timed out.")
    if proc.returncode != 0:
        raise CapabilityError(proc.stderr.strip() or "osascript failed.")
    return proc.stdout.strip()


def _sh(args, timeout=30):
    """Run a shell command as an argv list (no shell=True, no injection)."""
    try:
        proc = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise CapabilityError("Command timed out.")
    if proc.returncode != 0:
        raise CapabilityError(proc.stderr.strip() or f"{args[0]} failed.")
    return proc.stdout.strip()
