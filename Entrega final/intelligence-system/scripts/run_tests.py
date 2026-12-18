"""Evita cargar plugins de terceros ajenos a estas pruebas."""

import os
import subprocess
import sys
from pathlib import Path

root = Path(__file__).resolve().parents[1]
environment = {**os.environ, "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "PYTHONUTF8": "1"}
sys.exit(
    subprocess.call([sys.executable, "-m", "pytest", *sys.argv[1:]], cwd=root, env=environment)
)
