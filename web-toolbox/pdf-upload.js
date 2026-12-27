/**
 * PDF上传云笔记功能模块
 * 资源结构对齐「中育Toolbox 应用版」(NoteView 的 rt()/Ge())：
 * 逐页改写模板 bin 的 SHA-256 摘要链、md5 按真实内容算、resourceType 用固定语义、
 * 模板保留 <uuid>/ 子目录。早期版本照抄 core.py 的固定摘要/固定 md5，
 * 笔记能显示但无法被云笔记 App 导出或用别的应用打开。
 */

// ==================== 全局状态 ====================
let pdfImages = [];           // 存储PDF转换后的图片（blob数组）
let currentPdfFile = null;    // 当前选择的PDF文件
let templateFilesCache = null; // 缓存模板文件

// ==================== 初始化 ====================
document.addEventListener('DOMContentLoaded', function() {
    const pdfjs = window.pdfjsLib || window.pdfjs;
    if (typeof pdfjs !== 'undefined') {
        // 必须用同源 worker：跨域 new Worker 会被浏览器直接拒绝，pdf.js 退回 fake worker 后
        // 仍要去 workerSrc 抓脚本，那一步没有超时——cdnjs 一慢就永远停在“15% 正在转换PDF”。
        // 仓库根目录自带 pdf.worker.min.js（与 pdf.min.js 同版本 3.11.174）。
        pdfjs.GlobalWorkerOptions.workerSrc = 'pdf.worker.min.js';
    } else {
        console.warn('PDF.js 未加载');
    }
});

// ==================== 基础工具函数 ====================

function generateCustomFileId(prefix, length) {
    prefix = prefix || 'h';
    length = length || 32;
    const hexChars = '0123456789abcdef';
    const extraChars = 'ghijklmnopqrstuvwxyz';
    const allChars = hexChars + extraChars;
    while (true) {
        let body = '';
        for (let i = 0; i < length; i++) {
            body += allChars.charAt(Math.floor(Math.random() * allChars.length));
        }
        if (/[g-z]/.test(body)) {
            return prefix + body;
        }
    }
}

function generatePageHash() {
    // Python: int(time.time() * 1000) = 毫秒时间戳
    // JS: Date.now() 已返回毫秒，无需再乘1000
    return String(Date.now() + Math.floor(Math.random() * 1000));
}

// ==================== codeUtils.encode() JS实现 ====================

function generateAesKey() {
    var e = window.readCodeUtilsSeed();
    var t = new Date();
    var n = t.getFullYear();
    var r = t.getMonth() + 1;
    var o = t.getDate();
    var i = 33 + o * r * 33;
    var a = String.fromCharCode(i % 94 + 33);
    var s = e[o + r];
    var c = n * r * o % e.length;
    var f = (e.substring(c) + e.substring(0, c)).substring(0, 14);
    return a + f + s;
}

function codeUtilsEncode(dataStr) {
    var key = CryptoJS.enc.Utf8.parse(generateAesKey());
    return CryptoJS.AES.encrypt(dataStr, key, {
        mode: CryptoJS.mode.ECB,
        padding: CryptoJS.pad.Pkcs7
    }).toString();
}

// ==================== 模板文件加载 ====================

function base64ToBlob(b64, mime) {
    var bin = atob(b64);
    var len = bin.length;
    var bytes = new Uint8Array(len);
    for (var i = 0; i < len; i++) bytes[i] = bin.charCodeAt(i);
    return new Blob([bytes], { type: mime || 'application/octet-stream' });
}

async function loadTemplateFiles() {
    if (templateFilesCache) return templateFilesCache;

    var base = 'example/';
    var files = [
        'page_router.bin',
        'a888b5fb-e65d-4611-a3af-1f80a0fb6ced/059848e4-1971-47fb-9e47-517266cdef05_matrix.bin',
        'a888b5fb-e65d-4611-a3af-1f80a0fb6ced/a2b4fb47-3623-45be-9fe9-57fc62e66651_file.bin',
        'a888b5fb-e65d-4611-a3af-1f80a0fb6ced/e339e39b-64d9-4de0-bfaa-dace2a3f8e7d_command.bin',
        'a888b5fb-e65d-4611-a3af-1f80a0fb6ced/header.bin',
        'a888b5fb-e65d-4611-a3af-1f80a0fb6ced/router.bin',
        // 注意：这里故意不传 'screenshot.png'。模板里那张是写着「中育Toolbox / By Loshop」的
        // 占位图，云笔记预览里显示的"水印"就是它；缩略图改由第 1 页的真实渲染生成。
        'a888b5fb-e65d-4611-a3af-1f80a0fb6ced/snapshot.bin'
    ];

    var inline = window.PDF_TEMPLATES || {};
    var inlineMime = window.PDF_TEMPLATES_MIME || {};
    var cache = {};

    for (var i = 0; i < files.length; i++) {
        var f = files[i];
        var blob = null;
        // 1) 优先读同目录文件（http 下最直接）
        try {
            var resp = await fetch(base + f);
            if (resp.ok) blob = await resp.blob();
        } catch (e) {
            // file:// 下浏览器会拒绝 fetch 本地文件，落到内嵌副本
        }
        // 2) 内嵌副本（pdf-templates.js），保证 file:// 也能用
        if (!blob && inline[f]) {
            blob = base64ToBlob(inline[f], inlineMime[f]);
        }
        if (!blob) throw new Error('加载模板文件失败: ' + f);
        cache[f] = blob;
    }

    templateFilesCache = cache;
    return templateFilesCache;
}

// ==================== OSS上传（调用index.js的uploadFile）====================

async function uploadToOss(blob, userId, nonce, filename) {
    if (typeof uploadFile !== 'function') {
        throw new Error('uploadFile 函数不可用，请确保已登录');
    }
    // uploadFile(file/blob, userId, fc, nonceInput, fileNameInput)
    return await uploadFile(blob, userId, 'note_v2', nonce, filename);
}

// 并发上传：一次 OSS PUT 约 0.5-0.9 s，而每页要传十几个对象（页面图 + 模板 + 缩略图），
// 串行下来一页就是 8-11 s。这里改成固定并发度，路径与内容都不变，只是不再排队。
var UPLOAD_CONCURRENCY = 6;
async function uploadMany(items, userId, nonce, limit, _attempt) {
    var attempt = _attempt || 1;
    var idx = 0;
    var errs = [];
    var n = Math.max(1, Math.min(limit || UPLOAD_CONCURRENCY, items.length));
    var workers = [];
    for (var w = 0; w < n; w++) {
        workers.push((async function () {
            while (idx < items.length) {
                var it = items[idx++];
                try {
                    await uploadToOss(it.blob, userId, nonce, it.path);
                } catch (e) {
                    errs.push(it.path + ' → ' + ((e && e.message) || e));
                }
            }
        })());
    }
    await Promise.all(workers);
    if (!errs.length) return;

    // 整批全失败且是网络类错误：多半是系统代理不可达或瞬时断网，
    // 等 2 秒整批重试一次（并发 6 个请求会同时撞上同一故障，逐个重试没意义）。
    // 注意代理绕过名单（127.* 等）会让本地页面看着完全正常，掩盖外网已断的事实。
    var first = String(errs[0] || '');
    var isNetErr = /Failed to fetch|NetworkError|Load failed|network error|ERR_/i.test(first);
    if (isNetErr && errs.length >= items.length && attempt < 2) {
        try { if (typeof updatePdfProgress === 'function') updatePdfProgress(52, '上传失败，疑似网络/代理异常，2 秒后整批重试…'); } catch (e2) { }
        await new Promise(function (r) { setTimeout(r, 2000); });
        return uploadMany(items, userId, nonce, limit, attempt + 1);
    }

    var hint = isNetErr
        ? '｜网络类错误：若本机开着代理（如 127.0.0.1:7890 的 Clash），代理不可用时页面内所有外网请求都会 Failed to fetch；请关闭代理，或让 Chrome 以 --no-proxy-server 启动。'
        : '';
    throw new Error('OSS 上传失败（' + errs.length + '/' + items.length + '）：' + errs[0] + hint);
}

// ==================== PDF转图片（使用服务端 pdf2img）====================

/**
 * 取二进制：先走本地代理 / 仍存活的中转，再退直链。
 * 为什么要先代理：pdf2img 返回的图片在 OSS 上，没有 Access-Control-Allow-Origin，
 * 浏览器直连 fetch 会被 CORS 拦掉（以前靠那个已失效的公网中转绕，现在中转没了）。
 * @param {string} url
 * @param {{image?: boolean}} opts
 */
