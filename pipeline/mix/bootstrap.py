"""Prepare the checkout-local Python environment; no account state is read here."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MIN_PYTHON = (3, 10)
DEPENDENCY_PROBE = "from Crypto.Cipher import AES; from PIL import Image; import pymupdf"


def usable(python, probe):
    if not python.is_file():
        return False
    try:
        return subprocess.run([str(python), "-IBc", probe], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def prepare(root=ROOT):
    env = root / ".venv"
    python = env / "Scripts" / "python.exe"
    if not usable(python, f"import sys; assert sys.version_info >= {MIN_PYTHON!r}"):
        if sys.version_info < MIN_PYTHON:
            raise RuntimeError("Python 3.10 or later is required. Install it and reopen the launcher.")
        print("[setup] Creating pipeline/mix/.venv ...", flush=True)
        subprocess.run([sys.executable, "-Im", "venv", str(env)], check=True)
    if not usable(python, DEPENDENCY_PROBE):
        print("[setup] Installing Python dependencies into pipeline/mix/.venv ...", flush=True)
        subprocess.run([str(python), "-Im", "pip", "--disable-pip-version-check", "install",
                        "-r", str(root / "requirements.txt")], check=True)
        if not usable(python, DEPENDENCY_PROBE):
            raise RuntimeError("Python dependencies could not be imported after installation.")
    return python


if __name__ == "__main__":
    try:
        prepare()
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print(f"[setup] {exc}\nCheck Python, directory permissions, and pip connectivity, then retry.", file=sys.stderr)
        raise SystemExit(2)
