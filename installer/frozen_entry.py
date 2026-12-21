"""PyInstaller's entry point for MemexSetup.exe (skips __main__.py's run-by-path bootstrap)."""
import sys

from installer.__main__ import main

sys.exit(main())
