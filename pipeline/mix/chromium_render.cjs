const { spawn } = require('node:child_process');
const { mkdir, writeFile } = require('node:fs/promises');
const http = require('node:http');
const { isAbsolute, join, relative, resolve } = require('node:path');
const { setTimeout: delay } = require('node:timers/promises');
const { pathToFileURL } = require('node:url');

// Chromium's private, NUL-delimited DevTools pipe works independently of its
// console output. Pass the document through a file and never open a debug port.
function openBrowser(executable, profile, noSandbox = false) {
  const browser = spawn(executable, [
    '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
    // Keep Chrome in this process tree so an elevated launch preserves its CDP pipes.
    '--enable-automation',
    '--disable-background-networking', '--disable-extensions', '--no-proxy-server',
    '--host-resolver-rules=MAP * ~NOTFOUND', '--remote-debugging-pipe',
    `--user-data-dir=${profile}`, ...(noSandbox ? ['--no-sandbox'] : []), 'about:blank',
  ], { stdio: ['ignore', 'ignore', 'pipe', 'pipe', 'pipe'], windowsHide: true });
  const [input, replies] = [browser.stdio[3], browser.stdio[4]];
  const pending = new Map();
  let serial = 0;
  let buffer = '';
  let stderr = '';
  let failure;
  let onLoad;
  let loadedFailure;
  let eventSession;
  let handshake = false;
  let timer;

  function fail(error) {
    if (failure) return;
    failure = error;
    for (const { reject } of pending.values()) reject(error);
    pending.clear();
    loadedFailure?.(error);
  }

  const closed = new Promise(resolve => browser.once('close', (code, signal) => {
    const detail = stderr.trim();
    const error = new Error(`browser closed (${signal || code})${detail ? `: ${detail}` : ''}`);
    error.sandboxRetry = !handshake && [0, 2147483651, -2147483645].includes(code);
    fail(error);
    resolve();
  }));
  browser.once('error', fail);
  input.on('error', () => {}); // The close event carries the browser's exit status.
  replies.on('error', fail);
  browser.stderr.setEncoding('utf8').on('data', chunk => { stderr = (stderr + chunk).slice(-600); });
  replies.setEncoding('utf8').on('data', chunk => {
    buffer += chunk;
    let end;
    while ((end = buffer.indexOf('\0')) !== -1) {
      const raw = buffer.slice(0, end);
      buffer = buffer.slice(end + 1);
      if (!raw.trim()) continue;
      let message;
      try {
        message = JSON.parse(raw);
      } catch (error) {
        fail(error);
        return;
      }
      const response = pending.get(message.id);
      if (response) {
        pending.delete(message.id);
        if (message.error) response.reject(new Error(message.error.message));
        else response.resolve(message.result);
      }
      if (message.method === 'Page.loadEventFired' && message.sessionId === eventSession) onLoad?.();
    }
  });

  function call(method, params = {}, sessionId) {
    if (failure) return Promise.reject(failure);
    return new Promise((resolve, reject) => {
      const id = ++serial;
      pending.set(id, { resolve, reject });
      input.write(JSON.stringify({ id, method, params, sessionId }) + '\0');
    });
  }

  async function render(kind, source, output) {
    let targetId;
    try {
      timer = setTimeout(() => fail(new Error('Chromium render exceeded 40 seconds')), 40000);
      if (!handshake) {
        await call('Browser.getVersion');
        handshake = true;
      }
      ({ targetId } = await call('Target.createTarget', { url: 'about:blank' }));
      const { sessionId } = await call('Target.attachToTarget', { targetId, flatten: true });
      eventSession = sessionId;
      const page = (method, params) => call(method, params, sessionId);
      await page('Page.enable');
      if (kind === 'diagram') {
        await page('Network.enable');
        await page('Network.setBlockedURLs', { urls: ['http://*', 'https://*'] });
        await page('Emulation.setDeviceMetricsOverride', { width: 1000, height: 640, deviceScaleFactor: 2, mobile: false });
      }
      const loaded = new Promise((resolve, reject) => { onLoad = resolve; loadedFailure = reject; });
      // Observe a rejection even when navigation fails before awaiting the load event.
      loaded.catch(() => {});
      const { errorText } = await page('Page.navigate', { url: pathToFileURL(source).href });
      if (errorText) throw new Error(errorText);
      await loaded;
      const evaluated = await page('Runtime.evaluate', {
        expression: `document.fonts.ready.then(() => ${kind === 'dom' ? 'document.documentElement.outerHTML' : kind === 'diagram' ? 'document.body.dataset.diagramReady === "yes"' : 'true'})`,
        awaitPromise: true,
        returnByValue: true,
      });
      if (evaluated.exceptionDetails || evaluated.result?.value === undefined) {
        throw new Error('the local document did not finish loading');
      }
      if (kind === 'dom') {
        await writeFile(output, evaluated.result.value, 'utf8');
      } else if (kind === 'diagram') {
        if (!evaluated.result.value) throw new Error('JSXGraph did not complete the diagram');
        const { data } = await page('Page.captureScreenshot', { format: 'png' });
        await writeFile(output, Buffer.from(data, 'base64'));
      } else {
        const { data } = await page('Page.printToPDF', {
          displayHeaderFooter: false, printBackground: true, preferCSSPageSize: true,
        });
        await writeFile(output, Buffer.from(data, 'base64'));
      }
    } finally {
      onLoad = loadedFailure = eventSession = undefined;
      try {
        if (targetId && !failure) await call('Target.closeTarget', { targetId });
      } finally {
        clearTimeout(timer);
      }
    }
  }

  async function close() {
    clearTimeout(timer);
    if (handshake && !failure) input.write(JSON.stringify({ id: ++serial, method: 'Browser.close' }) + '\0');
    else browser.kill();
    await Promise.race([closed, delay(2000, undefined, { ref: false })]);
    if (browser.exitCode === null && browser.signalCode === null) browser.kill();
    await closed;
  }
  return { render, close };
}

