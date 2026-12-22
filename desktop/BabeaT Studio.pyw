"""Start BabeaT Studio 2 (tray + BLACKBOOK window). No recording on startup.

The previous Tkinter client is still available: .venv/Scripts/python.exe client.py
"""
import subprocess
from pathlib import Path

folder = Path(__file__).resolve().parent
subprocess.Popen([str(folder / ".venv/Scripts/pythonw.exe"), str(folder / "studio_app.py")],
                 cwd=folder, creationflags=subprocess.CREATE_NO_WINDOW)
