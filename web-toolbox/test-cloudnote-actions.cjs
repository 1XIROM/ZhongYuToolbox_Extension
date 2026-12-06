'use strict';
const assert = require('node:assert/strict');
const { test } = require('node:test');
const api = require('./cloudnote-actions.js');

function options(overrides = {}) {
    const calls = [];
    return {
        calls,
        args: {
            base: 'http://school.example', token: 'test-token', encrypt: text => `cipher:${text}`,
            id: 'h' + 'g'.repeat(32), fetchImpl: async (url, init) => {
                calls.push({ url, init, payload: init.body.slice('cipher:'.length) });
                return { ok: true, status: 200, json: async () => ({ code: 0 }) };
            }, ...overrides
        }
    };
}

test('createFolder sends encrypted folder payload with target parent', async () => {
    const { args, calls } = options();
    const id = await api.createFolder({ ...args, name: '  任务中心 ', parentId: 'parent-1' });
    assert.equal(id, args.id);
    assert.equal(calls[0].url, 'http://school.example/CloudNotes/api/Notes/AddOrUpdate');
    assert.deepEqual(JSON.parse(calls[0].payload), {
        fileId: args.id, fileName: '任务中心', parentId: 'parent-1', type: 0, fileUrl: ''
    });
});

test('placeholder note URL uses a private resource origin and a unique account path', () => {
    const result = api.placeholderNoteUrl({
        notes: [
            { type: 12, shared: true, fileUrl: 'https://ignored.example/shared/' },
            { type: 0, fileUrl: 'https://ignored.example/folder/' },
            { type: 12, fileUrl: 'https://cloud.example/note_v2/res/old/signed/path/?signature=hidden' }
        ],
        userId: 'user 7', id: 'h' + 'g'.repeat(32), date: '20261205'
    });
    assert.equal(result, `https://cloud.example/note_v2/res/user%207/20261205/${'h' + 'g'.repeat(32)}/`);
    assert.equal(result.includes('signature'), false);
});

test('createNote sends a native note with its valid placeholder resource directory', async () => {
    const { args, calls } = options();
    const fileUrl = 'https://cloud.example/note_v2/res/user/20261205/' + args.id + '/';
    await api.createNote({ ...args, name: '\u67E5\u770B\u72B6\u6001', parentId: 'folder', fileUrl });
    const payload = JSON.parse(calls[0].payload);
    assert.equal(payload.type, 12);
    assert.equal(payload.fileName, '\u67E5\u770B\u72B6\u6001');
    assert.equal(payload.fileUrl, fileUrl);
});
test('moveToRecycleBin sends only the selected single note ID', async () => {
    const { args, calls } = options();
    assert.equal(await api.moveToRecycleBin({ ...args, ids: ['note-1', 'note-1'] }), 'note-1');
    assert.equal(calls[0].url, 'http://school.example/CloudNotes/api/Notes/MoveToRecycleBin');
    assert.deepEqual(JSON.parse(calls[0].payload), ['note-1']);
});

test('mutations fail closed on API error, invalid IDs, empty names, and multiple recycle targets', async () => {
    assert.throws(() => api.createFolder({ name: ' ', parentId: '0', id: 'h' + 'g'.repeat(32) }), /名称/);
    assert.throws(() => api.moveToRecycleBin({ ids: ['a', 'b'] }), /单条/);
    assert.throws(() => api.createNote({ name: '\u67E5\u770B\u72B6\u6001', parentId: '0', id: 'x', fileUrl: '' }), /\u4E91\u8D44\u6E90/);
    await assert.rejects(api.createNote({ name: '查看状态', parentId: '0', id: 'x', fileUrl: 'https://cloud.example/test/', base: 'http://school.example', token: 't', encrypt: x => x,
        fetchImpl: async () => ({ ok: false, status: 500, json: async () => ({ code: 500 }) }) }), /未确认/);
});

test('school relay routes mutations through the relay path', () => {
    assert.equal(api.endpoint('https://zyapi.loshop.com.cn', 'AddOrUpdate'), 'https://zyapi.loshop.com.cn/special/AddOrUpdate');
});
