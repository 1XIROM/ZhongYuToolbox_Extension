from hashlib import sha256
from io import BytesIO
import json
import re
import time
from pathlib import Path
import sys
import tempfile

import pymupdf
from PIL import Image, ImageStat

from cloudnotes import CloudError

VERSION = "2200-webp90-v1"
MAX_PAGES = 200
FORMATS = {"png": "PNG", "webp": "WEBP"}


class PreviewError(CloudError):
    pass


def fingerprint(pdf):
    with pdf.open("rb") as stream:
        digest = sha256()
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def page_image(page):
    scale = 2200 / max(page.rect.width, page.rect.height)
    pixels = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    return Image.frombytes("RGB", (pixels.width, pixels.height), pixels.samples)


def encode(image, ext):
    buffer = BytesIO()
    image.save(buffer, FORMATS[ext], **({"quality": 90} if ext == "webp" else {}))
    return buffer.getvalue()


def validate(blob, ext, size, index):
    try:
        with Image.open(BytesIO(blob)) as decoded:
            if decoded.format != FORMATS[ext] or decoded.size != tuple(size):
                raise ValueError("format or size mismatch")
            decoded.load()
    except (OSError, ValueError) as exc:
        raise CloudError(f"第 {index + 1} 页 {ext.upper()} 解码或尺寸校验失败") from exc


