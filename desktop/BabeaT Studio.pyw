"""Start with the isolated local environment, with no recording on startup."""
import subprocess
from pathlib import Path

folder = Path(__file__).resolve().parent
subprocess.Popen([str(folder / ".venv/Scripts/pythonw.exe"), str(folder / "client.py")],
                 cwd=folder, creationflags=subprocess.CREATE_NO_WINDOW)
