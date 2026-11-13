r"""Aiman's ten delegation and Admin screens on their own, without logging in.

Run with .venv\Scripts\python.exe aiman_demo.py. The screens live in app/aiman_screens.py;
the base app (app/main.py) opens the same screens after log in.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / 'app'))
from aiman_screens import ADMIN_SCREENS, POWER_SCREENS, AimanScreens, QMessageBox, main  # noqa: E402,F401

if __name__ == '__main__':
    sys.exit(main())
