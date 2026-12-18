"""Render checked HTML to local PDF and send it as a native image note."""
import datetime as dt
import contextlib
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import task_log
import task_deadline
from board_geometry import layout
from cloudnotes import CN, CloudError, oss_url, request

PAGE = "a888b5fb-e65d-4611-a3af-1f80a0fb6ced"
FILE_BIN = PAGE + "/a2b4fb47-3623-45be-9fe9-57fc62e66651_file.bin"
ROUTER = PAGE + "/router.bin"
BODY = ("B466246B6F67160E63431159941CD9A9"
        "screenCaptureb59d24b6-00fa-4f53-bc4f-1df255a5101a.webp")
TEMPLATE = Path(__file__).resolve().parents[2] / "web-toolbox" / "example"
HEADER = PAGE + "/header.bin"
SNAPSHOT = PAGE + "/snapshot.bin"
MATRIX = PAGE + "/059848e4-1971-47fb-9e47-517266cdef05_matrix.bin"
COMMAND = PAGE + "/e339e39b-64d9-4de0-bfaa-dace2a3f8e7d_command.bin"
GEOMETRY = (HEADER, SNAPSHOT, COMMAND, MATRIX, FILE_BIN)
BIN_FILES = ("page_router.bin", ROUTER, *GEOMETRY)


def md5(blob):
    return hashlib.md5(blob).hexdigest().upper()


def sha(blob):
    return hashlib.sha256(blob).hexdigest().encode("ascii")


COMPACT_PRINT = """<style>
@media print {
  p, .analysis p, .answer-line { margin-block: 0 5px !important; }
  h2 { margin-block: 0 5px !important; padding-bottom: 3px !important; }
  h3 { margin-block: 9px 5px !important; }
  ul, ol, blockquote, table, .figure { margin-block: 4px !important; }
  th, td { padding-block: 3px !important; }
  .katex-display { margin-block: .55em !important; }
}
</style>"""


def pdf_contents(pdf):
    import pymupdf

    with pymupdf.open(str(pdf)) as doc:
        texts, images = [], []
        for page in doc:
            texts.append(re.sub(r"\s+", "", page.get_text()))
            images.extend(info["digest"] for info in page.get_image_info(hashes=True))
        final = doc[-1]
        blocks = [block for block in final.get_text("blocks")
                  if block[6] == 0 and not re.fullmatch(r"\s*\d+\s*", block[4])]
        extent = max((b[3] for b in blocks), default=0) - min((b[1] for b in blocks), default=0)
        short_final = len(doc) > 1 and bool(blocks) and extent <= final.rect.height * .16 and not final.get_image_info()
        return len(doc), "".join(texts), images, short_final


