(() => {
    'use strict';
    const byId = id => document.getElementById(id);
    let refreshing = false;
    let lastData = null;
    const flagged = value => value === true || value === 1 || String(value || '').trim().toLowerCase() === 'true' || String(value || '').trim() === '1';

    async function refresh() {
        if (refreshing) return;
        refreshing = true;
        const message = byId('taskCenterMessage');
        try {
            const response = await fetch('/api/task-center', { cache: 'no-store' });
            const data = await response.json();
            if (!response.ok || data.error) throw new Error(data.error || `HTTP ${response.status}`);
            lastData = data;
            render(data);
            message.textContent = `\u6700\u8FD1\u5237\u65B0\uFF1A${new Date(data.updatedAt).toLocaleString()}`;
            message.className = 'small text-muted';
        } catch (error) {
            message.textContent = `\u8BFB\u53D6\u672C\u5730\u4EFB\u52A1\u72B6\u6001\u5931\u8D25\uFF1A${error.message}\u3002\u8BF7\u4F7F\u7528\u53D1\u5E03\u7248\u7684\u672C\u5730\u670D\u52A1\u6253\u5F00\u9875\u9762\uFF0C\u786E\u8BA4\u4EFB\u52A1\u76EE\u5F55\u5DF2\u90E8\u7F72\u3002`;
            message.className = 'small text-danger';
        } finally { refreshing = false; }
    }

    function render(data) {
        const counts = data.counts || {};
        for (const [id, key, label] of [
            ['tcTotal', 'total', '\u4EFB\u52A1'], ['tcActive', 'processing', '\u5904\u7406\u4E2D'],
            ['tcWaiting', 'waiting', '\u5F85\u91CD\u8BD5'], ['tcFailed', 'failed', '\u5931\u8D25'],
            ['tcSkipped', 'skipped', '\u5DF2\u8DF3\u8FC7'], ['tcUploaded', 'uploaded', '\u5DF2\u56DE\u4F20'], ['tcQueued', 'queued', '\u5F85\u5904\u7406']
        ]) {
            const el = byId(id);
            if (el) el.textContent = `${label} ${Number(counts[key] || 0)}`;
        }
        const filter = byId('taskCenterFilter')?.value || 'all';
        const rows = (data.tasks || []).filter(row => filter === 'all' || row.status === filter);
        const body = byId('taskCenterRows');
        body.replaceChildren();
        if (!rows.length) {
            const tr = document.createElement('tr');
            const td = document.createElement('td');
            td.colSpan = 8;
            td.className = 'text-center text-muted py-3';
            td.textContent = '\u5F53\u524D\u7B5B\u9009\u6761\u4EF6\u4E0B\u6CA1\u6709\u4EFB\u52A1\u8BB0\u5F55\u3002\u65B0\u4EFB\u52A1\u9700\u7B49\u6D41\u6C34\u7EBF\u626B\u63CF\u5E76\u5F00\u59CB\u5904\u7406\u540E\u624D\u4F1A\u51FA\u73B0\u3002';
            tr.append(td); body.append(tr); return;
        }
        for (const row of rows) {
            const tr = document.createElement('tr');
            const route = [row.routeName, row.client, row.model].filter(Boolean).join(' · ');
            const vals = [route, row.title, row.status, row.stage,
                row.updatedAt ? new Date(row.updatedAt).toLocaleString() : '\u2014',
                row.retryAt ? new Date(row.retryAt).toLocaleString() : '\u2014', row.error || '\u2014'];
            for (const value of vals) {
                const td = document.createElement('td');
                td.textContent = String(value ?? '');
                tr.append(td);
            }
            const actions = document.createElement('td');
            const detail = document.createElement('button');
            detail.type = 'button';
            detail.className = 'btn btn-sm btn-outline-primary text-nowrap me-1';
            detail.textContent = '详情';
            detail.addEventListener('click', () => showDetail(row));
            actions.append(detail);
            if (!row.manuallyFailed && !['已回传', '处理中'].includes(row.status)) {
                const button = document.createElement('button');
                button.type = 'button';
                button.className = 'btn btn-sm btn-outline-danger text-nowrap';
                button.textContent = '标记失败';
                button.addEventListener('click', () => markFailed(row, button));
                actions.append(button);
            }
            tr.append(actions);
            body.append(tr);
        }
    }

    async function showDetail(row) {
        const query = new URLSearchParams({ route: row.route, id: row.id });
        const url = (action, extra = {}) => `/api/task-center/${action}?${new URLSearchParams([...query, ...Object.entries(extra)])}`;
        const pane = window.pagePreview.open(row.title, [row.routeName, row.client, row.model, row.status, row.id].filter(Boolean).join(' · '));
        pane.button('复制任务号', () => pane.copy(row.id));
        pane.message([row.stage, row.error, row.retryAt && `下次重试：${new Date(row.retryAt).toLocaleString()}`].filter(Boolean).join(' · '));
        try {
            const response = await fetch(url('detail'), { cache: 'no-store', signal: pane.signal });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
            if (data.pdf) pane.link('本机 PDF', url('pdf'));
            if (data.html) pane.link('HTML 源码', url('html'));
            if (data.previewError) {
                const message = data.previewError.message;
                pane.show([], null, `页图暂不可用：${message}`);
                return;
            }
            pane.show(data.pages, (page, format) => url('page', { page, format, version: data.version }), data.pdf
                ? (data.cached ? '已留存的编码页图，与回传使用的字节一致' : '从本机 PDF 重建；不保证与历史上传字节相同')
                : data.html ? '已有 HTML，尚未生成 PDF 或页图' : '此任务没有本机 PDF 或 HTML');
        } catch (error) {
            if (!pane.signal.aborted) pane.show([], null, `读取预览失败：${error.message}`);
        }
    }

    async function markFailed(row, button) {
        if (!window.confirm(`将「${row.title}」标记失败并停止自动重试？`)) return;
        button.disabled = true;
        try {
            const query = new URLSearchParams({ route: row.route, id: row.id });
            const response = await fetch(`/api/task-center/mark-failed?${query}`, {
                method: 'POST', headers: { 'X-Task-Center-Action': 'mark-failed' }
            });
            const data = await response.json();
            if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
            lastData = data;
            render(data);
        } catch (error) {
            const message = byId('taskCenterMessage');
            message.textContent = `标记失败未成功：${error.message}`;
            message.className = 'small text-danger';
        } finally { button.disabled = false; }
    }

    async function requestCloudSnapshot() {
        const status = byId('taskCenterCloudMessage');
        const button = byId('taskCenterCloudButton');
        if (!localStorage.getItem('token')) {
            status.textContent = '\u8BF7\u5148\u5728 Toolbox \u767B\u5F55\uFF0C\u518D\u8BF7\u6C42\u4E91\u7AEF\u62A5\u544A\u3002';
            return;
        }
        button.disabled = true;
        try {
            const root = await window.fetchCloudNotesByParent('0');
            const folders = root.filter(note => String(note.type) === '0'
                && String(note.fileName || '').trim().toLocaleLowerCase() === '\u4EFB\u52A1\u4E2D\u5FC3'.toLocaleLowerCase()
                && !flagged(note.isRecycleBin) && !flagged(note.shared));
            if (folders.length !== 1) throw new Error(folders.length ? '\u6839\u76EE\u5F55\u6709\u540C\u540D\u4EFB\u52A1\u4E2D\u5FC3\u6587\u4EF6\u5939\uFF0C\u8BF7\u5148\u6574\u7406\u4E3A\u552F\u4E00\u6587\u4EF6\u5939\u3002' : '\u8BF7\u5148\u5728\u4E91\u7B14\u8BB0\u6839\u76EE\u5F55\u65B0\u5EFA\u300C\u4EFB\u52A1\u4E2D\u5FC3\u300D\u6587\u4EF6\u5939\u3002');
            const folder = folders[0];
            const id = window.cloudNoteActions.fileId(new Set(root.map(note => String(note.fileId || ''))));
            const fileUrl = window.cloudNoteActions.placeholderNoteUrl({
                notes: root,
                userId: localStorage.getItem('id'),
                id
            });
            await window.cloudNoteActions.createNote({ base: window.API_BASE_URL,
                token: localStorage.getItem('token'), name: '\u67E5\u770B\u72B6\u6001', parentId: String(folder.fileId),
                id, fileUrl, encrypt: window.aesEncrypt });
            const destination = await window.fetchCloudNotesByParent(String(folder.fileId));
            const created = destination.some(note => String(note.fileId || '') === id
                && String(note.fileName || '').trim() === '\u67E5\u770B\u72B6\u6001'
                && String(note.parentId || '') === String(folder.fileId)
                && !flagged(note.isRecycleBin) && !flagged(note.shared));
            if (!created) throw new Error('\u521B\u5EFA\u8BF7\u6C42\u5DF2\u53D1\u9001\uFF0C\u4F46\u4E91\u7AEF\u56DE\u8BFB\u6682\u672A\u786E\u8BA4\uFF1B\u8BF7\u5148\u5237\u65B0\uFF0C\u52FF\u91CD\u590D\u63D0\u4EA4\u3002');
            status.textContent = `\u5DF2\u63D0\u4EA4\u72B6\u6001\u67E5\u8BE2\uFF08${id.slice(0, 13)}\uFF09\u3002\u786E\u4FDD\u6DF7\u5408\u7248\u6B63\u5728\u76D1\u6D4B\u5E76\u542F\u7528\u4E91\u7AEF\u56DE\u4F20\uFF1B\u7A0D\u540E\u5237\u65B0\u4E91\u7B14\u8BB0\u3002`;
            status.className = 'small text-success';
        } catch (error) {
            status.textContent = `\u72B6\u6001\u8BF7\u6C42\u5931\u8D25\uFF1A${error.message}`;
            status.className = 'small text-danger';
        } finally {
            window.setTimeout(() => { button.disabled = false; }, 5000);
        }
    }

    window.taskCenter = { refresh, requestCloudSnapshot, get data() { return lastData; } };
    document.addEventListener('DOMContentLoaded', () => {
        byId('taskCenterFilter')?.addEventListener('change', () => lastData && render(lastData));
        if (location.hash === '#TaskCenter') refresh();
        window.setInterval(() => {
            const pane = byId('TaskCenter');
            if (pane?.classList.contains('active') && pane.classList.contains('show')) refresh();
        }, 10000);
    });
})();
