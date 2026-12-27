'use strict';
const fs = require('node:fs');
const crypto = require('node:crypto');
const path = require('node:path');
const { pipeline: streamPipeline } = require('node:stream/promises');
const childProcess = require('node:child_process');

const LEGACY_WORKBUDDY_RECEIPT_TIMEOUT_MS = 25 * 60_000;
const ROUTES = new Set(['codex', 'deepseek', 'workbuddy', 'screenshot', 'task-center']);
const customRoute = value => typeof value === 'string' && /^model-[a-z0-9][a-z0-9-]{0,39}$/.test(value);
const validRoute = value => ROUTES.has(value) || customRoute(value);
const safeLabel = value => typeof value === 'string' ? value.replace(/[\u0000-\u001f\u007f]/g, ' ').slice(0, 120) : '';
const modelId = value => typeof value === 'string' && /^[A-Za-z0-9_./:-]{1,120}$/.test(value) ? value : '';
const STAGES = {
    discover: '发现笔记', model: '生成答案', workbuddy_dispatch: '发送给 WorkBuddy',
    workbuddy_receipt: '等待 WorkBuddy 草稿',
    html_render: '渲染 HTML', lint: '检查答案', pdf: '转换 PDF',
    pdf_queue: 'PDF 排队', cloud_upload: '上传云笔记', resources_register: '登记图片资源',
    note_register: '登记笔记', cloud_readback: '云端回读', capture: '截屏',
    cloud_scan: '扫描云笔记', task: '处理任务', preflight: '启动检查',
    oss_credentials: '准备上传凭证', oss_put: '上传图片资源'
};
const ROUTE_NAMES = { codex: 'Codex', deepseek: 'DeepSeek Harness', workbuddy: 'WorkBuddy', screenshot: '截屏', 'task-center': '状态报告' };

function readJson(file) {
    try { return JSON.parse(fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '')); } catch { return null; }
}

function tailRows(file, maxBytes = 1 << 20) {
    try {
        const size = fs.statSync(file).size;
        const fd = fs.openSync(file, 'r');
        try {
            const length = Math.min(size, maxBytes);
            const buffer = Buffer.alloc(length);
            fs.readSync(fd, buffer, 0, length, size - length);
            return buffer.toString('utf8').split(/\r?\n/).filter(Boolean).flatMap(line => {
                try { const item = JSON.parse(line); return item && typeof item === 'object' ? [item] : []; }
                catch { return []; }
            });
        } finally { fs.closeSync(fd); }
    } catch { return []; }
}

function stageName(value) { return STAGES[value] || (typeof value === 'string' ? value.slice(0, 32) : '处理中'); }

function failurePath(root, route, id) {
    return path.join(root, 'state', 'manual-failures', `${route}-${id.toLowerCase()}`);
}

function markFailed(root, rows) {
    if (!rows.length) return 0;
    fs.mkdirSync(path.join(root, 'state', 'manual-failures'), { recursive: true });
    let count = 0;
    for (const { route, id } of rows) {
        if (!validRoute(route) || !/^[a-f0-9]{12,32}$/i.test(id)) continue;
        try {
            fs.writeFileSync(failurePath(root, route, id), '', { flag: 'wx' });
            count++;
        } catch (error) {
            if (error.code !== 'EEXIST') throw error;
        }
    }
    return count;
}