async function fetchViaProxy(url, opts) {
    var wantImage = !!(opts && opts.image);
    var tries = [];
    var push = (u) => { if (u && tries.indexOf(u) === -1) tries.push(u); };

    // 1) 同源 /proxy/（页面本身就是 http 服务时一定有，不依赖探活时序）
    try {
        if (location.protocol === 'http:' || location.protocol === 'https:') {
            push(location.origin + '/proxy/' + url);
        }
    } catch (e) { /* ignore */ }

    // 2) index.js 选出来的代理（本地 5005 / 仍存活的公网中转）
    try {
        if (typeof window.proxyUrl === 'function') {
            push(window.proxyUrl(url));
        }
    } catch (e) { /* ignore */ }

    // 3) 最后才直链（OSS 上多数图片没有 CORS 头，通常会失败）
    push(url);

    var lastErr = null;
    for (var i = 0; i < tries.length; i++) {
        try {
            var resp = await fetch(tries[i]);
            if (!resp.ok) throw new Error('HTTP ' + resp.status);
            var ct = (resp.headers.get('content-type') || '').toLowerCase();
            if (wantImage && ct && ct.indexOf('image/') !== 0) {
                throw new Error('返回 ' + ct + '，不是图片');
            }
            return await resp.blob();
        } catch (e) {
            lastErr = e;
        }
    }
    throw (lastErr || new Error('取二进制失败'));
}

// 上传结束后回读 OSS 对象，确认登记用的 MD5 对应实际存储字节。
async function verifyUploadedImage(url, blob, pageIndex, label) {
    var expected = await blobToMd5(blob);
    var stored = await fetchViaProxy(url, {image: true});
    var actual = await blobToMd5(stored);
    if (actual !== expected) {
        throw new Error('第 ' + (pageIndex + 1) + ' 页' + label + '回读校验失败：云端图片与上传内容不一致');
    }
    return expected;
}

async function readBackResourceList(fileId) {
    var encrypted = window.aesEncrypt('fileId=' + fileId);
    var url = typeof getCloudNoteApiPathR === 'function'
        ? getCloudNoteApiPathR('GetByFileId', encrypted)
        : window.API_BASE_URL + '/CloudNotes/api/Resources/GetByFileId?' + encrypted;
    var response = await fetch(url, {
        method: 'GET',
        headers: {Authorization: 'Bearer ' + localStorage.getItem('token')},
        cache: 'no-store'
    });
    if (!response.ok) throw new Error('HTTP ' + response.status);
    var result = await response.json();
    if (!(result.code === 0 || result.code === '0') || !result.data) {
        throw new Error('云端资源回读接口返回异常');
    }
    var decoded = JSON.parse(window.aesDecrypt(result.data) || '{}');
    if (!Array.isArray(decoded.resourceList)) throw new Error('云端资源回读结果缺少资源清单');
    return decoded.resourceList;
}

async function verifyRegisteredResources(fileId, expected) {
    var lastError = null;
    for (var attempt = 0; attempt < 4; attempt++) {
        try {
            var actual = await readBackResourceList(fileId);
            var expectedById = new Map(expected.map(function (row) { return [String(row.id), row]; }));
            var actualById = new Map(actual.map(function (row) { return [String(row.id), row]; }));
            var matches = expectedById.size === expected.length && actualById.size === actual.length
                && expectedById.size === actualById.size;
            if (matches) {
                expectedById.forEach(function (row, id) {
                    var found = actualById.get(id);
                    if (!found || String(found.md5 || '').toUpperCase() !== String(row.md5 || '').toUpperCase()
                        || String(found.resourceType) !== String(row.resourceType)) matches = false;
                });
            }
            if (matches) return;
            lastError = new Error('云端资源清单与上传登记内容不一致');
        } catch (error) {
            lastError = error;
        }
        if (attempt < 3) await new Promise(function (resolve) { setTimeout(resolve, 300 * (attempt + 1)); });
    }
    throw new Error('云端资源登记回读校验失败：' + ((lastError && lastError.message) || '未知错误'));
}

// ==================== PDF 转图片 ====================
// 有 pdf.js 就本地渲染：不联网、没有 CORS 问题，file:// 打开也能用；
// 只有拿不到 pdf.js 时才退回服务端 pdf2img（那条路依赖同源/本地代理取图）。

async function convertPdfToImages(pdfFile, onProgress, autoRotate, rotation) {
    if (window.pdfjsLib && typeof window.pdfjsLib.getDocument === 'function') {
        return await renderPdfLocally(pdfFile, onProgress, autoRotate, rotation);
    }
    // 服务端转换（pdf2img）拿不到页面朝向控制，autoRotate 在本地渲染链路才生效
    return await convertPdfToImagesServer(pdfFile, onProgress);
}

// 笔记页画布尺寸：比例取自 App 实际可视区。
// 截图 1914x1090，左侧工具栏占 134px，去掉后可视区 1780x1087 = 1.6375。
// 2880 / 1.6375 ≈ 1759 —— 这样页面图与 App 可视区同比例，缩放后不产生黑边。
var CANVAS_W = 2880;
var CANVAS_H = 1759;

// 页面四周的「安全边」：占画布宽/高的比例，用来避开 App 的浮动工具栏。
// 左侧竖条 134/1914 = 7.0%，顶部横条（页码 + 右上按钮）73/1090 = 6.7%。
// 默认 0：画布本身已按「可视区」取比例，工具栏落在可视区之外。
// 若在 App 里发现内容仍被工具栏压住，把 left / top 调成 0.07 / 0.067 即可。
var PAGE_SAFE = { left: 0, top: 0, right: 0, bottom: 0 };

// 页面在画布里的摆放方式。只影响「页面图长什么样」，不动模板与资源结构。
var PAGE_FIT = {
    margin: 0,          // 在安全边之内再加一圈留白（占画布短边比例）：0 = 贴满
    bg: '#ffffff',      // 页面底色（留白处显示这个色）
    alignX: 'center',   // left | center | right
    alignY: 'center',   // top  | center | bottom
    quality: 0.92       // 页面图 webp 质量
};

// 在剩余空间里按对齐方式算偏移（left/top = 0，right/bottom = 全部，其余居中）
function pageAlignOffset(space, mode) {
    if (!(space > 0)) return 0;
    if (mode === 'left' || mode === 'top') return 0;
    if (mode === 'right' || mode === 'bottom') return space;
    return space / 2;
}

// ---------------- 自动旋转 ----------------
// 画布按 App 可视区取比例（2880x1759 ≈ 1.6375），PDF 页面可能横竖混排。
// 老版本按“转 0°/90° 谁把画布填得更满”判定，结果任何竖版页（如 A4 595x842）
// 都会被转 90°，App 里看到的就是整页文字侧躺——旋转功能反而是坏的。
// 现在只看页面内容本身，只有“内容确实横躺着”才转：
//   1) 有文字层 → 统计文字基线在屏幕上的朝向，把页面转正（0/90/180/270）；
//   2) 无文字层（扫描/纯图片页）→ 看非白像素包围盒：竖版页里只有一条横向内容带时转 90°；
//   3) 判断不了就不转（宁可少转，不可转错）。
// 旋转走 pdf.js 的 viewport rotation（重新排版再渲染），不是把位图二次插值。
var ROT_ANGLE_TOLERANCE = 20;   // 文字角度离 0/90/180/270 在多少度内仍算该朝向
var ROT_MIN_ASPECT = 1.15;      // 扫描页包围盒的长宽比阈值
var ROT_SCAN_SAMPLE = 480;      // 扫描页检测时的取样画布长边（像素）

// 屏幕上文字看起来转了 a 度（顺时针）时，需要补多少度才能转正
function uprightRotation(screenAngle) {
    var a = ((Math.round(screenAngle / 90) * 90) % 360 + 360) % 360;
    return (360 - a) % 360;
}

