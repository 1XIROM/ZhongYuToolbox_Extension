"""Unicode menu for the Windows mixed launcher."""
import os
import signal
import subprocess
import sys
from pathlib import Path

import bootstrap

ROOT = Path(__file__).resolve().parent
WATCH = ("--run", "--upload", "--watch", "10")
FA = "--ds-full-access"
IMAGE = "--codex-image-debug"
SCREENSHOT = "--screenshot"
MENU = """
在 答题-WorkBuddy.bat 中用菜单 9 绑定专用会话，混合版菜单 6 会使用该会话。
Codex 与 DeepSeek 按云笔记根目录下的文件夹名称匹配，忽略大小写。
  DeepSeek Harness -> DeepSeek Harness 或兼容 API
  Codex            -> Codex CLI
1. 只读自检并统计云笔记
2. 生成本地答案
3. 生成答案并回传通过校验的结果
4. 仅回传已渲染的本地结果
5. 首次配置或更改账号和答题线路
6. 每 10 秒监测 Codex、DeepSeek Harness、WorkBuddy 及本地配置的模型线路，默认启用 FA、截屏和生图
7. 自定义监测功能
8. 单次生成本地答案，允许标题含 [FA] 或以独立 FA 开头的 DeepSeek 笔记使用完全访问

D. 每 10 秒扫描、答题并回传，仅运行 DeepSeek Harness 和 Codex
I. 持续监测并启用生图（按线路设置）
S. 持续监测并启用主屏截屏回传
L. 查看近期失败和任务日志
J. 按任务号查看本地诊断
T. 快速离线自检
R. 按本地任务号恢复
"""
COMMON_ACTIONS = {
    "1": ("--check",),
    "2": ("--run",),
    "3": ("--run", "--upload"),
    "4": ("--upload",),
    "5": ("--setup",),
    "6": WATCH,
}
ACTIONS = {
    **COMMON_ACTIONS,
    "6": (*WATCH, "--with-workbuddy", FA, SCREENSHOT, IMAGE),
    "8": ("--run", FA),
    "D": (*WATCH, "--ds-engine", "harness"),
    "I": (*WATCH, IMAGE),
    "S": (*WATCH, SCREENSHOT),
    "L": ("--recent-failures",),
    "T": ("--local-test", "fast"),
    "R": ("--recover", "--upload"),
}

COMMON_MENU = """
1. 只读自检并统计云笔记
2. 生成本地答案
3. 生成答案并回传通过校验的结果
4. 仅回传已渲染的本地结果
5. 首次配置或更改学校账号
6. 每 10 秒扫描、答题并回传
"""
WORKBUDDY_MENU = """
读取云笔记根目录的 WorkBuddy 文件夹，结果回传到同一文件夹。
1. 只读自检并统计笔记
2. 单次投递并生成本地答案
3. 单次投递并回传通过校验的结果
4. 仅回传已渲染的本地结果
5. 配置学校账号
6. 每 10 秒扫描、投递并回传
9. 绑定 WorkBuddy 专用会话
L. 查看近期失败和任务日志
J. 按任务号查看本地诊断
T. 快速离线自检
R. 恢复 WorkBuddy 任务
"""
MENUS = {
    "mix": ("云笔记答题混合版", MENU, "1-8/D/I/S/L/J/T/R", ACTIONS),
    "workbuddy": (
        "云笔记答题 - WorkBuddy", WORKBUDDY_MENU, "1-6/9/L/J/T/R",
        {**COMMON_ACTIONS, "9": ("--workbuddy-bind",),
         "L": ("--recent-failures",), "T": ("--local-test", "fast"), "R": ("--recover", "--upload")},
    ),
    "codex": (
        "云笔记答题 - Codex", "\n读取云笔记根目录的 Codex 文件夹。" + COMMON_MENU
        + "7. 持续监测并启用 Codex 生图\n",
        "1-7", {**COMMON_ACTIONS, "7": (*WATCH, IMAGE)},
    ),
    "deepseek": (
        "云笔记答题 - DeepSeek Harness", "\n读取云笔记根目录的 DeepSeek Harness 文件夹。" + COMMON_MENU
        + "7. 持续监测，允许标题含 [FA] 或以独立 FA 开头的笔记使用完全访问\n"
          "8. 单次生成本地答案，允许标题含 [FA] 或以独立 FA 开头的笔记使用完全访问\n",
        "1-8", {**COMMON_ACTIONS, "7": (*WATCH, FA), "8": ("--run", FA)},
    ),
}
HELP = {
    "workbuddy": "专用入口支持 --check、--setup、--workbuddy-bind、--run、--upload 和 --recover。"
                 "\n持续监测：--run --upload --watch 10",
    "codex": "默认沿用本机 Codex CLI 配置。\n自定义模型：--codex-profile PROFILE --codex-model MODEL"
             "\n本地开源模型：--codex-oss --codex-model MODEL",
    "deepseek": "兼容 API：设置 MIX_DS_API_KEY、MIX_DS_API_BASE 和 MIX_DS_MODEL，再传入 --ds-engine api。"
                "\nHarness 自定义模型：--ds-profile PROFILE，或 --ds-provider PROVIDER --ds-model MODEL。"
                "\n--ds-full-access 仅对标题含 [FA] 或以独立 FA 开头的 DeepSeek Harness 笔记生效。",
}


