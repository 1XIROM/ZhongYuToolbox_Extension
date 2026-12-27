"""Prepare the checkout-local Python environment; no account state is read here."""
import hashlib
import os
import subprocess
import sys
from pathlib import Path
import windows_integrity

ROOT = Path(__file__).resolve().parent
MIN_PYTHON = (3, 10)
DEPENDENCY_PROBE = "from Crypto.Cipher import AES; from PIL import Image; import pymupdf; import importlib.util, sys; assert importlib.util.find_spec('hofmann' if sys.version_info >= (3, 11) else 'tomli')"


def usable(python, probe):
    if not python.is_file():
        return False
    try:
        return subprocess.run([str(python), "-IBc", probe], stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL, timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def low_integrity_python(python):
    if os.name != "nt" or not python.is_file():
        return False
    try:
        return subprocess.run([str(python), "-IB", str(ROOT / "windows_integrity.py")],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              timeout=20).returncode == 10
    except (OSError, subprocess.TimeoutExpired):
        return False


def desktop_env(root, profile):
    installation = hashlib.sha256(os.fsencode(str(root.resolve()).casefold())).hexdigest()[:16]
    return Path(profile) / "ZhongYuToolbox" / "python-envs" / installation


def offline_python(root=ROOT):
    local = root / ".venv" / "Scripts" / "python.exe"
    profile = os.environ.get("LOCALAPPDATA")
    if profile:
        desktop = desktop_env(root, profile) / "Scripts" / "python.exe"
        if desktop.is_file() and usable(desktop, DEPENDENCY_PROBE):
            return desktop
    return local if local.is_file() else sys.executable


def prepare(root=ROOT):
    env = root / ".venv"
    python = env / "Scripts" / "python.exe"
    if low_integrity_python(python):
        level = windows_integrity.current()
        profile = os.environ.get("LOCALAPPDATA")
        if level is None or level < windows_integrity.MEDIUM or not profile:
            raise RuntimeError("项目 Python 处于低完整性；请在普通桌面终端启动批处理，不能从低完整性进程投递。")
        env = desktop_env(root, profile)
        python = env / "Scripts" / "python.exe"
        print("[环境配置] 项目虚拟环境是低完整性，改用当前用户的桌面 Python 环境。", flush=True)
    if not usable(python, f"import sys; assert sys.version_info >= {MIN_PYTHON!r}"):
        if sys.version_info < MIN_PYTHON:
            raise RuntimeError("请安装 Python 3.10 或更新版本后重新打开。")
        print("[环境配置] 正在创建 Python 虚拟环境…", flush=True)
        subprocess.run([sys.executable, "-Im", "venv", str(env)], check=True)
    if low_integrity_python(python):
        raise RuntimeError("Python 环境仍处于低完整性，无法可靠操作 WorkBuddy。")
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
