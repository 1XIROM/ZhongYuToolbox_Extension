"""Checkout-local model credentials. Keys are passed only to the selected worker."""
from pathlib import Path
import re
from urllib.parse import urlsplit

from cloudnotes import CloudError

ROOT = Path(__file__).resolve().parent


def read(filename, section):
    path = ROOT / filename
    if not path.is_file():
        return {}
    try:
        try:
            import tomllib
        except ImportError:
            import tomli as tomllib
        values = tomllib.loads(path.read_text(encoding="utf-8-sig")).get(section, {})
        if not isinstance(values, dict):
            raise ValueError
        for field in ("api_key", "base_url", "model"):
            if field in values and not isinstance(values[field], str):
                raise ValueError
        key = values.get("api_key", "").strip()
        if key and not re.fullmatch(r"[!-~]{1,4096}", key):
            raise ValueError
    except (OSError, ValueError):
        raise CloudError(f"Invalid [{section}] in {filename}") from None
    return {field: values.get(field, "").strip() for field in ("api_key", "base_url", "model")}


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
