(function (root, factory) {
    if (typeof module === 'object' && module.exports) module.exports = factory();
    else root.cloudNoteActions = factory();
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    'use strict';

    const validName = value => typeof value === 'string' && value.trim().length > 0 && value.trim().length <= 120;
    const validId = value => typeof value === 'string' && value.trim().length > 0 && value.length <= 160;

    function fileId(used = new Set(), cryptoApi = globalThis.crypto) {
        if (!cryptoApi?.getRandomValues) throw new Error('当前环境无法安全生成云笔记 ID，请通过本地 HTTP 页面打开。');
        const chars = '0123456789abcdefghijklmnopqrstuvwxyz';
        for (let attempt = 0; attempt < 12; attempt++) {
            const bytes = new Uint8Array(32);
            cryptoApi.getRandomValues(bytes);
            let value = 'h';
            for (const byte of bytes) value += chars[byte % chars.length];
            // 云笔记自定义 fileId 需要包含 g-z 字符；首位固定在该范围确保满足约束。
            const first = 1 + bytes[0] % 16;
            value = value.slice(0, 1) + chars[10 + first] + value.slice(2);
            if (/[g-z]/.test(value) && !used.has(value)) return value;
        }
        throw new Error('无法生成不冲突的云笔记 ID。');
    }

    function endpoint(base, action) {
        const origin = String(base || '').replace(/\/+$/, '');
        if (!/^https?:\/\//i.test(origin)) throw new Error('云笔记 API 地址无效。');
        const special = /zyapi\.loshop\.com\.cn/i.test(origin);
        return special ? `${origin}/special/${action}` : `${origin}/CloudNotes/api/Notes/${action}`;
    }

    async function post({ base, token, action, payload, encrypt, fetchImpl = globalThis.fetch }) {
        if (!token) throw new Error('登录状态已失效，请重新登录。');
        if (typeof encrypt !== 'function') throw new Error('云笔记加密模块尚未就绪。');
        if (typeof fetchImpl !== 'function') throw new Error('浏览器网络请求不可用。');
        const response = await fetchImpl(endpoint(base, action), {
            method: 'POST',
            headers: {
                Authorization: `Bearer ${token}`,
                'Content-Type': 'application/json; charset=UTF-8'
            },
            body: encrypt(JSON.stringify(payload))
        });
        const data = await response.json().catch(() => null);
        if (!response.ok || !data || !(data.code === 0 || data.code === '0')) {
            throw new Error(data?.msg || data?.error?.message || `云笔记未确认请求（HTTP ${response.status}）。`);
        }
        return data;
    }

    function createFolder(options) {
        const name = String(options.name || '').trim();
        const parentId = String(options.parentId ?? '0');
        if (!validName(name)) throw new Error('文件夹名称需为 1–120 个字符。');
        if (!validId(parentId)) throw new Error('目标目录 ID 无效。');
        const id = options.id || fileId(options.usedIds, options.cryptoApi);
        return post({ ...options, action: 'AddOrUpdate', payload: {
            fileId: id, fileName: name, parentId, type: 0, fileUrl: ''
        } }).then(() => id);
    }

    function placeholderNoteUrl({ notes, userId, id, date }) {
        if (!validId(id)) throw new Error('\u7B14\u8BB0 ID \u65E0\u6548\u3002');
        const owner = String(userId || '').trim();
        if (!owner) throw new Error('\u65E0\u6CD5\u8BC6\u522B\u5F53\u524D\u8D26\u53F7 ID\u3002');
        const stamp = String(date || localDateStamp());
        if (!/^\d{8}$/.test(stamp)) throw new Error('\u8D44\u6E90\u76EE\u5F55\u65E5\u671F\u65E0\u6548\u3002');
        const candidates = Array.isArray(notes) ? notes : [];
        const source = candidates.find(note => {
            const type = String(note?.type);
            const shared = note?.shared === true || note?.shared === 1 || note?.shared === '1';
            const recycled = note?.isRecycleBin === true || note?.isRecycleBin === 1 || note?.isRecycleBin === '1';
            const url = String(note?.fileUrl || '').trim();
            return ['1', '12'].includes(type) && !shared && !recycled
                && (url.startsWith('http://') || url.startsWith('https://'));
        });
        if (!source) throw new Error('\u65E0\u6CD5\u4ECE\u73B0\u6709\u79C1\u6709\u7B14\u8BB0\u8BC6\u522B\u4E91\u8D44\u6E90\u5730\u5740\u3002');
        let origin;
        try {
            const parsed = new URL(source.fileUrl);
            if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') throw new Error();
            origin = parsed.origin;
        } catch {
            throw new Error('\u73B0\u6709\u7B14\u8BB0\u7684\u4E91\u8D44\u6E90\u5730\u5740\u65E0\u6548\u3002');
        }
        return `${origin}/note_v2/res/${encodeURIComponent(owner)}/${stamp}/${id}/`;
    }

    function localDateStamp(date = new Date()) {
        return `${date.getFullYear()}${String(date.getMonth() + 1).padStart(2, '0')}${String(date.getDate()).padStart(2, '0')}`;
    }

    function createNote(options) {
        const name = String(options.name || '').trim();
        const parentId = String(options.parentId ?? '0');
        const fileUrl = String(options.fileUrl || '').trim();
        if (!validName(name)) throw new Error('\u7B14\u8BB0\u540D\u79F0\u9700\u4E3A 1\u2013120 \u4E2A\u5B57\u7B26\u3002');
        if (!validId(parentId)) throw new Error('\u76EE\u6807\u76EE\u5F55 ID \u65E0\u6548\u3002');
        try {
            const parsed = new URL(fileUrl);
            if (parsed.protocol !== 'http:' && parsed.protocol !== 'https:') throw new Error();
        } catch {
            throw new Error('\u65B0\u5EFA\u7B14\u8BB0\u9700\u8981\u6709\u6548\u7684\u4E91\u8D44\u6E90\u76EE\u5F55\u5730\u5740\u3002');
        }
        const id = options.id || fileId(options.usedIds, options.cryptoApi);
        return post({ ...options, action: 'AddOrUpdate', payload: {
            fileId: id, fileName: name, parentId, type: 12, fileUrl
        } }).then(() => id);
    }
    function moveToRecycleBin(options) {
        const ids = [...new Set((options.ids || []).map(String).filter(validId))];
        if (ids.length !== 1) throw new Error('首版仅支持将单条笔记移至回收站。');
        return post({ ...options, action: 'MoveToRecycleBin', payload: ids }).then(() => ids[0]);
    }

    return { endpoint, fileId, placeholderNoteUrl, createFolder, createNote, moveToRecycleBin };
});