def render_pdf(chrome, html, pdf, profile, *, environment=None):
    if not chrome:
        raise CloudError("Chrome or Edge is required for local PDF rendering")
    node = shutil.which("node")
    if not node:
        raise CloudError("Node.js is required for local PDF rendering")
    text = html.read_text(encoding="utf-8")
    head = re.match(r"\s*<!doctype html>\s*<html(?:\s[^>]*)?>\s*<head(?:\s[^>]*)?>", text, re.I)
    if head is None:
        raise CloudError("Cannot apply the offline content policy to the checked HTML")
    policy = (
        '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
        'style-src \'unsafe-inline\'; img-src data:; font-src data:; base-uri \'none\'; '
        'form-action \'none\'">'
    )
    profile.parent.mkdir(parents=True, exist_ok=True)
    renderer = Path(__file__).with_name("chromium_render.cjs")
    with tempfile.TemporaryDirectory(prefix="pdf-pipe-", dir=pdf.parent, ignore_cleanup_errors=True) as folder:
        static = Path(folder) / "print.html"
        pending = Path(folder) / "answer.pdf"
        offline_html = text[:head.end()] + policy + text[head.end():]

        def print_pdf(document, target):
            static.write_text(document, encoding="utf-8")
            result = task_deadline.run(
                [node, str(renderer), chrome, "pdf", str(static), str(target), folder],
                text=True, encoding="utf-8", errors="replace",
                env={**os.environ, **(environment or {})},
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=120,
            )
            if result.returncode or not target.is_file() or target.stat().st_size < 500:
                raise CloudError(f"Local PDF rendering failed ({result.stderr.strip()[-600:] or 'no PDF output'})")
            with target.open("rb") as stream:
                if stream.read(5) != b"%PDF-":
                    raise CloudError("Local PDF rendering failed (invalid PDF signature)")
            if environment:
                with contextlib.suppress(ValueError):
                    task_log.write("pdf_timings", **json.loads(result.stdout))

        print_pdf(offline_html, pending)
        try:
            pages, content, images, short_final = pdf_contents(pending)
            if short_final and 'class="answer-phase"' not in text:
                compact = pending.with_name("compact.pdf")
                # Insert after the original stylesheet so print rules also cover inline formatting.
                end_head = re.search(r"</head\s*>", offline_html, re.I).start()
                print_pdf(offline_html[:end_head] + COMPACT_PRINT + offline_html[end_head:], compact)
                new_pages, new_content, new_images, _ = pdf_contents(compact)
                accepted = new_pages < pages and new_content == content and new_images == images
                task_log.write("pdf_compaction", before=pages, after=new_pages, accepted=accepted)
                if accepted:
                    pending = compact
        except (CloudError, OSError, RuntimeError, ValueError, AttributeError, subprocess.SubprocessError) as exc:
            task_log.write("pdf_compaction", diagnostic=type(exc).__name__, accepted=False)
        task_deadline.remaining()
        os.replace(pending, pdf)


def load_templates(directory):
    result = {}
    for name in BIN_FILES:
        raw = (directory / name).read_bytes()
        result[name] = raw if name not in (FILE_BIN, ROUTER, "page_router.bin") else raw.replace(b"\r\n", b"\n")
    return result


def page_entries(templates, png, webp, width, height):
    page = dict(templates)
    old_file = templates[FILE_BIN]
    hashes = list(re.finditer(rb"[0-9a-f]{64}", old_file))
    if len(hashes) != 1:
        raise CloudError("Cloud-note template image digest is missing or ambiguous")
    start, end = hashes[0].span()
    page[FILE_BIN] = old_file[:start] + sha(webp) + old_file[end:]
    try:
        page.update(zip(GEOMETRY, layout(*(page[name] for name in GEOMETRY), width, height)))
    except ValueError:
        raise CloudError("Cloud-note template geometry is incompatible") from None
    for name in (COMMAND, MATRIX, FILE_BIN):
        before = sha(templates[name])
        if page[ROUTER].count(before) != 1:
            raise CloudError("Cloud-note template resource digest is missing or ambiguous")
        page[ROUTER] = page[ROUTER].replace(before, sha(page[name]))
    yield from ((name, name, 1, data, "application/octet-stream") for name, data in page.items())
    yield PAGE + "/screenshot.png", PAGE + "/screenshot.png", 2, png, "image/png"
    yield "res/image/" + BODY, BODY, 0, webp, "image/webp"


def verify(client, fid, expected=None, *, read_bytes=False):
    rows = [r for r in client.resources(fid) if not r.get("wasDeleted")]
    found = {str(r["id"]): str(r.get("md5", "")).upper() for r in rows}
    if not found or len(found) != len(rows) or (expected is not None and found != expected):
        raise CloudError("Cloud read-back resource list does not match the upload")
    if read_bytes:
        for r in rows:
            if not r.get("ossImageUrl"):
                raise CloudError("Cloud resource has no storage URL")
            if md5(request(oss_url(r["ossImageUrl"]))) != found[str(r["id"])]:
                raise CloudError("Cloud read-back resource checksum did not match")


def pdf_pages(pdf):
    import page_images

    with page_images.pymupdf.open(str(pdf)) as doc:
        page_images.check_page_count(doc)
        for page in doc:
            yield page_images.page_image(page)


