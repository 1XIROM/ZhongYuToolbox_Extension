(() => {
    'use strict';
    function open(title, subtitle) {
        const node = (tag, text = '', parent) => {
            const el = document.createElement(tag);
            el.textContent = text;
            parent?.append(el);
            return el;
        };
        const dialog = node('dialog', '', document.body);
        dialog.setAttribute('aria-label', '本机页图预览');
        dialog.style.cssText = 'margin:auto;width:min(96vw,2000px);max-width:none;max-height:94vh;border:0;border-radius:10px;padding:1rem;box-shadow:0 8px 40px #0005;background:white;color:#222';
        const controller = new AbortController();
        let blobUrl, activePage = 0;
        const release = () => { if (blobUrl) URL.revokeObjectURL(blobUrl); blobUrl = null; };
        dialog.addEventListener('close', () => { controller.abort(); release(); dialog.remove(); }, { once: true });
        node('h3', title, dialog);
        node('p', subtitle, dialog);
        const actions = node('div', '', dialog);
        actions.className = 'd-flex flex-wrap gap-2 align-items-center mb-2';
        const button = (label, fn, parent = actions) => {
            const el = node('button', label, parent);
            el.type = 'button'; el.className = 'btn btn-outline-primary btn-sm'; el.onclick = fn;
            return el;
        };
        button('关闭', () => dialog.close());
        const detail = node('div', '', dialog);
        const caption = node('p', '正在读取页图信息…', dialog);
        caption.setAttribute('aria-live', 'polite');
        const body = node('div', '', dialog);
        const hitsBackdrop = event => {
            if (event.target !== dialog) return false;
            const rect = dialog.getBoundingClientRect();
            return event.clientX < rect.left || event.clientX >= rect.right ||
                event.clientY < rect.top || event.clientY >= rect.bottom;
        };
        let startedOutside = false;
        dialog.addEventListener('pointerdown', event => { startedOutside = hitsBackdrop(event); });
        dialog.addEventListener('click', event => {
            if (startedOutside && hitsBackdrop(event)) dialog.close();
            startedOutside = false;
        });
        dialog.showModal();
        const pane = { signal: controller.signal, button, message(text) { detail.textContent = text; },
            async copy(text) { try { await navigator.clipboard.writeText(text); detail.textContent = `已复制：${text}`; }
                catch { detail.textContent = `任务号：${text}`; } },
            link(label, url) { const anchor = node('a', label, actions); anchor.href = url; anchor.className = 'btn btn-outline-secondary btn-sm'; },
            show(pages, source, label) {
                if (controller.signal.aborted) return;
                caption.textContent = label; body.replaceChildren(); release();
                if (!pages.length) return;
                const toolbar = node('div', '', body);
                toolbar.className = 'd-flex flex-wrap gap-2 align-items-center mb-2';
                let mode = 'split', index = 0;
                const prev = button('上一页', () => { index--; draw(); }, toolbar);
                const next = button('下一页', () => { index++; draw(); }, toolbar);
                for (const [id, text] of [['split', '分栏模拟'], ['full', '全屏首屏模拟'], ['raw', '原始像素']])
                    button(text, () => { mode = id; draw(false); }, toolbar);
                const toggle = (text, checked, parent = toolbar) => {
                    const label = node('label', '', parent);
                    const input = node('input', '', label); input.type = 'checkbox'; input.checked = checked;
                    label.append(` ${text}`); return input;
                };
                const png = toggle('PNG 对照', false);
                const edit = toggle('编辑按钮遮挡', true);
                const tool = toggle('右侧工具条遮挡', false);
                const offset = node('input', '', toolbar); offset.type = 'range'; offset.min = 0; offset.max = 90; offset.value = 48;
                offset.setAttribute('aria-label', '工具条垂直位置');
                const warning = node('div', '', body); warning.className = 'text-warning-emphasis mb-2';
                const surface = node('div', '', body);
                surface.style.cssText = 'position:relative;background:#eee;container-type:inline-size';
                const scroll = node('div', '', surface); scroll.style.cssText = 'overflow:auto';
                const img = node('img', '', scroll); img.style.cssText = 'display:block;max-width:none';
                const overlay = (style, text) => {
                    const el = node('span', text, surface); el.style.cssText = `position:absolute;pointer-events:none;border:2px dashed #d33;background:#e3313126;color:#812121;text-align:center;${style}`; return el;
                };
                const bubble = overlay('width:5.29%;aspect-ratio:1;right:0;bottom:2.74%;border-radius:50%', '');
                const tools = overlay('width:6%;height:10%;right:0', '');
                const asyncImage = async () => {
                    const ticket = ++activePage;
                    release(); img.removeAttribute('src');
                    img.alt = `第 ${index + 1} 页`;
                    try {
                        const value = await source(index + 1, png.checked ? 'png' : 'webp');
                        if (ticket !== activePage || controller.signal.aborted) return;
                        if (value instanceof Blob) { blobUrl = URL.createObjectURL(value); img.src = blobUrl; }
                        else img.src = value;
                    } catch { if (ticket === activePage) warning.textContent = '无法加载这张页图'; }
                };
                img.onerror = () => { warning.textContent = '无法加载这张页图，可重新打开详情或试用另一种格式'; };
                function draw(load = true) {
                    const page = pages[index];
                    prev.disabled = index === 0; next.disabled = index === pages.length - 1;
                    caption.textContent = `${label} · 第 ${index + 1}/${pages.length} 页${page.width ? ` · ${page.width}×${page.height}` : ''}`;
                    warning.textContent = (page.warnings || []).map(w => `第 ${index + 1} 页：${w}`).join('；');
                    surface.style.width = mode === 'split' ? 'min(100%,1195px)' : 'min(100%,1854px)';
                    scroll.style.height = mode === 'full' ? `${949 / 1854 * 100}cqw` : mode === 'split' ? `${845 / 1195 * 100}cqw` : '58vh';
                    img.style.width = mode === 'raw' ? 'auto' : '100%';
                    scroll.scrollTop = 0; scroll.scrollLeft = 0;
                    bubble.hidden = mode === 'raw' || !edit.checked;
                    tools.hidden = mode === 'raw' || !tool.checked;
                    tools.style.top = `${offset.value}%`;
                    offset.disabled = !tool.checked || mode === 'raw';
                    if (load) void asyncImage();
                }
                png.onchange = () => draw(); edit.onchange = tool.onchange = offset.oninput = () => draw(false);
                draw();
            }
        };
        return pane;
    }
    window.pagePreview = { open };
})();
