'use strict';
const assert = require('node:assert/strict');
const { test } = require('node:test');
const core = require('./exam-submit-core.js');

test('single choice uses radio controls and preserves the saved answer', () => {
    const parts = core.getParts({ qstFlows: [{ uuid: 'q1', qstType: 0, options: ['A', 'B', 'C'] }],
        answerList: [{ uuid: 'q1', examAnswers: ['B'] }] });
    assert.equal(parts[0].mode, 'radio');
    assert.deepEqual(parts[0].selected, ['B']);
});

test('multiple choice remains editable when platform returns null for a blank answer', () => {
    const parts = core.getParts({ qstFlows: [{ uuid: 'q2', qstType: 2, options: ['A', 'B', 'C'] }],
        answerList: [{ uuid: 'q2', examAnswers: null }] });
    assert.equal(parts[0].mode, 'checkbox');
    assert.deepEqual(parts[0].selected, []);
});

test('choice labels support Chinese prefixes and Chinese option punctuation', () => {
    const parts = core.getParts({ qstFlows: [{ uuid: 'q-cn', qstType: 0,
        options: ['\u7532\u3001\u9009\u9879\u7532', '\u4e59\uff09\u9009\u9879\u4e59'] }],
        answerList: [{ uuid: 'q-cn', examAnswers: ['\u4e59'] }] });
    assert.equal(parts[0].mode, 'radio');
    assert.deepEqual(parts[0].selected, ['\u4e59']);
});

test('choice options support object DTOs and saved values matching option IDs', () => {
    const parts = core.getParts({ qstFlows: [{ uuid: 3, type: 2, optionList: [
        { id: 'opt-a', content: 'A. 选项甲' }, { id: 'opt-b', content: 'B. 选项乙' }
    ] }], answerList: [{ uuid: '3', examAnswers: ['opt-b'] }] });
    assert.equal(parts[0].mode, 'checkbox');
    assert.equal(parts[0].options[1].display, 'B. 选项乙');
    assert.deepEqual(parts[0].selected, ['opt-b']);
});

test('object options reuse server answer coding when it matches a display alias', () => {
    const parts = core.getParts({ qstFlows: [{ uuid: 'q4', type: 1, options: [
        { value: 'choice-a', label: 'A. 甲' }, { value: 'choice-b', label: 'B. 乙' }
    ] }], answerList: [{ uuid: 'q4', examAnswers: ['B'] }] });
    assert.equal(parts[0].mode, 'radio');
    assert.deepEqual(parts[0].selected, ['B']);
});

test('recursively visits grouped questions and preserves unmapped handwritten answers', () => {
    const parts = core.getParts({ qstFlows: [{ subQuestions: [
        { uuid: 'single', qstType: 0, options: ['A', 'B'] },
        { uuid: 'text', qstType: 9 }
    ] }], answerList: [{ uuid: 'text', examAnswers: ['手写答案'] }] });
    assert.equal(parts.length, 2);
    assert.equal(parts[0].mode, 'radio');
    assert.equal(parts[1].mode, '');
    assert.deepEqual(parts[1].selected, ['手写答案']);
});

test('rejects ambiguous or malformed options without inventing a wire answer', () => {
    assert.throws(() => core.getParts({ qstFlows: [{ uuid: 'q', qstType: 0, options: ['A', 'A'] }] }), /作答数据不完整/);
    assert.throws(() => core.getParts({ qstFlows: [{ uuid: 'q', qstType: 2, options: ['A', 'B'] }],
        answerList: [{ uuid: 'q', examAnswers: { answer: 'A' } }] }), /作答数据不完整/);
});

test('single and multiple choices produce the expected manual-submit payloads', () => {
    const single = core.getParts({ qstFlows: [{ uuid: 'single', qstType: 0, options: ['A', 'B'] }], answerList: [] })[0];
    single.selected = ['B'];
    const one = core.payload({ id: 31, serverDraft: '', parts: [single] });
    assert.deepEqual(one.answers, [{ uuid: 'single', answers: ['B'] }]);
    assert.equal(core.changed({ parts: [single] }), true);

    const multiple = core.getParts({ qstFlows: [{ uuid: 'multi', qstType: 2, options: ['A', 'B', 'C'] }],
        answerList: [{ uuid: 'multi', examAnswers: [] }] })[0];
    multiple.selected = ['A', 'C'];
    const many = core.payload({ id: 32, serverDraft: '', parts: [multiple] });
    assert.deepEqual(many.answers, [{ uuid: 'multi', answers: ['A', 'C'] }]);
});

test('payload preserves existing handwritten answers alongside editable choices', () => {
    const parts = core.getParts({ qstFlows: [{ subQuestions: [
        { uuid: 'choice', qstType: 0, options: ['A', 'B'] }, { uuid: 'written', qstType: 9 }
    ] }], answerList: [{ uuid: 'written', examAnswers: ['手写作答'] }] });
    parts[0].selected = ['A'];
    const result = core.payload({ id: 33, serverDraft: 'draft', parts });
    assert.deepEqual(result.answers, [
        { uuid: 'choice', answers: ['A'] }, { uuid: 'written', answers: ['手写作答'] }
    ]);
});