// 读文字层，返回页面在“屏幕上”的文字主朝向（0/90/180/270）；读不到返回 null
async function textScreenAngle(page, baseRot) {
    var tc = null;
    try {
        tc = await page.getTextContent();
    } catch (e) {
        return null;
    }
    var items = (tc && tc.items) || [];
    var score = { 0: 0, 90: 0, 180: 0, 270: 0 };
    var used = 0;
    for (var i = 0; i < items.length; i++) {
        var t = items[i].transform;
        if (!t || t.length < 4) continue;
        if (!(Math.abs(t[0]) + Math.abs(t[1]) > 0)) continue;
        // 文字基线角度 + 页面自带 /Rotate = 显示角度（pdf.js 的 rotation 为顺时针）
        var deg = Math.atan2(t[1], t[0]) * 180 / Math.PI + (baseRot || 0);
        var snap = ((Math.round(deg / 90) * 90) % 360 + 360) % 360;
        if (Math.abs(((deg - snap + 540) % 360) - 180) > ROT_ANGLE_TOLERANCE) continue;
        score[snap] += (items[i].str ? items[i].str.length : 1) || 1;
        used++;
    }
    if (!used) return null;
    // 只有水印（一行 8pt 小字）的页面不能拿它定朝向：统计字符数与文字面积占比，
    // 占比不足 1% 视为“没有可用的文字层”，交给下面的像素兜底（scan/贴图页常见）。
    var chars = 0, area = 0;
    for (var j = 0; j < items.length; j++) {
        var it = items[j];
        if (!it || !it.str) continue;
        chars += it.str.length;
        area += Math.abs(it.width || 0) * Math.abs(it.height || 0);
    }
    var view = page.view || [0, 0, 612, 792];
    var pageArea = Math.abs((view[2] - view[0]) * (view[3] - view[1])) || 1;
    if (chars < 8 || area / pageArea < 0.01) return null;
    var best = 0, bestScore = -1;
    for (var k in score) {
        if (score[k] > bestScore) { bestScore = score[k]; best = +k; }
    }
    return best;
}

// 无文字层时：量非白像素包围盒，判断内容是不是横躺在竖版页里
async function inkScreenAngle(page, baseRot) {
    var probe = page.getViewport({ scale: 1, rotation: baseRot || 0 });
    var scale = ROT_SCAN_SAMPLE / Math.max(probe.width, probe.height);
    var vp = page.getViewport({ scale: scale, rotation: baseRot || 0 });
    var canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.ceil(vp.width));
    canvas.height = Math.max(1, Math.ceil(vp.height));
    var ctx = canvas.getContext('2d');
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    try {
        await page.render({ canvasContext: ctx, viewport: vp }).promise;
    } catch (e) {
        return 0;
    }
    var data;
    try {
        data = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    } catch (e) {
        return 0;
    }
    var minX = canvas.width, minY = canvas.height, maxX = -1, maxY = -1;
    for (var y = 0; y < canvas.height; y++) {
        for (var x = 0; x < canvas.width; x++) {
            var o = (y * canvas.width + x) * 4;
            if (data[o] < 240 || data[o + 1] < 240 || data[o + 2] < 240) {
                if (x < minX) minX = x;
                if (x > maxX) maxX = x;
                if (y < minY) minY = y;
                if (y > maxY) maxY = y;
            }
        }
    }
    if (maxX < 0 || maxY < 0) return 0;   // 空白页
    var bw = maxX - minX + 1, bh = maxY - minY + 1;
    if (canvas.height > canvas.width && bw / bh >= ROT_MIN_ASPECT) return 90;
    return 0;
}

// 返回该页需要额外旋转的角度（0/90/180/270）
async function pickPageRotation(page, w, h, autoRotate, baseRot) {
    if (!autoRotate) return 0;
    var longSide = Math.max(w, h), shortSide = Math.min(w, h);
    if (!(shortSide > 0)) return 0;
    if (longSide / shortSide < ROT_MIN_ASPECT) return 0;
    var screenAngle = await textScreenAngle(page, baseRot);
    if (screenAngle === null) screenAngle = await inkScreenAngle(page, baseRot);
    return screenAngle ? uprightRotation(screenAngle) : 0;
}

// 上传界面上的开关；只读本次点击状态，不落盘。找不到元素时按“开”处理（与 UI 默认一致）
function isAutoRotateOn() {
    var el = document.getElementById('pdf_autorotate');
    return el ? !!el.checked : true;
}

// ---------------- 填充优先：竖版页转 90° ----------------
// 竖版页（A4 等）放进横版画布，等比缩放后左右各留一大片白，实际只占约 44% 宽。
// 转 90° 能把内容放大约 1.6 倍，代价是文字侧躺——所以做成开关，默认开。
function fillRotateDecision(pageW, pageH) {
    if (!(pageH > pageW)) return 0;                        // 只处理竖版页
    if (pageH / pageW < ROT_MIN_ASPECT) return 0;          // 接近正方形，转了也没收益
    if (!(CANVAS_W > CANVAS_H)) return 0;                  // 画布本身是竖版时不做
    return 90;
}

function isFillRotateOn() {
    var el = document.getElementById('pdf_fillrotate');
    return el ? !!el.checked : true;
}

// 勾选变化：重新按新策略算默认角度（会丢弃已手动改过的角度）
async function onPdfFillRotateToggle() {
    if (currentPdfFile) {
        await preparePdfRotation(currentPdfFile);
    }
}

// 先按内容朝向判（内容侧躺才转正），再叠加「填充优先」策略
async function decidePageRotation(page, w, h, autoRotate, baseRot, fillRotate = isFillRotateOn()) {
    var rot = await pickPageRotation(page, w, h, autoRotate, baseRot);
    if (!rot && fillRotate) rot = fillRotateDecision(w, h);
    return rot;
}

// 勾选状态变化：重新按新策略算一遍默认角度（会丢弃已手动改过的角度）
async function onPdfAutoRotateToggle() {
    if (currentPdfFile) {
        await preparePdfRotation(currentPdfFile);
    }
}

// ---------------- 渲染超时 ----------------
// pdf.js 的 page.render() 在没有可用 worker 时可能永远不 resolve（没有 reject、没有事件），
// 单靠 try/catch 抓不到。这里给渲染加一个硬超时，失败时能明确告诉用户卡在哪一页。
var PDF_RENDER_TIMEOUT_MS = 60000;

function withTimeout(promise, ms, what) {
    return new Promise(function (resolve, reject) {
        var settled = false;
        var timer = setTimeout(function () {
            if (settled) return;
            settled = true;
            reject(new Error(what + '超过 ' + Math.round(ms / 1000) + ' 秒没有响应。'
                + 'PDF.js 渲染被卡住，常见原因：窗口在后台被浏览器降频（最小化）、'
                + 'worker 脚本没加载成功、或该页内容过大。请把窗口切到前台后重试。'));
        }, ms);
        Promise.resolve(promise).then(function (v) {
            if (settled) return;
            settled = true;
            clearTimeout(timer);
            resolve(v);
        }, function (e) {
            if (settled) return;
            settled = true;
            clearTimeout(timer);
            reject(e);
        });
    });
}

// ---------------- 逐页手动旋转 ----------------
// 自动判定只给默认值：纯图片页（扫描件、手机拍的、PPT 贴图）没有文字层，
// 朝向是烧进像素里的，任何启发式都可能判错，所以把最终决定权交给用户。
// 缩略图就是“上传后长什么样”，点箭头改角度，上传时按当前角度渲染。
var PDF_ROT_MAX_PAGES = 40;      // 缩略图最多给多少页（再多就没法一屏翻了）
var PDF_ROT_THUMB_HEIGHT = 88;   // 缩略图高度（px）
var pdfRotState = null;          // { file, total, doc, auto:[], angles:[], thumbs:[] }
let pdfSelection = 0;
let pdfRotationRequest = 0;
let pdfSelectionReady = false;
let pdfUploadBusy = false;

function syncPdfUploadButton() {
    const button = document.getElementById("btnUploadPdf");
    if (button) button.disabled = pdfUploadBusy || pdfRotBusy || !pdfSelectionReady;
}

var pdfRotBusy = false;          // 同一页并发 render 会被 pdf.js 拒绝，串行化

function disposePdfRotState() {
    if (pdfRotState && pdfRotState.doc) {
        try { pdfRotState.doc.destroy(); } catch (e) { /* ignore */ }
    }
    pdfRotState = null;
    var panel = document.getElementById('pdfRotPanel');
    if (panel) panel.style.display = 'none';
    var strip = document.getElementById('pdfRotStrip');
    if (strip) strip.innerHTML = '';
    var status = document.getElementById('pdfRotStatus');
    if (status) status.textContent = '';
}

