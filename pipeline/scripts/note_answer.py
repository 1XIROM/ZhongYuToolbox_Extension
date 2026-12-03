#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""云笔记 -> input -> DeepSeek -> output 全流程编排。

一条命令做三件事，并把每一步都打到控制台（同时追加到 .workbuddy/note_answer.log）：

  1) 扫云笔记：按原工具的方式确认 8088/9222 在跑，然后 `node html2note.js --cloud`
     下载新笔记到 input/<时间>_<标题>_<id8>/；
  2) 逐条读 input：把目录里的图片、resources.json 元数据、章节图都列出来，
     拼成提示词，交给 DeepSeek（默认走本机 `dsh --profile headless`，也可走
     OpenAI 兼容 HTTP 接口）；
  3) 写 output：`output/<label>_回答.md`，一条笔记一个文件，文件名即来源目录名。

为什么答案不写成 HTML：output/ 里的 HTML 会被 html2note 自动转 PDF 传上云，
人工没复核过的内容不该走那条链路。这里只落 Markdown，确认后再走 publish。

Key 一律从外部读，脚本里没有任何硬编码：
  DEEPSEEK_API_KEY 环境变量  >  <root>\\.workbuddy\\deepseek.key  >  <root>\\config.api.key
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
INPUT_DIR = ROOT / "input"
OUTPUT_DIR = ROOT / "output"
LOG_PATH = ROOT / ".workbuddy" / "note_answer.log"
CFG_API = ROOT / "config.api.json"
SPEC_FILE = ROOT / "提示词-外部AI接管答题链路-Codex版.md"

sys.path.insert(0, str(ROOT / "tools" / "answer-pipeline" / "src"))

from answer_pipeline import apiclient  # noqa: E402
from answer_pipeline import solver  # noqa: E402
from answer_pipeline.queue import safe_name  # noqa: E402

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
# 这三个是云笔记的私有容器，不参与答题，也不打印内容（AGENTS.md 明确要求忽略）
IGNORED_FILES = {"00_data.mdb", "00_lock.mdb", "00_snapshot.bin"}
ANSWER_SUFFIX = "_回答.md"

DEFAULT_ENGINE = "harness"
DEFAULT_API_BASE = "https://api.deepseek.com"
DEFAULT_API_MODEL = "deepseek-chat"

# 三份既有账本，只读语义见 read_dedup()；回写规矩见 record_dedup()
DEDUP_CLOUD = ROOT / ".workbuddy" / "cloud-seen.json"
DEDUP_WAKE = ROOT / ".workbuddy" / "wake_note_seen.json"
DEDUP_UPLOAD = ROOT / ".workbuddy" / "uploaded.json"
# 系列号 -> DSH 会话 id（本流水线自己的映射，不改动上面三份文件的字段语义）
SERIES_MAP = ROOT / ".workbuddy" / "series-sessions.json"
# 并发锁：同一系列的会话同一时刻只允许一个进程写入
LOCK_DIR = ROOT / ".workbuddy" / "locks"
# 「ds 140」「DS140」「ds_140」都能认出系列 140；ds 140.1 的系列号仍是 140
SERIES_RE = re.compile(r"(?<![A-Za-z])ds[\s_]*(\d+)", re.IGNORECASE)
# 带小数点的编号（ds 140.1 -> 140.1），用于草稿/成品命名
NUMBER_RE = re.compile(r"(?<![A-Za-z])ds[\s_]*(\d+(?:\.\d+)?)", re.IGNORECASE)

# B 方案（用户 2026-11-29 定）：模型只写草稿，render/publish/上传由脚本统一跑
DRAFTS_DIR = ROOT / ".workbuddy" / "auto" / "drafts"
STAGING_DIR = ROOT / ".workbuddy" / "auto" / "staging"
TMPWORK_DIR = ROOT / ".workbuddy" / "auto" / "tmp"
PIPELINE_PY = ROOT / "scripts" / "pipeline.py"
HTML2NOTE_JS = ROOT / "html2note.js"
# 本流水线自己的成品账本：目录名 -> {label, html, at}；成品名来自模型给的概述，
# 事先算不出来，所以不能靠 output 目录名反查（旧版 _回答.md 仍按名字兼容）。
LEDGER = ROOT / ".workbuddy" / "answer-ledger.json"
LEGACY_BASELINE = ROOT / ".workbuddy" / "legacy-baseline.json"
# headless profile 关掉 rea：profile 的 patch 层在全局 insert 之前，改不到那一行，
# 只有启动参数 --patch 是最后一层，所以由脚本自己写这个补丁文件传进去。
NO_REA_PATCH = ROOT / ".workbuddy" / "no-rea.patch.yml"
RENDER_RETRIES = 7
# 常驻时没有新笔记就不刷屏，每这么多秒打一行心跳
HEARTBEAT_SECONDS = 60
IMG_MD_RE = re.compile(r"!\[[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")

EXIT_OK = 0
EXIT_PARTIAL = 1
EXIT_FATAL = 2


class Fatal(RuntimeError):
    """整条流程没法开始：缺 python 依赖、缺 node、缺目录等。"""


class NoteError(RuntimeError):
    """单条笔记处理失败，记录后继续下一条。"""


class RetryableError(NoteError):
    """整批都做不了、但等一会儿可能恢复（典型：key 没生效、接口 401/503）。

    常驻模式下不算「这一条失败」，而是停下来等 delay 秒再重试；单跑模式下
    返回 EXIT_PARTIAL 并提示重跑。
    """

    def __init__(self, message: str, delay: int = 300):
        super().__init__(message)
        self.delay = max(1, int(delay))


# 由 _main 用 read_key() 读到的 key 填进来；call_harness 把它注入 dsh 子进程的
# 环境变量。不能只依赖 os.environ：用户双击 bat 时环境里没有这个变量，key 是
# 从 .workbuddy/deepseek.key 或 config.api.key 文件里读的。
_HARNESS_KEY = ""


# ---------------------------------------------------------------- 控制台 + 日志

_log_file = None


def _open_log() -> None:
    global _log_file
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        _log_file = LOG_PATH.open("a", encoding="utf-8")
        _log_file.write("\n" + "#" * 72 + "\n")
        _log_file.write("# %s  运行开始\n" % _now())
        _log_file.write("#" * 72 + "\n")
    except OSError:
        _log_file = None


def _close_log() -> None:
    if _log_file is not None:
        try:
            _log_file.close()
        except OSError:
            pass


def logout(msg: str = "") -> None:
    """打一行到控制台，并同步写日志。"""
    try:
        print(msg, flush=True)
    except UnicodeEncodeError:  # 控制台编码异常时不要因为一个汉字崩掉
        print(msg.encode("utf-8", "replace").decode("utf-8", "replace"), flush=True)
    if _log_file is not None:
        try:
            _log_file.write(msg + "\n")
            _log_file.flush()
        except OSError:
            pass


def rule(title: str = "") -> None:
    logout("")
    logout("=" * 74)
    if title:
        logout(title)
        logout("=" * 74)


def stage(title: str) -> None:
    logout("")
    logout("-" * 74)
    logout(title)
    logout("-" * 74)


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _decode(raw: bytes) -> str:
    """node/Chrome 的输出可能是 UTF-8 也可能是 OEM(GBK)，按顺序试。"""
    for enc in ("utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", "replace")


def _mask(key: str) -> str:
    if not key:
        return "（未提供）"
    return "已提供（%d 字符，尾号 %s）" % (len(key), key[-4:])


# ---------------------------------------------------------------- 云笔记素材

def read_resources(note_dir: Path) -> Dict[str, Any]:
    path = note_dir / "resources.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - 元数据坏了不该阻断答题
        logout("  [警告] resources.json 解析失败：%s" % exc)
        return {}


def note_images(note_dir: Path, meta: Dict[str, Any]) -> List[Path]:
    """按「原图优先、整页预览最后」的顺序排出要送模型的图。

    resources.json 里 type=0 是原图，type=2 是整页截图（纸面空白多、字被缩小），
    原图缺失时才退回截图。本地文件名对不上时按目录里的实际图片补齐。
    """
    by_local: Dict[str, int] = {}
    for item in meta.get("resources") or []:
        local = item.get("local")
        if not local:
            continue
        try:
            by_local[str(local)] = int(item.get("type") or 0)
        except (TypeError, ValueError):
            by_local[str(local)] = 0

    images = [p for p in note_dir.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXT]

    def weight(p: Path) -> Tuple[int, str]:
        t = by_local.get(p.name)
        if t == 0:
            return (0, p.name)   # 原图
        if t == 2:
            return (2, p.name)   # 整页预览
        if t == 1:
            return (3, p.name)
        return (1, p.name)       # 元数据里没有的图，排中间

    return sorted(images, key=weight)


def note_texts(note_dir: Path) -> List[Path]:
    """目录里若有纯文本素材（少数笔记会带），也当作原文一并展示。"""
    out = []
    for p in sorted(note_dir.iterdir()):
        if not p.is_file():
            continue
        if p.name in IGNORED_FILES or p.name == "resources.json":
            continue
        if p.suffix.lower() in IMAGE_EXT:
            continue
        if p.suffix.lower() in {".txt", ".md"}:
            out.append(p)
    return out


def print_sources(note_dir: Path, meta: Dict[str, Any], images: List[Path],
                  texts: List[Path]) -> None:
    """把这条笔记的「原文」摊开打印：目录、元数据、文件清单、文本正文。"""
    logout("  来源目录 : %s" % note_dir)
    if meta:
        logout("  笔记信息 : 标题=%s | 创建=%s | 页数=%s | 行数=%s | 文件=%s | 字节=%s"
               % (meta.get("fileName", "?"), meta.get("createTime", "?"),
                  meta.get("pages", "?"), meta.get("rows", "?"),
                  meta.get("files", "?"), meta.get("bytes", "?")))
        logout("  笔记 ID  : %s" % meta.get("fileId", "?"))
    else:
        logout("  笔记信息 : （没有 resources.json，按目录内容处理）")

    logout("  文件清单 :")
    for p in sorted(note_dir.iterdir()):
        if not p.is_file():
            continue
        mark = "  "
        if p.name in IGNORED_FILES:
            mark = "（忽略）"
        logout("    - %-24s %8d 字节 %s" % (p.name, p.stat().st_size, mark))

    logout("  送入模型 : %d 张图片" % len(images))
    for i, p in enumerate(images, 1):
        logout("    %d. %s" % (i, p))

    for p in texts:
        try:
            body = p.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            logout("  [警告] 读不了 %s：%s" % (p.name, exc))
            continue
        logout("  文本素材 %s（%d 字符）：" % (p.name, len(body)))
        logout("  " + "-" * 70)
        for line in body.splitlines():
            logout("  | " + line)
        logout("  " + "-" * 70)


# ---------------------------------------------------------------- 提示词

def _material_block(note_dir: Path, meta: Dict[str, Any], images: List[Path],
                    texts: List[Path], list_paths: bool = True) -> str:
    """把素材描述成文字。list_paths=False 用于 HTTP 接口：图片已内联，不必列绝对路径。"""
    lines = ["===== 笔记素材 =====", "目录：%s" % note_dir]
    if meta:
        lines.append("标题：%s   创建时间：%s   页数：%s"
                     % (meta.get("fileName", "?"), meta.get("createTime", "?"),
                        meta.get("pages", "?")))
    if list_paths:
        lines.append("图片（共 %d 张，按顺序阅读）：" % len(images))
        for i, p in enumerate(images, 1):
            lines.append("  %d. %s" % (i, p))
    else:
        lines.append("图片（共 %d 张，已按顺序内联在本条消息里）：" % len(images))
    for p in texts:
        lines.append("")
        lines.append("文本素材 %s：" % p.name)
        lines.append(p.read_text(encoding="utf-8", errors="replace"))
    return "\n".join(lines)