def page_info(page):
    width, height = page.rect.width, page.rect.height
    words = page.get_text("words")
    images = page.get_image_info()
    warnings = []
    text_extent = max((w[3] for w in words if w[1] < height - 25), default=0)
    text_top = min((w[1] for w in words if w[1] < height - 25), default=height)
    if not words and not images and not page.get_drawings():
        # A PDF can have content represented only by vector glyphs; confirm with a thumbnail.
        preview = page.get_pixmap(matrix=pymupdf.Matrix(.25, .25), colorspace=pymupdf.csGRAY, alpha=False)
        if min(preview.samples, default=255) > 248:
            warnings.append("页面接近全白，请核对是否意外空页")
    elif words and not images and text_extent - text_top < height * .16:
        warnings.append("本页文字很少，请检查是否为孤行或续页标题")
    if any(w[0] < 8 or w[2] > width - 8 for w in words):
        warnings.append("文字接近纸张边缘，请核对是否裁切")
    # Button and usable paper bounds from the full-screen sample (1854 × 949 crop).
    overlay = pymupdf.Rect(width * 1759 / 1854, width * 825 / 1854, width, width * 923 / 1854)
    if any(pymupdf.Rect(w[:4]).intersects(overlay) for w in words):
        warnings.append("首屏右下角文字靠近客户端编辑按钮")
    if any(min(img["width"], img["height"]) < 100 and
           max(pymupdf.Rect(img["bbox"]).width, pymupdf.Rect(img["bbox"]).height) > 110 for img in images):
        warnings.append("存在低像素来源图片，请核对图注和细线")
    return {"warnings": warnings, "width": 2200 if width >= height else int(-(-2200 * width // height)),
            "height": 2200 if height >= width else int(-(-2200 * height // width))}


def check_page_count(doc):
    if not 1 <= len(doc) <= MAX_PAGES:
        raise CloudError(f"PDF 页数为 {len(doc)}，允许 1～{MAX_PAGES} 页")


def cache_directory(pdf, pdf_hash):
    return pdf.parent / ".pages" / pdf.stem / f"{pdf_hash}-{VERSION}"


def next_pages(directory, manifest):
    for index, row in enumerate(manifest["pages"]):
        size = row["width"], row["height"]
        blobs = [(directory / f"{index}.{ext}").read_bytes() for ext in FORMATS]
        for ext, blob in zip(FORMATS, blobs):
            if sha256(blob).hexdigest() != row[ext]:
                raise CloudError(f"第 {index + 1} 页 {ext.upper()} 摘要不匹配")
            validate(blob, ext, size, index)
        yield *blobs, *size


def stage(pdf, directory, pdf_hash, *, remaining=lambda: None):
    directory.mkdir(parents=True, exist_ok=True)
    pages = []
    total = 0
    with pymupdf.open(str(pdf)) as doc:
        check_page_count(doc)
        for index, page in enumerate(doc):
            remaining()
            info = page_info(page)
            with page_image(page) as image:
                info.update(width=image.width, height=image.height)
                for ext in FORMATS:
                    blob = encode(image, ext)
                    validate(blob, ext, image.size, index)
                    total += len(blob)
                    if total > 768 * (1 << 20):
                        raise CloudError("逐页图片暂存超过 768 MiB，请拆分 PDF 后回传")
                    (directory / f"{index}.{ext}").write_bytes(blob)
                    info[ext] = sha256(blob).hexdigest()
            pages.append(info)
    if fingerprint(pdf) != pdf_hash:
        raise CloudError("编码期间 PDF 已变更，请重新预览")
    manifest = {"pdf": pdf_hash, "version": VERSION, "pages": pages, "bytes": total}
    (directory / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf8")
    return manifest


def cached_manifest(directory):
    try:
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf8"))
        if (f"{manifest['pdf']}-{manifest['version']}" == directory.name and
                1 <= len(manifest['pages']) <= MAX_PAGES):
            return manifest
    except (OSError, ValueError, TypeError, KeyError):
        pass
    return None


def prepare(pdf, *, remaining=lambda: None):
    pdf_hash = fingerprint(pdf)
    target = cache_directory(pdf, pdf_hash)
    if target.resolve() != target.absolute():
        raise CloudError("不支持链接到其他路径的页图缓存")
    if target.exists():
        manifest = cached_manifest(target)
        if not manifest:
            raise CloudError("本地页图缓存清单无效")
        # Complete verification precedes all network writes, including on retry.
        try:
            for _ in next_pages(target, manifest):
                remaining()
        except (CloudError, OSError, KeyError, ValueError):
            raise CloudError("本地页图缓存校验失败，请检查该任务的 .pages 缓存") from None
        return target, manifest
    target.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="encoding-", dir=target.parent, ignore_cleanup_errors=True) as name:
        temporary = Path(name) / "pages"
        manifest = stage(pdf, temporary, pdf_hash, remaining=remaining)
        try:
            temporary.rename(target)
        except OSError:
            if cached_manifest(target) != manifest:
                raise
    prune_old_versions(target)
    return target, manifest


def prune_old_versions(current):
    # Retain the current PDF and recently superseded versions for open previews.
    cutoff = time.time() - 7 * 86400
    for previous in current.parent.iterdir():
        if (previous == current or not re.fullmatch(r"[0-9a-f]{64}-" + re.escape(VERSION), previous.name)
                or previous.resolve() != previous or not previous.is_dir()):
            continue
        try:
            if previous.stat().st_mtime >= cutoff:
                continue
            for item in previous.iterdir():
                if re.fullmatch(r"(?:[0-9]{1,3}\.(?:png|webp)|manifest\.json)", item.name) and item.is_file():
                    item.unlink()
            previous.rmdir()
        except OSError:
            pass


def preview(pdf, page_number=None, ext="webp", expected=""):
    pdf = pdf.resolve()
    pdf_hash = fingerprint(pdf)
    if expected and pdf_hash != expected:
        raise PreviewError("PREVIEW_PDF_CHANGED")
    cached = cache_directory(pdf, pdf_hash)
    if cached.resolve() != cached or (cached / "manifest.json").resolve() != cached / "manifest.json":
        raise CloudError("不支持通过链接读取页图缓存")
    manifest = cached_manifest(cached)
    if not manifest:
        try:
            doc = pymupdf.open(str(pdf))
        except (pymupdf.FileDataError, pymupdf.EmptyFileError):
            raise PreviewError("PREVIEW_INVALID_PDF") from None
        with doc:
            check_page_count(doc)
            if page_number is None:
                manifest = {"pdf": pdf_hash, "pages": [page_info(page) for page in doc]}
            else:
                if not 0 <= page_number < len(doc):
                    raise PreviewError("PREVIEW_INVALID_PAGE")
                with page_image(doc[page_number]) as image:
                    return encode(image, ext)
        return {**manifest, "cached": False}
    if page_number is None:
        return {**manifest, "cached": True}
    if not 0 <= page_number < len(manifest['pages']):
        raise PreviewError("PREVIEW_INVALID_PAGE")
    row = manifest['pages'][page_number]
    image_path = cached / f"{page_number}.{ext}"
    if image_path.resolve() != image_path:
        raise CloudError("不支持通过链接读取页图")
    blob = image_path.read_bytes()
    if sha256(blob).hexdigest() != row[ext]:
        raise CloudError("已暂存页图摘要不匹配")
    return blob


if __name__ == "__main__":
    try:
        filename, action, *args = sys.argv[1:]
        if action == "info" and not args:
            sys.stdout.buffer.write(json.dumps(preview(Path(filename)), ensure_ascii=False).encode("utf-8"))
        elif action == "image" and len(args) in (2, 3) and args[1] in FORMATS:
            sys.stdout.buffer.write(preview(Path(filename), int(args[0]), args[1], *args[2:]))
        else:
            raise ValueError("invalid preview request")
    except PermissionError:
        print("PREVIEW_ACCESS_DENIED", file=sys.stderr)
        raise SystemExit(2)
    except (CloudError, OSError, ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        raise SystemExit(2)