async function preparePdfRotation(file) {
    const request = ++pdfRotationRequest;
    pdfSelectionReady = false;
    syncPdfUploadButton();
    disposePdfRotState();
    if (!file || !window.pdfjsLib) {
        pdfSelectionReady = !!file;
        syncPdfUploadButton();
        return null;
    }
    var panel = document.getElementById('pdfRotPanel');
    var status = document.getElementById('pdfRotStatus');
    if (panel) panel.style.display = '';
    if (status) status.textContent = '正在生成页面缩略图...';
    try {
        var data = await file.arrayBuffer();
        var doc = await withTimeout(window.pdfjsLib.getDocument({
            data: data,
            isEvalSupported: false,
            useWorkerFetch: false
        }).promise, PDF_RENDER_TIMEOUT_MS, '打开 PDF ');
        if (request !== pdfRotationRequest) {
            await doc.destroy();
            return null;
        }
        var shown = Math.min(doc.numPages, PDF_ROT_MAX_PAGES);
        var st = {
            file: file,
            total: doc.numPages,
            doc: doc,
            auto: new Array(shown).fill(0),
            angles: new Array(shown).fill(0),
            thumbs: new Array(shown).fill('')
        };
        pdfRotState = st;
        var autoOn = isAutoRotateOn();
        for (var i = 0; i < shown; i++) {
            var page = await doc.getPage(i + 1);
            var raw = page.getViewport({ scale: 1 });
            var baseRot = (typeof page.rotate === 'number') ? page.rotate : 0;
            st.auto[i] = await decidePageRotation(page, raw.width, raw.height, autoOn, baseRot);
            st.angles[i] = st.auto[i];
            st.thumbs[i] = await renderPdfThumb(page, baseRot, st.angles[i]);
            if (request !== pdfRotationRequest) return null;
            if (status) status.textContent = '正在生成页面缩略图... ' + (i + 1) + '/' + shown;
        }
        renderPdfRotStrip();
        if (status) {
            status.textContent = doc.numPages > shown
                ? ('共 ' + doc.numPages + ' 页，仅前 ' + shown + ' 页可手动调整，其余按自动判定')
                : ('共 ' + doc.numPages + ' 页');
        }
        return st;
    } catch (e) {
        if (request !== pdfRotationRequest) return null;
        disposePdfRotState();
        if (status) status.textContent = '缩略图生成失败：' + (e && e.message ? e.message : e);
        console.warn('[pdf-rot]', e);
        return null;
    } finally {
        if (request === pdfRotationRequest) {
            pdfSelectionReady = currentPdfFile === file;
            syncPdfUploadButton();
        }
    }
}

async function renderPdfThumb(page, baseRot, angle) {
    var base = page.getViewport({ scale: 1, rotation: baseRot });
    var scale = PDF_ROT_THUMB_HEIGHT / Math.max(1, base.height);
    var vp = page.getViewport({ scale: scale, rotation: baseRot + (angle || 0) });
    var canvas = document.createElement('canvas');
    canvas.width = Math.max(1, Math.ceil(vp.width));
    canvas.height = Math.max(1, Math.ceil(vp.height));
    var ctx = canvas.getContext('2d');
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    await withTimeout(page.render({ canvasContext: ctx, viewport: vp }).promise,
        PDF_RENDER_TIMEOUT_MS, '渲染缩略图');
    return canvas.toDataURL('image/jpeg', 0.8);
}

function renderPdfRotStrip() {
    var strip = document.getElementById('pdfRotStrip');
    if (!strip) return;
    if (!pdfRotState) { strip.innerHTML = ''; return; }
    var html = '';
    for (var i = 0; i < pdfRotState.angles.length; i++) {
        var deg = pdfRotState.angles[i] || 0;
        var isAuto = deg === (pdfRotState.auto[i] || 0);
        html += '<div style="flex:0 0 auto;text-align:center;width:96px;">'
            + '<img data-rot-thumb="' + i + '" src="' + pdfRotState.thumbs[i] + '" '
            + 'style="height:' + PDF_ROT_THUMB_HEIGHT + 'px;max-width:96px;border:1px solid #ccc;'
            + 'border-radius:4px;background:#fff;cursor:pointer;" title="点击左转 90°" '
            + 'onclick="rotatePdfPage(' + i + ',-90)">'
            + '<div class="small text-muted" style="margin-top:2px;">第 ' + (i + 1) + ' 页'
            + (isAuto ? '' : ' · 手动') + '</div>'
            + '<div style="white-space:nowrap;">'
            + '<button type="button" class="btn btn-sm btn-outline-secondary" style="padding:0 5px;" '
            + 'onclick="rotatePdfPage(' + i + ',-90)">↺</button>'
            + '<span class="small" style="display:inline-block;width:34px;">' + deg + '°</span>'
            + '<button type="button" class="btn btn-sm btn-outline-secondary" style="padding:0 5px;" '
            + 'onclick="rotatePdfPage(' + i + ',90)">↻</button>'
            + '</div></div>';
    }
    strip.innerHTML = html;
}

async function updatePdfRotations(indices, transform) {
    const state = pdfRotState;
    if (!state || !pdfSelectionReady || pdfRotBusy) return;
    pdfRotBusy = true;
    syncPdfUploadButton();
    try {
        for (const index of indices) {
            if (pdfRotState !== state || index < 0 || index >= state.angles.length) break;
            const angle = transform(state, index);
            try {
                const page = await state.doc.getPage(index + 1);
                const base = typeof page.rotate === 'number' ? page.rotate : 0;
                const thumbnail = await renderPdfThumb(page, base, angle);
                if (pdfRotState !== state) break;
                state.angles[index] = angle;
                state.thumbs[index] = thumbnail;
            } catch (error) {
                if (pdfRotState === state) console.warn('[pdf-rot]', error);
            }
        }
        if (pdfRotState === state) renderPdfRotStrip();
    } finally {
        pdfRotBusy = false;
        syncPdfUploadButton();
    }
}

function rotatePdfPage(index, delta) {
    return updatePdfRotations([index], (state, i) => ((state.angles[i] + (delta || 0)) % 360 + 360) % 360);
}

function rotateAllPdfPages(delta) {
    return updatePdfRotations(pdfRotState?.angles.keys() || [],
        (state, i) => ((state.angles[i] + (delta || 0)) % 360 + 360) % 360);
}

function resetPdfPageRotations() {
    return updatePdfRotations(pdfRotState?.angles.keys() || [], (state, i) => state.auto[i] || 0);
}

function manualRotationFor(pageNum, pdfFile) {
    if (!pdfRotState || pdfRotState.file !== pdfFile) return null;
    var a = pdfRotState.angles[pageNum - 1];
    return (typeof a === 'number') ? a : null;
}

