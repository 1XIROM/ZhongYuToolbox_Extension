'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const { test } = require('node:test');
const api = require('./task-center-api.js');

function temp() { return fs.mkdtempSync(path.join(os.tmpdir(), 'mix-status-')); }
function write(root, file, value) {
    const target = path.join(root, file);
    fs.mkdirSync(path.dirname(target), { recursive: true });
    fs.writeFileSync(target, typeof value === 'string' ? value : JSON.stringify(value), 'utf8');
}

test('status merges ledgers and event logs, exposes only sanitized summary fields', () => {
    const root = temp();
    try {
        const account = 'a'.repeat(64);
        write(root, `state/${account}.json`, '\uFEFF' + JSON.stringify({
            srcA: { route: 'codex', task_id: 'a'.repeat(20), title: '4.1 \u5b89\u5168\u6807\u9898', uploaded: false, api_key: 'never expose' },
            srcB: { route: 'deepseek', task_id: 'b'.repeat(20), title: '5 \u9898\u76ee', uploaded: true }
        }));
        write(root, `logs/codex/${'a'.repeat(20)}.jsonl`, [
            { time: '2026-12-05T01:00:00Z', stage: 'task', event: 'start' },
            { time: '2026-12-05T01:00:03Z', stage: 'html_render', event: 'start' }
        ].map(row => JSON.stringify(row)).join('\n'));
        write(root, `logs/deepseek/${'b'.repeat(20)}.jsonl`, JSON.stringify({ time: '2026-12-05T01:01:00Z', stage: 'task', ok: true }));
        const result = api.buildStatus(root, Date.parse('2026-12-05T01:02:00Z'));
        assert.equal(result.counts.processing, 1);
        assert.equal(result.counts.uploaded, 1);
        const task = result.tasks.find(item => item.id === 'a'.repeat(20));
        assert.equal(task.title, '4.1 \u5b89\u5168\u6807\u9898');
        assert.equal(task.status, '\u5904\u7406\u4e2d');
        assert.equal(task.stage, '\u6e32\u67d3 HTML');
        assert.equal(JSON.stringify(result).includes('never expose'), false);
        assert.equal(JSON.stringify(result).includes('srcA'), false);
    } finally { fs.rmSync(root, { recursive: true, force: true }); }
});

test('status preserves the full WorkBuddy result title', () => {
    const root = temp();
    const title = '04.1 答·' + '解题概述'.repeat(30);
    try {
        write(root, `state/${'a'.repeat(64)}.json`, {
            src: { route: 'workbuddy', task_id: 'a'.repeat(20), title, uploaded: true }
        });
        assert.equal(api.buildStatus(root).tasks[0].title, title);
    } finally { fs.rmSync(root, { recursive: true, force: true }); }
});

test('status recognizes a retry deadline and ignores unrelated or credential files', () => {
    const root = temp();
    try {
        write(root, `state/${'f'.repeat(64)}-workbuddy.json`, { src: { route: 'codex', task_id: 'c'.repeat(20), uploaded: false } });
        write(root, `logs/codex/${'c'.repeat(20)}.jsonl`, JSON.stringify({ stage: 'attempt', ok: false, error: 'CloudError', retry_at: 1890000000 }));
        const result = api.buildStatus(root, Date.parse('2026-12-05T00:00:00Z'));
        assert.equal(result.tasks.length, 1);
        assert.equal(result.tasks[0].status, '等待重试');
    } finally { fs.rmSync(root, { recursive: true, force: true }); }
});

test('HTTP handler is loopback-only and GET-only', () => {
    const root = temp();
    function invoke(method, address) {
        const headers = {};
        let status, body;
        const res = { setHeader(k, v) { headers[k] = v; }, writeHead(v, more) { status = v; Object.assign(headers, more || {}); }, end(v) { body = v; } };
        const handled = api.handle({ url: '/api/task-center', method, socket: { remoteAddress: address } }, res, root);
        return { handled, status, body, headers };
    }
    try {
        assert.equal(invoke('GET', '127.0.0.1').status, 200);
        assert.equal(invoke('GET', '192.168.1.4').status, 403);
        assert.equal(invoke('POST', '127.0.0.1').status, 405);
        assert.equal(invoke('GET', '127.0.0.1').headers['Cache-Control'], 'no-store');
    } finally { fs.rmSync(root, { recursive: true, force: true }); }
});


