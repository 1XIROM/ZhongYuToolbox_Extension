"""Keep a private Chromium renderer available for the lifetime of the mixed run."""
import contextlib
import contextvars
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import time
import os
import queue
import secrets
import shutil
import subprocess
import tempfile
import threading

from cloudnotes import CloudError
import task_log
import task_deadline


class Renderer:
    def __init__(self, root, state):
        self.root, self.state = root, state
        self.proc = self.folder = self.settings = None
        self.lock = threading.Lock()

    def env(self):
        with self.lock:
            if not self.proc or self.proc.poll() is not None:
                self.close()
                self.start()
            return self.settings.copy()

    def start(self):
        from answer_pipeline.latex import find_chrome

        node, browser = shutil.which("node"), find_chrome()
        if not node or not browser:
            raise CloudError("Node.js and Chrome or Edge are needed for rendering")
        self.state.mkdir(parents=True, exist_ok=True)
        self.folder = tempfile.TemporaryDirectory(prefix="render-service-", dir=self.state, ignore_cleanup_errors=True)
        token = secrets.token_urlsafe(32)
        env = dict(os.environ, MIX_RENDER_TOKEN=token)
        env.pop("MIX_RENDER_PORT", None)
        with task_log.step("renderer_start"):
            try:
                self.proc = subprocess.Popen([node, str(self.root / "chromium_render.cjs"), browser, "serve",
                                              self.folder.name, str(self.root)], env=env, stdin=subprocess.PIPE,
                                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                                             creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                result = queue.Queue()
                threading.Thread(target=lambda: result.put(self.proc.stdout.readline()), daemon=True).start()
                port = int(result.get(timeout=task_deadline.remaining(10)))
                if not 0 < port < 65536:
                    raise ValueError
                self.settings = {"MIX_RENDER_PORT": str(port), "MIX_RENDER_TOKEN": token}
            except task_deadline.Expired:
                self.close()
                raise
            except (OSError, ValueError, queue.Empty):
                self.close()
                raise CloudError("Could not start private Chromium renderer") from None

    def close(self):
        if self.proc:
            with contextlib.suppress(OSError):
                self.proc.stdin.close()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
            self.proc.stdout.close()
            self.proc = None
        if self.folder:
            self.folder.cleanup()
            self.folder = None


PDF_REVISION = "pdf-layout-v1"


def pdf_signature(html):
    return PDF_REVISION + ":" + sha256(html.read_bytes()).hexdigest()


def pdf_current(html, pdf, *, require_stamp=False):
    try:
        if pdf.stat().st_mtime_ns < html.stat().st_mtime_ns:
            return False
        stamp = pdf.with_suffix(".pdf.source")
        if not stamp.exists():  # Existing PDFs predate the source signature.
            return not require_stamp
        return stamp.read_text(encoding="ascii") == pdf_signature(html)
    except (OSError, ValueError):
        return False


class PdfJobs:
    """Convert checked HTML while the mixed watcher prepares the next answer."""
    def __init__(self, convert):
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mix-pdf")
        self.convert = convert
        self.pending = {}
        self.pending_lock = threading.Lock()

    def ready(self, html, pdf, *, require_stamp=False):
        with self.pending_lock:
            return self._ready(html, pdf, require_stamp=require_stamp)

    def _ready(self, html, pdf, *, require_stamp=False):
        future = self.pending.get(pdf)
        if future:
            if not future.done():
                return False
            del self.pending[pdf]
            future.result()
            if pdf_current(html, pdf, require_stamp=require_stamp):
                return True
        if pdf_current(html, pdf, require_stamp=require_stamp):
            return True
        if sum(not future.done() for future in self.pending.values()) >= 2:
            return False
        deadline = time.monotonic() + 120
        task_log.write("pdf_queue", event="start")

        def render():
            with task_log.step("pdf", queue_ms=round((time.monotonic() - (deadline - 120)) * 1000)):
                task_deadline.remaining()
                if time.monotonic() > deadline:
                    task_log.write("pdf_queue", ok=False, diagnostic="queue_timeout")
                    raise CloudError("PDF queue timeout")
                task_log.write("pdf_queue", ok=True)
                self.convert(html, pdf)

        self.pending[pdf] = self.worker.submit(contextvars.copy_context().run, render)
        return False

    def discard(self, pdf):
        with self.pending_lock:
            future = self.pending.pop(pdf, None)
        if future:
            future.cancel()

    def close(self):
        self.worker.shutdown(wait=True, cancel_futures=True)