async function renderPdfLocally(pdfFile, onProgress, autoRotate, rotation) {
    if (autoRotate === undefined) autoRotate = true;
    var data = await pdfFile.arrayBuffer();
    var pdf = await withTimeout(window.pdfjsLib.getDocument({
        data: data,
        isEvalSupported: false,
        useWorkerFetch: false
    }).promise, PDF_RENDER_TIMEOUT_MS, '打开 PDF ');

    var total = pdf.numPages;
    var images = [];
    var rotatedPages = [];
    if (total < 1 || total > 200) { await pdf.destroy(); throw new Error('仅支持 1～200 页，请拆分 PDF'); }
    var stagedBytes = 0;

    try {
        for (var p = 1; p <= total; p++) {
            var page = await pdf.getPage(p);
            var raw = page.getViewport({ scale: 1 });

            // 关键：笔记页的画布是固定的 CANVAS_W×CANVAS_H（比例对齐 App 可视区），
            // 图片超出部分会被裁掉。所以整页要等比缩放后完整放进画布。
            // 留白多少、底色、左右/上下对齐由 PAGE_FIT 控制（见文件上方）。
            var canvas = document.createElement('canvas');
            canvas.width = CANVAS_W;
            canvas.height = CANVAS_H;
            var ctx = canvas.getContext('2d');
            ctx.fillStyle = PAGE_FIT.bg;
            ctx.fillRect(0, 0, canvas.width, canvas.height);

            // 自动旋转：raw 已经包含 PDF 自带的 /Rotate，这里按内容判朝向，只叠加 0/90/180/270
            var baseRot = (typeof page.rotate === 'number') ? page.rotate : 0;
            // 用户在上传面板里逐页调过的角度优先；没调过才用自动判定
            var extraRot = rotation ? (rotation.angles[p - 1] ?? null) : manualRotationFor(p, pdfFile);
            if (extraRot === null) {
                extraRot = await decidePageRotation(page, raw.width, raw.height, autoRotate, baseRot, rotation?.fillRotate);
            }
            // 转 90/270 时长宽互换，缩放比例要按转完之后的方向算，否则页面会缩得很小
            var fitW = (extraRot % 180) ? raw.height : raw.width;
            var fitH = (extraRot % 180) ? raw.width : raw.height;
            // 先按 PAGE_FIT.margin 收出可用区域，再等比缩放，保证整页完整可见、不被裁切
            // 可用区域 = 画布 − 安全边 − 统一留白；页面在其中等比缩放，再按 align 摆放
            var marginPx = Math.round(Math.min(CANVAS_W, CANVAS_H) * PAGE_FIT.margin);
            var inL = Math.round(CANVAS_W * PAGE_SAFE.left) + marginPx;
            var inR = Math.round(CANVAS_W * PAGE_SAFE.right) + marginPx;
            var inT = Math.round(CANVAS_H * PAGE_SAFE.top) + marginPx;
            var inB = Math.round(CANVAS_H * PAGE_SAFE.bottom) + marginPx;
            var availW = Math.max(1, CANVAS_W - inL - inR);
            var availH = Math.max(1, CANVAS_H - inT - inB);
            var fit = Math.min(availW / fitW, availH / fitH);
            var viewport = extraRot
                ? page.getViewport({ scale: fit, rotation: baseRot + extraRot })
                : page.getViewport({ scale: fit });
            if (extraRot) rotatedPages.push(p);
            var dx = inL + Math.round(pageAlignOffset(availW - viewport.width, PAGE_FIT.alignX));
            var dy = inT + Math.round(pageAlignOffset(availH - viewport.height, PAGE_FIT.alignY));
            if (dx < 0) { dx = 0; }
            if (dy < 0) { dy = 0; }

            var renderOpts = {
                canvasContext: ctx,
                viewport: viewport,
                transform: (dx || dy) ? [1, 0, 0, 1, dx, dy] : null
            };
            if (!renderOpts.transform) { delete renderOpts.transform; }

            await withTimeout(page.render(renderOpts).promise, PDF_RENDER_TIMEOUT_MS, '渲染第 ' + p + ' 页');

            var blob = await new Promise(function (resolve) {
                canvas.toBlob(function (b) { resolve(b); }, 'image/webp', PAGE_FIT.quality);
            });
            if (!blob) {
                // 少见的兜底：浏览器不支持 webp 编码时退回 jpeg。
                // 对象名（NOTE_PAGE_IMAGE）结尾固定 .webp、模板里也这么引用，改不了名，
                // 所以这里留一条日志，出问题时能立刻确认走的是这条路径。
                console.warn('[pdf-upload] 第 ' + p + ' 页 webp 编码失败，已退回 jpeg（对象名仍为 .webp）');
                blob = await new Promise(function (resolve) {
                    canvas.toBlob(function (b) { resolve(b); }, 'image/jpeg', PAGE_FIT.quality);
                });
            }
            if (!blob) throw new Error('第 ' + p + ' 页渲染失败');

            // 缩略图用 PNG（预览里显示的就是它）
            var pngBlob = await new Promise(function (resolve) {
                canvas.toBlob(function (b) { resolve(b); }, 'image/png');
            });

            stagedBytes += blob.size + (pngBlob?.size || 0);
            if (stagedBytes > 768 * 1024 * 1024) throw new Error('暂存页图过大，请拆分 PDF');
            images.push({ pageNum: p, blob: blob, pngBlob: pngBlob, url: 'local://page/' + p });
            if (onProgress) onProgress(p / total * 0.95, p, total);
        }
    } finally {
        try { pdf.destroy(); } catch (e) { /* ignore */ }
    }

    if (onProgress) onProgress(1.0, total, total);
    // 附带本次的旋转情况，便于日志/提示（数组上挂属性，不改变 images 的数组形态）
    images.rotatedPages = rotatedPages;
    images.autoRotate = autoRotate;
    return images;
}

// 生成一张“无网址”的占位缩略图（仅在拿不到第 1 页 PNG 时兜底）。
// 模板自带的 screenshot.png 左下角有 https://zytb.loshop.com.cn 与署名，
// 这里改用 canvas 现画，内容只保留一句说明，不引用任何外部资源。
function makePlaceholderPng() {
    return new Promise(function (resolve) {
        var W = 2200, H = 1309;
        var canvas = document.createElement('canvas');
        canvas.width = W;
        canvas.height = H;
        var ctx = canvas.getContext('2d');
        ctx.fillStyle = '#808080';
        ctx.fillRect(0, 0, W, H);
        ctx.fillStyle = '#ffffff';
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        ctx.font = 'bold 62px "Microsoft YaHei", "PingFang SC", sans-serif';
        ctx.fillText('这一页的缩略图未能生成', W / 2, H / 2 - 70);
        ctx.font = '44px "Microsoft YaHei", "PingFang SC", sans-serif';
        ctx.fillText('打开笔记后逐页加载即可正常显示', W / 2, H / 2 + 40);
        canvas.toBlob(function (b) { resolve(b); }, 'image/png');
    });
}

async function convertPdfToImagesServer(pdfFile, onProgress) {
    // 方案：直接上传 PDF 到 pdf2img.zyai.cc，获取转换后的图片 URL 列表
    var formData = new FormData();
    formData.append('file', pdfFile, pdfFile.name);

    if (onProgress) {
        onProgress(0.1, 0, 1);
    }

    var resp = await fetch('https://pdf2img.zyai.cc/upload', {
        method: 'POST',
        body: formData
    });

    if (!resp.ok) {
        throw new Error('PDF转图片失败: HTTP ' + resp.status);
    }

    var result = await resp.json();
    // 返回格式: { imgPaths: ["url1", "url2", ...] }
    if (!result.imgPaths || !Array.isArray(result.imgPaths)) {
        throw new Error('PDF转图片返回格式错误: ' + JSON.stringify(result));
    }

    var imgPaths = result.imgPaths;
    if (!imgPaths.length) {
        throw new Error('转换服务没有返回任何页面图片（可能是 PDF 内容为空或该服务异常）');
    }
    var images = [];

    for (var i = 0; i < imgPaths.length; i++) {
        if (onProgress) {
            onProgress((i + 1) / imgPaths.length * 0.9, i + 1, imgPaths.length);
        }

        // OSS 上的页面图没有 CORS 头，必须走代理（本地 5005 优先）
        var blob;
        try {
            blob = await fetchViaProxy(imgPaths[i], { image: true });
        } catch (e) {
            throw new Error('下载第 ' + (i + 1) + ' 页图片失败：' + ((e && e.message) || e));
        }

        // 转为 webp（如果原图不是 webp）
        if (blob.type !== 'image/webp') {
            blob = await convertBlobToWebp(blob);
        }

        images.push({
            pageNum: i + 1,
            blob: blob,
            url: imgPaths[i]
        });
    }

    if (onProgress) {
        onProgress(1.0, imgPaths.length, imgPaths.length);
    }

    return images;
}

/**
 * 把任意图片 blob 重新编码成 PNG（用于生成笔记缩略图，替代模板占位图）
 */
async function toPngBlob(blob) {
    var url = URL.createObjectURL(blob);
    try {
        var img = await new Promise(function (resolve, reject) {
            var i = new Image();
            i.onload = function () { resolve(i); };
            i.onerror = function () { reject(new Error('图片解码失败')); };
            i.src = url;
        });
        var canvas = document.createElement('canvas');
        canvas.width = img.width;
        canvas.height = img.height;
        canvas.getContext('2d').drawImage(img, 0, 0);
        return await new Promise(function (resolve) {
            canvas.toBlob(function (b) { resolve(b); }, 'image/png');
        });
    } finally {
        URL.revokeObjectURL(url);
    }
}

/**
 * 将图片 blob 转为 webp 格式
 */
async function convertBlobToWebp(blob) {
    return new Promise(function(resolve, reject) {
        var img = new Image();
        var url = URL.createObjectURL(blob);

        img.onload = function() {
            var canvas = document.createElement('canvas');
            canvas.width = img.width;
            canvas.height = img.height;
            var ctx = canvas.getContext('2d');
            ctx.drawImage(img, 0, 0);

            canvas.toBlob(function(webpBlob) {
                URL.revokeObjectURL(url);
                if (webpBlob && webpBlob.type === 'image/webp') {
                    resolve(webpBlob);
                } else {
                    // webp 不支持，返回原图
                    resolve(blob);
                }
            }, 'image/webp', 0.85);
        };

        img.onerror = function() {
            URL.revokeObjectURL(url);
            reject(new Error('图片解码失败'));
        };

        img.src = url;
    });
}

