(() => {
    'use strict';

    const drafts = new Map();
    let session;
    const safeTags = new Set('DIV P SPAN BR B I U STRONG EM SUB SUP S UL OL LI TABLE THEAD TBODY TFOOT TR TD TH IMG BLOCKQUOTE PRE CODE'.split(' '));
    const omitted = 'script, style, iframe, object, embed, template, button, .toolBar, .answers, .analysis';
    // 重建节点时允许透传的属性：排版、表格结构与题干自定义数据。
    // 事件处理器（on*）、href / src / srcdoc / formaction 等可执行或可跳转属性一律不透传，
    // src 只在下面的 IMG 分支里按协议白名单重建。
    const safeAttrs = new Set('class style title dir lang align valign width height border cellpadding cellspacing rowspan colspan span label alt'.split(' '));
    const unsafeStyle = /expression|javascript\s*:|behaviou?r\s*:|-moz-binding|@import/i;

    function copyAttributes(from, to) {
        for (const attr of from.attributes) {
            const name = attr.name.toLowerCase();
            if (name.startsWith('on')) continue;
            if (!name.startsWith('data-') && !safeAttrs.has(name)) continue;
            if (name === 'style') {
                // 逐条声明过滤，剔除可执行写法后再整体写回
                const value = attr.value.split(';').filter(part => part.trim() && !unsafeStyle.test(part)).join(';');
                if (value) to.setAttribute('style', value);
                continue;
            }
            to.setAttribute(name, attr.value);
        }
    }

    function element(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text !== undefined) node.textContent = text;
        return node;
    }

    function appendQuestionHtml(parent, html, base) {
        const template = document.createElement('template');
        template.innerHTML = html || '';
        template.content.querySelectorAll(omitted).forEach(node => node.remove());
        function copy(node, target) {
            if (node.nodeType === Node.TEXT_NODE) {
                target.append(document.createTextNode(node.textContent));
                return;
            }
            if (node.nodeType !== Node.ELEMENT_NODE) return;
            const clean = safeTags.has(node.tagName) ? element(node.tagName.toLowerCase()) : target;
            if (clean !== target) copyAttributes(node, clean);
            if (node.tagName === 'IMG') {
                const src = node.getAttribute('src');
                if (!src) return;
                let url;
                try { url = new URL(src, base); } catch { return; }
                if (!['https:', 'http:'].includes(url.protocol) || url.username || url.password) return;
                // img-fluid 只兜底「不超出容器」，原 style 里的 width/height 优先，公式图不会再被放大
                clean.classList.add('img-fluid');
                clean.alt = node.alt || '';
                clean.referrerPolicy = 'no-referrer';
                clean.src = url.href;
            }
            for (const child of node.childNodes) copy(child, clean);
            if (clean !== target) target.append(clean);
        }
        for (const child of template.content.childNodes) copy(child, parent);
    }

    function referenceLetters(html, choices) {
        const template = document.createElement('template');
        template.innerHTML = html || '';
        const letters = template.content.querySelector('[data-answer-letters]')?.dataset.answerLetters;
        return letters && /^[A-H]+$/.test(letters) && [...letters].every(letter => choices.includes(letter))
            ? [...letters].sort().join('') : '';
    }

    function open(body, context, questions) {
        if (!body || !questions?.length) return;
        if (session?.token !== context.token || session?.base !== context.base) drafts.clear();
        session = { token: context.token, base: context.base };
        const key = String(context.taskId);
        if (!drafts.has(key)) drafts.set(key, new Map());
        const draft = drafts.get(key);
        const reviewNodes = [...body.childNodes];
        const practice = element('div');
        const toolbar = element('div', 'd-flex gap-2 align-items-center flex-wrap mb-2');
        const back = element('button', 'btn btn-sm btn-outline-secondary', '返回题目');
        const check = element('button', 'btn btn-sm btn-primary', '核对答案');
        back.type = check.type = 'button';
        const progress = element('span', 'text-muted small ms-auto');
        progress.setAttribute('role', 'status');
        toolbar.append(back, check, progress);
        practice.append(toolbar, element('p', 'small text-muted', '作答草稿保留至本次页面关闭或刷新。'));
        const entries = questions.map(question => {
            const questionKey = `${question.number}:${question.id ?? ''}`;
            const card = element('section', 'card mb-3');
            const field = element('fieldset', 'card-body');
            const legend = element('legend', 'h6', `第 ${question.number} 题`);
            const stem = element('div', 'mb-2');
            const base = `${context.base.replace(/\/+$/, '')}/Question/View/${encodeURIComponent(question.id || '')}`;
            appendQuestionHtml(stem, question.stem, base);
            field.append(legend, stem);
            const options = window.answerChoiceOptions(stem.innerHTML);
            const choices = Object.keys(options).sort();
            const choiceQuestion = choices.length >= 2 && choices.every((letter, index) => letter === 'ABCDEFGH'[index]);
            let read;
            if (choiceQuestion) {
                const controls = element('div', 'mb-2');
                const selection = draft.get(questionKey)?.value || '';
                const inputs = choices.map(letter => {
                    const label = element('label', 'form-check form-check-inline');
                    const input = element('input', 'form-check-input');
                    input.type = 'checkbox';
                    input.value = letter;
                    input.checked = selection.includes(letter);
                    label.append(input, element('span', 'form-check-label', letter));
                    controls.append(label);
                    return input;
                });
                field.append(controls);
                read = () => inputs.filter(input => input.checked).map(input => input.value).join('');
            } else {
                const label = element('label', 'd-block', '我的答案');
                const input = element('textarea', 'form-control mt-1');
                input.rows = 3;
                input.value = draft.get(questionKey)?.value || '';
                label.append(input);
                field.append(label);
                read = () => input.value;
            }
            const result = element('div', 'mt-3 border-top pt-2');
            result.hidden = true;
            card.append(field, result);
            practice.append(card);
            field.addEventListener(choiceQuestion ? 'change' : 'input', () => {
                draft.set(questionKey, { value: read() });
                updateProgress();
                clearResults();
            });
            return { question, read, result, base, choices: choiceQuestion ? choices : [] };
        });

        function updateProgress() {
            const completed = entries.filter(entry => entry.read().trim()).length;
            progress.textContent = `已作答 ${completed} / ${entries.length} 题`;
            check.disabled = completed === 0;
        }

        function clearResults() {
            for (const entry of entries) entry.result.hidden = true;
        }

        check.addEventListener('click', () => {
            for (const { question, read, result, base, choices } of entries) {
                const expected = referenceLetters(question.answer, choices);
                const given = read().trim();
                const heading = !given ? '未作答' : expected ? (given === expected ? '回答正确' : '答案不同') : '请对照参考答案';
                result.replaceChildren(element('p', 'fw-semibold mb-1', heading));
                const answer = element('div', 'mb-2');
                answer.append(element('strong', '', '参考答案'), element('br'));
                if (question.answerRaw) appendQuestionHtml(answer, question.answerRaw, base);
                else answer.append('当前题目没有参考答案。');
                result.append(answer);
                if (question.explanation) {
                    const explanation = element('div');
                    explanation.append(element('strong', '', '解析'), element('br'));
                    appendQuestionHtml(explanation, question.explanation, base);
                    result.append(explanation);
                }
                result.hidden = false;
            }
        });
        back.addEventListener('click', () => {
            body.replaceChildren(...reviewNodes);
            body.querySelector('[onclick="startExamPractice()"]')?.focus();
        });
        updateProgress();
        body.replaceChildren(practice);
        back.focus();
    }

    window.examPractice = { open, appendQuestionHtml };
})();