def load_spec() -> Tuple[str, str]:
    """取答题规范：优先 Codex 版提示词里的 ```text 代码块，读不到再退回旧版。

    Codex 版把「执行者要遵守的全部规则」包在一个 text 代码块里，块外是用法说明，
    所以这里只截那个块，避免把 bash 示例也塞进提示词。
    返回 (规范正文, 来源说明)。
    """
    try:
        text = SPEC_FILE.read_text(encoding="utf-8")
    except OSError:
        old, src = solver.load_spec(ROOT)
        return old, "%s（没找到 Codex 版，回退）" % src
    start = re.search(r"^```text[ \t]*$", text, re.M)
    if start:
        end = re.search(r"^```[ \t]*$", text[start.end():], re.M)
        if end:
            block = text[start.end():start.end() + end.start()].strip()
            if len(block) >= 200:
                return block, "%s 的 text 代码块" % SPEC_FILE.name
    old, src = solver.load_spec(ROOT)
    return old, "%s（Codex 版里没有 text 代码块，回退）" % src


def build_api_system() -> str:
    """走 HTTP 接口时的 system 提示：同样用 Codex 版规范，但不许它调工具。"""
    spec, _ = load_spec()
    return (
        "你是「题目自动答题管线」的写稿环节。你只做一件事：读题目图片，"
        "写出完全符合下面规范的答案草稿（Markdown）。\n"
        "不要调用任何工具，不要提问，不要复述任务，不要在正文前后加说明。\n"
        "规范里关于 scripts/pipeline.py 命令、草稿与成品命名、出 HTML、队列的段落，"
        "由调用脚本负责，你不执行、也不要提。\n"
        "你也不能生成或保存图片文件，所以不要在草稿里引用本地图片路径"
        "（规范里要求裁图/画图的地方，用文字、表格或 $...$ 公式等价表达）。\n"
        "无机/离子/热化学方程式统一用 `$\\ce{...}$` 写（已支持），沉淀写 `v`、气体写 `^`；"
        "含环有机物用「中文名 + 必要时文字描述结构」表达，不要编造图片。\n\n"
        "===== 执行规范（Codex 版提示词，必须逐条遵守）=====\n%s\n===== 规范结束 =====\n\n"
        "额外输出要求：\n"
        "1. 第一行是 `# 学科 · 主题`；\n"
        "2. 第二行单独给一行 `<!-- 概述: 不超过12字的主题词 -->`（脚本用它命名）；\n"
        "3. 不要用 ``` 代码块包住整篇；\n"
        "4. 看不清的地方写「该处无法辨认」，不要编造题干或数值。\n" % spec
    )


def build_harness_prompt(note_dir: Path, meta: Dict[str, Any], images: List[Path],
                         texts: List[Path]) -> str:
    """给 dsh headless 的单条提示词：它必须自己 read_image，所以不能抄那份
    「不要调用任何工具」的系统提示。

    B 方案：模型只负责写草稿（含裁图/键线式等内嵌图片），render/publish/上传
    都由脚本在它返回后统一执行，所以这里明确「不跑 pipeline.py」。
    """
    spec, _src = load_spec()
    tmp_dir = TMPWORK_DIR / note_dir.name
    draw = "python scripts/chem_draw.py"
    image_rules = (
        "2. 图片与方程式的写法（唯一规则，不用去源码里找别的写法）：\n"
        "   - 单分子：%s --smiles \"<SMILES>\" --out \"%s\\<名字>.png\" --label \"<中文名>\"\n"
        "   - 反应式：%s --reaction \"CC(C)C(=O)O.Oc1ccc(Cl)cc1>>CC(C)C(=O)Oc1ccc(Cl)cc1.%%H2O\" "
        "--condition \"浓硫酸\\n△\" --out \"%s\\<名字>.png\"\n"
        "     `%%` 开头是文字物种（%%H2O、%%SO4^2- 会自动排上下标）；`.` 分同一侧的物种；"
        "多个 `>>` 是多步串联；--arrow reversible 画可逆箭头；--condition 里可用 \\n 分多行。\n"
        "   - 同分异构体并列：--grid \"<SMILES1>;<SMILES2>\" --labels \"甲;乙\"；"
        "聚合物：--smiles \"*CC*\" --polymer。\n"
        "   - 手性/顺反异构：SMILES 里带 @/@@ 与 / \\，RDKit 会画楔形键和双键构型。\n"
        "   - 加热一律写 △（空心三角），写成 ▲ 会被自动替换；沉淀/气体箭头不要画进结构图。\n"
        "   - 草稿里写 `![说明](绝对路径)`，png/jpg，单张 ≤4 MB，渲染器自动内嵌；图片只写进 %s。\n"
        "   - 无机/离子/热化学方程式用文字，`$\\ce{...}$` 已可用（含 ↑↓、电荷、状态、ΔH）：\n"
        "     `$\\ce{CaCO3 + 2HCl -> CaCl2 + H2O + CO2 ^}$`、"
        "`$\\ce{SO4^2- + Ba^2+ -> BaSO4 v}$`。\n"
        "   - 电子式、轨道式、晶胞、实验装置图：不画，正文用文字把图形条件交代清楚；"
        "确实复现不了的图，在解析里写「该图无法复现」并列出已知条件，不要臆造。\n"
        "   - 画完最多 read_image 一次；不要读 render.py / check.py / pipeline.py，"
        "不要自己写 matplotlib / RDKit 绘图脚本，不要预检 Python/字体/目录，直接调用。\n"
        "   - 草稿一次成型，写完不要 read 回读；render --check 的报错会由脚本回传，你再改。\n"
    ) % (draw, tmp_dir, draw, tmp_dir, tmp_dir)
    return (
        "【云笔记答题】%s\n\n"
        "你是「云笔记自动答题」的执行环节。工作目录是 %s。\n"
        "任务：读取下面这条云笔记的素材，按后面的执行规范写出一份完整的答案草稿"
        "（Markdown），然后把草稿正文作为最终回答输出。\n"
        "动手前必须用 read_image 工具把列出的每一张图片都实际看一遍，"
        "不要凭文件名、不要凭元数据猜题目内容。\n\n"
        "本次交接与 Codex 版略有不同，只按下面四条执行：\n"
        "1. 【硬性禁止】绝对不要运行 scripts/pipeline.py，也不要运行它里面的任何子命令"
        "（status / render / check / publish / done / solve / answer 都不行），"
        "不要在草稿里写 HTML，不要自己启动 Chrome。为什么：脚本马上会亲自跑 render --check，"
        "失败最多重试 %d 轮，每轮的 lint/版面报错都会原样回给你改写——你再跑一遍只是"
        "重复劳动，还会额外拉起一套浏览器、白等十几秒。\n"
        "%s"
        "3. 除这个临时目录外不要写任何文件，不要碰 input/、output/、.workbuddy/ "
        "的其他位置；\n"
        "4. 规范里关于「草稿/成品命名」「出 HTML」「队列」的段落由脚本负责，"
        "你只管正文；正文第一行是 `# 学科 · 主题`，第二行单独给一行 "
        "`<!-- 概述: 不超过12字的主题词 -->`，脚本用它命名草稿与成品。\n\n"
        "===== 执行规范（Codex 版提示词，必须逐条遵守）=====\n%s\n===== 规范结束 =====\n\n"
        "%s\n"
        % (note_dir.name, ROOT, RENDER_RETRIES, image_rules, spec,
           _material_block(note_dir, meta, images, texts))
    )


def build_api_messages(note_dir: Path, meta: Dict[str, Any], images: List[Path],
                       texts: List[Path], cfg: Dict[str, Any]) -> List[Dict[str, Any]]:
    """给 OpenAI 兼容接口的消息：图片内联成 data URI，复用管线里的系统提示。"""
    user_text = (
        "请读下面的笔记图片，按规范写出完整答案草稿。\n\n"
        + _material_block(note_dir, meta, images, texts, list_paths=False)
    )
    parts: List[Dict[str, Any]] = [apiclient.text_part(user_text)]
    limit = int(cfg.get("max_images") or 4)
    for p in images[:limit]:
        parts.append(apiclient.image_part(p))
    return [
        {"role": "system", "content": build_api_system()},
        {"role": "user", "content": parts},
    ]


# ---------------------------------------------------------------- Key

def read_key(cfg: Dict[str, Any]) -> Tuple[str, str]:
    """返回 (key, 来源说明)。顺序：环境变量 > .workbuddy/deepseek.key > config.api.key。"""
    env = (os.environ.get("DEEPSEEK_API_KEY") or "").strip()
    if env:
        return env, "环境变量 DEEPSEEK_API_KEY"
    for rel in (".workbuddy/deepseek.key", "config.api.key"):
        p = ROOT / rel
        if p.exists():
            try:
                text = p.read_text(encoding="utf-8", errors="replace").strip()
            except OSError:
                continue
            if text:
                return text.splitlines()[0].strip(), str(p)
    if cfg.get("api_key"):
        src = ("环境变量 ANSWER_API_KEY"
               if (os.environ.get("ANSWER_API_KEY") or "").strip() else "config.api.json")
        return str(cfg["api_key"]), src
    return "", "（未找到）"


# ---------------------------------------------------------------- 云笔记扫描

def port_open(port: int, timeout: float = 1.0) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=timeout):
            return True
    except OSError:
        return False


def wait_port(port: int, seconds: float) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if port_open(port):
            return True
        time.sleep(0.5)
    return port_open(port)


DEFAULT_PROXY = "http://127.0.0.1:7890"
PROXY_BYPASS = "127.0.0.1,localhost,::1"


def ensure_proxy_env() -> str:
    """把本机代理交给子进程和 api 客户端。

    curl / PowerShell / urllib / DSH 的 web_fetch 都只认三种来源：命令行参数、
    环境变量、系统代理设置。这台机器的 WinINET 是 ProxyEnable=0、WinHTTP 是
    Direct、也没有 HTTP(S)_PROXY 环境变量，所以子进程一律直连——国内站点正常，
    wikipedia / commons / google 会 6～20 秒超时，模型只好反复试。

    这里只补环境变量这一层：已经有人设过就用现成的，否则探测 7890 端口，
    通了就注入（大小写各一份，兼容不同运行时）。NO_PROXY 必须带上回环地址，
    否则 toolbox 的 9222 / 8088 和 DSH 自己的本地端口也会被塞进代理。
    """
    existing = (os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy")
                or os.environ.get("HTTP_PROXY") or os.environ.get("http_proxy") or "").strip()
    if existing:
        return "沿用已有环境变量 %s" % existing
    if not port_open(7890, timeout=0.5):
        return "未检测到 127.0.0.1:7890（联网查证可能超时，但不影响答题）"
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY",
                 "http_proxy", "https_proxy", "all_proxy"):
        os.environ[name] = DEFAULT_PROXY
    os.environ["NO_PROXY"] = PROXY_BYPASS
    os.environ["no_proxy"] = PROXY_BYPASS
    return "已注入 %s（NO_PROXY=%s）" % (DEFAULT_PROXY, PROXY_BYPASS)


def _serve_entry(folder: Path) -> Optional[str]:
    """返回 serve.js 相对目录的路径。

    独立版是扁平结构（serve.js 在根上），本仓库是 web-toolbox/serve.js。
    两种都要认，否则在发布版里双击这个 bat 会找不到工具箱。
    """
    for rel in ("serve.js", os.path.join("web-toolbox", "serve.js")):
        if (folder / rel).exists():
            return rel
    return None


def find_toolbox(explicit: Optional[str]) -> Optional[Path]:
    if explicit:
        p = Path(explicit)
        return p if _serve_entry(p) else None
    configured = os.environ.get("ZY_TOOLBOX_DIR")
    if configured:
        folder = Path(configured)
        return folder if _serve_entry(folder) else None
    for folder in (ROOT.parent, ROOT):
        if _serve_entry(folder):
            return folder
    scan_root = os.environ.get("ANSWER_WORKBUDDY_ROOT")
    if scan_root and Path(scan_root).is_dir():
        return next((child for child in Path(scan_root).iterdir() if _serve_entry(child)), None)
    return None


