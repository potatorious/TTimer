"""Start TTimer when the portable TTimer.exe launches.

TTimer.exe is the signed pythonw.exe from the embeddable Python package,
renamed but otherwise untouched, so Smart App Control still trusts it.
It runs no script of its own: Python imports this module at startup.
"""

import os
from pathlib import Path
import sys

if Path(sys.executable).stem.lower() == "ttimer":
    try:
        from ttimer.window import main

        main()
    finally:
        # With no script to run, Python would otherwise go on to read stdin.
        os._exit(0)