// ==================== MD5计算 ====================

async function blobToMd5(blob) {
    var buffer = await blob.arrayBuffer();
    var wordArray = CryptoJS.lib.WordArray.create(buffer);
    return CryptoJS.MD5(wordArray).toString().toUpperCase();
}

// ==================== 笔记模板的资源摘要链（对齐「中育Toolbox 应用版」） ====================
//
// 模板是二进制结构，出厂时写死了示例资源的 SHA-256：
//   router.bin → 记着 file.bin / matrix.bin / command.bin 的摘要
//   file.bin   → 记着该页图片的摘要
// 把模板原样上传，App 按摘要找到的仍是模板里那张示例图，于是笔记能「显示」，
// 却无法被导出或用别的应用打开。应用版（NoteView 的 rt()/Ge()）在每页上传前
// 都会把这条链改写成当页真实图片的摘要，这里照做。
var NOTE_TEMPLATE_UUID = 'a888b5fb-e65d-4611-a3af-1f80a0fb6ced';
var NOTE_FILE_BIN = NOTE_TEMPLATE_UUID + '/a2b4fb47-3623-45be-9fe9-57fc62e66651_file.bin';
var NOTE_ROUTER_BIN = NOTE_TEMPLATE_UUID + '/router.bin';
var NOTE_PAGE_IMAGE = 'B466246B6F67160E63431159941CD9A9screenCaptureb59d24b6-00fa-4f53-bc4f-1df255a5101a.webp';

async function sha256Hex(blob) {
    var buffer = await blob.arrayBuffer();
    if (!(window.crypto && window.crypto.subtle)) {
        // 个别环境（某些 file:// 场景）没有 SubtleCrypto，退回页面已加载的 CryptoJS
        return CryptoJS.SHA256(CryptoJS.lib.WordArray.create(new Uint8Array(buffer))).toString();
    }
    var digest = await window.crypto.subtle.digest('SHA-256', buffer);
    return Array.from(new Uint8Array(digest)).map(function (b) {
        return ('0' + b.toString(16)).slice(-2);
    }).join('');
}

// 替换 bin 中唯一一处 64 位十六进制摘要。oldHash 用来在 router.bin 的
// 三个摘要里精确定位「file.bin」那一个（其余两个属于 matrix/command）。
async function replaceTemplateHash(blob, newHash, oldHash) {
    var bytes = new Uint8Array(await blob.arrayBuffer());
    var text = '';
    for (var i = 0; i < bytes.length; i++) text += String.fromCharCode(bytes[i]);
    var re = oldHash ? new RegExp(oldHash, 'g') : /[0-9a-f]{64}/g;
    var hits = Array.from(text.matchAll(re));
    if (hits.length !== 1) {
        throw new Error('笔记模板中的资源摘要结构无效（匹配 ' + hits.length + ' 处）');
    }
    var patched = bytes.slice();
    patched.set(new TextEncoder().encode(newHash), hits[0].index);
    return new Blob([patched], { type: blob.type || 'application/octet-stream' });
}

async function patchTemplatesForPage(templates, pageImageBlob) {
    var out = Object.assign({}, templates);
    var oldFileHash = await sha256Hex(out[NOTE_FILE_BIN]);
    out[NOTE_FILE_BIN] = await replaceTemplateHash(
        out[NOTE_FILE_BIN], await sha256Hex(pageImageBlob));
    out[NOTE_ROUTER_BIN] = await replaceTemplateHash(
        out[NOTE_ROUTER_BIN], await sha256Hex(out[NOTE_FILE_BIN]), oldFileHash);
    return out;
}

// ==================== 文件选择处理 ====================

// PDF 内容校验：真读一下文件头，别只信 MIME / 扩展名。
// 原来 `file.type.includes('pdf') || name.endsWith('.pdf')` 会把「把 .docx 改成 .pdf」
// 的文件放进来，要等 pdf.js 解析时才炸，报错也看不懂。PDF 规范允许 %PDF- 前有少量字节，
// 所以在前 1KB 里找魔数即可。
var PDF_MAGIC = '%PDF-';
async function looksLikePdf(file) {
    try {
        var buf = await file.slice(0, 1024).arrayBuffer();
        var bytes = new Uint8Array(buf);
        var head = '';
        for (var i = 0; i < bytes.length; i++) head += String.fromCharCode(bytes[i]);
        return head.indexOf(PDF_MAGIC) >= 0;
    } catch (e) {
        return false;
    }
}

// 文件大小上限：50MB（只对 PDF 源文件生效，转成页面图后与它无关）
var PDF_MAX_BYTES = 50 * 1024 * 1024;

async function handlePdfSelect(event) {
    preparedPdfPages = null;
    var file = event.target.files[0];
    const selection = ++pdfSelection;
    ++pdfRotationRequest;
    pdfSelectionReady = false;
    currentPdfFile = null;
    disposePdfRotState();
    syncPdfUploadButton();
    const info = document.getElementById('pdfFileInfo');
    if (info) info.replaceChildren();
    if (!file) return;

    // 被拒时清空 input：否则再次选同一个文件不会触发 change，用户会以为界面卡死
    function reject(msg) {
        swal(msg);
        try { event.target.value = ''; } catch (e) { }
        currentPdfFile = null;
        var el = document.getElementById('pdfFileInfo');
        if (el) el.innerHTML = '';
    }

    if (!file.size) return reject('文件是空的（0 字节），请重新选择');
    if (file.size > PDF_MAX_BYTES) return reject('PDF文件不能超过50MB');

    // 名字/类型像 PDF 但内容不是 → 给可操作的提示；完全不像 → 只说选错格式
    var byName = /\.pdf$/i.test(file.name) || String(file.type || '').toLowerCase().indexOf('pdf') >= 0;
    const validPdf = await looksLikePdf(file);
    if (selection !== pdfSelection) return;
    if (!validPdf) {
        return reject(byName
            ? '这个文件不是有效的 PDF（常见于把 Word / 图片直接改名成 .pdf）。请用「另存为 PDF」或「打印 → 另存为 PDF」重新导出后再上传。'
            : '请选择 PDF 文件');
    }

    currentPdfFile = file;
    var nameInput = document.getElementById('pdfNoteName');
    if (nameInput && !nameInput.value) {
        nameInput.value = file.name.replace(/\.pdf$/i, '');
    }
    var fileInfo = document.getElementById('pdfFileInfo');
    if (fileInfo) {
        fileInfo.textContent = '已选择：' + file.name + '（' + formatFileSize(file.size) + '）';
    }
    // 生成逐页缩略图：自动判定只给默认角度，用户可以在上传前逐页改
    try {
        await preparePdfRotation(file);
    } catch (e) {
        console.warn('[pdf-rot] 缩略图准备失败', e);
    }
}

// ==================== Token验证 ====================

function isTokenValid() {
    var token = localStorage.getItem('token');
    if (!token) return false;
    try {
        var payload = JSON.parse(atob(token.split('.')[1]));
        return payload.exp && payload.exp > (Date.now() / 1000 + 300);
    } catch (e) { return false; }
}

async function getUserId() {
    var token = localStorage.getItem('token');
    try {
        var payload = JSON.parse(atob(token.split('.')[1]));
        return payload.sub || payload.nameid || payload.userId || '';
    } catch (e) { return ''; }
}

// ==================== 主流程 ====================