def ensure_toolbox_server(toolbox: Optional[Path]) -> bool:
    if port_open(8088):
        logout("  8088 已在监听，复用现有 serve.js")
        return True
    if toolbox is None:
        logout("  [提示] 8088 未监听，也没找到 serve.js（可用 --toolbox 指定），跳过拉起")
        return False
    logout("  8088 未监听，按原工具的方式启动 serve.js：%s" % (toolbox / "serve.js"))
    try:
        subprocess.Popen(["node", "serve.js", "8088"], cwd=str(toolbox),
                         creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    except OSError as exc:
        logout("  [警告] serve.js 启动失败：%s" % exc)
        return False
    if wait_port(8088, 15):
        logout("  8088 已就绪")
        return True
    logout("  [警告] 8088 等了 15 秒仍未就绪")
    return False


def chrome_path() -> Optional[Path]:
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"),
                 os.environ.get("LOCALAPPDATA")):
        if not base:
            continue
        p = Path(base) / "Google" / "Chrome" / "Application" / "chrome.exe"
        if p.exists():
            return p
    return None


def ensure_chrome() -> bool:
    if port_open(9222):
        logout("  9222 已在监听，复用现有浏览器会话")
        return True
    exe = chrome_path()
    if not exe:
        logout("  [提示] 9222 未监听且找不到 Chrome，跳过拉起（云笔记需要它才能读）")
        return False
    profile = Path(os.environ.get("TEMP") or ".") / "zhongyu-toolbox-chrome-prof"
    args = [
        str(exe),
        "--remote-debugging-port=9222",
        "--user-data-dir=%s" % profile,
        # 系统代理残留会让工具箱页面的 fetch 全部失败，必须显式关掉代理
        "--no-proxy-server",
        "--no-first-run",
        "--no-default-browser-check",
        "--window-size=1440,960",
        "http://127.0.0.1:8088/",
    ]
    logout("  9222 未监听，启动 Chrome（复用 %s 登录态）" % profile)
    try:
        subprocess.Popen(args, creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0))
    except OSError as exc:
        logout("  [警告] Chrome 启动失败：%s" % exc)
        return False
    if wait_port(9222, 20):
        logout("  9222 已就绪")
        return True
    logout("  [警告] 9222 等了 20 秒仍未就绪（可能 profile 正被别的 Chrome 占用）")
    return False


def cloud_scan(args, toolbox: Optional[Path]) -> Tuple[int, set]:
    """跑一轮云笔记扫描；返回 (返回码, 新增目录名集合)。失败只提示，不中断。"""
    html2note = ROOT / "html2note.js"
    if not html2note.exists():
        logout("  [警告] 找不到 %s，跳过云扫描" % html2note)
        return 1, set()
    node = shutil.which("node")
    if not node:
        logout("  [警告] PATH 里没有 node，跳过云扫描")
        return 1, set()

    before = {p.name for p in INPUT_DIR.iterdir() if p.is_dir()} if INPUT_DIR.exists() else set()

    if args.no_cloud:
        logout("  /no-cloud：跳过扫描，只用 input 里已有的内容")
        return 0, set()

    stage("[1/3] 扫描云笔记（node html2note.js --cloud）")
    if not args.no_start:
        ensure_toolbox_server(toolbox)
        ensure_chrome()
    else:
        logout("  /no-start：不自动拉起 8088/9222，直接尝试扫描")

    if not port_open(9222):
        logout("  [跳过] 9222 没有可用的浏览器调试端口，云笔记读不到。")
        logout("         先跑「答题-WorkBuddy-笔记唤醒.bat」把工具箱和 Chrome 起来，再回来跑本脚本。")
        return 1, set()

    cmd = [node, str(html2note), "--cloud"]
    if args.cloud_all:
        cmd.append("--cloud-all")
    if args.cloud_limit is not None:
        cmd += ["--cloud-limit", str(args.cloud_limit)]
    logout("  执行：%s" % " ".join('"%s"' % c if " " in str(c) else str(c) for c in cmd))

    rc = 1
    timed_out = {"hit": False}
    try:
        proc = subprocess.Popen(
            [str(c) for c in cmd], cwd=str(ROOT),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, bufsize=0,
        )
    except OSError as exc:
        logout("  [警告] 启动 node 失败：%s" % exc)
        return 1, set()

    assert proc.stdout is not None

    def _kill() -> None:
        # 卡在登录/网络时 html2note 可能一行都不输出，readline 会一直等，
        # 所以用看门狗到点直接杀进程，让 readline 拿到 EOF。
        timed_out["hit"] = True
        try:
            proc.kill()
        except OSError:
            pass

    watchdog = threading.Timer(max(1, args.cloud_timeout), _kill)
    watchdog.start()
    try:
        while True:
            raw = proc.stdout.readline()
            if not raw:
                break
            line = _decode(raw).rstrip("\r\n")
            if line.strip():
                logout("  [cloud] " + line)
        rc = proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        logout("  [警告] 云扫描进程没有按时退出，已强制结束")
        rc = 1
    finally:
        watchdog.cancel()
        try:
            proc.stdout.close()
        except OSError:
            pass

    if timed_out["hit"]:
        logout("  [警告] 云扫描超过 %d 秒，已中止（--cloud-timeout 可调）" % args.cloud_timeout)
        rc = rc or 1

    after = {p.name for p in INPUT_DIR.iterdir() if p.is_dir()} if INPUT_DIR.exists() else set()
    added = after - before
    if rc == 0:
        logout("  扫描结束：本轮新增 %d 个笔记目录（input 现有 %d 个）" % (len(added), len(after)))
    else:
        logout("  [警告] 云扫描返回码 %d：可能是没登录/网络不通/云笔记侧报错。" % rc)
        logout("         上面若出现 login/auth 字样，请在 9222 的 Chrome 窗口里重新登录云笔记；")
        logout("         本次仍会用 input 里已有的内容继续答题。")
        logout("  本轮新增 %d 个笔记目录" % len(added))
    return rc, added


# ---------------------------------------------------------------- 选待答目录

def note_label(note_dir: Path) -> str:
    """output 文件名用的短标签。

    必须和原流水线一致：queue.safe_name 把空格和 \\ / : * ? " < > | 一律换成下划线
    （input 目录名 `..._ds 116_xxx` 对应的成品就是 `..._ds_116_xxx`），
    否则会「已有成品也当成没答过」重复调用模型。
    """
    return safe_name(note_dir.name)


def output_path(note_dir: Path) -> Path:
    return OUTPUT_DIR / (note_label(note_dir) + ANSWER_SUFFIX)


def published_html(note_dir: Path) -> Path:
    """旧版流水线的成品名（`<safe_name>_答案横版.html`），只用于兼容判断。"""
    return OUTPUT_DIR / (note_label(note_dir) + "_答案横版.html")


def read_ledger() -> Dict[str, Any]:
    """本流水线的成品账本：目录名 -> {label, html, at}。"""
    data = _load_json(LEDGER, {})
    return data if isinstance(data, dict) else {}


# 兜底页：下次启动要重试，但不能在同一轮常驻里每秒重试（会反复调模型）。
# 记下本轮已经兜底过的目录，同一进程内不再重答，重启后才重试。
_FALLBACK_THIS_RUN: set = set()


def ledger_answer(note_dir: Path) -> Optional[str]:
    rec = read_ledger().get(note_dir.name)
    if isinstance(rec, dict):
        # 兜底说明页不算答过：下次运行要重试，不能因为一页「无法作答」就永久跳过
        if str(rec.get("status") or "ok") == "fallback":
            if note_dir.name not in _FALLBACK_THIS_RUN:
                return None
        html = str(rec.get("html") or "")
        if html and (ROOT / html).exists():
            return str(ROOT / html)
    return None


def write_ledger(note_dir: Path, label: str, html_rel: str, status: str = "ok") -> None:
    data = read_ledger()
    data[note_dir.name] = {"label": label, "html": html_rel, "status": status, "at": _now()}
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    _save_json(LEDGER, data)
    if status == "fallback":
        _FALLBACK_THIS_RUN.add(note_dir.name)


def already_answered(note_dir: Path) -> Optional[str]:
    hit = ledger_answer(note_dir)
    if hit:
        return hit
    if output_path(note_dir).exists():
        return str(output_path(note_dir))
    if published_html(note_dir).exists():
        return str(published_html(note_dir))
    return None


def mark_legacy_backlog(verbose: bool = True) -> int:
    """第一次运行时给「历史积压」建基线：只标记，不补做。

    用户定的规则是旧素材只标已完成、不补做。这条基线必须在第一次云扫描之前
    建好——扫描之后下载进来的才是要处理的新笔记。基线文件存在就不再执行，
    所以之后每次启动都不会把新笔记误标成旧素材。
    """
    if LEGACY_BASELINE.exists():
        return 0
    dirs = list(dict.fromkeys(_input_notes() + ds_dirs(ROOT)))
    ledger = read_ledger()
    marked: List[str] = []
    for d in dirs:
        if d.name in ledger or already_answered(d):
            continue
        try:
            write_ledger(d, "", "", "legacy")
        except OSError as exc:
            if verbose:
                logout("  [警告] 标记旧素材失败：%s（%s）" % (d.name, exc))
            continue
        marked.append(d.name)
    _save_json(LEGACY_BASELINE, {"at": _now(), "marked": len(marked), "dirs": marked})
    if verbose:
        logout("  历史基线 : 标记 %d 个旧素材为已完成（不补做；要回补加 /backlog）" % len(marked))
        logout("             基线文件：%s" % LEGACY_BASELINE)
    return len(marked)


def _input_notes() -> List[Path]:
    if not INPUT_DIR.exists():
        return []
    return [p for p in INPUT_DIR.iterdir() if p.is_dir()]


def ds_dirs(root: Path) -> List[Path]:
    """根目录下名称含 DS 的子目录（大小写不敏感），排除流水线自身目录。"""
    skip = {INPUT_DIR.resolve(), OUTPUT_DIR.resolve(),
            (ROOT / "scripts").resolve(), (ROOT / "tools").resolve(),
            (ROOT / ".workbuddy").resolve()}
    found: List[Path] = []
    try:
        children = list(root.iterdir())
    except OSError as exc:
        raise Fatal("读不了扫描根目录 %s（%s）" % (root, exc))
    for p in children:
        if not p.is_dir():
            continue
        if "ds" not in p.name.lower():
            continue
        try:
            if p.resolve() in skip:
                continue
        except OSError:
            pass
        found.append(p)
    return sorted(found, key=lambda p: p.stat().st_mtime, reverse=True)


def list_notes(args) -> Tuple[List[Path], str]:
    """返回 (候选目录, 来源说明)。

    优先扫「根目录下名称含 DS 的子目录」；一个都没有时回退到 input，
    并把回退原因写进返回的说明里（调用方会打日志，不静默）。
    """
    root = Path(args.ds_root).expanduser() if getattr(args, "ds_root", None) else ROOT
    if root.is_dir():
        found = ds_dirs(root)
        if found:
            return found, "DS 目录：%s 下名称含 DS 的子目录，共 %d 个" % (root, len(found))
        reason = "%s 下没有名称含 DS 的子目录" % root
    else:
        reason = "扫描根目录不存在：%s" % root
    return _input_notes(), "回退 input（%s）" % reason


def select_notes(args, added: set, dedup: Dict[str, Any],
                 notes: List[Path]) -> Tuple[List[Path], str, int]:
    """按「本轮新增 > 未答过的历史」的顺序挑，默认 0 = 全部（无人值守跑完整批）。"""
    mode = ""
    if args.only:
        wanted = [s.strip().lower() for s in args.only.split(",") if s.strip()]

        def _hit(p: Path) -> bool:
            # 只在「标题_id8」这一段里找，避免时间戳里的数字误命中
            tail = p.name.split("_", 1)[1].lower() if "_" in p.name else p.name.lower()
            return p.name.lower() in wanted or any(w in tail for w in wanted)

        notes = [p for p in notes if _hit(p)]
        mode = "按 --only 指定（子串匹配：%s）" % ", ".join(wanted)

    notes.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    skipped = 0
    if args.no_dedup:
        pending = list(notes)
        mode = mode or "按 --no-dedup 关闭去重"
    else:
        pending = []
        for p in notes:
            hit = None if args.force else dedup_hit(p, dedup, args.backlog)
            if hit:
                skipped += 1
                continue
            pending.append(p)
        mode = mode or "去重后待答"

    limit = 0 if args.all else max(0, args.limit)
    if args.only_new:
        pending = [p for p in pending if p.name in added]
        mode = mode or "只看本轮新下载"

    if not mode and added:
        fresh = [p for p in pending if p.name in added]
        if fresh:
            pending, mode = fresh, "本轮新下载的笔记"
        else:
            mode = "历史回补（本轮新笔记都已有回答）"

    if not mode:
        mode = "历史回补（还没答过的）" if not args.force else "按 --force 重答"
    return (pending[:limit] if limit else pending), mode, skipped


