"""paths.py — where things live on disk, defined once.

Only needed because a couple of files (the Spotify playlist map) sit at the
repo root rather than inside a package, so a __file__-relative path from a
module would move whenever that module does.
"""

import os

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
