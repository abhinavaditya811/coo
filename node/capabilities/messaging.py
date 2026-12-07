"""messaging.py — contacting other people. The only sensitive executor, and
kept on its own so that stays obvious."""

from .runner import _osa


def send_imessage(recipient, body):
    script = (
        'on run argv\n'
        '  set targetBuddy to item 1 of argv\n'
        '  set targetMessage to item 2 of argv\n'
        '  tell application "Messages"\n'
        '    set targetService to 1st account whose service type = iMessage\n'
        '    send targetMessage to participant targetBuddy of targetService\n'
        '  end tell\n'
        'end run'
    )
    _osa(script, recipient, body, timeout=20)
    return f"Message sent to {recipient}."