# ---------------------------------------------------------------- 去重账本

def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _save_json(path: Path, data: Any) -> None:
    """按原文件的格式写回：UTF-8、不转义中文、indent=2、末尾不带换行。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2),
                   encoding="utf-8", newline="\n")
    os.replace(str(tmp), str(path))


def meta_quiet(note_dir: Path) -> Dict[str, Any]:
    """读 resources.json，读不到就 {}（去重判断不该为此报错）。"""
    try:
        data = json.loads((note_dir / "resources.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


# 账本按 mtime+size 缓存：常驻时每秒重读三份账本（约 167 KB JSON）不值得，
# 文件没变就直接复用上次解析结果；写入方一改文件，mtime 变，下一次自然重读。
_JSON_CACHE: Dict[str, Tuple[int, int, Any]] = {}


def _load_json_cached(path: Path, default):
    try:
        st = path.stat()
    except OSError:
        return default
    key = (st.st_mtime_ns, st.st_size)
    hit = _JSON_CACHE.get(str(path))
    if hit is not None and hit[0] == key[0] and hit[1] == key[1]:
        return hit[2]
    data = _load_json(path, default)
    _JSON_CACHE[str(path)] = (key[0], key[1], data)
    return data


def note_ready(note_dir: Path) -> Tuple[bool, str]:
    """素材是否已经写完：不看过期时间，只看必需文件是否齐全。

    html2note 的 downloadOne 是「建目录 → 写图片/snapshot（html2note.js:620）→
    最后写 resources.json（html2note.js:629）」的顺序，所以 resources.json 存在且能解析
    就是「这份素材已经落全」的信号。这样 1 秒扫一次也不会读到半个素材，又不用等固定秒数。
    图片为空（纯测试/空笔记）也算写完：这种笔记要照常出一页说明，不能卡在等待里。
    """
    res = note_dir / "resources.json"
    if not res.is_file():
        return False, "还在下载（缺 resources.json）"
    try:
        if res.stat().st_size <= 2:
            return False, "resources.json 为空"
    except OSError:
        return False, "resources.json 读不到"
    if not meta_quiet(note_dir):
        return False, "resources.json 还没写完（解析失败）"
    return True, ""


def read_dedup() -> Dict[str, Any]:
    """三份既有账本，结构按各自的写入方：

    - cloud-seen.json     (html2note 下载账本) : {baselineAt, seen:{fileId:{at,title,ver,upd,dir,files,bytes}}}
    - wake_note_seen.json (wake_on_note 通知账本): {seen:[目录名…], fails:{}, at}
    - uploaded.json       (html2note 上传账本) : {output 相对路径:{htmlSha,pdf,pages,pdfBytes,note:{fileId,title}}}
    """
    cloud = _load_json_cached(DEDUP_CLOUD, {})
    wake = _load_json_cached(DEDUP_WAKE, {})
    upload = _load_json_cached(DEDUP_UPLOAD, {})
    cloud = cloud if isinstance(cloud, dict) else {}
    wake = wake if isinstance(wake, dict) else {}
    upload = upload if isinstance(upload, dict) else {}
    seen = cloud.get("seen")
    names = wake.get("seen")
    return {
        "cloud": cloud,
        "wake": wake,
        "upload": upload,
        "cloud_seen": seen if isinstance(seen, dict) else {},
        "wake_seen": set(names) if isinstance(names, list) else set(),
    }


def dedup_hit(note_dir: Path, dedup: Dict[str, Any],
              backlog: bool = False) -> Optional[str]:
    """命中就返回一句人话（说明被哪份账本拦下），否则 None。

    cloud-seen / wake_note_seen 只能证明「下载过、通知过」，不能证明「答过」，
    所以它们必须和「回答/成品已存在」同时成立才算命中——否则刚下载的新笔记
    会被它自己的下载记录误跳过。
    """
    rec = read_ledger().get(note_dir.name)
    if (isinstance(rec, dict) and str(rec.get("status") or "") == "legacy"
            and not backlog):
        return "旧素材：首次建基线时已标记完成（/backlog 可回补）"
    meta = meta_quiet(note_dir)
    fid = str(meta.get("fileId") or "")
    title = str(meta.get("fileName") or "")
    answered = already_answered(note_dir)

    for rel, rec in (dedup.get("upload") or {}).items():
        note = (rec or {}).get("note") or {}
        if fid and str(note.get("fileId") or "") == fid:
            return "uploaded.json 已有上传记录（%s）" % rel
        if not fid and title and str(note.get("title") or "") == title:
            return "uploaded.json 已有同标题上传记录（%s）" % rel

    if answered:
        if fid and fid in dedup.get("cloud_seen", {}):
            return "已答过，且 cloud-seen.json 有该笔记（%s）" % answered
        if note_dir.name in dedup.get("wake_seen", set()):
            return "已答过，且 wake_note_seen.json 通知过（%s）" % answered
        return "已答过（%s）" % answered
    return None


def record_dedup(note_dir: Path, meta: Dict[str, Any]) -> None:
    """把「这条已答过」合并进账本，原有字段一律不动。

    - cloud-seen.json：变更判定靠 title/ver，所以只补 at/title/dir，
      不写 ver/upd/files/bytes，避免被 html2note 误判成「标题变化」重新下载。
    - wake_note_seen.json：seen 是目录名数组，追加后按原脚本的 sorted 落盘。
    - uploaded.json：不动。它记的是「HTML→PDF 已上传」，按 htmlSha/pdf 校验，
      写进去会让 html2note 以为某份 HTML 传过，属于污染账本。
    """
    fid = str(meta.get("fileId") or "")
    title = str(meta.get("fileName") or note_dir.name)
    now = datetime.now().astimezone().isoformat(timespec="seconds")

    cloud = _load_json(DEDUP_CLOUD, {})
    cloud = cloud if isinstance(cloud, dict) else {}
    seen = cloud.get("seen")
    if not isinstance(seen, dict):
        seen = {}
        cloud["seen"] = seen
    if fid:
        rec = seen.get(fid)
        if isinstance(rec, dict):
            rec["at"] = now
            rec.setdefault("title", title)
            rec.setdefault("dir", "input\\" + note_dir.name)
        else:
            seen[fid] = {"at": now, "title": title,
                         "dir": "input\\" + note_dir.name}
        _save_json(DEDUP_CLOUD, cloud)
        logout("  [账本] cloud-seen.json ← %s「%s」" % (fid, title))

    wake = _load_json(DEDUP_WAKE, {})
    wake = wake if isinstance(wake, dict) else {}
    names = wake.get("seen")
    names = list(names) if isinstance(names, list) else []
    if note_dir.name not in names:
        names.append(note_dir.name)
    wake["seen"] = sorted(names)
    if not isinstance(wake.get("fails"), dict):
        wake["fails"] = {}
    wake["at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    _save_json(DEDUP_WAKE, wake)
    logout("  [账本] wake_note_seen.json ← %s（共 %d 条）" % (note_dir.name, len(names)))
    logout("  [账本] uploaded.json 只读，不改（上传账本归 html2note 维护）")


# ---------------------------------------------------------------- 系列会话

def note_title(note_dir: Path, meta: Dict[str, Any]) -> str:
    for key in ("fileName", "title", "name"):
        val = meta.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
    return note_dir.name


def series_of(note_dir: Path, meta: Dict[str, Any]) -> Optional[str]:
    """ds 140 / ds 140.1 / DS140 都归到系列 "140"；没有编号返回 None。"""
    for text in (note_title(note_dir, meta), note_dir.name):
        m = SERIES_RE.search(text or "")
        if m:
            return m.group(1)
    return None


class SeriesSessions:
    """系列号 -> DSH 会话 id 的持久映射（.workbuddy/series-sessions.json）。

    { "140": {"session": "session-…", "created": "...", "updated": "...",
              "notes": ["input\\…"]} }
    """

    def __init__(self) -> None:
        data = _load_json(SERIES_MAP, {})
        self.data: Dict[str, Any] = data if isinstance(data, dict) else {}

    def get(self, series: Optional[str]) -> Optional[str]:
        if not series:
            return None
        rec = self.data.get(series)
        sid = rec.get("session") if isinstance(rec, dict) else None
        return str(sid) if sid else None

    def remember(self, series: str, session_id: str, note_name: str) -> None:
        now = datetime.now().astimezone().isoformat(timespec="seconds")
        rec = self.data.get(series)
        if not isinstance(rec, dict):
            rec = {"created": now}
        notes = rec.get("notes")
        notes = list(notes) if isinstance(notes, list) else []
        if note_name not in notes:
            notes.append(note_name)
        rec["session"] = session_id
        rec["updated"] = now
        rec["notes"] = notes
        self.data[series] = rec
        _save_json(SERIES_MAP, self.data)

    def forget(self, series: str) -> None:
        if series in self.data:
            self.data.pop(series, None)
            _save_json(SERIES_MAP, self.data)


def _pid_alive(pid: int) -> bool:
    """判断持锁进程是否还活着；用来识别「上次被强杀留下的锁」。"""
    if pid <= 0:
        return False
    try:
        if os.name == "nt":
            import ctypes

            handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, pid)
            if not handle:
                return False
            ctypes.windll.kernel32.CloseHandle(handle)
            return True
        os.kill(pid, 0)
        return True
    except OSError:
        return False
    except Exception:  # noqa: BLE001 - 判断不了就当作活着，宁可排队
        return True


@contextlib.contextmanager
def series_lock(series: Optional[str], wait_seconds: int = 600):
    """同一系列的会话同一时刻只允许一个进程写；抢不到就排队，超时才报错。"""
    try:
        LOCK_DIR.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise Fatal("建不了锁目录 %s（%s）" % (LOCK_DIR, exc))
    path = LOCK_DIR / ("series-%s.lock" % (series or "none"))
    started = time.time()
    announced = False
    fd = -1
    while True:
        try:
            fd = os.open(str(path), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, ("%d %s" % (os.getpid(), _now())).encode("utf-8"))
            os.close(fd)
            fd = -1
            break
        except FileExistsError:
            holder = 0
            with contextlib.suppress(OSError, ValueError, IndexError):
                holder = int(path.read_text("utf-8", "replace").split()[0])
            if holder and holder != os.getpid() and not _pid_alive(holder):
                logout("  [锁] %s 的持锁进程 %d 已退出，接管" % (path.name, holder))
                with contextlib.suppress(OSError):
                    path.unlink()
                continue
            try:
                age = time.time() - path.stat().st_mtime
            except OSError:
                age = 0.0
            if age > wait_seconds:
                logout("  [锁] %s 已陈旧 %.0f 秒（持锁进程可能已退出），接管" % (path.name, age))
                with contextlib.suppress(OSError):
                    path.unlink()
                continue
            if time.time() - started > wait_seconds:
                raise Fatal("系列 %s 的会话被另一个进程占用超过 %d 秒：%s"
                            % (series, wait_seconds, path))
            if not announced:
                logout("  [锁] 系列 %s 的会话正被另一个进程使用，排队等待…" % series)
                announced = True
            time.sleep(0.5)
        except OSError as exc:
            if fd >= 0:
                os.close(fd)
            raise Fatal("建不了锁文件 %s（%s）" % (path, exc))
    try:
        yield
    finally:
        if fd >= 0:
            with contextlib.suppress(OSError):
                os.close(fd)
        with contextlib.suppress(OSError):
            path.unlink()


# ---------------------------------------------------------------- 引擎

def resolve_dsh(explicit: Optional[str]) -> Optional[str]:
    if explicit:
        return explicit if Path(explicit).exists() else None
    found = shutil.which("dsh")
    if found:
        return found
    for variable in ("ProgramFiles", "ProgramFiles(x86)"):
        directory = os.environ.get(variable)
        if directory:
            candidate = Path(directory) / "DSH/resources/runtime/cli/bin/dsh.cmd"
            if candidate.is_file():
                return str(candidate)
    return None


def harness_sessions() -> set:
    """DSH 已经落盘的会话 id 集合。

    headless 跑完会把整段往返（提示词 + 回答 + 工具调用）写成
    <DSH_HOME>/sessions/<工作区>/session-*/session.v4.jsonl.zstd，
    在 DSH 里打开这个会话就能看到本条的全部记录。
    """
    home = os.environ.get("DSH_HOME") or str(Path.home() / ".dsh")
    try:
        return {p.parent.name for p in Path(home, "sessions").glob("*/session-*/*.jsonl.zstd")}
    except OSError:
        return set()


def call_harness(prompt: str, args, series: Optional[str] = None,
                 sessions: Optional["SeriesSessions"] = None,
                 note_name: str = "") -> Tuple[str, Optional[str]]:
    dsh = resolve_dsh(args.dsh)
    if not dsh:
        raise Fatal(
            "找不到 dsh 命令。请把 DSH 装好并让它进 PATH，或用 --dsh 指定 dsh.cmd 的完整路径。"
        )
    env = dict(os.environ)
    # 文件里读到的 key 也要生效（双击 bat 时环境变量是空的）
    key = (os.environ.get("DEEPSEEK_API_KEY") or "").strip() or _HARNESS_KEY.strip()
    if key:
        env["DEEPSEEK_API_KEY"] = key

    session_id = sessions.get(series) if (sessions and series) else None
    if series:
        if session_id:
            logout("  [系列] ds %s 接管已有会话 %s（同系列前序问答都在里面）"
                   % (series, session_id))
        else:
            logout("  [系列] ds %s 还没有会话，本次新建；后续同系列的笔记会接管它" % series)

    def _run(run_session: Optional[str]):
        cmd = [dsh, "--profile", args.profile]
        # --patch 是 dsh 启动器自己的开关（必须紧跟在 --profile 后，放在它后面会
        # 被当成 app 参数）：把全局 insert 的 rea MCP（229 个逆向工具）关掉，
        # 每次请求少发约 290 KB 工具定义，模型也不会去点无关工具。
        if not getattr(args, "keep_rea", False):
            cmd += ["--patch", str(ensure_no_rea_patch())]
        cmd += ["--approval-policy", "never"]
        if run_session:
            cmd += ["--session-id", run_session]
        cmd.append("-")
        logout("  命令：%s" % " ".join(cmd))
        logout("  说明：提示词走 stdin，最终回答取 stdout；诊断信息在 stderr。")
        logout("  正在等待 harness 返回（最长 %d 秒；这期间控制台没有新行是正常的）…"
               % args.timeout)
        try:
            return subprocess.run(
                cmd, input=prompt.encode("utf-8"), cwd=str(ROOT), env=env,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=args.timeout,
            )
        except subprocess.TimeoutExpired:
            raise NoteError(
                "harness 超过 %d 秒没有返回（--timeout 可调）。图片多/题量大时正常，"
                "可以先 /limit 1 单条重试。" % args.timeout
            )

    before_sessions = harness_sessions()
    proc = _run(session_id)
    out = _decode(proc.stdout).strip()
    err = _decode(proc.stderr).strip()

    # 会话被清掉（DSH 里删过/换过 profile）时 --session-id 会报错：丢掉映射，重建一次
    if (session_id and proc.returncode != 0 and not out
            and "session" in err.lower() and ("unknown" in err.lower() or "not found" in err.lower())):
        logout("  [系列] 会话 %s 已不可用，丢弃映射并新建会话后重试一次" % session_id)
        if sessions:
            sessions.forget(series)
        session_id = None
        proc = _run(None)
        out = _decode(proc.stdout).strip()
        err = _decode(proc.stderr).strip()

    if err:
        # 诊断信息也打出来，出问题时能直接看到是哪一层挂了
        logout("  [harness stderr]")
        for line in err.splitlines()[-20:]:
            logout("    " + line)

    new_sessions = sorted(harness_sessions() - before_sessions)
    if new_sessions:
        logout("  [harness 会话] %s" % "、".join(new_sessions))
        logout("    这次往返的完整记录已存进 DSH 会话；在 DSH 的会话列表里打开它，"
               "就能看到本条发出的请求和模型的回答。")
    if session_id is None and new_sessions:
        session_id = new_sessions[0]
        if sessions and series:
            logout("  [系列] 记下 ds %s -> %s（下次同系列自动接管）" % (series, session_id))
    if sessions and series and session_id and note_name:
        sessions.remember(series, session_id, note_name)

    if "MISSING_CREDENTIAL" in err or "no API key" in err:
        raise RetryableError(
            "DeepSeek harness 没有可用的 API Key。三种给法任选一种：\n"
            "        1) 先在命令行 set DEEPSEEK_API_KEY=sk-xxx 再运行本脚本；\n"
            "        2) 把 key 单独一行写进 %s；\n"
            "        3) 把 key 写进 %s（或 config.api.json 的 apiKeyFile）。\n"
            "        脚本不会把 key 打印出来，也不会写进日志。"
            % (ROOT / ".workbuddy" / "deepseek.key", ROOT / "config.api.key"),
            delay=getattr(args, "credential_retry", 300),
        )
    if proc.returncode != 0 and not out:
        raise NoteError("harness 退出码 %d，且没有输出：\n        %s"
                        % (proc.returncode, (err or "（stderr 为空）")[:800]))
    if not out:
        raise NoteError("harness 没有输出内容（退出码 %d）" % proc.returncode)
    return out, session_id


def api_config() -> Dict[str, Any]:
    cfg = solver.load_api_config(ROOT)
    cfg["base_url"] = cfg.get("base_url") or os.environ.get("ANSWER_API_BASE") or DEFAULT_API_BASE
    cfg["model"] = cfg.get("model") or os.environ.get("ANSWER_API_MODEL") or DEFAULT_API_MODEL
    if not cfg.get("api_key"):
        # 文件里的 key（.workbuddy/deepseek.key、config.api.key）也要能用
        cfg["api_key"] = read_key(cfg)[0] or (os.environ.get("DEEPSEEK_API_KEY") or "").strip()
    return cfg


def call_api(note_dir: Path, meta: Dict[str, Any], images: List[Path],
             texts: List[Path], args) -> str:
    cfg = api_config()
    messages = build_api_messages(note_dir, meta, images, texts, cfg)
    logout("  system=%d 字符 | user 文本=%d 字符 | 图片=%d 张"
           % (len(messages[0]["content"]), len(messages[1]["content"][0]["text"]),
              len(messages[1]["content"]) - 1))
    return call_api_messages(messages, cfg, args)


def call_api_messages(messages: List[Dict[str, Any]], cfg: Dict[str, Any], args) -> str:
    """把一组消息发给 OpenAI 兼容端点；call_api 与「改写重试」共用这一段。"""
    key = str(cfg.get("api_key") or "")
    if not key:
        raise Fatal(
            "走 HTTP 接口需要 key：设置 ANSWER_API_KEY 或 DEEPSEEK_API_KEY，"
            "或写进 %s。" % (ROOT / "config.api.key")
        )
    url = apiclient.normalize_endpoint(str(cfg["base_url"]))
    logout("  POST %s" % url)
    logout("  model=%s | temperature=%s | 消息 %d 条"
           % (cfg["model"], cfg.get("temperature", 0.3), len(messages)))
    logout("  Key：%s" % _mask(key))
    try:
        return apiclient.chat(
            messages,
            base_url=str(cfg["base_url"]),
            api_key=key,
            model=str(cfg["model"]),
            timeout=float(cfg.get("timeout") or 240),
            temperature=float(cfg.get("temperature") or 0.3),
            max_tokens=int(cfg["max_tokens"]) if cfg.get("max_tokens") else None,
            retries=int(cfg.get("retries") or 1),
        )
    except apiclient.ApiError as exc:
        status = getattr(exc, "status", None)
        hint = ""
        if status in (400, 413, 422):
            hint = ("\n        常见原因：这个模型不支持图片输入（deepseek-chat 是纯文本）。"
                    "改用 --engine harness，或把 base_url 指向支持视觉的 OpenAI 兼容端点。")
        elif status in (401, 403):
            hint = "\n        常见原因：key 无效、过期，或该 key 没有这个模型的权限。"
        elif status is None:
            hint = ("\n        常见原因：网络不通/代理拦截/DNS 失败。"
                    "确认能直接访问 %s。" % cfg["base_url"])
        if status in (401, 403, 429) or (isinstance(status, int) and status >= 500):
            # 换一批调用也一样的结果：不记这一条失败，退避后整批重试
            raise RetryableError("接口调用失败：%s%s" % (exc, hint),
                                 delay=getattr(args, "credential_retry", 300))
        raise NoteError("接口调用失败：%s%s" % (exc, hint))




def note_number(note_dir: Path, meta: Dict[str, Any]) -> str:
    """笔记编号：ds 140 -> 140，ds 140.1 -> 140.1；没有编号返回空串。"""
    for text in (note_title(note_dir, meta), note_dir.name):
        m = NUMBER_RE.search(text or "")
        if m:
            return m.group(1)
    return ""


def _safe_stem(text: str) -> str:
    text = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", text)
    text = re.sub(r"\s+", " ", text).strip(" .")
    return text[:40].strip()


def _topic_from_md(md_text: str) -> str:
    """从草稿里取概述：先看模型给的 `<!-- 概述: … -->`，再退回首行标题 `# 学科 · 主题`。"""
    m = re.search(r"<!--\s*概述\s*[:：]\s*(.+?)\s*-->", md_text)
    if m:
        return _safe_stem(m.group(1))
    for line in md_text.splitlines():
        line = line.strip()
        if line.startswith("# "):
            head = line[2:].strip()
            if "·" in head:
                head = head.split("·", 1)[1]
            return _safe_stem(head)
    return ""


def draft_label(note_dir: Path, meta: Dict[str, Any], md_text: str) -> str:
    """草稿/成品名：`<编号> <概述>`（新版 AGENTS），没编号就只用概述。"""
    num = note_number(note_dir, meta)
    topic = _topic_from_md(md_text)
    if not topic:
        # 模型没给概述时退回首行标题/笔记标题，但要先把「ds 140」这段去掉
        topic = _safe_stem(re.sub(r"(?<![A-Za-z])ds[\s_]*\d+(?:\.\d+)?", "",
                                  note_title(note_dir, meta), flags=re.IGNORECASE))
    topic = _safe_stem(topic) or "答题"
    if num and topic.startswith(num):
        return _safe_stem(topic) or ("%s 答题" % num)
    return _safe_stem(("%s %s" % (num, topic)).strip()) or note_dir.name


def strip_label_comment(md_text: str) -> str:
    return re.sub(r"^[ \t]*<!--\s*概述\s*[:：].*?-->[ \t]*\r?\n?", "", md_text, count=1,
                  flags=re.M)


def draft_path(label: str) -> Path:
    return DRAFTS_DIR / ("%s.md" % label)


def staged_path(label: str) -> Path:
    return STAGING_DIR / ("%s.html" % label)


def final_html(label: str) -> Path:
    return OUTPUT_DIR / ("%s.html" % label)


def precheck_images(md_text: str) -> List[str]:
    """落盘前查草稿里的图片引用：渲染器找不到文件会静默降级成 alt 文字。

    规范要求「裁局部放大」「画键线式」的图都要内嵌，所以这一步不能省：
    路径不存在、格式不支持、超过 4 MB 都要当场报出来，交回模型改。
    """
    problems: List[str] = []
    for target in IMG_MD_RE.findall(md_text):
        raw = target.strip().strip("<>")
        if not raw:
            continue
        if re.match(r"^[a-z]+://", raw, re.IGNORECASE):
            problems.append("图片用了外链（渲染器只认本地文件）：%s" % raw[:120])
            continue
        p = Path(raw)
        if not p.is_absolute():
            p = ROOT / raw
        if not p.exists():
            problems.append("图片文件不存在：%s" % raw[:160])
            continue
        if p.suffix.lower() not in {".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"}:
            problems.append("图片格式不支持（png/jpg/jpeg/webp/gif/svg）：%s" % raw[:160])
            continue
        try:
            size = p.stat().st_size
        except OSError as exc:
            problems.append("读不了图片 %s（%s）" % (raw[:120], exc))
            continue
        if size > 4 * 1024 * 1024:
            problems.append("图片超过 4 MB（%d 字节），渲染器会拒绝：%s" % (size, raw[:120]))
    return problems


# 正文里的裸写化学式（不在 $...$ 内）。规范要求化学式用 \mathrm{} 写正体，
# 但渲染器只处理 $...$，裸写的 O2 会原样印成 ASCII；这里只做「提示」，
# 不阻断发布（用户 2026-11-29 定：回喂警告即可，不强制）。
BARE_FORMULA_RE = re.compile(
    r"(?<![A-Za-z0-9_\\])"
    r"(?:O2|O3|H2O|H2O2|CO2|SO2|SO3|NO2|N2|H2|Cl2|Br2|F2|I2|HClO3|HClO|"
    r"H2SO4|HNO3|NH3|CH4|C2H5OH|NaHCO3|Na2CO3|NaOH|CaCO3|Cl2\(aq\)|Cl2\(g\))"
    r"(?![A-Za-z0-9_])"
)


def _formula_tex(name: str) -> str:
    r"""把 O2 这样的裸写转成规范写法 $\mathrm{O_2}$。"""
    return "$\\mathrm{%s}$" % re.sub(r"(\d+)", r"_\1", name)


def bare_formula_warnings(md_text: str, limit: int = 12) -> List[str]:
    """找正文里没包进 `$...$` 的化学式，返回给模型看的改写提示。

    只提示、不拦截：process_one() 会把它拼进 feedback 让模型改一轮，
    模型坚持不改也照样发布，只在控制台留一行 `[警告]`。
    """
    hits: List[str] = []
    for lineno, line in enumerate(md_text.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or stripped.startswith("!["):
            continue
        # 按 $ 切段，偶数下标在公式外；奇偶不会错，因为 $ 都成对出现
        segs = line.split("$")
        for k in range(0, len(segs), 2):
            for m in BARE_FORMULA_RE.finditer(segs[k]):
                hits.append("第 %d 行：「%s」应写成 %s"
                            % (lineno, m.group(0), _formula_tex(m.group(0))))
    if len(hits) > limit:
        hidden = len(hits) - limit
        hits = hits[:limit] + ["……另外还有 %d 处同类问题" % hidden]
    return hits


# `\ce{...}` 方程式：mhchem 扩展已随 KaTeX 一起注入，可以做质量守恒的提示检查。
# 只提示不拦截（和裸写化学式同一套处理），因为 mhchem 也支持一些本解析器
# 不认识的写法（水合物、配合物、电子式），误报不能挡住发布。
CE_RE = re.compile(r"\\ce\{((?:[^{}]|\{[^{}]*\})*)\}")


def _count_formula_group(s: str) -> Dict[str, int]:
    """数一段化学式里的原子，支持 Ca(OH)2、CuSO4·5H2O 这种写法。"""
    counts: Dict[str, int] = {}
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "(":
            depth, j = 1, i + 1
            while j < len(s) and depth:
                if s[j] == "(":
                    depth += 1
                elif s[j] == ")":
                    depth -= 1
                j += 1
            inner = _count_formula_group(s[i + 1:j - 1])
            m = re.match(r"(\d+)", s[j:])
            mult = int(m.group(1)) if m else 1
            j += len(m.group(1)) if m else 0
            for el, n in inner.items():
                counts[el] = counts.get(el, 0) + n * mult
            i = j
        elif ch.isupper():
            m = re.match(r"([A-Z][a-z]?)(\d*)", s[i:])
            if not m:
                i += 1
                continue
            counts[m.group(1)] = counts.get(m.group(1), 0) + int(m.group(2) or 1)
            i += m.end()
        else:
            i += 1
    return counts


def _count_side(text: str) -> Dict[str, int]:
    text = re.sub(r"\[[^\]]*\]", "", text)      # \ce{->[\text{催化剂}]} 的箭头条件
    text = re.sub(r"\^(?:\{[^{}]*\}|\d*[+-])", "", text)  # 电荷 SO4^2-（不能贪心，否则吃掉后面的物种）
    text = re.sub(r"_(?:\{[^{}]*\}|\d+)", "", text)
    total: Dict[str, int] = {}
    for term in text.split("+"):
        term = term.strip().replace("·", ".").replace(" ", "")
        term = term.rstrip("v^").rstrip(".")
        if not term:
            continue
        for part in term.split("."):
            part = part.strip()
            if not part:
                continue
            coeff = 1
            m = re.match(r"^(\d+)", part)
            if m:
                coeff = int(m.group(1))
                part = part[m.end():]
            for el, n in _count_formula_group(part).items():
                total[el] = total.get(el, 0) + n * coeff
    return total


def ce_balance_warnings(md_text: str, limit: int = 6) -> List[str]:
    r"""检查 `\ce{...}` 里用 `->`/`<=>` 写的方程式两边原子数是否相等。

    只返回提示文字（给模型看），不阻断发布：水合物、配合物等写法会误报，
    宁可漏报也不能把正确的草稿卡住。
    """
    hits: List[str] = []
    for m in CE_RE.finditer(md_text):
        body = m.group(1).strip()
        if "->" not in body:
            continue
        left, _, right = body.partition("->")
        right = right.split("<=>")[0]
        if not left.strip() or not right.strip():
            continue
        lcount, rcount = _count_side(left), _count_side(right)
        if not lcount and not rcount:
            continue
        if lcount != rcount:
            diff = [el for el in sorted(set(lcount) | set(rcount))
                    if lcount.get(el, 0) != rcount.get(el, 0)]
            detail = "，".join("%s %d→%d" % (el, lcount.get(el, 0), rcount.get(el, 0))
                              for el in diff)
            hits.append("方程式「%s」两边原子数不等（%s）" % (body, detail))
    if len(hits) > limit:
        hits = hits[:limit] + ["……另外还有 %d 条方程式没配平" % (len(hits) - limit)]
    return hits


def ensure_no_rea_patch() -> Path:
    """写一份 `--patch` 覆盖层，把 rea MCP（229 个逆向工具）在本流水线里关掉。

    为什么不写进 profile 的 cordis.patch.yml：那个层在全局 insert 之前应用，
    `dsh --dump-config` 会报 `patch: entry "rea-mcp" not found`。`--patch`
    是最后一层，实测工具从 256 降到 24，rea 归零。
    """
    text = ("# generated by scripts/note_answer.py for this pipeline only\n"
            "# disable the globally inserted rea-mcp (229 reverse-engineering tools)\n"
            "- id: rea-mcp\n"
            "  disabled: true\n")
    try:
        NO_REA_PATCH.parent.mkdir(parents=True, exist_ok=True)
        old = NO_REA_PATCH.read_text(encoding="utf-8") if NO_REA_PATCH.exists() else ""
        if old != text:
            NO_REA_PATCH.write_text(text, encoding="utf-8", newline="\n")
    except OSError as exc:
        logout("  [警告] 写不了 %s（%s）；本次会带着 rea 工具跑" % (NO_REA_PATCH, exc))
    return NO_REA_PATCH


def run_pipeline(argv: List[str], timeout: int = 600) -> Tuple[int, str]:
    """跑 scripts/pipeline.py 的子命令，逐行打印它的输出并返回 (退出码, 全文)。"""
    cmd = [sys.executable, str(PIPELINE_PY)] + argv
    logout("  命令：%s" % " ".join(cmd))
    try:
        proc = subprocess.run(cmd, cwd=str(ROOT), stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=timeout,
                              env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    except subprocess.TimeoutExpired:
        raise NoteError("pipeline.py %s 超过 %d 秒没结束" % (argv[0], timeout))
    except OSError as exc:
        raise NoteError("跑不了 pipeline.py：%s" % exc)
    text = _decode(proc.stdout).strip()
    for line in text.splitlines():
        logout("    " + line)
    return proc.returncode, text


def render_check(draft: Path) -> Tuple[int, str]:
    return run_pipeline(["render", str(draft), "--check"])


def publish_staged(label: str, draft: Path, force: bool = False) -> Optional[Path]:
    argv = ["publish", str(staged_path(label)), "--md", str(draft)]
    if force:
        argv.append("--force")
    rc, _text = run_pipeline(argv)
    if rc != 0:
        return None
    return final_html(label)


def fallback_draft(label: str, reason: str) -> str:
    """模型/渲染都失败时用内置模板写一页说明，照常 render + publish + 上传。"""
    reason = reason.strip() or "（没有给出原因）"
    body = "\n".join("  " + ln if ln.strip() else "" for ln in reason.splitlines()[:30])
    return (
        "# 说明 · 本条无法作答\n\n"
        "## %s\n\n"
        "**答案**：本条素材暂时无法生成答案页，下面说明原因与已做的检查。\n\n"
        "**解析**\n"
        "生成失败的经过：\n\n"
        "%s\n"
        "草稿与渲染日志已留在 `.workbuddy` 下，修好素材或提示词后重跑同一条命令即可。\n\n"
        "**补充理解**\n"
        "这一页是兜底产物：模型连续 %d 次没能交出通过自检的草稿，或渲染/发布环节报错。\n"
        "保留这一页是为了让每条素材在 output 里都有对应文件，不会被静默丢掉。\n\n"
        "**高中范围**：本页不含学科内容，仅说明处理状态。\n" % (label, body, RENDER_RETRIES)
    )


def upload_outputs() -> None:
    """把本轮新产出的 HTML 交给 html2note：转 PDF 并上传云笔记（未变则自动跳过）。"""
    if not HTML2NOTE_JS.exists():
        logout("  [上传] 找不到 %s，跳过上传。" % HTML2NOTE_JS)
        return
    node = shutil.which("node") or "node"
    cmd = [node, str(HTML2NOTE_JS)]
    logout("  上传命令：%s" % " ".join(cmd))
    try:
        proc = subprocess.run(cmd, cwd=str(ROOT), stdout=subprocess.PIPE,
                              stderr=subprocess.STDOUT, timeout=900,
                              env=dict(os.environ, PYTHONIOENCODING="utf-8"))
    except subprocess.TimeoutExpired:
        logout("  [上传] 超过 900 秒没结束，已放弃；稍后重跑 bat 会补传（未变的不重传）。")
        return
    except OSError as exc:
        logout("  [上传] 起不了 node（%s），已跳过。" % exc)
        return
    for line in _decode(proc.stdout).splitlines()[-40:]:
        logout("    " + line)
    logout("  上传进程退出码：%d" % proc.returncode)


# ---------------------------------------------------------------- 单条处理

def process_one(idx: int, total: int, note_dir: Path, engine: str, args,
                series: Optional[str] = None,
                sessions: Optional["SeriesSessions"] = None) -> str:
    """返回 "ok" / "skip" / "fail"。异常已在这里转成提示。"""
    stage("[%d/%d] %s" % (idx, total, note_dir.name))
    try:
        if not note_dir.exists():
            raise NoteError("目录不存在")
        meta = read_resources(note_dir)
        images = note_images(note_dir, meta)
        texts = note_texts(note_dir)
        print_sources(note_dir, meta, images, texts)

        if not images and not texts:
            logout("  [跳过] 这条笔记没有可读的图片或文本，无法作答。")
            return "skip"

        stage("[%d/%d] 发往模型的请求" % (idx, total))
        if engine == "api":
            cfg = api_config()
            key = str(cfg.get("api_key") or "")
            if not key:
                raise Fatal("走 HTTP 接口需要 key（ANSWER_API_KEY / DEEPSEEK_API_KEY / config.api.key）")
            messages = build_api_messages(note_dir, meta, images, texts, cfg)
            logout("  端点：%s" % apiclient.normalize_endpoint(str(cfg["base_url"])))
            logout("  模型：%s" % cfg["model"])
            logout("  消息：system（%d 字符）+ user（文本 %d 字符 + %d 张图片内联）"
                   % (len(messages[0]["content"]),
                      len(messages[1]["content"][0]["text"]), len(messages[1]["content"]) - 1))
            logout("  ---- user 文本 ----")
            for line in messages[1]["content"][0]["text"].splitlines():
                logout("  | " + line)
            logout("  ---- 文本结束（图片以 base64 内联，不打印） ----")
            if args.dry_run:
                logout("  [dry-run] 未真正发送请求，也未写文件。")
                return "skip"
            answer = call_api(note_dir, meta, images, texts, args)
            session_id: Optional[str] = None
        else:
            prompt = build_harness_prompt(note_dir, meta, images, texts)
            logout("  完整提示词（%d 字符）：" % len(prompt))
            logout("  " + "-" * 70)
            for line in prompt.splitlines():
                logout("  | " + line)
            logout("  " + "-" * 70)
            if args.dry_run:
                logout("  [dry-run] 未调用 harness，也未写文件。")
                return "skip"
            answer, session_id = call_harness(prompt, args, series, sessions, note_dir.name)

        logout("")
        logout("  ===== 模型返回的回答（原文） =====")
        for line in answer.splitlines():
            logout("  " + line)
        logout("  ===== 回答结束（%d 字符） =====" % len(answer))

        body = strip_label_comment(solver.clean_markdown(answer))
        if len(body.strip()) < 20:
            raise NoteError("清洗后的回答过短（%d 字符），当作失败处理，避免落一个空草稿"
                            % len(body.strip()))

        label = draft_label(note_dir, meta, answer)
        draft = draft_path(label)
        logout("")
        logout("  [命名] %s（编号=%s）" % (label, note_number(note_dir, meta) or "无"))
        logout("  [草稿] %s" % draft)
        if final_html(label).exists() and not args.force:
            logout("  [跳过] 已有成品：%s（要重答加 /force）" % final_html(label))
            return "skip"

        # B 方案：模型只写草稿；草稿要过「图片预检 -> render --check」才算过关。
        # 不过关就把问题原样交回模型改写，最多 RENDER_RETRIES 轮。
        approved = False
        problems: List[str] = []
        render_text = ""
        feedback = ""
        warned_once = False          # 裸写化学式只回喂一次，不硬卡
        remaining_warn: List[str] = []
        for attempt in range(1, RENDER_RETRIES + 1):
            if attempt > 1:
                stage("[%d/%d] 第 %d 轮改写（上一轮没过自检）" % (idx, total, attempt))
                if engine == "api":
                    cfg = api_config()
                    msgs = build_api_messages(note_dir, meta, images, texts, cfg) + [
                        {"role": "user", "content": apiclient.text_part(feedback)}]
                    answer = call_api_messages(msgs, cfg, args)
                    session_id = None
                else:
                    answer, session_id = call_harness(
                        prompt + "\n\n" + feedback, args, series, sessions, note_dir.name)
                for line in answer.splitlines():
                    logout("  " + line)
                body = strip_label_comment(solver.clean_markdown(answer))
                if len(body.strip()) < 20:
                    feedback = "上一轮回答过短（%d 字符），请输出完整草稿。" % len(body.strip())
                    problems = [feedback]
                    continue

            problems = precheck_images(body)
            if problems:
                logout("  [图片预检] 发现 %d 个问题：" % len(problems))
                for x in problems:
                    logout("    - " + x)
                feedback = ("图片预检未通过，请修正后重新输出完整草稿（只改有问题的图片引用，"
                            "其余内容保持不变）：\n" + "\n".join("- " + x for x in problems))
                continue

            # 裸写化学式 + \ce 方程式未配平：都只提示一次，模型不改也照常发布。
            remaining_warn = bare_formula_warnings(body) + ce_balance_warnings(body)
            if remaining_warn and not warned_once:
                warned_once = True
                logout("  [提示] 正文有 %d 处化学写法可改进（裸写化学式 / 方程式未配平），"
                       "已交回模型改写一轮" % len(remaining_warn))
                for x in remaining_warn:
                    logout("    - " + x)
                feedback = ("正文里有化学写法需要改进：裸写的 O2 会被原样印成 ASCII，"
                            "\\ce{} 里未配平的方程式会被判错。请按下面逐条改，其余内容保持不变，"
                            "重新输出完整草稿：\n" + "\n".join("- " + x for x in remaining_warn))
                continue

            DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
            draft.write_text(body, encoding="utf-8", newline="\n")
            rc, render_text = render_check(draft)
            if rc == 0:
                approved = True
                break
            feedback = ("上面这版草稿渲染自检未通过（exit %d）。请按下面的报错逐条修正，"
                        "重新输出完整草稿，不要只给差异片段：\n%s"
                        % (rc, "\n".join(render_text.splitlines()[-40:])))

        if not approved:
            stage("[%d/%d] 兜底说明页（模型 %d 轮都没过自检）" % (idx, total, RENDER_RETRIES))
            reason = "\n".join(problems) if problems else render_text[-1500:]
            DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
            draft.write_text(fallback_draft(label, reason), encoding="utf-8", newline="\n")
            rc, render_text = render_check(draft)
            if rc != 0:
                raise NoteError("兜底说明页也没通过自检（exit %d），这条不发布" % rc)

        # 兜底页允许覆盖上一次的兜底页（它不算终版），其余仍按「发布即终版」拒绝覆盖
        dest = publish_staged(label, draft, force=args.force or not approved)
        if dest is None:
            raise NoteError("publish 未通过自检，成品仍在 staging：%s" % staged_path(label))

        if series and sessions and session_id:
            sessions.remember(series, session_id, note_dir.name)
        try:
            write_ledger(note_dir, label, dest.relative_to(ROOT).as_posix(),
                         "fallback" if not approved else "ok")
        except OSError as exc:
            logout("  [警告] 成品账本写不进去（%s）；重跑可能重复处理" % exc)
        if not args.no_dedup:
            try:
                record_dedup(note_dir, meta)
            except OSError as exc:
                logout("  [警告] 账本回写失败（%s）；本条已发布，重跑时可能重复处理" % exc)

        logout("")
        logout("  [已发布] %s" % dest)
        if remaining_warn:
            logout("  [警告] 正文仍有 %d 处化学写法可改进（已提示模型，未强制；已按现状发布）"
                   % len(remaining_warn))
        logout("           草稿：%s" % draft)
        logout("           来源：input\\%s" % note_dir.name)
        return "ok"
    except Fatal:
        raise
    except RetryableError:
        # 整批都做不了（key/接口），交给 _cycle 退避重试，不记成这条失败
        raise
    except NoteError as exc:
        logout("  [失败] %s" % exc)
        return "fail"
    except Exception as exc:  # noqa: BLE001 - 单条出意外不该打断整批
        logout("  [失败] 未预期错误：%s: %s" % (type(exc).__name__, exc))
        return "fail"


# ---------------------------------------------------------------- 入口

def normalize_argv(argv: List[str]) -> List[str]:
    """兼容原工具的 /xxx 风格：/all -> --all，/limit 3 -> --limit 3。"""
    mapping = {
        "/all": "--all", "/dry": "--dry-run", "/force": "--force",
        "/no-cloud": "--no-cloud", "/cloud-all": "--cloud-all",
        "/no-start": "--no-start", "/help": "--help", "/?": "--help",
        "/only-new": "--only-new", "/no-dedup": "--no-dedup",
        "/no-upload": "--no-upload", "/keep-rea": "--keep-rea",
        "/watch": "--watch", "/once": "--once", "/backlog": "--backlog",
    }
    with_value = {"/limit": "--limit", "/engine": "--engine",
                  "/cloud-limit": "--cloud-limit", "/toolbox": "--toolbox",
                  "/timeout": "--timeout", "/profile": "--profile",
                  "/cloud-timeout": "--cloud-timeout", "/ds-root": "--ds-root",
                  "/watch-interval": "--watch-interval",
                  "/cloud-interval": "--cloud-interval",
                  "/credential-retry": "--credential-retry",
                  "/dsh": "--dsh", "/only": "--only"}
    out: List[str] = []
    i = 0
    while i < len(argv):
        tok = argv[i]
        low = tok.lower()
        if low in with_value:
            out.append(with_value[low])
            if i + 1 < len(argv):
                out.append(argv[i + 1])
                i += 2
                continue
            i += 1
            continue
        out.append(mapping.get(low, tok))
        i += 1
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="note_answer.py",
        description="云笔记 -> input -> DeepSeek -> output 全流程",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""示例：
  python scripts\\note_answer.py                     # 扫云笔记，答最新的 3 条
  python scripts\\note_answer.py /all                # 扫完把没答过的全答了
  python scripts\\note_answer.py /no-cloud /limit 1  # 只答 input 里已有的 1 条
  python scripts\\note_answer.py /dry                # 只打印计划，不调用模型
  python scripts\\note_answer.py /engine api         # 走 HTTP 接口而不是 harness
""",
    )
    p.add_argument("--limit", type=int, default=0,
                   help="本轮最多答几条（0=全部；默认 0，无人值守跑完整批）")
    p.add_argument("--all", action="store_true", help="等价 --limit 0（保留兼容）")
    p.add_argument("--engine", choices=["harness", "api", "auto"], default=DEFAULT_ENGINE,
                   help="harness=本机 dsh（默认）；api=OpenAI 兼容接口；auto=有接口配置就用 api")
    p.add_argument("--force", action="store_true", help="已有回答文件也重答，并忽略去重账本")
    p.add_argument("--no-dedup", action="store_true",
                   help="关闭三份账本去重（调试用；不会跳过任何候选）")
    p.add_argument("--no-upload", action="store_true",
                   help="本轮不调用 html2note 转 PDF 上传（默认会自动传新产出的 HTML）")
    p.add_argument("--keep-rea", action="store_true",
                   help="保留 rea 的 229 个逆向工具（默认用 --patch 关掉，省约 290 KB/次）")
    p.add_argument("--ds-root", default=None,
                   help="DS 子目录的扫描根（默认本仓库根目录 E:\\WorkBuddy\\题目）")
    p.add_argument("--only", default="", help="只处理指定 label，逗号分隔")
    p.add_argument("--only-new", action="store_true", help="只处理本轮云扫描新增的目录")
    p.add_argument("--dry-run", action="store_true", help="只打印，不调用模型、不写文件")
    p.add_argument("--no-cloud", action="store_true", help="跳过云扫描")
    p.add_argument("--cloud-all", action="store_true", help="扫描时回补历史（html2note --cloud-all）")
    p.add_argument("--cloud-limit", type=int, default=None, help="html2note --cloud-limit")
    p.add_argument("--cloud-timeout", type=int, default=300, help="云扫描超时秒数")
    p.add_argument("--no-start", action="store_true", help="不自动拉起 8088/9222")
    p.add_argument("--toolbox", default=None, help="工具箱目录（含 serve.js）")
    p.add_argument("--profile", default="headless", help="dsh profile 名")
    p.add_argument("--dsh", default=None, help="dsh 可执行文件路径")
    p.add_argument("--timeout", type=int, default=600, help="单条 harness 超时秒数")
    p.add_argument("--watch", action="store_true",
                   help="常驻监测 input：跑完一批后继续等新笔记，直到 Ctrl+C（批处理默认开）")
    p.add_argument("--once", action="store_true",
                   help="只跑一轮就退出（覆盖 --watch）")
    p.add_argument("--watch-interval", type=int, default=1,
                   help="监测模式下每隔多少秒看一次 input（默认 1）")
    p.add_argument("--cloud-interval", type=int, default=10,
                   help="监测模式下每隔多少秒扫一次云笔记（默认 10，与 config.json 的 cloud.intervalMs 一致）")
    p.add_argument("--credential-retry", type=int, default=300,
                   help="key/接口整批不可用时，监测模式退避多少秒后重试（默认 300，不退出）")
    p.add_argument("--backlog", action="store_true",
                   help="回补首次运行时被标记为「旧素材」的历史积压（默认不补做）")
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(normalize_argv(sys.argv[1:] if argv is None else argv))
    if args.all:
        args.limit = 0
    if args.once:
        args.watch = False
    _open_log()
    try:
        return _main(args)
    except Fatal as exc:
        logout("")
        logout("[致命] %s" % exc)
        return EXIT_FATAL
    finally:
        logout("")
        logout("# 日志：%s" % LOG_PATH)
        _close_log()