def upload(client, pdf, fid, title, parent, created, checkpoint, template_dir=TEMPLATE):
    import page_images

    persistent = pdf.parent.name in {"codex", "deepseek", "workbuddy"} and pdf.parent.parent.name == "output"
    with tempfile.TemporaryDirectory(prefix="validated-pages-", ignore_cleanup_errors=True) as folder:
        with task_log.step("page_validation") as event:
            if persistent:
                directory, manifest = page_images.prepare(pdf, remaining=task_deadline.remaining)
            else:
                directory = Path(folder)
                manifest = page_images.stage(pdf, directory, page_images.fingerprint(pdf), remaining=task_deadline.remaining)
            event.update(pages=len(manifest["pages"]), bytes=manifest["bytes"],
                         warnings=[{"page": i, "reasons": row["warnings"]}
                                   for i, row in enumerate(manifest["pages"], 1) if row["warnings"]])
        _upload_encoded(client, page_images.next_pages(directory, manifest), fid, title, parent, created, checkpoint, template_dir)


def image_pages(path):
    from PIL import Image

    with Image.open(path) as source:
        image = source.convert("RGB")
    image.thumbnail((2200, 2200), Image.Resampling.LANCZOS)
    yield image


def upload_image(client, path, fid, title, parent, created, checkpoint):
    upload_pages(client, image_pages(path), fid, title, parent, created, checkpoint)


def upload_pages(client, pages, fid, title, parent, created, checkpoint, template_dir=TEMPLATE):
    import page_images

    def encoded():
        for image in pages:
            yield page_images.encode(image, "png"), page_images.encode(image, "webp"), image.width, image.height

    _upload_encoded(client, encoded(), fid, title, parent, created, checkpoint, template_dir)


def _upload_encoded(client, pages, fid, title, parent, created, checkpoint, template_dir):
    templates = load_templates(template_dir)
    # Keep page IDs stable, while writing to the storage date allowed by the current token.
    stamp = dt.datetime.now(CN)
    day = stamp.strftime("%Y%m%d")
    text_stamp = stamp.strftime("%Y-%m-%d %H:%M:%S")
    folder = f"note_v2/res/{client.uid}/{day}/{fid}"
    with task_log.step("oss_credentials"):
        store = client.storage(fid)
    resources = []
    for index, (png, webp, width, height) in enumerate(pages):
        page_id = str(created * 1000 + index)
        page_path = ("/storage/emulated/0/Android/data/com.friday.cloudsnote/userNote/"
                     f"{client.uid}/note/{fid}/{page_id}")
        entries = page_entries(templates, png, webp, width, height)
        for rel, oss_rel, kind, blob, mime in entries:
            key = f"{folder}/{page_id}/{oss_rel}"
            with task_log.step("oss_put", page=index, resource_type=kind, bytes=len(blob)):
                store.put(key, blob, mime)
            resources.append(dict(id=page_path + "/" + rel, fileId=fid, pageName=page_path,
                                  pageIndex=index, md5=md5(blob), resourceType=kind,
                                  ossImageUrl=store.origin + "/" + key,
                                  createTimeStamp=text_stamp, updateTimeStamp=text_stamp,
                                  toBeUploaded=False, wasDeleted=False))
    expected = {r["id"]: r["md5"] for r in resources}
    checkpoint(expected)
    with task_log.step("resources_register", count=len(resources)):
        client.notes_api("Resources/AddOrUpdate", resources)
    with task_log.step("note_register"):
        client.notes_api("Notes/AddOrUpdate", dict(fileId=fid, fileName=title, parentId=parent,
                                                   type="12", fileUrl=store.origin + "/" + folder + "/"))
    with task_log.step("cloud_readback"):
        matching = [n for n in client.notes() if str(n.get("fileId")) == fid]
        if (len(matching) != 1 or str(matching[0].get("parentId")) != parent
                or str(matching[0].get("type")) != "12" or matching[0].get("fileName") != title
                or matching[0].get("isRecycleBin")):
            raise CloudError("Cloud read-back cannot confirm the answer note")
        verify(client, fid, expected, read_bytes=True)