test('a fresh attempt clears stale retries and includes image/capture stages', () => {
    const root = temp();
    try {
        const account = 'd'.repeat(64);
        write(root, `state/${account}.json`, {
            codexTask: { route: 'codex', task_id: 'd'.repeat(20), title: 'Codex image debug' },
            shotTask: { route: 'screenshot', task_id: 'e'.repeat(20), title: 'Screenshot task' },
            retryTask: { route: 'deepseek', task_id: 'f'.repeat(20), title: 'Retry task' }
        });
        write(root, `logs/codex-image/${'d'.repeat(20)}.jsonl`, JSON.stringify({
            time: '2026-12-05T01:02:00Z', stage: 'image_generation', event: 'start'
        }));
        write(root, `logs/capture/${'e'.repeat(20)}.jsonl`, [
            { time: '2026-12-05T01:00:00Z', stage: 'task', event: 'start' },
            { time: '2026-12-05T01:00:01Z', stage: 'capture', event: 'start' }
        ].map(row => JSON.stringify(row)).join('\n'));
        write(root, `logs/screenshot/${'e'.repeat(20)}.jsonl`, [
            { time: '2026-12-05T01:00:02Z', stage: 'task', event: 'start' },
            { time: '2026-12-05T01:00:03Z', stage: 'cloud_upload', event: 'start' }
        ].map(row => JSON.stringify(row)).join('\n'));
        write(root, `logs/deepseek/${'f'.repeat(20)}.jsonl`, [
            { stage: 'task', event: 'start' },
            { stage: 'model', event: 'start' },
            { stage: 'model', ok: false, error: 'temporary', retry_at: 1890000000 },
            { stage: 'task', event: 'start' },
            { stage: 'html_render', event: 'start' }
        ].map(row => JSON.stringify(row)).join('\n'));
        const result = api.buildStatus(root, Date.parse('2026-12-05T01:03:00Z'));
        const image = result.tasks.find(item => item.id === 'd'.repeat(20));
        const screenshot = result.tasks.find(item => item.id === 'e'.repeat(20));
        const retry = result.tasks.find(item => item.id === 'f'.repeat(20));
        assert.equal(image.stage, 'image_generation');
        assert.equal(image.status, '\u5904\u7406\u4e2d');
        assert.equal(screenshot.stage, '\u4e0a\u4f20\u4e91\u7b14\u8bb0');
        assert.equal(screenshot.status, '\u5904\u7406\u4e2d');
        assert.equal(retry.stage, '\u6e32\u67d3 HTML');
        assert.equal(retry.status, '\u5904\u7406\u4e2d');
    } finally { fs.rmSync(root, { recursive: true, force: true }); }
});


test('image versions and timeouts use the task ledger without duplicate rows', () => {
    const root = temp();
    const imageId = '1'.repeat(20);
    const assetId = '2'.repeat(32);
    const timeoutId = '3'.repeat(20);
    try {
        write(root, `state/${'a'.repeat(64)}.json`, {
            image: { route: 'codex', task_id: imageId, image_version: 'new', image_results: {
                old: { uploaded: false }, new: { answer: 'h' + assetId, uploaded: true }
            } },
            timeout: { route: 'deepseek', task_id: timeoutId, timed_out: { stage: 'html_render' } }
        });
        write(root, `logs/codex-image/${assetId.slice(0, 16)}.jsonl`, JSON.stringify({ stage: 'task', ok: false }));
        write(root, `logs/deepseek/${timeoutId}.jsonl`, JSON.stringify({ stage: 'task', ok: false, retry_at: 1900000000 }));
        const result = api.buildStatus(root, Date.parse('2026-12-07T10:00:00Z'));
        assert.equal(result.tasks.length, 2);
        assert.equal(result.tasks.find(row => row.id === imageId).status, '\u5df2\u56de\u4f20');
        const skipped = result.tasks.find(row => row.id === timeoutId);
        assert.equal(skipped.status, '\u5df2\u8df3\u8fc7\uff08\u8d85\u65f6\uff09');
        assert.equal(skipped.retryAt, null);
        assert.equal(result.counts.skipped, 1);
    } finally { fs.rmSync(root, { recursive: true, force: true }); }
});

