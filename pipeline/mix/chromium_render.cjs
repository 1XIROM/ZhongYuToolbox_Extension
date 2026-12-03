const { spawn } = require('node:child_process');
const { writeFile } = require('node:fs/promises');
const { join } = require('node:path');
const { setTimeout: delay } = require('node:timers/promises');
const { pathToFileURL } = require('node:url');

// Chromium's private, NUL-delimited DevTools pipe works independently of its
// console output. Pass the document through a file and never open a debug port.
async function render(executable, kind, source, output, profile, noSandbox = false) {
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
      if (message.method === 'Page.loadEventFired') onLoad?.();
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

  try {
    timer = setTimeout(() => fail(new Error('browser did not finish rendering within 40 seconds')), 40000);
    await call('Browser.getVersion');
    handshake = true;
    const { targetId } = await call('Target.createTarget', { url: 'about:blank' });
    const { sessionId } = await call('Target.attachToTarget', { targetId, flatten: true });
    const page = (method, params) => call(method, params, sessionId);
    await page('Page.enable');
    const loaded = new Promise((resolve, reject) => { onLoad = resolve; loadedFailure = reject; });
    // Observe a rejection even when navigation fails before awaiting the load event.
    loaded.catch(() => {});
    const { errorText } = await page('Page.navigate', { url: pathToFileURL(source).href });
    if (errorText) throw new Error(errorText);
    await loaded;
    const evaluated = await page('Runtime.evaluate', {
      expression: `document.fonts.ready.then(() => ${kind === 'dom' ? 'document.documentElement.outerHTML' : 'true'})`,
      awaitPromise: true,
      returnByValue: true,
    });
    if (evaluated.exceptionDetails || evaluated.result?.value === undefined) {
      throw new Error('the local document did not finish loading');
    }
    if (kind === 'dom') {
      await writeFile(output, evaluated.result.value, 'utf8');
    } else {
      const { data } = await page('Page.printToPDF', {
        displayHeaderFooter: false, printBackground: true, preferCSSPageSize: true,
      });
      await writeFile(output, Buffer.from(data, 'base64'));
    }
  } finally {
    clearTimeout(timer);
    if (handshake && !failure) input.write(JSON.stringify({ id: ++serial, method: 'Browser.close' }) + '\0');
    else browser.kill();
    await Promise.race([closed, delay(2000, undefined, { ref: false })]);
    if (browser.exitCode === null && browser.signalCode === null) browser.kill();
    await closed;
  }
}

(async () => {
  const [executable, kind, source, output, work] = process.argv.slice(2);
  if (!work || !['dom', 'pdf'].includes(kind)) throw new Error('expected browser, dom/pdf, source, output and work directory');
  try {
    await render(executable, kind, source, output, join(work, 'profile'));
  } catch (error) {
    // The local, CSP-restricted documents can still render when Windows fails
    // to initialize Chromium's sandbox. Use a separate profile for that retry.
    if (process.platform !== 'win32' || !error.sandboxRetry) throw error;
    await render(executable, kind, source, output, join(work, 'profile-retry'), true);
  }
})().catch(error => {
  console.error(error.message);
  process.exitCode = 1;
});
