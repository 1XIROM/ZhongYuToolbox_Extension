'use strict';
const fs = require('node:fs');
const crypto = require('node:crypto');
const path = require('node:path');

const ROUTES = new Set(['codex', 'deepseek', 'workbuddy', 'screenshot', 'task-center']);
const STAGES = {
    discover: '发现笔记', model: '生成答案', workbuddy_dispatch: '发送给 WorkBuddy',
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
        if (!ROUTES.has(route) || !/^[a-f0-9]{12,32}$/i.test(id)) continue;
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
            if (!entry || typeof entry !== 'object' || !ROUTES.has(entry.route)) continue;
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
                id, route: entry.route, title: String(entry.title || id).replace(/[\r\n\u0000-\u001f]/g, ' ').slice(0, 100),
                uploaded: entry.uploaded === true || imageUploaded, timedOut: entry.timed_out, created: Number(entry.created) || 0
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
    for (const route of ROUTES) {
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
        task.routeName = ROUTE_NAMES[task.route];
        delete task.uploaded;
        delete task.created;
        delete task.timedOut;
    }
    return { updatedAt: new Date(now).toISOString(), counts, tasks };
}

function isLoopback(address) {
    return address === '127.0.0.1' || address === '::1' || address === '::ffff:127.0.0.1';
}

function handle(req, res, root) {
    const url = new URL(req.url || '/', 'http://127.0.0.1');
    const mark = url.pathname === '/api/task-center/mark-failed';
    if (!mark && url.pathname !== '/api/task-center') return false;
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
    if (mark) {
        const host = req.headers.host || '';
        if (!/^(?:localhost|127\.0\.0\.1|\[::1\])(?::[0-9]+)?$/i.test(host)
            || req.headers.origin !== `http://${host}` || req.headers['x-task-center-action'] !== 'mark-failed') {
            res.writeHead(403);
            res.end(JSON.stringify({ error: 'same_origin_required' }));
            return true;
        }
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