function buildStatus(root, now = Date.now(), limit = 200) {
    const byTask = new Map();
    const stateDir = path.join(root, 'state');
    let ledgers = [];
    try {
        ledgers = fs.readdirSync(stateDir).filter(name => /^[a-f0-9]{64}\.json$/i.test(name));
    } catch {}
    const linkedImages = new Set();
    for (const name of ledgers) {
        const ledger = readJson(path.join(stateDir, name));
        if (!ledger || typeof ledger !== 'object' || Array.isArray(ledger)) continue;
        for (const entry of Object.values(ledger)) {
            if (!entry || typeof entry !== 'object' || !validRoute(entry.route)) continue;
            const source = Object.keys(ledger).find(key => ledger[key] === entry) || '';
            const derived = source ? crypto.createHash('sha256').update(JSON.stringify([name.slice(0, -5), source]).replace(',', ', ')).digest('hex').slice(0, 20) : '';
            const id = typeof entry.task_id === 'string' && /^[a-f0-9]{12,32}$/i.test(entry.task_id) ? entry.task_id : derived;
            if (!id) continue;
            const imageResults = entry.image_results || {};
            const results = Object.values(imageResults);
            const imageUploaded = entry.image_version ? imageResults[entry.image_version]?.uploaded === true
                : results.length > 0 && results.every(result => result?.uploaded === true);
            for (const result of results) {
                if (typeof result?.answer === 'string') linkedImages.add(result.answer.slice(1, 17));
            }
            byTask.set(`${entry.route}:${id}`, {
                id, route: entry.route, title: String(entry.title || id).replace(/[\r\n\u0000-\u001f]/g, ' ')
                    .slice(0, entry.route === 'workbuddy' ? undefined : 100),
                uploaded: entry.uploaded === true || imageUploaded, timedOut: entry.timed_out, created: Number(entry.created) || 0,
                ...(customRoute(entry.route) ? { routeName: safeLabel(entry.route_name),
                    client: entry.route_client === 'codex' ? 'Codex' : entry.route_client === 'deepseek' ? 'DeepSeek Harness' : '',
                    model: modelId(entry.route_model) } : {})
            });
        }
    }

    for (const accountFile of ledgers) {
        const account = accountFile.slice(0, -5);
        const screenshotState = readJson(path.join(stateDir, `${account}-screenshots.json`));
        if (!screenshotState || typeof screenshotState !== 'object') continue;
        for (const folder of Object.values(screenshotState)) {
            for (const entry of Object.values(folder?.seen || {})) {
                const id = String(entry?.answer || '').slice(1, 13);
                if (!/^[a-f0-9]{12}$/i.test(id)) continue;
                byTask.set(`screenshot:${id}`, { id, route: 'screenshot', title: String(entry.title || '\u622A\u5C4F').slice(0, 100),
                    uploaded: entry.uploaded === true, timedOut: entry.timed_out, created: Number(entry.created) || 0 });
            }
        }
    }

    let taskCenterFiles = [];
    try { taskCenterFiles = fs.readdirSync(stateDir).filter(name => /^[a-f0-9]{64}-task-center\.json$/i.test(name)); } catch {}
    for (const name of taskCenterFiles) {
        const ledger = readJson(path.join(stateDir, name));
        if (!ledger || typeof ledger !== 'object') continue;
        for (const entry of Object.values(ledger)) {
            const id = String(entry?.answer || '').slice(1, 13);
            if (!/^[a-f0-9]{12}$/i.test(id)) continue;
            byTask.set(`task-center:${id}`, { id, route: 'task-center', title: String(entry.title || '任务状态').slice(0, 100),
                uploaded: entry.uploaded === true, created: Number(entry.created) || 0 });
        }
    }

    const logsDir = path.join(root, 'logs');
    const routes = new Set([...ROUTES, ...[...byTask.values()].map(task => task.route)]);
    for (const route of routes) {
        const dirs = route === 'screenshot' ? ['capture', 'screenshot'] : route === 'codex' ? ['codex', 'codex-image'] : [route];
        let files = [];
        for (const dirName of dirs) {
            try {
                files.push(...fs.readdirSync(path.join(logsDir, dirName))
                    .filter(name => /^[a-f0-9]{12,32}\.jsonl$/i.test(name))
                    .map(name => ({ name, dir: dirName })));
            } catch {}
        }
        for (const file of files) {
            const { name } = file;
            const id = name.slice(0, -6);
            if (file.dir === 'codex-image' && linkedImages.has(id)) continue;
            const key = `${route}:${id}`;
            const events = tailRows(path.join(logsDir, file.dir, name));
            const registered = byTask.has(key);
            const row = byTask.get(key) || { id, route, title: id, uploaded: false, created: 0 };
            const pending = new Map();
            let lastTime = '';
            let retryAt = null;
            let error = '';
            for (const event of events) {
                if (typeof event.time === 'string') lastTime = event.time;
                const eventStage = typeof event.stage === 'string' ? event.stage : '';
                if (event.event === 'start') {
                    if (eventStage === 'task') { pending.clear(); error = ''; retryAt = null; }
                    pending.set(eventStage, event);
                }
                if (event.ok === true) {
                    pending.delete(eventStage);
                    if (!(eventStage === 'task' && !event.outcome && retryAt)) {
                        error = '';
                        if (eventStage === 'task') retryAt = null;
                    }
                }
                if (event.ok === false) {
                    pending.delete(eventStage);
                    error = typeof event.error === 'string' ? event.error.slice(0, 48) : '任务失败';
                }
                if (event.retry_at && Number.isFinite(Number(event.retry_at))) retryAt = Number(event.retry_at);
            }
            const activeStage = [...pending.keys()].reverse().find(stage => stage !== 'task') || (pending.has('task') ? 'task' : '');
            row.stage = stageName(activeStage || (row.uploaded ? 'cloud_readback' : ''));
            row.status = row.uploaded ? '已回传' : retryAt && retryAt * 1000 > now ? '等待重试' : activeStage ? '处理中' : error ? '失败' : '待处理';
            row.updatedAt = lastTime || '';
            row.retryAt = retryAt && retryAt * 1000 > now ? new Date(retryAt * 1000).toISOString() : null;
            row.error = error;
            // The watcher records timeout in the ledger for registered tasks. An isolated run may leave only a log.
            if (!registered && route === 'workbuddy' && activeStage === 'workbuddy_receipt') {
                const receipt = pending.get(activeStage);
                const deadline = Number.isFinite(receipt.deadline_at) && receipt.deadline_at > 0
                    ? receipt.deadline_at * 1000
                    : Date.parse(receipt.time) + LEGACY_WORKBUDDY_RECEIPT_TIMEOUT_MS;
                if (now >= deadline) row.timedOut = { stage: activeStage };
            }
            byTask.set(key, row);
        }
    }
    for (const row of byTask.values()) {
        if (row.uploaded) {
            row.stage = stageName('cloud_readback');
            row.status = '已回传';
            row.retryAt = null;
            row.error = '';
        } else if (fs.existsSync(failurePath(root, row.route, row.id))) {
            row.status = '失败';
            row.retryAt = null;
            row.error = '手动标记失败';
            row.manuallyFailed = true;
        } else if (row.timedOut) {
            row.status = '已跳过（超时）';
            row.stage = stageName(row.timedOut.stage || '');
            row.retryAt = null;
            row.error = 'TaskTimeout';
        } else if (!row.status) {
            row.status = '待处理';
        }
    }
    const tasks = [...byTask.values()].sort((a, b) => String(b.updatedAt).localeCompare(String(a.updatedAt))).slice(0, limit);
    const counts = { total: tasks.length, processing: 0, waiting: 0, failed: 0, uploaded: 0, queued: 0, skipped: 0 };
    for (const task of tasks) {
        if (task.status === '处理中') counts.processing++;
        else if (task.status === '等待重试') counts.waiting++;
        else if (task.status === '失败') counts.failed++;
        else if (task.status === '已跳过（超时）') counts.skipped++;
        else if (task.status === '已回传') counts.uploaded++;
        else counts.queued++;
        task.routeName = ROUTE_NAMES[task.route] || task.routeName || task.route;
        delete task.uploaded;
        delete task.created;
        delete task.timedOut;
    }
    return { updatedAt: new Date(now).toISOString(), counts, tasks };
}