// The manual preview and upload share one batch of immutable encoded blobs.
let preparedPdfPages;
async function validatedPdfPages(file, angles, autoRotate, fillRotate, progress) {
    const key = JSON.stringify([angles, autoRotate, fillRotate]);
    if (preparedPdfPages?.file === file && preparedPdfPages.key === key) return preparedPdfPages.promise;
    const entry = { file, key, promise: null };
    entry.promise = (async () => {
        const pages = await convertPdfToImages(file, progress, autoRotate, { angles, fillRotate });
        if (!pages.length || pages.length > 200) throw new Error('仅支持 1～200 页，请拆分 PDF');
        let bytes = 0;
        for (const [i, page] of pages.entries()) {
            try {
                if (page.blob?.type !== 'image/webp') throw new Error('WebP 编码失败');
                if (!page.pngBlob) page.pngBlob = await toPngBlob(page.blob);
                if (page.pngBlob?.type !== 'image/png') throw new Error('PNG 编码失败');
                bytes += page.blob.size + page.pngBlob.size;
                if (bytes > 768 * 1024 * 1024) throw new Error('暂存页图过大，请拆分 PDF');
                for (const image of [page.blob, page.pngBlob]) {
                    const bitmap = await createImageBitmap(image);
                    try {
                        if (!bitmap.width || !bitmap.height || (page.width && (bitmap.width !== page.width || bitmap.height !== page.height)))
                            throw new Error('图片尺寸不一致');
                        page.width = bitmap.width; page.height = bitmap.height;
                    } finally { bitmap.close(); }
                }
            } catch (error) { throw new Error(`第 ${i + 1} 页未通过图片校验：${error.message}`); }
        }
        return pages;
    })();
    preparedPdfPages = entry;
    try { return await entry.promise; }
    catch (error) { if (preparedPdfPages === entry) preparedPdfPages = null; throw error; }
}

async function previewFinalPdfPages() {
    if (!pdfSelectionReady || pdfRotBusy || !currentPdfFile) { swal('请先选择 PDF 并等待预览就绪'); return; }
    if (typeof window.pdfjsLib?.getDocument !== 'function') { swal('本机 PDF 渲染组件未加载，无法离线预览'); return; }
    const file = currentPdfFile;
    const angles = pdfRotState?.file === file ? [...pdfRotState.angles] : [];
    const pane = window.pagePreview.open(file.name, '本机预览 · 不会提交笔记');
    try {
        const pages = await validatedPdfPages(file, angles, isAutoRotateOn(), isFillRotateOn());
        pane.show(pages, (page, format) => format === 'png' ? pages[page - 1].pngBlob : pages[page - 1].blob,
            '按当前旋转设置编码；设置不变时上传复用同一批图片');
    } catch (error) { pane.show([], null, error.message); }
}

async function uploadPdfAsNote() {
    if (!pdfSelectionReady || pdfRotBusy) { swal('请先选择 PDF 并等待预览就绪'); return; }
    const result = await uploadPdfFile(currentPdfFile, document.getElementById('pdfNoteName').value.trim(),
        generateCustomFileId(), pdfRotState?.file === currentPdfFile ? [...pdfRotState.angles] : []);
    if (!result.ok) swal('失败', result.error, 'error');
    else swal('成功', '笔记"' + result.title + '"已保存，共 ' + result.pages + ' 页', 'success');
    return result;
}