def read_choice(prompt, keys):
    if not sys.stdin.isatty():
        while (key := input(prompt).strip().upper()) not in keys:
            pass
        return key
    import msvcrt

    print(prompt, end="", flush=True)
    while True:
        key = msvcrt.getwch().upper()
        if key == "\x03":
            raise KeyboardInterrupt
        if key in ("\x00", "\xe0"):
            msvcrt.getwch()
        elif key in keys:
            print(key, flush=True)
            return key


def run(python, route, arguments):
    # The child owns Ctrl+C and renderer cleanup while it is running.
    handler = signal.signal(signal.SIGINT, lambda *_: None)
    try:
        if arguments and arguments[0] in ("--local-test", "--task-info"):
            return subprocess.run([str(python), "-B", str(ROOT / "maintenance.py"), *arguments],
                                  cwd=ROOT).returncode
        route_flags = ("--route", route)
        flags = (*arguments, *route_flags) if route == "workbuddy" else (*route_flags, *arguments)
        return subprocess.run([str(python), "-B", str(ROOT / "pipeline.py"), *flags], cwd=ROOT).returncode
    finally:
        signal.signal(signal.SIGINT, handler)


def prepare():
    log_path = os.environ.get("MIX_BOOT_LOG")
    try:
        python = bootstrap.prepare()
    except (RuntimeError, OSError, subprocess.CalledProcessError):
        if log_path:
            with Path(log_path).open("a", encoding="utf-8") as log:
                log.write("bootstrap exit 2\n")
        raise
    if log_path:
        with Path(log_path).open("a", encoding="utf-8") as log:
            log.write("bootstrap exit 0\n")
    return python


def main(arguments, default_route="mix"):
    title, menu, choices, actions = MENUS[default_route]
    try:
        if arguments:
            if arguments[0] in ("--local-test", "--task-info"):
                python = bootstrap.offline_python() if arguments[0] == "--local-test" else sys.executable
                return run(python, default_route, arguments)
            if arguments[0].lower() in ("--help", "/help", "-h"):
                if default_route in HELP:
                    print(HELP[default_route], flush=True)
                return run(bootstrap.offline_python(), default_route, ("--help",))
            return run(prepare(), default_route, arguments)
        if sys.stdin.isatty():
            import ctypes

            ctypes.windll.kernel32.SetConsoleTitleW(title)
        while True:
            if not (ROOT / "state" / "account.dpapi").is_file():
                print("首次使用请选择 5，配置云笔记账号。" if default_route == "workbuddy"
                      else "首次使用请选择 5，配置云笔记账号和答题线路。")
            print(menu, end="")
            keys = (*actions, "7", "J") if default_route == "mix" else (
                (*actions, "J") if default_route == "workbuddy" else actions)
            key = read_choice(f"请选择 [{choices}]：", keys)
            if key == "J":
                task = input("本地任务号（留空取消）：").strip()
                if task:
                    run(sys.executable, default_route, ("--task-info", task))
                continue
            if key == "T":
                run(bootstrap.offline_python(), default_route, actions[key])
                continue
            route = "dual" if default_route == "mix" and key in ("6", "D") else default_route
            if key == "7" and default_route == "mix":
                action = list(WATCH)
                for flag, prompt in (
                    (FA, "允许已授权线路中带 [FA] 或以独立 FA 开头的笔记使用完全访问？[Y/N] "),
                    (IMAGE, "启用支持生图的线路？[Y/N] "),
                    (SCREENSHOT, "启用截屏笔记？[Y/N] "),
                ):
                    if read_choice(prompt, ("Y", "N")) == "Y":
                        action.append(flag)
            else:
                action = actions[key]
            code = run(prepare(), route, action)
            if code in (130, 0xC000013A, -1073741510):
                return 130
            print(f"\n退出码：{code}", flush=True)
            if default_route != "workbuddy" and key not in ("5", "R"):
                if sys.stdin.isatty():
                    import msvcrt

                    print("按任意键继续…", flush=True)
                    msvcrt.getwch()
                return code
    except (KeyboardInterrupt, EOFError):
        return 130
    except (RuntimeError, OSError, subprocess.CalledProcessError) as exc:
        print(f"[启动失败] {exc}", file=sys.stderr)
        if not arguments and sys.stdin.isatty():
            try:
                input("按 Enter 退出…")
            except (KeyboardInterrupt, EOFError):
                pass
        return 2


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:], os.environ.get("MIX_LAUNCH_ROUTE", "mix")))