test('B06 a legacy task success event does not erase a scheduled retry', () => {
    const root = temp();
    try {
        const id = 'e'.repeat(20);
        write(root, `state/${'e'.repeat(64)}.json`, {source:{route:'codex',task_id:id}});
        write(root, `logs/codex/${id}.jsonl`, [
            {stage:'task',event:'start'},
            {stage:'download',ok:false,error:'CloudError'},
            {stage:'attempt',ok:false,error:'CloudError',retry_at:1890000000},
            {stage:'task',ok:true},
        ].map(row => JSON.stringify(row)).join('\n'));
        const {tasks} = api.buildStatus(root, Date.parse('2026-12-05T00:00:00Z'));
        assert.equal(tasks[0].status, '等待重试');
        assert.equal(tasks[0].error, 'CloudError');
        assert.equal(Date.parse(tasks[0].retryAt), 1890000000000);
    } finally { fs.rmSync(root, { recursive:true, force:true }); }
});


test('an orphaned WorkBuddy receipt stops showing as active once its deadline has passed', () => {
    const root = temp();
    const started = Date.parse('2026-12-15T09:46:54.517Z');
    const account = 'a'.repeat(64);
    const ids = { legacy: '1'.repeat(20), custom: '2'.repeat(20), managed: '3'.repeat(20), received: '4'.repeat(20) };
    try {
        write(root, `state/${account}.json`, { source: { route: 'workbuddy', task_id: ids.managed } });
        for (const [kind, id] of Object.entries(ids)) {
            const events = [
                { time: new Date(started).toISOString(), stage: 'task', event: 'start' },
                { time: new Date(started).toISOString(), stage: 'workbuddy_receipt', event: 'start',
                    ...(kind === 'custom' ? { deadline_at: (started + 10_000) / 1000 } : {}) },
                { time: new Date(started).toISOString(), stage: 'task', ok: true }
            ];
            if (kind === 'received') events.push({ stage: 'workbuddy_receipt', ok: true });
            write(root, `logs/workbuddy/${id}.jsonl`, events.map(row => JSON.stringify(row)).join('\n'));
        }
        const row = (kind, elapsed) => api.buildStatus(root, started + elapsed).tasks.find(item => item.id === ids[kind]);
        assert.equal(row('legacy', 25 * 60_000 - 1).status, '\u5904\u7406\u4e2d');
        assert.equal(row('legacy', 25 * 60_000).error, 'TaskTimeout');
        assert.equal(row('legacy', 25 * 60_000).status, '\u5df2\u8df3\u8fc7\uff08\u8d85\u65f6\uff09');
        assert.equal(row('custom', 10_000).error, 'TaskTimeout');
        assert.equal(row('custom', 10_000).stage, '等待 WorkBuddy 草稿');
        assert.equal(row('managed', 25 * 60_000).status, '\u5904\u7406\u4e2d');
        assert.equal(row('received', 25 * 60_000).error, '');
    } finally { fs.rmSync(root, { recursive: true, force: true }); }
});


