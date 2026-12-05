"""Prepare the checkout-local Python environment; no account state is read here."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MIN_PYTHON = (3, 10)
DEPENDENCY_PROBE = "from Crypto.Cipher import AES; from PIL import Image; import pymupdf; import importlib.util, sys; assert sys.version_info >= (3, 11) or importlib.util.find_spec('tomli')"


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
            raise RuntimeError("请安装 Python 3.10 或更新版本后重新打开。")
        print("[环境配置] 正在创建 pipeline/mix/.venv…", flush=True)
        subprocess.run([sys.executable, "-Im", "venv", str(env)], check=True)
    if not usable(python, DEPENDENCY_PROBE):
        print("[环境配置] 正在安装 Python 依赖…", flush=True)
        subprocess.run([str(python), "-Im", "pip", "--disable-pip-version-check", "install",
                        "-r", str(root / "requirements.txt")], check=True)
        if not usable(python, DEPENDENCY_PROBE):
            raise RuntimeError("安装后仍无法导入所需的 Python 库。")
    return python


if __name__ == "__main__":
    try:
        prepare()
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print(f"[环境配置] {exc}\n请检查 Python、目录权限和 pip 网络连接后重试。", file=sys.stderr)
        raise SystemExit(2)