function renderer(executable, work) {
  let browser;
  let epoch = 0;
  let relaxed = false;
  return {
    async render(kind, source, output) {
      for (let attempt = 0; attempt < 2; attempt++) {
        try {
          if (!browser) browser = openBrowser(executable, join(work, `profile-${++epoch}`), relaxed);
          await browser.render(kind, source, output);
          return;
        } catch (error) {
          await browser?.close();
          browser = undefined;
          if (process.platform === 'win32' && error.sandboxRetry) relaxed = true;
          if (attempt === 1) throw error;
        }
      }
    },
    async close() { await browser?.close(); },
  };
}

async function daemon(executable, work, workspace) {
  const token = process.env.MIX_RENDER_TOKEN;
  if (!token || !workspace) throw new Error('renderer token or workspace missing');
  const lanes = Object.fromEntries(["dom", "pdf", "diagram"].map(kind => [kind, {
    engine: renderer(executable, join(work, kind)), queue: Promise.resolve(), waiting: 0,
  }]));
  const inside = (path) => {
    if (typeof path !== 'string' || !isAbsolute(path)) return false;
    const rel = relative(workspace, resolve(path));
    return rel && !isAbsolute(rel) && rel !== '..' && !rel.startsWith('..\\') && !rel.startsWith('../');
  };
  let closing = false;
  const server = http.createServer(async (req, res) => {
    if (closing || req.method !== 'POST' || req.url !== '/render' || req.headers.authorization !== `Bearer ${token}`) {
      res.writeHead(403).end();
      return;
    }
    try {
      let raw = '';
      for await (const chunk of req) {
        raw += chunk;
        if (raw.length > 32768) throw new Error('request too large');
      }
      const { kind, source, output } = JSON.parse(raw);
      if (!['dom', 'pdf', 'diagram'].includes(kind) || !inside(source) || !inside(output)) throw new Error('invalid renderer request');
      const lane = lanes[kind];
      if (lane.waiting >= 4) {
        res.writeHead(503).end('render queue is full');
        return;
      }
      const start = Date.now();
      lane.waiting++;
      const job = lane.queue.then(async () => {
        if (Date.now() - start > 30000) throw new Error('render queue timeout');
        const queued_ms = Date.now() - start;
        await lane.engine.render(kind, source, output);
        return { queued_ms, render_ms: Date.now() - start - queued_ms };
      });
      lane.queue = job.catch(() => {});
      try {
        const timings = await job;
        res.writeHead(200, { 'Content-Type': 'application/json' }).end(JSON.stringify(timings));
      } catch (error) {
        if (!res.headersSent) res.writeHead(500);
        res.end(error.message);
      } finally {
        lane.waiting--;
      }
    } catch (error) {
      res.writeHead(400).end('invalid renderer request');
    }
  });
  server.listen(0, '127.0.0.1', () => process.stdout.write(`${server.address().port}\n`));
  const close = async () => {
    closing = true;
    server.close();
    await Promise.all(Object.values(lanes).map(async lane => {
      await lane.queue;
      await lane.engine.close();
    }));
  };
  process.stdin.resume();
  process.stdin.once('end', () => close().catch(() => { process.exitCode = 1; }));
}

async function submit(port, kind, source, output) {
  const body = JSON.stringify({ kind, source: resolve(source), output: resolve(output) });
  await new Promise((ok, fail) => {
    const req = http.request({ hostname: '127.0.0.1', port, path: '/render', method: 'POST',
      timeout: 115000, headers: { Authorization: `Bearer ${process.env.MIX_RENDER_TOKEN}`,
                                  'Content-Length': Buffer.byteLength(body) } }, res => {
      let data = '';
      res.setEncoding('utf8').on('data', chunk => { data += chunk; });
      res.on('end', () => {
        if (res.statusCode === 200) { process.stdout.write(data + '\n'); ok(); }
        else fail(new Error(data || `local renderer HTTP ${res.statusCode}`));
      });
    });
    req.on('timeout', () => req.destroy(new Error('local renderer timed out')));
    req.on('error', fail);
    req.end(body);
  });
}

(async () => {
  const [executable, kind, source, output, work] = process.argv.slice(2);
  if (kind === 'serve') {
    await daemon(executable, source, output);
    return;
  }
  if (!work || !['dom', 'pdf', 'diagram'].includes(kind)) throw new Error('expected browser, dom/pdf/diagram, source, output and work directory');
  if (process.env.MIX_RENDER_PORT && process.env.MIX_RENDER_TOKEN) {
    await submit(Number(process.env.MIX_RENDER_PORT), kind, source, output);
    return;
  }
  await mkdir(work, { recursive: true });
  const engine = renderer(executable, work);
  try { await engine.render(kind, source, output); }
  finally { await engine.close(); }
})().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