function isLoopback(address) {
    return address === '127.0.0.1' || address === '::1' || address === '::ffff:127.0.0.1';
}

function localArtifact(root, ...parts) {
    try {
        const base = fs.realpathSync(root);
        const candidate = path.join(base, ...parts);
        const real = fs.realpathSync(candidate);
        // Disallow junctions/symlinks, even if they point at another task inside the root.
        const normalize = value => process.platform === 'win32' ? value.toLowerCase() : value;
        if (normalize(real) === normalize(candidate) && fs.statSync(real).isFile()) return real;
    } catch (error) { if (error.code !== 'ENOENT' && error.code !== 'ENOTDIR') throw error; }
    return null;
}

function previewPython(root) {
    if (process.env.MIX_PREVIEW_PYTHON) return process.env.MIX_PREVIEW_PYTHON;
    const relative = process.platform === 'win32' ? ['Scripts', 'python.exe'] : ['bin', 'python'];
    const bundled = path.join(root, '.venv', ...relative);
    // POSIX virtualenv interpreters can be symlinks to the base Python.
    return fs.existsSync(bundled) ? bundled : 'python';
}

function previewProblem(error) {
    if (error.code === 'ENOENT') return [503, 'preview_python_missing', '找不到预览用 Python，请检查混合版环境或 MIX_PREVIEW_PYTHON'];
    if (error.killed) return [503, 'preview_timeout', '页图生成超时，请稍后重试'];
    const stderr = error.stderr || '';
    if (error.code === 'EACCES' || error.code === 'EPERM' || /PermissionError:|^PREVIEW_ACCESS_DENIED\r?$/m.test(stderr))
        return [503, 'preview_access_denied', 'Toolbox 无权运行预览或读取本机产物，请检查启动账号和文件权限'];
    if (/ModuleNotFoundError: No module named ['"](?:PIL|pymupdf)(?:[.'"])/.test(stderr))
        return [503, 'preview_dependencies_missing', '预览用 Python 缺少 Pillow 或 PyMuPDF，请检查混合版环境'];
    if (/^PREVIEW_PDF_CHANGED\r?$/m.test(stderr)) return [409, 'preview_pdf_changed', 'PDF 已变更，请重新打开详情'];
    if (/^PREVIEW_INVALID_PAGE\r?$/m.test(stderr)) return [404, 'preview_page_missing', '该 PDF 中没有这一页'];
    if (/^PREVIEW_INVALID_PDF\r?$/m.test(stderr)) return [422, 'preview_invalid_pdf', '本机 PDF 无法打开，请检查文件或重新生成'];
    return [422, 'preview_render_failed', '页图无法生成；仍可尝试打开本机 PDF 或 HTML 源码'];
}

async function servePreview(res, root, url, action) {
    const route = url.searchParams.get('route');
    const id = url.searchParams.get('id');
    const reply = (status, value) => { res.writeHead(status); res.end(JSON.stringify(value)); };
    let detail = null;
    function unavailable(status, code, error) {
        return action === 'detail' && detail ? reply(200, { ...detail, pages: [], previewError: { code, message: error } })
            : reply(status, { code, error });
    }
    try {
        if (!validRoute(route) || !/^[a-f0-9]{12,32}$/.test(id || ''))
            return reply(400, { error: '任务号或线路无效' });
        const row = buildStatus(root, Date.now(), Infinity).tasks.find(task => task.route === route && task.id === id);
        if (!row) return reply(404, { error: '找不到本机任务记录' });
        const pdf = localArtifact(root, 'output', route, `${id}.pdf`);
        const html = localArtifact(root, 'output', route, `${id}.html`);
        const rawPage = url.searchParams.get('page');
        const format = url.searchParams.get('format');
        if (action === 'page' && (!/^(?:[1-9]|[1-9][0-9]|1[0-9]{2}|200)$/.test(rawPage || '') || !['webp', 'png'].includes(format)))
            return reply(400, { error: '页码或图片格式无效' });
        if (action === 'pdf' || action === 'html') {
            const file = action === 'pdf' ? pdf : html;
            if (!file) return reply(404, { error: '本机产物不存在' });
            // Open before sending headers so a local permission failure returns JSON instead of an empty PDF response.
            let handle;
            try { handle = await fs.promises.open(file, 'r'); }
            catch (error) {
                if (error.code === 'ENOENT') return reply(404, { code: 'artifact_missing', error: '本机产物不存在或已移动' });
                throw error;
            }
            try {
                res.writeHead(200, { 'Content-Type': action === 'pdf' ? 'application/pdf' : 'text/plain; charset=utf-8',
                    'Content-Disposition': `attachment; filename="${id}.${action === 'pdf' ? 'pdf' : 'html.txt'}"` });
                await streamPipeline(handle.createReadStream({ autoClose: false }), res);
            } finally { await handle.close(); }
            return;
        }
        detail = { row, html: !!html, pdf: !!pdf };
        if (!pdf) return action === 'detail' ? reply(200, { ...detail, pages: [] })
            : reply(404, { error: '尚无可预览的 PDF' });
        const script = localArtifact(root, 'page_images.py');
        if (!script) return unavailable(503, 'preview_component_missing', '逐页预览组件未部署');
        if (previewActive >= 3) return unavailable(503, 'preview_busy', '预览繁忙，请稍后重试');
        const version = url.searchParams.get('version') || '';
        if (version && !/^[a-f0-9]{64}$/.test(version)) return reply(400, { error: '页图版本无效' });
        const args = action === 'page' ? ['image', String(Number(rawPage) - 1), format, version] : ['info'];
        previewActive++;
        let stdout;
        try {
            stdout = await new Promise((resolve, reject) => childProcess.execFile(
                previewPython(root), ['-EB', script, pdf, ...args],
                { cwd: path.dirname(script), encoding: 'buffer', windowsHide: true, timeout: 30000, maxBuffer: 16 * 1024 * 1024 },
                (error, out, err) => error ? reject(Object.assign(error, { stderr: err?.toString('utf8') })) : resolve(out)));
        } finally { previewActive--; }
        if (action === 'detail') {
            const result = JSON.parse(stdout.toString('utf8'));
            return reply(200, { row, pdf: true, html: !!html, cached: result.cached, pages: result.pages,
                version: result.pdf });
        }
        res.writeHead(200, { 'Content-Type': format === 'png' ? 'image/png' : 'image/webp' });
        res.end(stdout);
    } catch (error) {
        if (res.headersSent || res.destroyed) return;
        const [status, code, message] = previewProblem(error);
        // Never expose Python stderr, paths, or environment variables to the browser or console.
        console.warn(`[task-center] ${route}/${id} ${action}: ${code}`);
        return unavailable(status, code, message);
    }
}

let previewActive = 0;

function handle(req, res, root) {
    const url = new URL(req.url || '/', 'http://127.0.0.1');
    const mark = url.pathname === '/api/task-center/mark-failed';
    const preview = /^\/api\/task-center\/(detail|page|pdf|html)$/.exec(url.pathname)?.[1];
    if (!mark && !preview && url.pathname !== '/api/task-center') return false;
    res.setHeader('Content-Type', 'application/json; charset=utf-8');
    res.setHeader('Cache-Control', 'no-store');
    const method = mark ? 'POST' : 'GET';
    if (req.method !== method) {
        res.writeHead(405, { Allow: method });
        res.end(JSON.stringify({ error: 'method_not_allowed' }));
        return true;
    }
    if (!isLoopback(req.socket?.remoteAddress)) {
        res.writeHead(403);
        res.end(JSON.stringify({ error: 'loopback_only' }));
        return true;
    }
    if (mark || preview) {
        const host = req.headers.host || '';
        if (!/^(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]+)?$/i.test(host)
            || (mark && (req.headers.origin !== `http://${host}` || req.headers['x-task-center-action'] !== 'mark-failed'))
            || (preview && ((req.headers.origin && req.headers.origin !== `http://${host}`)
                || ![undefined, 'same-origin', 'none'].includes(req.headers['sec-fetch-site'])))) {
            res.writeHead(403);
            res.end(JSON.stringify({ error: 'same_origin_required' }));
            return true;
        }
    }
    if (preview) {
        res.setHeader('X-Content-Type-Options', 'nosniff');
        res.setHeader('Cross-Origin-Resource-Policy', 'same-origin');
        void servePreview(res, root, url, preview);
        return true;
    }
    try {
        if (mark) {
            const row = buildStatus(root, Date.now(), Infinity).tasks.find(task =>
                task.route === url.searchParams.get('route') && task.id === url.searchParams.get('id'));
            if (!row || row.status === '已回传' || row.status === '处理中') {
                res.writeHead(409);
                res.end(JSON.stringify({ error: '任务当前无法标记失败，请刷新列表' }));
                return true;
            }
            markFailed(root, [row]);
        }
        const payload = JSON.stringify(buildStatus(root));
        res.writeHead(200);
        res.end(payload);
    } catch {
        res.writeHead(500);
        res.end(JSON.stringify({ error: 'status_unavailable' }));
    }
    return true;
}

module.exports = { buildStatus, handle, isLoopback, markFailed };