test('page preview failure keeps the PDF and HTML links and only exposes a safe diagnostic', async (t) => {
    const http = require('node:http');
    const child = require('node:child_process');
    const root = temp();
    const id = 'a'.repeat(20);
    write(root, `state/${'1'.repeat(64)}.json`, { task: { route: 'codex', task_id: id } });
    write(root, `output/codex/${id}.pdf`, '%PDF fixture');
    write(root, `output/codex/${id}.html`, '<p>fixture</p>');
    write(root, 'page_images.py', 'fixture preview component');
    const stub = t.mock.method(child, 'execFile', (exe, args, options, done) => {
        assert.equal(options.cwd, fs.realpathSync(root));
        done(Object.assign(new Error('private command line'), { code: 1 }), Buffer.alloc(0),
            Buffer.from("private system path\nModuleNotFoundError: No module named 'pymupdf'"));
    });
    const server = http.createServer((req, res) => api.handle(req, res, root));
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    const request = (action, params = '') => new Promise((resolve, reject) => {
        http.get(`http://127.0.0.1:${server.address().port}/api/task-center/${action}?route=codex&id=${id}${params}`, res => {
            let text = '';
            res.setEncoding('utf8');
            res.on('data', chunk => text += chunk);
            res.on('end', () => resolve([res.statusCode, text]));
            res.on('error', reject);
        }).on('error', reject);
    });
    try {
        const [status, text] = await request('detail');
        const detail = JSON.parse(text);
        assert.equal(status, 200);
        assert.deepEqual(detail.pages, []);
        assert.equal(detail.pdf, true);
        assert.equal(detail.html, true);
        assert.equal(detail.previewError.code, 'preview_dependencies_missing');
        assert.doesNotMatch(text, /private (?:command|system)/);
        assert.deepEqual(await request('pdf'), [200, '%PDF fixture']);
        assert.deepEqual(await request('html'), [200, '<p>fixture</p>']);
        stub.mock.mockImplementation((exe, args, options, done) => {
            done(Object.assign(new Error('private path'), { code: 2 }), Buffer.alloc(0), Buffer.from('PREVIEW_PDF_CHANGED\n'));
        });
        const [pageStatus, page] = await request('page', '&page=1&format=png');
        assert.equal(pageStatus, 409);
        assert.equal(JSON.parse(page).code, 'preview_pdf_changed');
    } finally {
        await new Promise(resolve => server.close(resolve));
        const pathChecked = fs.realpathSync(root);
        if (path.basename(pathChecked).startsWith('mix-status-') && path.dirname(pathChecked) === fs.realpathSync(os.tmpdir())) {
            fs.rmSync(pathChecked, { recursive: true, force: true });
        }
    }
});


test('configured routes are shown, previewable and markable without exposing credentials', async (t) => {
    const http = require('node:http');
    const root = temp();
    const route = 'model-special';
    const id = '9'.repeat(20);
    const account = 'a'.repeat(64);
    t.after(() => {
        const checked = fs.realpathSync(root);
        if (path.basename(checked).startsWith('mix-status-') && path.dirname(checked) === fs.realpathSync(os.tmpdir())) {
            fs.rmSync(checked, { recursive: true, force: true });
        }
    });
    write(root, `state/${account}.json`, { task: { route, task_id: id, route_name: '????',
        route_model: 'fixture-model', route_client: 'deepseek', api_key: 'private fixture key' } });
    write(root, `output/${route}/${id}.html`, '<p>custom route fixture</p>');
    write(root, `logs/${route}/${id}.jsonl`, JSON.stringify({ stage: 'task', ok: false, error: 'CloudError' }));
    const server = http.createServer((req, res) => api.handle(req, res, root));
    await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
    try {
        const base = `http://127.0.0.1:${server.address().port}/api/task-center`;
        const response = await fetch(base);
        const body = await response.text();
        assert.doesNotMatch(body, /api_key|private fixture key/);
        const row = JSON.parse(body).tasks[0];
        assert.deepEqual([row.routeName, row.client, row.model], ['????', 'DeepSeek Harness', 'fixture-model']);
        const query = new URLSearchParams({ route, id });
        const detail = await fetch(`${base}/detail?${query}`);
        assert.equal(detail.status, 200);
        assert.equal((await detail.json()).html, true);
        const html = await fetch(`${base}/html?${query}`);
        assert.equal(await html.text(), '<p>custom route fixture</p>');
        const invalid = await fetch(`${base}/detail?${new URLSearchParams({route: 'model-../codex', id})}`);
        assert.equal(invalid.status, 400);
        const marked = await fetch(`${base}/mark-failed?${query}`, {method: 'POST',
            headers: {'X-Task-Center-Action': 'mark-failed', origin: new URL(base).origin}});
        assert.equal(marked.status, 200);
        assert.equal((await marked.json()).tasks[0].manuallyFailed, true);
    } finally { await new Promise(resolve => server.close(resolve)); }
});