def _main(args) -> int:
    rule("云笔记 -> input -> DeepSeek -> output")
    logout("  时间     : %s" % _now())
    logout("  工作根   : %s" % ROOT)
    logout("  output   : %s" % OUTPUT_DIR)
    logout("  引擎     : %s%s" % (args.engine, "（dry-run）" if args.dry_run else ""))
    logout("  运行方式 : 无人值守（不问、不等确认；失败写日志并返回非 0 退出码）")
    logout("  代理配置 : %s" % ensure_proxy_env())
    try:
        spec, spec_src = load_spec()
        logout("  写作规范 : %s（%d 字符，逐条写进提示词）" % (spec_src, len(spec)))
    except Exception as exc:  # noqa: BLE001 - 规范读不到只是回退，不阻断
        logout("  写作规范 : 读取失败（%s），将用内置精简版" % exc)

    cfg = api_config()
    key, key_src = read_key(cfg)
    global _HARNESS_KEY
    _HARNESS_KEY = key
    logout("  API Key  : %s ← %s" % (_mask(key), key_src))
    for d in (OUTPUT_DIR, DRAFTS_DIR, STAGING_DIR, TMPWORK_DIR):
        try:
            d.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise Fatal("创建目录失败：%s（%s）" % (d, exc))
    if not key:
        logout("  [提示] 现在没有任何 key。默认的 harness 引擎仍会尝试使用 DSH 已保存的凭据；")
        logout("         如果它报 MISSING_CREDENTIAL，按下面任一方式给 key 再跑：")
        logout("           set DEEPSEEK_API_KEY=sk-xxx")
        logout("           或写一行到 %s" % (ROOT / ".workbuddy" / "deepseek.key"))
        logout("           或写一行到 %s" % (ROOT / "config.api.key"))

    dedup = read_dedup()
    sessions = SeriesSessions()
    if not args.dry_run and not args.backlog:
        # 首次运行：把「已经躺在 input 里、却从来没有成品」的旧目录标成已完成，
        # 只处理本次扫描新下载的笔记（用户规则：旧素材不补做）。
        try:
            mark_legacy_backlog()
        except OSError as exc:
            logout("  [警告] 历史基线写入失败（%s）；本轮可能仍会处理旧素材" % exc)
    engine = args.engine
    if engine == "auto":
        engine = "api" if (cfg.get("base_url") or CFG_API.exists()) else "harness"
        logout("  引擎 auto 解析为：%s" % engine)

    if not args.watch:
        rc, _n, _fatal = _cycle(args, dedup, sessions, engine, {"last_scan": 0.0})
        return rc

    logout("  监测模式 : 常驻，每 %d 秒看一次 input%s（Ctrl+C 结束）"
           % (args.watch_interval,
              "，云扫描由 html2note 常驻负责" if args.no_cloud
              else "，云扫描每 %d 秒一次" % args.cloud_interval))
    ctx = {"last_scan": 0.0}
    rounds = 0
    last_beat = time.time()
    try:
        while True:
            rounds += 1
            quiet = rounds > 1 and not args.dry_run
            # 每轮重读账本：外部（html2note / 人工）改了账本也能立刻生效（按 mtime 缓存，没变不重解析）
            rc, handled, fatal = _cycle(args, read_dedup(), sessions, engine, ctx, quiet=quiet)
            if fatal:
                logout("")
                logout("  [停止监测] 遇到致命错误（见上），监测结束；修好后重新运行本批处理即可。")
                return rc
            if args.dry_run:
                return rc
            if args.force:
                # 常驻时 /force 只该改写第一轮；否则每秒都会把同一批重答一遍
                args.force = False
                logout("  [提示] /force 只在第一轮生效，之后照常按去重账本跳过。")
            backoff = int(ctx.pop("backoff", 0) or 0)
            if backoff:
                logout("")
                logout("  [退避] 不退出，%d 秒后自动重试（Ctrl+C 结束）。" % backoff)
                last_beat = time.time()
                _sleep_interruptible(backoff)
                continue
            now = time.time()
            if handled:
                last_beat = now
                logout("")
                logout("  （第 %d 轮处理 %d 条；%d 秒后再看一次 input，Ctrl+C 结束）"
                       % (rounds, handled, args.watch_interval))
            elif now - last_beat >= HEARTBEAT_SECONDS:
                last_beat = now
                logout("[心跳] %s 无新笔记，继续每 %d 秒查看 input（Ctrl+C 结束）"
                       % (_now(), args.watch_interval))
            _sleep_interruptible(args.watch_interval)
    except KeyboardInterrupt:
        logout("")
        logout("[中断] 已停止监测；处理过的不会再重复，重跑会接着做剩下的。")
        return EXIT_OK


