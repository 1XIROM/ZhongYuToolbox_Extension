(() => {
    'use strict';

    const apiPath = '/api/services/app/Task/';
    const draftByTask = new Map();
    let draftSession;
    let active;

    const isCode = (value, code) => value === code || value === String(code);
    const isSet = value => value === true || value === 1 || value === 'true' || value === '1';
    const asId = value => /^(?:[1-9]\d*)$/.test(String(value)) && Number.isSafeInteger(Number(value)) ? Number(value) : 0;
    const taskId = task => asId(task.examTaskId) || asId(task.id);
    const isPending = (state, examState) => isCode(state, 0) && isCode(examState, 0);

    function canOpen(task) {
        return isPending(task.taskState, task.examState) && taskId(task) > 0
            && !isSet(task.isExempted);
    }

    function element(tag, className, text) {
        const node = document.createElement(tag);
        node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function checkSession(state) {
        if (localStorage.getItem('token') !== state.token || window.API_BASE_URL !== state.base) {
            throw new Error('登录状态已变化，请重新打开测评。');
        }
    }

    function signalFor(state) {
        return AbortSignal.any([state.abort.signal, AbortSignal.timeout(30000)]);
    }

    async function request(state, action, params, method = 'GET', payload) {
        checkSession(state);
        const response = await fetch(`${state.apiBase}${apiPath}${action}?${new URLSearchParams(params)}`, {
            method,
            headers: {
                Authorization: `Bearer ${state.token}`,
                ...(payload === undefined ? {} : { 'Content-Type': 'application/json; charset=UTF-8' })
            },
            body: payload === undefined ? undefined : JSON.stringify(payload),
            signal: signalFor(state)
        });
        if (response.status === 401) throw new Error('登录已失效，请重新登录。');
        const data = await response.json().catch(() => null);
        if (!response.ok || data?.success !== true || data.error) {
            throw new Error(data?.error?.message || `平台未确认请求（HTTP ${response.status}）。`);
        }
        checkSession(state);
        return data.result;
    }

    function unsupported() {
        throw new Error('这份测评的作答数据不完整。请在官方「新测评」客户端打开。');
    }

    async function loadStem(state, questionId, detail) {
        const url = `${state.apiBase}/Question/View/${questionId}?showAnalysis=false`;
        const stem = element('div', 'mb-3 text-break');
        let html = typeof detail.stem === 'string' ? detail.stem : '';
        if (!html.trim()) {
            const response = await fetch(url, { signal: signalFor(state) });
            if (!response.ok) throw new Error(`题干加载失败（HTTP ${response.status}）。`);
            const template = document.createElement('template');
            template.innerHTML = await response.text();
            html = template.content.querySelector('.stem')?.innerHTML || '';
        }
        window.examPractice.appendQuestionHtml(stem, html, url);
        if (!stem.textContent.trim() && !stem.querySelector('img')) {
            throw new Error('有题目无法加载题干，请重新打开测评或在官方客户端作答。');
        }
        return stem;
    }

    function choiceMode(flow) {
        // qstType 是作答控件，type 是题库题型。兼容只有题库题型的响应。
        if (isCode(flow.qstType, 2)) return 'checkbox';
        if (isCode(flow.qstType, 0)) return 'radio';
        if (flow.qstType == null || isCode(flow.qstType, 1) || isCode(flow.qstType, 3)) {
            if (isCode(flow.type, 2)) return 'checkbox';
            if (isCode(flow.type, 1) || isCode(flow.type, 3)) return 'radio';
        }
        return '';
    }

    function getParts(detail, draft) {
        const answerList = Array.isArray(detail.answerList) ? detail.answerList : [];
        const serverAnswers = new Map(answerList.filter(item => item).map(item => [item.uuid, item.examAnswers]));
        const parts = new Map();
        function visit(flow) {
            if (!flow || typeof flow !== 'object') return unsupported();
            if (Array.isArray(flow.subQuestions) && flow.subQuestions.length) {
                flow.subQuestions.forEach(visit);
                return;
            }
            const { uuid, options } = flow;
            if (typeof uuid !== 'string' || !uuid.trim() || parts.has(uuid)) return unsupported();
            const existing = serverAnswers.get(uuid) ?? [];
            if (!Array.isArray(existing) || existing.some(value => typeof value !== 'string')) return unsupported();
            const mode = choiceMode(flow);
            const valid = mode && Array.isArray(options) && options.length >= 2
                && new Set(options).size === options.length
                && options.every(option => typeof option === 'string' && option.trim())
                && existing.every(value => options.includes(value)) && (mode !== 'radio' || existing.length < 2);
            // 混合测评仍可选择选项，其他作答按服务器原值保留。
            const saved = valid ? options.filter(option => existing.includes(option)) : existing;
            const selected = valid && draft.has(uuid) ? options.filter(option => draft.get(uuid).includes(option)) : saved;
            parts.set(uuid, { uuid, options, mode: valid ? mode : '', saved,
                selected: valid && mode === 'radio' ? selected.slice(0, 1) : selected,
                number: flow.displayNumber || flow.number });
        }
        if (Array.isArray(detail.qstFlows)) detail.qstFlows.forEach(visit);
        for (const [uuid, saved] of serverAnswers) {
            if (!parts.has(uuid) && typeof uuid === 'string' && Array.isArray(saved)
                && saved.length && saved.every(answer => typeof answer === 'string')) {
                parts.set(uuid, { uuid, mode: '', saved, selected: saved });
            }
        }
        return [...parts.values()];
    }

    function setStatus(state, message, error = false) {
        state.status.textContent = message;
        state.status.classList.toggle('text-danger', error);
    }

    function updateProgress(state) {
        const parts = state.questions.flatMap(question => question.parts).filter(part => part.mode);
        const answered = parts.filter(part => part.selected.length > 0).length;
        setStatus(state, `已作答 ${answered} / ${parts.length}`);
    }

    function renderQuestion(state, question, index) {
        const card = element('section', 'card mb-3');
        const number = question.number || index + 1;
        card.append(element('h6', 'card-header mb-0', `第 ${number} 题`));
        const content = element('div', 'card-body');
        if (question.stem) content.append(question.stem);
        if (!question.parts.some(part => part.mode) || question.parts.some(part => !part.mode)) {
            content.append(element('p', 'small text-muted mb-2', '这道题的非选择部分请在官方客户端作答。'));
        }
        question.parts.forEach((part, partIndex) => {
            if (!part.mode) return;
            const field = element('fieldset', 'mb-2');
            const type = part.mode === 'checkbox' ? '多选' : '单选';
            const label = question.parts.length > 1 ? `${part.number || partIndex + 1} · ${type}` : type;
            field.append(element('legend', 'small fw-semibold mb-1', label));
            const inputs = [];
            for (const option of part.options) {
                const optionLabel = element('label', 'form-check form-check-inline mb-1');
                const input = element('input', 'form-check-input');
                input.type = part.mode;
                input.name = `exam-submit-${index}-${partIndex}`;
                input.value = option;
                input.checked = part.selected.includes(option);
                optionLabel.append(input, element('span', 'form-check-label', option));
                field.append(optionLabel);
                inputs.push(input);
            }
            field.addEventListener('change', () => {
                part.selected = inputs.filter(input => input.checked).map(input => input.value);
                question.draft.set(part.uuid, part.selected);
                updateProgress(state);
            });
            content.append(field);
        });
        card.append(content);
        return card;
    }

    function fetchTask(state) {
        const action = state.noStem ? 'GetNoQstExamTaskAsync' : 'GetExamTaskAsync';
        return request(state, action, { id: state.id });
    }

    async function loadQuestions(state) {
        let exam = await fetchTask(state);
        if (!isPending(exam?.state, exam?.examState)) throw new Error('当前测评已结束或已提交。');
        if (!state.noStem && isSet(exam.noQstStem)) {
            state.noStem = true;
            exam = await fetchTask(state);
            if (!isPending(exam?.state, exam?.examState)) throw new Error('当前测评已结束或已提交。');
        }
        const examId = asId(exam.examId);
        if ((!state.noStem && !examId) || !Array.isArray(exam.groups)
            || exam.groups.some(group => !Array.isArray(group?.questions))) unsupported();
        const entries = exam.groups.flatMap(group => group.questions);
        if (!entries.length) throw new Error('测评暂无题目。');
        const seen = new Map();
        const groups = new Set();
        const questions = [];

        async function append(detail, id, number, groupId = 0) {
            if (!detail || !id) unsupported();
            if (seen.has(id)) {
                if (groupId && seen.get(id) === groupId) return;
                unsupported();
            }
            seen.set(id, groupId);
            if (!state.draft.has(id)) state.draft.set(id, new Map());
            const draft = state.draft.get(id);
            const parts = getParts(detail, draft);
            const stem = state.noStem ? null : await loadStem(state, id, detail);
            questions.push({ id, number, groupId, stem, parts, draft,
                serverDraft: typeof detail.examDraft === 'string' ? detail.examDraft : '',
                completed: isSet(detail.completed) || Boolean(detail.examDraft) });
        }

        for (const [index, entry] of entries.entries()) {
            const questionId = asId(entry?.id);
            if (!questionId) unsupported();
            setStatus(state, `正在加载题目 ${index + 1} / ${entries.length}…`);
            if (state.noStem) {
                await append(entry, questionId, entry.number);
            } else if (isSet(entry.answerByGroup)) {
                const groupId = asId(entry.relatedGroupId);
                if (!groupId) unsupported();
                if (groups.has(groupId)) continue;
                const related = await request(state, 'GetRelatedQstViewAsync', { examId, relatedGroupId: groupId });
                if (!Array.isArray(related) || !related.length) unsupported();
                groups.add(groupId);
                for (const detail of related) await append(detail, asId(detail?.id), detail?.number, groupId);
            } else {
                const detail = await request(state, 'GetQuestionViewAsync', { examId, questionId });
                await append(detail, questionId, entry.number);
            }
        }
        if (!questions.some(question => question.parts.some(part => part.mode))) {
            throw new Error('这份测评没有可识别的选择题。请在官方「新测评」客户端打开。');
        }
        return questions;
    }

    function changed(question) {
        return question.parts.some(part => part.mode && (part.saved.length !== part.selected.length
            || part.saved.some((value, index) => value !== part.selected[index])));
    }

    function payload(question) {
        return { questionId: question.id, draft: question.serverDraft,
            answers: question.parts.map(part => ({ uuid: part.uuid, answers: part.selected })) };
    }

    function markSaved(question) {
        question.parts.forEach(part => { part.saved = part.selected.slice(); });
    }

    function messageFor(error) {
        if (error.name === 'TimeoutError') return '请求超时，请检查网络后重试。';
        return error.message;
    }

    async function submit(state) {
        if (state.busy || state.done || !state.questions.length) return;
        const fields = [...state.body.querySelectorAll('fieldset')];
        const unanswered = fields.filter(field => !field.querySelector(':checked'));
        if (unanswered.length === fields.length) {
            setStatus(state, '请至少作答一题后交卷。', true);
            unanswered[0]?.querySelector('input')?.focus();
            return;
        }
        const other = state.questions.filter(question => !question.completed
            && (!question.parts.length || question.parts.some(part => !part.mode && !part.saved.length))).length;
        const note = (unanswered.length ? `还有 ${unanswered.length} 道选择小题未作答。` : '')
            + (other ? `另有 ${other} 道题包含未作答的非选择部分。` : '');
        if (!window.confirm(`${note}确定向新测评平台提交「${state.name}」的作答？交卷将写入正式记录。`)) return;
        state.busy = true;
        state.button.disabled = state.close.disabled = true;
        fields.forEach(field => { field.disabled = true; });
        let operation = '检查测评状态';
        try {
            setStatus(state, '正在检查测评状态…');
            const current = await fetchTask(state);
            if (!isPending(current?.state, current?.examState)) {
                state.done = true;
                state.trigger.disabled = true;
                throw new Error('平台显示当前测评已结束或已提交，请查看测评列表。');
            }
            if (state.noStem) {
                operation = '交卷';
                setStatus(state, '正在交卷…');
                // 无题干答题卡使用整卷接口，成功后任务已提交。
                await request(state, 'NoQstExamAnswerAsync', { taskId: state.id }, 'POST', state.questions.map(payload));
            } else {
                const sentGroups = new Set();
                for (const [index, question] of state.questions.entries()) {
                    if (question.groupId) {
                        if (sentGroups.has(question.groupId)) continue;
                        sentGroups.add(question.groupId);
                        const related = state.questions.filter(item => item.groupId === question.groupId);
                        if (!related.some(changed)) continue;
                        operation = '保存关联题组';
                        setStatus(state, `正在${operation}…`);
                        await request(state, 'ExamRelatedAnswerAsync', { taskId: state.id }, 'POST', related.map(payload));
                        related.forEach(markSaved);
                    } else if (changed(question)) {
                        operation = `保存第 ${question.number || index + 1} 题`;
                        setStatus(state, `正在${operation}…`);
                        await request(state, 'ExamAnswerAsync', { taskId: state.id }, 'POST', payload(question));
                        markSaved(question);
                    }
                }
                operation = '交卷';
                setStatus(state, '正在交卷…');
                await request(state, 'CompleteAsync', { id: state.id, isRevising: false }, 'POST');
            }
            state.done = true;
            draftByTask.delete(state.id);
            state.trigger.disabled = true;
            state.button.textContent = '已交卷';
            setStatus(state, '交卷成功');
            Promise.resolve().then(state.refresh).catch(() => {});
        } catch (error) {
            if (state.done) state.button.textContent = '无法交卷';
            setStatus(state, state.done ? messageFor(error) : `${operation}未完成。${messageFor(error)}`, true);
        } finally {
            state.busy = false;
            state.button.disabled = state.done;
            state.close.disabled = false;
            fields.forEach(field => { field.disabled = state.done; });
        }
    }

    async function open(task, trigger, refresh) {
        if (active || !canOpen(task)) return;
        const token = localStorage.getItem('token');
        if (!token) return alert('请先登录。');
        const base = window.API_BASE_URL;
        const id = taskId(task);
        if (draftSession?.token !== token || draftSession?.base !== base) draftByTask.clear();
        draftSession = { token, base };
        if (!draftByTask.has(id)) draftByTask.set(id, new Map());
        const modal = document.getElementById('examSubmitModal');
        const state = {
            id, token, base, apiBase: base.replace(/\/+$/, ''), name: task.examName || '新测评', trigger, refresh,
            noStem: isSet(task.isNoStem),
            body: document.getElementById('examSubmitBody'), status: document.getElementById('examSubmitStatus'),
            button: document.getElementById('examSubmitButton'), close: modal.querySelector('.btn-close'),
            abort: new AbortController(), draft: draftByTask.get(id), questions: [], busy: false, done: false
        };
        active = state;
        document.getElementById('examSubmitTitle').textContent = state.name;
        state.body.replaceChildren(element('p', 'text-muted mb-0', '正在加载测评…'));
        setStatus(state, '');
        state.button.disabled = true;
        state.button.textContent = '确认交卷';
        state.button.onclick = () => submit(state);
        state.close.disabled = false;
        const guard = event => { if (state.busy) event.preventDefault(); };
        modal.addEventListener('hide.bs.modal', guard);
        modal.addEventListener('hidden.bs.modal', () => {
            state.abort.abort();
            modal.removeEventListener('hide.bs.modal', guard);
            state.button.onclick = null;
            state.body.replaceChildren();
            active = null;
            if (trigger.isConnected && !trigger.disabled) trigger.focus();
        }, { once: true });
        bootstrap.Modal.getOrCreateInstance(modal).show(trigger);

        try {
            state.questions = await loadQuestions(state);
            if (active !== state) return;
            state.body.replaceChildren(...state.questions.map((question, index) => renderQuestion(state, question, index)));
            updateProgress(state);
            state.button.disabled = false;
        } catch (error) {
            if (active !== state) return;
            state.body.replaceChildren(element('p', 'text-danger mb-0', messageFor(error)));
            setStatus(state, '');
        }
    }

    window.examSubmit = { canOpen, open };
})();
