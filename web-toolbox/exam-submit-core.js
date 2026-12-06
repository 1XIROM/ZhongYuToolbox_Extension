(function (root, factory) {
    if (typeof module === 'object' && module.exports) module.exports = factory();
    else root.examSubmitCore = factory();
})(typeof globalThis !== 'undefined' ? globalThis : this, function () {
    'use strict';
    const isCode = (value, code) => value === code || value === String(code);
    const fail = () => { throw new Error('测评作答数据不完整，无法安全识别题目选项。请在官方「新测评」客户端打开。'); };
    const str = value => typeof value === 'string' || typeof value === 'number' ? String(value).trim() : '';

    function choiceMode(flow) {
        const widget = String(flow.qstType ?? '').trim().toLowerCase();
        if (['radio', 'single', 'singlechoice', 'single_choice'].includes(widget)) return 'radio';
        if (['checkbox', 'multiple', 'multichoice', 'multiplechoice', 'multiple_choice'].includes(widget)) return 'checkbox';
        if (isCode(flow.qstType, 2)) return 'checkbox';
        if (isCode(flow.qstType, 0)) return 'radio';
        if (flow.qstType == null || isCode(flow.qstType, 1) || isCode(flow.qstType, 3)) {
            const kind = String(flow.type ?? '').trim().toLowerCase();
            if (['checkbox', 'multiple', 'multichoice', 'multiplechoice', 'multiple_choice'].includes(kind)
                || isCode(flow.type, 2)) return 'checkbox';
            if (['radio', 'single', 'singlechoice', 'single_choice'].includes(kind)
                || isCode(flow.type, 1) || isCode(flow.type, 3)) return 'radio';
        }
        return '';
    }

    function answersOf(value) {
        if (value == null || value === '') return [];
        if (Array.isArray(value)) {
            if (value.some(item => item == null || !['string', 'number'].includes(typeof item))) fail();
            return value.map(str).filter(Boolean);
        }
        if (typeof value === 'string') {
            const text = value.trim();
            if (!text) return [];
            if (text.startsWith('[')) {
                try { return answersOf(JSON.parse(text)); } catch { fail(); }
            }
            return [text];
        }
        fail();
    }

    function optionSource(flow) {
        for (const key of ['options', 'optionList', 'answerOptions', 'qstOptions']) {
            let value = flow[key];
            if (typeof value === 'string' && value.trim().startsWith('[')) {
                try { value = JSON.parse(value); } catch { continue; }
            }
            if (Array.isArray(value)) return value;
        }
        return [];
    }

    function optionParts(flow, existing, draftValues) {
        const rawOptions = optionSource(flow);
        const rows = [];
        const valueKeys = ['value', 'answer', 'answerValue', 'optionValue', 'code', 'key', 'optionId', 'id', 'uuid'];
        for (const raw of rawOptions) {
            let display = '';
            const candidates = {};
            if (typeof raw === 'string' || typeof raw === 'number') {
                display = str(raw);
                if (display) {
                    candidates.raw = display;
                    const prefix = display.match(/^\s*([A-Za-z\u4e00-\u9fff])\s*[.\u3001)\uff09:\uff1a-]\s*/);
                    if (prefix) candidates.letter = prefix[1].toUpperCase();
                }
            } else if (raw && typeof raw === 'object' && !Array.isArray(raw)) {
                for (const key of valueKeys) {
                    const value = str(raw[key]);
                    if (value && !Object.values(candidates).includes(value)) candidates[key] = value;
                }
                const textKeys = ['content', 'text', 'label', 'name', 'title', 'optionText', 'value'];
                for (const key of textKeys) {
                    const value = str(raw[key]);
                    if (value) { display = value; break; }
                }
                if (display && !Object.values(candidates).includes(display)) candidates.display = display;
                const prefix = display.match(/^\s*([A-Za-z\u4e00-\u9fff])\s*[.\u3001)\uff09:\uff1a-]\s*/);
                if (prefix) candidates.letter = prefix[1].toUpperCase();
            }
            if (!display || !Object.keys(candidates).length) continue;
            rows.push({ display, candidates });
        }
        // When existing answers reveal the platform wire format, reuse that field for every option.
        // Otherwise prefer explicit option identifiers, then recognized labels or display text.
        let wireKey = '';
        for (const answer of [...existing, ...draftValues]) {
            const match = rows.find(row => Object.values(row.candidates).includes(answer));
            if (match) {
                wireKey = Object.keys(match.candidates).find(key => match.candidates[key] === answer) || '';
                if (wireKey) break;
            }
        }
        for (const row of rows) {
            row.value = (wireKey && row.candidates[wireKey]) || row.candidates.value || row.candidates.answer
                || row.candidates.answerValue || row.candidates.optionValue || row.candidates.code
                || row.candidates.key || row.candidates.optionId || row.candidates.id || row.candidates.uuid
                || row.candidates.letter || row.candidates.raw || row.candidates.display;
            row.aliases = Object.values(row.candidates);
        }
        if (rows.some(row => !row.value) || new Set(rows.map(row => row.value)).size !== rows.length) fail();
        return rows;
    }

    function changed(question) {
        return question.parts.some(part => part.mode && (part.saved.length !== part.selected.length
            || part.saved.some((value, index) => value !== part.selected[index])));
    }

    function payload(question) {
        return { questionId: question.id, draft: question.serverDraft,
            answers: question.parts.map(part => ({ uuid: part.uuid, answers: part.selected.slice() })) };
    }

    function getParts(detail, draft = new Map()) {
        if (!detail || typeof detail !== 'object') fail();
        const answerList = Array.isArray(detail.answerList) ? detail.answerList : [];
        const serverAnswers = new Map();
        for (const item of answerList) {
            if (!item || item.uuid == null) continue;
            const uuid = str(item.uuid);
            if (!uuid) continue;
            if (serverAnswers.has(uuid)) fail();
            serverAnswers.set(uuid, answersOf(item.examAnswers));
        }
        const parts = new Map();
        function visit(flow) {
            if (!flow || typeof flow !== 'object') fail();
            if (Array.isArray(flow.subQuestions) && flow.subQuestions.length) {
                flow.subQuestions.forEach(visit);
                return;
            }
            if (flow.uuid == null || !str(flow.uuid)) fail();
            const uuid = str(flow.uuid);
            if (parts.has(uuid)) fail();
            const existing = serverAnswers.get(uuid) || [];
            const mode = choiceMode(flow);
            const draftValues = Array.isArray(draft.get(uuid)) ? draft.get(uuid).map(str) : [];
            const options = optionParts(flow, existing, draftValues);
            const valid = Boolean(mode) && options.length >= 2
                && existing.every(answer => options.some(option => option.aliases.includes(answer) || option.value === answer))
                && (mode !== 'radio' || existing.length <= 1);
            const selectedValues = valid ? options.filter(option => existing.includes(option.value)
                || option.aliases.some(alias => existing.includes(alias))).map(option => option.value) : existing;
            const draftMapped = valid ? options.filter(option => draftValues.some(value => option.aliases.includes(value)
                || option.value === value)).map(option => option.value) : [];
            const selected = valid && draft.has(uuid) ? draftMapped : selectedValues;
            parts.set(uuid, { uuid, options: valid ? options : [], mode: valid ? mode : '',
                unavailable: mode ? '未识别到可提交的选项编码' : '', saved: selectedValues,
                selected: valid && mode === 'radio' ? selected.slice(0, 1) : selected,
                number: flow.displayNumber || flow.number });
        }
        if (Array.isArray(detail.qstFlows)) detail.qstFlows.forEach(visit);
        for (const [uuid, saved] of serverAnswers) {
            if (!parts.has(uuid) && saved.length) parts.set(uuid, { uuid, mode: '', options: [], saved,
                selected: saved, unavailable: '平台已保存的非选择作答将原样保留' });
        }
        return [...parts.values()];
    }

    return { choiceMode, answersOf, optionParts, getParts, changed, payload };
});