// Both the button and CDP upload use this entry point. Each call owns its file and pages.
async function uploadPdfFile(file, noteName, customFileId, angles = []) {
    if (pdfUploadBusy) return {ok: false, error: '已有 PDF 正在上传'};
    if (!file || !noteName) return {ok: false, error: '请选择 PDF 并输入笔记名称'};
    if (typeof customFileId !== 'string' || !/^[\w-]{8,100}$/.test(customFileId)) {
        return {ok: false, error: '笔记 ID 无效'};
    }
    if (!localStorage.getItem('token') || !isTokenValid()) {
        return {ok: false, error: '请先登录，或重新登录后再上传'};
    }
    pdfUploadBusy = true;
    syncPdfUploadButton();
    const rotation = {angles: [...angles], fillRotate: isFillRotateOn()};
    const autoRotate = isAutoRotateOn();
    let registrationStarted = false;
    try {
        // 步骤1：加载模板文件
        updatePdfProgress(5, '正在加载模板文件...');
        var templates = await loadTemplateFiles();

        // 步骤2：PDF转图片
        updatePdfProgress(15, autoRotate ? '正在转换PDF（自动旋转已开启）...' : '正在转换PDF...');
        const pages = await validatedPdfPages(file, rotation.angles, autoRotate, rotation.fillRotate, function(p, c, t) {
            updatePdfProgress(15 + p * 30, '转换PDF：第 ' + c + '/' + t + ' 页');
        });
        if (pages.rotatedPages && pages.rotatedPages.length) {
            updatePdfProgress(46, '已旋转 ' + pages.rotatedPages.length + ' 页：第 '
                + pages.rotatedPages.join('、') + ' 页');
        }

        var userId = await getUserId();
        var todayStr = new Date().toISOString().slice(0, 10).replace(/-/g, '');
        var timestamp = new Date().toLocaleString('zh-CN', {
            year: 'numeric', month: '2-digit', day: '2-digit',
            hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: false
        }).replace(/\//g, '-').replace(/ /g, ' ');

        // 步骤3：上传模板文件到OSS
        updatePdfProgress(50, '正在上传模板文件...');
        
        // 先生成 ossPageHash（用于模板文件路径）
        var ossPageHash = generatePageHash();
        var uuid = 'a888b5fb-e65d-4611-a3af-1f80a0fb6ced';
        
        // App 的约定：每一页的资源都放在「笔记目录/页目录/文件名」下，
        // 因此模板文件要按页各存一份（它们很小），不能共用 ossPageHash 目录。
        var templateBlobs = Object.assign({}, templates);

        // 从本次上传返回的 URL 获取 OSS 入口，避免切换学校时复用上次的桶。
        updatePdfProgress(52, '正在获取OSS配置...');
        var routerUrl = await uploadToOss(templates['page_router.bin'], userId, customFileId, ossPageHash + '/page_router.bin');
        var ossRoot = new URL(routerUrl).origin + '/';

        // 模板文件不再共用一份，改为在下面的按页循环里逐页上传

        // 步骤4：上传每页图片并构建 resourceList
        updatePdfProgress(65, '正在上传图片...');
        var resourceList = [];
        // uploadFile 可能因服务端策略的日期口径不同而改用 UTC 日期，
        // 这里跟随它实际写入的日期，否则 ossBase / 笔记 fileUrl 会和对象路径对不上。
        if (window.ossDateStr) { todayStr = window.ossDateStr; }
        // ossBase 不包含 ossPageHash，模板文件和图片文件的路径不同
        var ossBase = ossRoot + 'note_v2/res/' + userId + '/' + todayStr + '/' + customFileId;

        // 缩略图：每一页都要有自己的 screenshot.png（App 按 页目录/文件名 逐页取），
        // 用该页的 PNG 渲染结果，md5 也按该页实际内容算。
        var shotMd5 = null;

        for (var pageIndex = 0; pageIndex < pages.length; pageIndex++) {
            var pageHash = generatePageHash();
            var pageBase = '/storage/emulated/0/Android/data/com.friday.cloudsnote/userNote/' + userId + '/note/' + customFileId + '/' + pageHash;

            // 上传当前页图片（webp 格式，文件名固定）
            var imgFilename = pageHash + '/' + NOTE_PAGE_IMAGE;
            var imgBlob = pages[pageIndex].blob;

            // 每页先按当页图片改写模板里的 SHA-256 摘要链，再上传模板。
            // 改的是这一页的副本，不会污染缓存中的出厂模板。
            var pageTemplates = await patchTemplatesForPage(templateBlobs, imgBlob);

            // 先把本页要传的对象收齐，再并发上传（原来逐个 await，一页 16 次串行）
            var pageUploads = [{ path: imgFilename, blob: imgBlob }];

            // 模板按应用版的目录结构逐页各存一份：page_router.bin 在页目录根，
            // 其余在 <uuid>/ 下（page_router.bin 内部就引用了这个 uuid 目录）。
            // 页目录根另留一份扁平副本，兼容此前「fileUrl + 页目录 + 文件名」的取法。
            var templateNames = Object.keys(pageTemplates);
            for (var tk = 0; tk < templateNames.length; tk++) {
                var tName = templateNames[tk];
                var tBase = tName.split('/').pop();
                pageUploads.push({ path: pageHash + '/' + tName, blob: pageTemplates[tName] });
                if (tName !== tBase) {
                    pageUploads.push({ path: pageHash + '/' + tBase, blob: pageTemplates[tName] });
                }
            }

            // 缩略图：每页都用自己的真实渲染结果；<uuid>/ 下与页目录根各一份。
            var shotBlob = pages[pageIndex].pngBlob || null;
            if (!shotBlob) {
                try { shotBlob = await toPngBlob(imgBlob); } catch (e) { shotBlob = null; }
            }
            if (!shotBlob) {
                try { shotBlob = await makePlaceholderPng(); } catch (e) { shotBlob = null; }
            }
            if (!shotBlob) shotBlob = imgBlob;   // 兜底：至少保证这条资源有对象可下
            pageUploads.push({ path: pageHash + '/' + NOTE_TEMPLATE_UUID + '/screenshot.png', blob: shotBlob });
            pageUploads.push({ path: pageHash + '/screenshot.png', blob: shotBlob });

            updatePdfProgress(65 + (pageIndex / Math.max(1, pages.length)) * 15,
                '正在上传第 ' + (pageIndex + 1) + '/' + pages.length + ' 页（' + pageUploads.length + ' 个对象）...');
            await uploadMany(pageUploads, userId, customFileId);

            // 只检查将登记为页面图和缩略图的两个图片对象；其它模板二进制不参与页面显示。
            await verifyUploadedImage(
                ossBase + '/' + pageHash + '/' + NOTE_PAGE_IMAGE,
                imgBlob, pageIndex, '页面图片'
            );
            await verifyUploadedImage(
                ossBase + '/' + pageHash + '/' + NOTE_TEMPLATE_UUID + '/screenshot.png',
                shotBlob, pageIndex, '缩略图'
            );

            // 9 条资源行，与应用版一致：id 是 App 本地路径、ossImageUrl 是 OSS 路径、
            // md5 全部按真实字节算、resourceType 用固定语义（1=模板 bin / 2=缩略图 / 0=页面图）。
            var pageEntries = [
                { rel: 'page_router.bin', blob: pageTemplates['page_router.bin'], type: 1, ossRel: 'page_router.bin' },
                { rel: NOTE_TEMPLATE_UUID + '/059848e4-1971-47fb-9e47-517266cdef05_matrix.bin', type: 1 },
                { rel: NOTE_FILE_BIN, type: 1 },
                { rel: NOTE_TEMPLATE_UUID + '/e339e39b-64d9-4de0-bfaa-dace2a3f8e7d_command.bin', type: 1 },
                { rel: NOTE_TEMPLATE_UUID + '/header.bin', type: 1 },
                { rel: NOTE_ROUTER_BIN, type: 1 },
                { rel: NOTE_TEMPLATE_UUID + '/screenshot.png', blob: shotBlob, type: 2 },
                { rel: NOTE_TEMPLATE_UUID + '/snapshot.bin', type: 1 },
                { rel: 'res/image/' + NOTE_PAGE_IMAGE, blob: imgBlob, type: 0, ossRel: NOTE_PAGE_IMAGE }
            ];
            for (var ei = 0; ei < pageEntries.length; ei++) {
                var e = pageEntries[ei];
                var eBlob = e.blob || pageTemplates[e.rel];
                if (!eBlob) throw new Error('缺少模板资源: ' + e.rel);
                resourceList.push({
                    id: pageBase + '/' + e.rel,
                    fileId: customFileId,
                    pageName: pageBase,
                    pageIndex: pageIndex,
                    md5: await blobToMd5(eBlob),
                    resourceType: e.type,
                    ossImageUrl: ossBase + '/' + pageHash + '/' + (e.ossRel || e.rel),
                    createTimeStamp: timestamp,
                    updateTimeStamp: timestamp,
                    toBeUploaded: false,
                    wasDeleted: false
                });
            }

            updatePdfProgress(65 + (pageIndex + 1) / pages.length * 25,
                '已上传第 ' + (pageIndex + 1) + '/' + pages.length + ' 页');
        }

        // 步骤5：保存资源
        updatePdfProgress(92, '正在保存资源...');
        await saveResourceList(userId, resourceList);
        await verifyRegisteredResources(customFileId, resourceList);

        // 步骤6：保存笔记
        updatePdfProgress(97, '正在保存笔记...');
        registrationStarted = true;
        await saveNote(userId, customFileId, noteName, todayStr, ossRoot);

        updatePdfProgress(100, '上传完成！');
        pdfImages = pages;
        return {ok: true, fileId: customFileId, pages: pages.length, title: noteName};
    } catch (error) {
        console.error(error);
        updatePdfProgress(0, '失败：' + error.message);
        return {ok: false, pending: registrationStarted, error: error.message};
    } finally {
        pdfUploadBusy = false;
        syncPdfUploadButton();
    }
}

// ==================== 保存资源/笔记 ====================

async function saveResourceList(userId, resourceList) {
    var token = localStorage.getItem('token');
    // 与 api.py addOrUpdateResource 一致：直接加密数组
    var plainData = JSON.stringify(resourceList);
    var data = codeUtilsEncode(plainData);

    var resp = await fetch(window.API_BASE_URL + '/CloudNotes/api/Resources/AddOrUpdate', {
        method: 'POST',
        headers: {
            'Authorization': 'Bearer ' + token,
            'Content-Type': 'application/json; charset=UTF-8',
            'Connection': 'Keep-Alive'
        },
        body: data
    });
    var result = await resp.json();
    if (result.code !== 0) throw new Error('保存资源失败: ' + JSON.stringify(result));
    return result;
}

async function saveNote(userId, customFileId, fileName, todayStr, ossRoot) {
    const token = localStorage.getItem('token');
    if (!token) throw new Error('请先登录后再上传 PDF');

    var fileUrl = ossRoot + 'note_v2/res/' + userId + '/' + todayStr + '/' + customFileId + '/';
    var plainData = JSON.stringify({
        fileId: customFileId,
        fileName: fileName,
        parentId: '0',
        type: '12',
        fileUrl: fileUrl
    });
    var data = codeUtilsEncode(plainData);

    var resp = await fetch(window.API_BASE_URL + '/CloudNotes/api/Notes/AddOrUpdate', {
        method: 'POST',
        headers: {
            'Authorization': 'Bearer ' + token,
            'Content-Type': 'application/json; charset=UTF-8',
            'Connection': 'Keep-Alive'
        },
        body: data
    });
    var result = await resp.json();
    if (result.code !== 0) throw new Error('保存笔记失败: ' + JSON.stringify(result));
    return result;
}

// ==================== 工具函数 ====================

function updatePdfProgress(percent, text) {
    var bar = document.getElementById('pdfProgress');
    var txt = document.getElementById('pdfProgressText');
    if (bar) {
        bar.style.width = percent + '%';
        bar.className = percent < 100
            ? 'progress-bar progress-bar-striped progress-bar-animated'
            : 'progress-bar bg-success';
    }
    if (txt) txt.textContent = text || (percent + '%');
}

function formatFileSize(bytes) {
    if (bytes < 1024) return bytes + ' B';
    if (bytes < 1048576) return (bytes / 1024).toFixed(2) + ' KB';
    return (bytes / 1048576).toFixed(2) + ' MB';
}

// ==================== 预览 ====================

async function previewPdfImages() {
    var container = document.getElementById('pdfPreviewContainer');
    if (!container || pdfImages.length === 0) return;
    container.innerHTML = '';
    var count = Math.min(5, pdfImages.length);
    for (var i = 0; i < count; i++) {
        var url = URL.createObjectURL(pdfImages[i].blob);
        var img = document.createElement('img');
        img.src = url;
        img.className = 'img-fluid mb-2';
        img.style.maxHeight = '200px';
        img.alt = '第' + (i + 1) + '页';
        var div = document.createElement('div');
        div.className = 'text-center mb-2';
        div.innerHTML = '<small>第' + (i + 1) + '页</small><br>';
        div.appendChild(img);
        container.appendChild(div);
    }
    if (pdfImages.length > 5) {
        var p = document.createElement('p');
        p.className = 'text-muted';
        p.textContent = '...还有' + (pdfImages.length - 5) + '页';
        container.appendChild(p);
    }
}

// ==================== 下载 ====================

function downloadPdfImages() {
    if (pdfImages.length === 0) { swal('没有可下载的文件'); return; }
    if (typeof JSZip === 'undefined') { swal('JSZip未加载'); return; }
    var zip = new JSZip();
    for (var i = 0; i < pdfImages.length; i++) {
        var fname = 'page_' + String(i + 1).padStart(3, '0') + '.jpg';
        zip.file(fname, pdfImages[i].blob);
    }
    zip.generateAsync({ type: 'blob' }).then(function(blob) {
        var a = document.createElement('a');
        a.href = URL.createObjectURL(blob);
        a.download = (document.getElementById('pdfNoteName').value.trim() || 'pdf_note') + '.zip';
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
    });
}
