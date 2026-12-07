"""system.py — the Mac itself: clipboard, speech, and machine status."""

from .runner import CapabilityError, _osa, _sh


def get_clipboard():
    text = _osa('the clipboard')
    return text if text else "(clipboard is empty)"


def set_clipboard(text):
    _osa('on run argv\nset the clipboard to (item 1 of argv)\nend run', text)
    return "Clipboard updated."


def speak(text):
    _sh(["say", text], timeout=60)
    return "Spoke the text aloud."


def system_status():
    parts = []
    try:
        parts.append("Front app: " + _osa(
            'tell application "System Events" to get name of first process whose frontmost is true'))
    except CapabilityError:
        pass
    try:
        parts.append("Volume: " + _osa('output volume of (get volume settings)') + "%")
    except CapabilityError:
        pass
    try:
        batt = _sh(["pmset", "-g", "batt"])
        line = next((l for l in batt.splitlines() if "%" in l), "")
        if line:
            pct = line.split(";")[0].split("\t")[-1].strip()
            state = "charging" if "AC Power" in batt else "on battery"
            parts.append(f"Battery: {pct} ({state})")
    except (CapabilityError, StopIteration, IndexError):
        pass
    try:
        wifi = _sh(["networksetup", "-getairportnetwork", "en0"])
        if ":" in wifi:
            parts.append("Wi-Fi: " + wifi.split(":", 1)[1].strip())
    except CapabilityError:
        pass
    return "\n".join(parts) if parts else "No status available."
