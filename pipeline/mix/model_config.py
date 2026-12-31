"""Checkout-local model credentials. Keys are passed only to the selected worker."""
from pathlib import Path
import re
from urllib.parse import urlsplit

from cloudnotes import CloudError

ROOT = Path(__file__).resolve().parent


BUILTIN_FOLDERS = ("Codex", "DeepSeek Harness", "WorkBuddy", "截屏", "任务中心")
ROUTE = re.compile(r"model-[a-z0-9][a-z0-9-]{0,39}")
HARNESS_PROTOCOLS = {"openai-completions", "openai-responses", "anthropic-messages", "google-generative-ai"}
REASONING_EFFORTS = {"minimal", "low", "medium", "high", "xhigh"}
WEB_SEARCH_MODES = {"disabled", "cached", "live"}
CONTEXT_MODES = {"off", "summary", "solution"}
STREAM_MODES = {"on", "off"}


def document(filename):
    path = ROOT / filename
    if not path.is_file():
        return {}
    try:
        try:
            import tomllib
        except ImportError:
            import tomli as tomllib
        return tomllib.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise CloudError(f"Invalid TOML: {filename}") from None


def read(filename, section, *, nested=None):
    doc = document(filename)
    values = doc.get(section, {})
    fields = ("api_key", "base_url", "model")
    try:
        if nested is not None:
            values = values[nested]
            fields += ("protocol",)
        elif section in ("codex", "deepseek"):
            fields += ("reasoning_effort",)
            if section == "codex":
                fields += ("web_search",)
        if not isinstance(values, dict):
            raise ValueError
        for field in fields:
            if field in values and not isinstance(values[field], str):
                raise ValueError
        key = values.get("api_key", "").strip()
        if key and not re.fullmatch(r"[!-~]{1,4096}", key):
            raise ValueError
        if section == "deepseek" and "web_search" in values:
            raise CloudError("[deepseek] 不支持 web_search；仅 Codex 可配置网页搜索")
        effort = values.get("reasoning_effort", "")
        if effort and effort not in REASONING_EFFORTS:
            raise ValueError
        search = values.get("web_search", "")
        if search and search not in WEB_SEARCH_MODES:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        label = section if nested is None else f"{section}.{nested}"
        raise CloudError(f"Invalid [{label}] in {filename}") from None
    return {field: values.get(field, "").strip() for field in fields}


