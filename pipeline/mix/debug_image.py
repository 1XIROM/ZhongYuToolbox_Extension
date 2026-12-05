"""Codex debugging images, using the configured Kedaya gateway."""
import base64
import binascii
import io
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

from cloudnotes import CloudError, NoRedirect, proxy_handler
import task_log
import model_config

MARKER = "[生图调试]"
MODEL = "gpt-image-2.5-flare"
BASE = "https://kedaya.ai/v1"
LIMIT = 32 << 20


def credential():
    settings = model_config.image_config()
    if settings.get("api_key"):
        return (settings["api_key"], model_config.endpoint(settings["base_url"] or BASE), "image-api.local.toml")
    key = os.environ.get("MIX_KEDAYA_IMAGE_API_KEY", "").strip()
    if not key:
        raise CloudError("Set MIX_KEDAYA_IMAGE_API_KEY for the intended Kedaya account")
    return key, BASE, "environment"


def api(endpoint, *, payload=None, timeout=180):
    key, base, source = credential()
    body = json.dumps(payload).encode() if payload else None
    headers = {"Authorization": "Bearer " + key, "Accept": "application/json"}
    if body:
        headers["Content-Type"] = "application/json"
    with task_log.step("kedaya_http", endpoint="/v1" + endpoint,
                       method="POST" if body else "GET", credential_source=source) as event:
        try:
            req = Request(base + endpoint, body, headers)
            with build_opener(proxy_handler("MIX_MODEL_PROXY"), NoRedirect()).open(req, timeout=timeout) as response:
                event.update(status=response.status, request_id=task_log.request_id(response.headers))
                raw = response.read(LIMIT + 1)
        except HTTPError as exc:
            code = None
            try:
                error = json.loads(exc.read(8192)).get("error", {})
                code = task_log.identifier(error.get("code")) or task_log.identifier(error.get("type"))
            except (ValueError, OSError, AttributeError):
                pass
            error = CloudError(f"Kedaya {endpoint}: HTTP {exc.code}" + (f" ({code})" if code else ""), exc.code)
            error.request_id = task_log.request_id(exc.headers)
            error.error_code = code
            raise error from None
        except (URLError, OSError):
            raise CloudError(f"Kedaya {endpoint}: network error or timeout") from None
        if len(raw) > LIMIT:
            raise CloudError("Kedaya response exceeds the size limit")
        try:
            return json.loads(raw)
        except ValueError:
            raise CloudError("Kedaya returned invalid JSON") from None


def generate(model, prompt):
    from PIL import Image

    with task_log.step("image_generation", model=model) as event:
        reply = api("/images/generations", payload={"model": model, "prompt": prompt, "n": 1,
                                                     "size": "1024x1024"})
        try:
            encoded = reply["data"][0]["b64_json"]
            blob = base64.b64decode(encoded, validate=True)
            with Image.open(io.BytesIO(blob)) as source:
                if max(source.size) > 8192 or min(source.size) < 1:
                    raise ValueError("unsupported image size")
                image = source.convert("RGB")
            usage = {k: v for k, v in (reply.get("usage") or {}).items()
                     if k in {"input_tokens", "output_tokens", "total_tokens"} and type(v) is int}
        except (AttributeError, KeyError, IndexError, TypeError, ValueError, OSError, binascii.Error):
            raise CloudError("Kedaya response did not contain a valid base64 image") from None
        event.update(width=image.width, height=image.height, usage=usage)
        return image, usage


def annotate(image, task):
    from PIL import Image, ImageDraw, ImageFont

    label = f"Kedaya image generated | task {task}"
    size = max(12, min(24, image.width // 45))
    try:
        font = ImageFont.truetype("arial.ttf", size)
    except OSError:
        font = ImageFont.load_default()
    output = Image.new("RGB", (image.width, image.height + size * 3), "white")
    output.paste(image)
    ImageDraw.Draw(output).text((size, image.height + size), label, font=font, fill="#253243")
    return output