def _sleep_interruptible(seconds: int) -> None:
    """分段睡，Ctrl+C 能在一秒内生效。"""
    for _ in range(max(1, int(seconds))):
        time.sleep(1)


def _cycle(args, dedup, sessions, engine, ctx, quiet: bool = False) -> Tuple[int, int, bool]:
    """跑一轮：云扫描（按间隔）→ 选择 → 逐条答题 → 上传。

    quiet=True 用于常驻的稳态轮：没有新笔记时不打印任何东西，避免每秒刷屏。
    返回 (退出码, 本轮处理条数, 是否遇到致命错误)。
    """
    scan_due = (time.time() - float(ctx.get("last_scan") or 0.0)) >= args.cloud_interval
    if args.no_cloud or not scan_due:
        if not args.no_cloud and not quiet:
            logout("[1/4] 云扫描：距上次 %.0f 秒，未到 %d 秒，本轮跳过"
                   % (time.time() - float(ctx.get("last_scan") or 0.0), args.cloud_interval))
        added = set()
    else:
        if not quiet:
            stage("[1/4] 扫描云笔记")
        toolbox = find_toolbox(args.toolbox)
        _rc, added = cloud_scan(args, toolbox)
        ctx["last_scan"] = time.time()

    if not quiet:
        stage("[2/4] 选择待答笔记")
    candidates, source = list_notes(args)
    if not quiet:
        logout("  扫描来源 : %s" % source)
        logout("  去重账本 : cloud-seen %d 条 / wake 已通知 %d 条 / uploaded 已上传 %d 条"
               % (len(dedup.get("cloud_seen") or {}), len(dedup.get("wake_seen") or set()),
                  len(dedup.get("upload") or {})))
        logout("  系列会话 : %d 个 ← %s" % (len(sessions.data), SERIES_MAP))

    # 不看过期时间，只看素材是否写完：html2note 是「建目录 → 写图片 → 写 resources.json」，
    # 边下边读会答出一份空答案并被账本记成「已答」，所以没写完的下一秒再复查。
    ready, waiting = [], []
    for d in candidates:
        ok, why = note_ready(d)
        if ok:
            ready.append(d)
        else:
            waiting.append((d, why))
    if waiting and not quiet:
        logout("  [等待] %d 个目录还没写完，每秒复查：%s"
               % (len(waiting),
                  "；".join("%s（%s）" % (d.name, why) for d, why in waiting[:3])))
    candidates = ready

    notes, mode, skipped = select_notes(args, added, dedup, candidates)
    if not quiet:
        if skipped:
            logout("  去重跳过 : %d 条（三份账本 + 已有成品命中；/force 可强制重答）" % skipped)
        stage("[3/4] 逐条答题（选中 %d 条；%s）" % (len(notes), mode))
    if not notes:
        if not quiet:
            logout("  没有待处理的新笔记，继续等下一批。")
        return EXIT_OK, 0, False

    plan = []
    for i, note in enumerate(notes, 1):
        meta = meta_quiet(note)
        series = series_of(note, meta)
        plan.append((note, meta, series))
        logout("  %2d. %s" % (i, note.name))
        logout("      系列=%s　会话=%s"
               % (("ds " + series) if series else "（无编号，各自独立）",
                  (sessions.get(series) or "（本条新建）") if series else "（每条新建）"))
        logout("      编号=%s　草稿待定：%s\\<编号> <概述>.md"
               % (note_number(note, meta) or "无", DRAFTS_DIR))
        logout("      成品：%s\\<编号> <概述>.html（概述由模型给，落盘后打印完整路径）"
               % OUTPUT_DIR)

    counters = {"ok": 0, "skip": 0, "fail": 0}
    results: List[Tuple[str, str, str]] = []
    fatal: Optional[Fatal] = None
    for i, (note, meta, series) in enumerate(plan, 1):
        try:
            # 同一系列的会话串行：拿不到锁就排队，不会被两个进程同时写；
            # dry-run 只打印计划、不碰会话，不需要排队。
            guard = (series_lock(series)
                     if (series and not args.dry_run) else contextlib.nullcontext())
            with guard:
                state = process_one(i, len(plan), note, engine, args, series, sessions)
                sid = (sessions.get(series) or "-") if series else "-"
        except RetryableError as exc:
            # 不是「这条笔记答错了」，而是整批现在都做不了（key 没生效、接口挂了）。
            # 不记失败、不写账本，交给主循环退避后重试。
            ctx["backoff"] = exc.delay
            logout("")
            logout("  [等待] %s" % exc)
            break
        except Fatal as exc:
            fatal = exc
            counters["fail"] += 1
            results.append((note.name, "fail", "-"))
            logout("")
            logout("  [中断] %s" % exc)
            break
        counters[state] += 1
        results.append((note.name, state, sid))

    if not quiet:
        rule("[4/4] 本轮汇总")
        logout("  云扫描新增 : %d 个笔记目录" % len(added))
    for label, state, sid in results:
        text = {"ok": "[OK]  ", "skip": "[跳过]", "fail": "[失败]"}[state]
        logout("  %s %s　会话=%s" % (text, label, sid))
    logout("  成功 %d / 跳过 %d / 失败 %d（共 %d 条）"
           % (counters["ok"], counters["skip"], counters["fail"], len(results)))

    if fatal is not None:
        logout("  致命错误：%s" % fatal)
        left = len(plan) - len(results)
        if left > 0:
            logout("  已中止，还剩 %d 条没跑；解决问题后重跑同一条命令即可，"
                   "已成功的不会重复调用（除非 /force）。" % left)
        return EXIT_FATAL, len(results), True
    if ctx.get("backoff"):
        # 整批暂时做不了（key/接口），没写任何文件、没记失败；常驻模式由主循环退避重试
        if args.watch:
            return EXIT_PARTIAL, len(results), False
        logout("  本次没有处理任何笔记：修好上面的问题后重跑同一条命令即可。")
        return EXIT_PARTIAL, len(results), False
    if counters["fail"]:
        logout("  有 %d 条失败，修好上面的提示后重跑；已成功的不会重复调用（除非 /force）。"
               % counters["fail"])
        return EXIT_PARTIAL, len(results), False

    if counters["ok"] and not args.no_upload:
        stage("[5/5] 转 PDF 并上传云笔记")
        upload_outputs()
    elif not counters["ok"]:
        logout("  本轮没有新成品，跳过上传。")
    else:
        logout("  （--no-upload：本轮不转 PDF、不上传）")

    logout("  成品在 %s，草稿在 %s" % (OUTPUT_DIR, DRAFTS_DIR))
    return EXIT_OK, len(results), False


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\n[中断] 用户取消。", file=sys.stderr)
        sys.exit(130)