def configured_routes():
    """Parse routes independently of the secret entries. Never log a row's raw contents."""
    rows = document("model-keys.local.toml").get("model_routes", [])
    routes, warnings = {}, []
    folders = {name.casefold() for name in BUILTIN_FOLDERS}
    if not isinstance(rows, list):
        return {}, ["model_routes 应使用 [[model_routes]] 数组表"]
    for index, row in enumerate(rows, 1):
        def require(condition, message):
            if not condition:
                raise ValueError(message)

        try:
            require(isinstance(row, dict), "不是有效的表")
            require(not row.keys() - {"id", "folder", "client", "model", "enabled", "fa", "image",
                                      "provider", "profile", "connection", "accept_images",
                                      "reasoning_effort", "web_search", "prompt_profile", "context",
                                      "live_progress", "api_stream"}, "包含未知属性")
            require(type(row.get("enabled", True)) is bool, "enabled 必须为布尔值")
            if not row.get("enabled", True):
                continue
            require(all(isinstance(row.get(field), str) for field in ("id", "folder", "client", "model")),
                    "需要字符串 id、folder、client 和 model")
            name, folder, client, model = (row[field] for field in ("id", "folder", "client", "model"))
            route = "model-" + name
            require(ROUTE.fullmatch(route) is not None, "id 应为 1–40 位小写字母、数字或连字符")
            require(route not in routes, "id 重复")
            require(0 < len(folder) <= 100 and folder == folder.strip()
                    and not re.search(r"[\x00-\x1f\x7f/\\]", folder), "folder 不合法")
            require(folder.casefold() not in folders, "folder 与内置或另一条线路重名")
            require(client in ("codex", "deepseek"), "client 只能是 codex 或 deepseek")
            require(len(model) <= 120 and re.fullmatch(r"[A-Za-z0-9_./:-]+", model), "model 不合法")
            fa, image = row.get("fa", "off"), row.get("image", "off")
            require(fa in ("off", "tagged") and (fa == "off" or client == "deepseek"),
                    "fa 只能是 off，或对 Harness 使用 tagged")
            require(image in ("off", "explicit", "auto"), "image 只能是 off、explicit 或 auto")
            require(type(row.get("accept_images", True)) is bool, "accept_images 必须为布尔值")
            effort = row.get("reasoning_effort")
            require(effort is None or (isinstance(effort, str) and effort in REASONING_EFFORTS),
                    "reasoning_effort 须为 minimal、low、medium、high 或 xhigh")
            search = row.get("web_search")
            require(search is None or (client == "codex" and isinstance(search, str)
                                       and search in WEB_SEARCH_MODES),
                    "web_search 只用于 Codex，值须为 disabled、cached 或 live")
            prompt_profile = row.get("prompt_profile", "")
            require(isinstance(prompt_profile, str) and
                    (not prompt_profile or re.fullmatch(r"[A-Za-z0-9_-]{1,80}", prompt_profile)),
                    "prompt_profile 不合法")
            context = row.get("context", "summary")
            require(context in CONTEXT_MODES, "context 只能是 off、summary 或 solution")
            for field in ("live_progress", "api_stream"):
                value = row.get(field)
                require(value is None or (isinstance(value, str) and value in STREAM_MODES),
                        f"{field} 只能是 on 或 off")
            for field in ("provider", "profile", "connection"):
                value = row.get(field, "")
                require(isinstance(value, str) and (not value or re.fullmatch(r"[A-Za-z0-9_-]{1,80}", value)),
                        f"{field} 不合法")
            require(not row.get("provider") or (client == "deepseek" and not row.get("connection")),
                    "provider 只用于未指定 connection 的 Harness 客户端配置")
        except ValueError as exc:
            warnings.append(f"model_routes 第 {index} 项已跳过：{exc}")
            continue
        routes[route] = dict(row, fa=fa, image=image)
        folders.add(folder.casefold())
    return routes, warnings


def route_connection(config):
    client = config["client"]
    default = "responses" if client == "codex" else "openai-completions"
    name = config.get("connection")
    if name:
        local = read("model-keys.local.toml", "connections", nested=name)
        if not local["api_key"]:
            raise CloudError(f"连接 {name} 缺少 API Key")
    else:
        local = text_config(client)
    protocol = local.get("protocol") or default
    if protocol not in ({"responses"} if client == "codex" else HARNESS_PROTOCOLS):
        raise CloudError("模型连接协议与所选客户端不兼容")
    if local.get("api_key"):
        endpoint(local["base_url"])
    elif client == "deepseek" and not config.get("provider"):
        raise CloudError("没有本地 API Key 时，Harness 新线路需要指定客户端的 provider")
    return local, protocol


def endpoint(value):
    try:
        url = urlsplit(value)
        _ = url.port
        if (not url.hostname or url.username or url.password or url.query or url.fragment
                or not re.fullmatch(r"https?://[A-Za-z0-9._:/\[\]-]+", value)
                or (url.scheme != "https" and url.hostname not in ("localhost", "127.0.0.1", "::1"))):
            raise ValueError
    except ValueError:
        raise CloudError("Use an HTTPS or loopback model base URL without credentials or query parameters") from None
    return value.rstrip("/")


def model_name(value):
    if not value or not re.fullmatch(r"[A-Za-z0-9_./:-]+", value):
        raise CloudError("Select a model ID for the local API key")
    return value


def text_config(route):
    return read("model-keys.local.toml", route)


def image_config():
    return read("image-api.local.toml", "image")
