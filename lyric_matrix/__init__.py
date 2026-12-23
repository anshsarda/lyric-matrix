"""LED matrix display: the song Spotify is playing, with animated modes in between."""
import sys

if sys.version_info < (3, 11):
    sys.exit(f"This needs Python 3.11 or newer, and this is {sys.version.split()[0]}.\n"
             "On a Mac, install a current one from https://www.python.org/downloads/, delete the .venv folder,\n"
             "and make it again with: python3.13 -m venv .venv (or whichever version you installed)")
