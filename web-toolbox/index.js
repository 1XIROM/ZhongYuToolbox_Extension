(() => {
    // Bootstrap 5 不再自带 jQuery 插件，页面里仍保留 $(sel).modal('show') 这类旧写法；
    // 这里补一个最小适配层：缺插件时转调 BS5 原生 API，避免 TypeError 打断后面的初始化。
    (function () {
        if (!window.jQuery || typeof bootstrap === "undefined") return;
        var map = { modal: "Modal", tab: "Tab", collapse: "Collapse", tooltip: "Tooltip", popover: "Popover", carousel: "Carousel" };
        Object.keys(map).forEach(function (fn) {
            if (jQuery.fn[fn]) return;
            jQuery.fn[fn] = function (action) {
                var Klass = window.bootstrap[map[fn]];
                return this.each(function () {
                    if (!Klass) return;
                    var inst = Klass.getOrCreateInstance ? Klass.getOrCreateInstance(this) : new Klass(this);
                    if (typeof action === "string" && typeof inst[action] === "function") inst[action]();
                });
            };
        });
    })();
    // 头像兜底：旧版本把默认头像指向第三方 CDN（anilist.co），这里统一改回本地资源
    function avatarSrc() {
        var p = "";
        try { p = localStorage.getItem("photo") || ""; } catch (e) {}
        if (!p || /anilist\.co/.test(p)) return "default-avatar.svg";
        return p;
    }
    // 直连学校开关（2026-11-15）：默认把主 API 指向学校源站，不再经作者服务器中转。
    // 一键回退：控制台执行 localStorage.setItem("useSchoolDirect","0") 后刷新。
    window.SCHOOL_DIRECT = localStorage.getItem("useSchoolDirect") !== "0";
    window.SCHOOL_API_BASE = "http://sxz.api.zykj.org";
    window.RELAY_API_BASE = "https://zyapi.loshop.com.cn";
    // 迁移：已登录浏览器可能存着旧的中转地址，直连模式下换回对应学校源站。
    // 若用户手动设了别的学校地址，则原样保留（不做覆盖）。
    (function () {
        var back = {
            "https://zyapi.loshop.com.cn": "http://sxz.api.zykj.org",
            "https://zyapi-sxzsyxx.loshop.com.cn": "http://sxzsyxx.api.zykj.org",
            "https://zyapi-bjbsz.loshop.com.cn": "http://bjbsz.api2.zykj.org"
        };
        var schoolHosts = ["http://sxz.api.zykj.org",
            "http://sxzsyxx.api.zykj.org", "http://bjbsz.api2.zykj.org"];
        ["apiBaseUrl", "apiBaseOrigin"].forEach(function (k) {
            try {
                var v = localStorage.getItem(k);
                if (!v) return;
                if (window.SCHOOL_DIRECT && back[v]) {
                    localStorage.setItem(k, back[v]);          // 旧中转地址 -> 学校源站
                } else if (!window.SCHOOL_DIRECT &&
                        schoolHosts.indexOf(v.replace(/\/+$/, "")) >= 0) {
                    localStorage.removeItem(k);                 // 回退：清掉学校地址，让默认值生效
                }
            } catch (e) { /* localStorage 不可用时忽略 */ }
        });
    })();
    window.API_BASE_URL = localStorage.getItem("apiBaseUrl")
        || (window.SCHOOL_DIRECT ? window.SCHOOL_API_BASE : window.RELAY_API_BASE);
    window.API_BASE_BASE_URL = localStorage.getItem("apiBaseOrigin")
        || (window.SCHOOL_DIRECT ? window.SCHOOL_API_BASE : window.RELAY_API_BASE);
    // 旧中转 https://zytbdownloadagent.loshop.com.cn/download/ 已失效（见下方 proxyUrl 注释），
    // 先留空；detectLocalProxy 探活后会填成 本地代理 / 仍存活的中转 / 空串。
    window.proxyBaseUrl = "";
    window.SHARE_SERVER = localStorage.getItem("shareServer") || "https://zytbshareapi.loshop.com.cn";
    // 在线专栏 iframe 的宿主页面。
    // 历史：https://zyapi.loshop.com.cn/navPage.html —— 已 404（平台下线该页）。
    // 学校域名 http://sxz.school.zykj.org/navPage.html 仍 200，但它的 Referer 不在
    // CDN 白名单里（column_v2 资源实测 403 denied by Referer ACL）。
    // CDN 实测允许：不带 Referer、*.example.com 家族。
    // 默认嵌「资源中心 → 云笔记（个人资源）」，这一页里能直接看到老师共享过来的文件夹。
    // navPageFull 可指定当前学校的完整 SPA 地址。
    // 想回退到本地壳：localStorage.setItem("navPageFull", "") ，再配 navPageBase。
    // 重要事实（从已安装客户端 v0.0.8 的 app.asar 里读出来的）：
    // 官方客户端的「在线专栏」并没有用新版 SPA 的 #/index/onlineColumns（那条对学生 404），
    // 而是打开老专栏页，并且用的是**老 API host**：
    //   base = localStorage["iframeBase"] || "http://sxz.school.zykj.org"
    //   src  = `${base}/navPage.html?apiHost=${encodeURIComponent(apiBaseUrl)}&apiToken=${token}#/list?messageType=pager`
    //   其中 apiBaseUrl = 客户端配置里的 apiBaseUrl 或默认的 api host
    // 也就是说 navPage 必须配「当前正在使用的 api host」才有数据，换成别家的会空。
    // 每所学校各有自己的 web host / api host 组合，两者规则并不一致（老域名只属于某一所学校），
    // 所以这里不硬编码任何学校 —— 由当前 api host 反推 web host。
    const navWebFromApi = (api) => {
        try {
            const u = new URL(api);
            if (!u.hostname.includes('-api.')) return '';
            u.hostname = u.hostname.replace('-api.', '.');
            return u.origin;
        } catch (e) { return ''; }
    };
    window.navWebFromApi = navWebFromApi;
    window.navSchoolCode = () => {
        const code = String(localStorage.getItem("schoolCode") || "").trim().toLowerCase();
        return /^[a-z0-9][a-z0-9-]{0,62}$/.test(code) ? code : "";
    };
    window.navColumnSession = () => {
        const code = window.navSchoolCode();
        const host = localStorage.getItem("navApiHost") || "";
        const token = localStorage.getItem("navToken") || "";
        if (!code || localStorage.getItem("colSchool") !== code || !host || !token) return null;
        return { host: host.replace(/\/+$/, ""), token, page: localStorage.getItem("navPageBase") };
    };
    window.clearNavColumnSession = () => {
        for (const key of ["colSchool", "navApiHost", "navPageBase", "navToken", "navTokenUser", "navTokenAt"]) {
            localStorage.removeItem(key);
        }
    };
    // navPage 的完整地址。历史上 localStorage["navPageBase"] 被写成过裸域名/根路径，
    // 结果 iframe 载进的是 SPA 首页并弹登录框，所以这里统一校正到 …/navPage.html。
    const normNavPage = (base) => {
        if (!base) return '';
        let b = String(base).trim();
        if (!/^https?:\/\//i.test(b)) return '';
        if (/navPage\.html/i.test(b)) return b.replace(/#.*$/, '');
        try {
            const u = new URL(b);
            u.pathname = u.pathname.replace(/\/+$/, '') + '/navPage.html';
            u.search = ''; u.hash = '';
            return u.toString();
        } catch (e) { return ''; }
    };
    window.syncColumnSchool = () => {
        const school = window.navSchoolCode();
        const session = window.navColumnSession();
        const sameMainSchool = school && localStorage.getItem("token");
        window.NAV_HOST = session?.host
            || (sameMainSchool ? window.API_BASE_BASE_URL : "");
        const discoveredWeb = localStorage.getItem("schoolWebBase");
        const navOrigin = discoveredWeb || navWebFromApi(window.NAV_HOST)
            || (school ? `https://${school}.zyai.cc` : "");
        window.NAV_PAGE_BASE = normNavPage(session?.page || navOrigin);
        const full = String(localStorage.getItem("navPageFull") || "").trim();
        // 旧学校的自定义 SPA 地址不能覆盖当前学校。
        window.NAV_PAGE_FULL = "";
        try {
            if (full && navOrigin && !/navPage\.html/i.test(full)
                && new URL(full).origin === new URL(navOrigin).origin) window.NAV_PAGE_FULL = full;
        } catch (e) { /* 无效历史配置 */ }
        const field = document.getElementById("col_school");
        if (field) field.value = school;
    };
    window.syncColumnSchool();
    // 统一出口：优先用真实 SPA（NAV_PAGE_FULL），否则走 navPage + 反推的 apiHost
    // token 优先用正常登录的 token（app 自己签发的），navToken 只作回退
    window.navSrc = (hash) => {
        if (window.NAV_PAGE_FULL) {
            const origin = window.NAV_PAGE_FULL.split('#')[0];
            const fallbackHash = (window.NAV_PAGE_FULL.split('#')[1] || '');
            return origin + '#' + (hash || fallbackHash);
        }
        // navPage 形态以前把 hash 写死了，导致传进来的路由被忽略；
        // 现在 hash 也生效，默认仍是专栏列表。
        // 注意 token 优先级：navPage 认的是「专栏登录」签发的 navToken（老 host 体系），
        // 用 app 自己登录的 token 会被判定无效并弹回登录页，所以 navToken 优先。
        const session = window.navColumnSession();
        const token = session?.token || localStorage.getItem("token");
        if (!window.NAV_PAGE_BASE || !window.NAV_HOST || !token) return "about:blank";
        const url = new URL(window.NAV_PAGE_BASE);
        url.searchParams.set("apiHost", window.NAV_HOST);
        url.searchParams.set("apiToken", token);
        url.searchParams.set("schoolCode", window.navSchoolCode());
        url.hash = String(hash || "/list?messageType=pager").replace(/^#/, "");
        return url.toString();
    };
    window.CK_HASH = "/index/courseChoosing/StudentsCoursesList";
    // 教务系统 SPA 里「云笔记」页的路由；作为云笔记的第二个入口
    window.CLOUDNOTE_HASH = "/index/resourceCenter/cloudNote?menu=dir";
    // ---------------- 中转 / 代理选择 ----------------
    // 原公网中转 https://zytbdownloadagent.loshop.com.cn/download/ 已失效：
    // 实测对任何路径都返回 200 + 405 字节的“GForm 授权管理”登录页 HTML，
    // 浏览器把它当成图片存下来，于是“下载全部图片”得到的 jpg 全都打不开。
    // 现在按 本地代理 → 公网中转 → 直链 的顺序降级，并且对下载做类型校验。
    // 原公网中转已失效；两种模式下都不再向作者域名发探活请求。
    // 需要恢复旧行为时：控制台设 useSchoolDirect=0 并手动给 window.RELAY_BASE 赋值。
    window.RELAY_BASE = "";
    window.LOCAL_PROXY_BASE = "http://127.0.0.1:5005/proxy/";
    // 同源转发：页面本身是 http(s) 时，用它自己的 /proxy/ 转发，
    // 同源请求没有跨域问题，也不依赖 5005 那个额外进程。
    window.PAGE_PROXY_BASE = (() => {
        try {
            if (location.protocol === 'http:' || location.protocol === 'https:') {
                return location.origin + '/proxy/';
            }
        } catch (e) { /* ignore */ }
        return '';
    })();
    window.__relayAlive = null;        // null = 还没探测
    window.__localProxyAlive = false;
    window.__pageProxyAlive = false;

    /** 当前可用的“取字节”基地址；null 表示直接请求原始 URL */
    window.proxyBase = () => {
        if (window.__pageProxyAlive) return window.PAGE_PROXY_BASE;
        if (window.__localProxyAlive) return window.LOCAL_PROXY_BASE;
        if (window.__relayAlive) return window.RELAY_BASE;
        return null;
    };
    window.proxyUrl = (url) => {
        const base = window.proxyBase();
        if (!base) return url;
        return base.endsWith('/') ? base + url : base + '/' + url;
    };
    window.proxyImgSrc = (url) => {
        // 空值：给一张「无图」占位，别让浏览器显示裂图标
        if (!url || typeof url !== 'string' || !url.trim()) {
            return 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(
                '<svg xmlns="http://www.w3.org/2000/svg" width="240" height="140">'
                + '<rect width="100%" height="100%" fill="#f1f3f5" stroke="#dee2e6"/>'
                + '<text x="50%" y="50%" fill="#adb5bd" font-size="14" font-family="sans-serif" '
                + 'text-anchor="middle" dominant-baseline="middle">\u8be5\u9898\u76ee\u6ca1\u6709\u914d\u56fe</text></svg>');
        }
        if (url.startsWith('http://sxz.alicdn.zykj.org/')) {
            return url.replace('http://sxz.alicdn.zykj.org/', 'https://ezy-sxz.oss-cn-hangzhou.aliyuncs.com/');
        }
        // <img> 不受 CORS 限制，图片一律走直链（中转已死，绕开它）
        return url;
    };
    /** 探活公网中转：只有返回的不是 text/html 才算活着 */
    window.__probeRelay = async () => {
        if (!window.RELAY_BASE) { window.__relayAlive = false; return false; }
        try {
            const r = await fetch(window.RELAY_BASE, { method: 'GET', cache: 'no-store' });
            const ct = (r.headers.get('content-type') || '').toLowerCase();
            window.__relayAlive = !!r.ok && !ct.includes('text/html');
        } catch (e) {
            window.__relayAlive = false;
        }
        return window.__relayAlive;
    };
    let breadcrumbStack = [
        { id: "0", name: "根目录" }
    ];
    window.breadcrumbStack = breadcrumbStack;
    updateBreadcrumb();

    let currentExamPage = 1;
    const examPageSize = 20;
    let totalExamCount = 0;
    window.currentExamPage = currentExamPage;
    window.examPageSize = examPageSize;
    window.totalExamCount = totalExamCount;


    let searchNotesRunning = false;
    let searchCurrentPage = 1;
    let searchPageSize = 20;
    let searchResults = [];
    let searchKeyword = "";
    window.searchNotesRunning = searchNotesRunning;
    window.searchCurrentPage = searchCurrentPage;
    window.searchPageSize = searchPageSize;
    window.searchResults = searchResults;
    window.searchKeyword = searchKeyword;


    var a = [
        [4, "语文"],
        [5, "数学"],
        [6, "外语"],
        [7, "物理"],
        [8, "化学"],
        [9, "生物"],
        [10, "政治"],
        [11, "历史"],
        [12, "地理"],
        [13, "全科专用（级部发布）"],
        [14, "信息技术"],
        [15, "通用技术"],
        [24, "体育与健康"],
        [34, "技术"],
        [35, "艺术"],
        [41, "研创大任务"],
        [42, "级部管理"],
        [53, "家务劳动"],
        [66, "调查问卷"]
    ];
    for (var i in a)
        $(ques_subject).append(`<option value="${a[i][0]}">${a[i][1]}</option>`)

    let aeskey = () => {
        var e = window.readCodeUtilsSeed(),
            t = new Date,
            n = t.getFullYear(),
            r = t.getMonth() + 1,
            o = t.getDate(),
            i = 33 + o * r * 33,
            a = String.fromCharCode(i % 94 + 33),
            s = e[o + r],
            c = n * r * o % e.length,
            u = e.substring(0, c),
            l = e.substring(c),
            f = (l + u).substring(0, 14);
        return "".concat(a).concat(f).concat(s)
    }

    // 日期派生的 key 原来只在页面加载时算一次：页面开着过夜后服务端已换成当天的 key，
    // 页面还在用昨天的，解密必然失败（表现为 “undefined” is not valid JSON）。
    // 这里每次加解密前按当天重算，跨天不用刷新页面。
    window.aesKey = () => {
        var k = CryptoJS.enc.Utf8.parse(aeskey());
        if (!window.key || window.key.toString() !== k.toString()) {
            window.key = k;
        }
        return window.key;
    };

    window.key = CryptoJS.enc.Utf8.parse(aeskey()),
        window.aesDecrypt = (encryptedBase64Str) => {
            if (!encryptedBase64Str)
                return "";
            try {
                let decryptedData = CryptoJS.AES.decrypt(encryptedBase64Str, window.aesKey(), {
                    mode: CryptoJS.mode.ECB,
                    padding: CryptoJS.pad.Pkcs7
                });
                return decryptedData.toString(CryptoJS.enc.Utf8);
            } catch (e) {
                console.log(e);
            }
        },
        window.aesEncrypt = (data) => {
            let encryptedData = CryptoJS.AES.encrypt(data, window.aesKey(), {
                mode: CryptoJS.mode.ECB,
                padding: CryptoJS.pad.Pkcs7
            });
            return encryptedData.toString();
        };

    if (localStorage.getItem("token")) {
        const ezyToken = localStorage.getItem("token");
        let expired = true;

        try {
            const parts = ezyToken.split(".");
            if (parts.length >= 2) {
                const payloadJson = atob(parts[1]);
                const payload = JSON.parse(payloadJson);
                if (payload.exp && payload.exp > Date.now() / 1000) {
                    expired = false;
                }
            }
        } catch {
            // 静默处理，不打印错误、不弹窗
            expired = true;
        }

        if (expired) {
            $("#welc").html("身份过期，建议重新登录");
            $("#loginc").show();
            $("#logoutc").hide();
        } else {
            startTokenRefresh();
            $("#welc2").html(
                `你好！<img src="${avatarSrc()}" style="height:calc(1.425rem + 2.5vw);margin-right:2%;margin-bottom:0.5vh;">${localStorage.getItem("realName")}`
            );
            $("#logoutc").show();
            $("#loginc").hide();
            $(login_btn).html("重新登录");
        }
    } else {
        $("#loginc").show();
        $("#logoutc").hide();
    }

    // ==================== 分享功能：通过 #share=xxx 参数查看分享内容 ====================
    (function checkShareHash() {
        const m = location.hash.match(/^#share=([a-f0-9]+)/);
        if (!m) return;
        const shareId = m[1];
        // 确保 DOM 就绪后加载
        function doLoad() {
            loadSharedContent(shareId);
        }
        if (document.readyState === 'loading') {
            document.addEventListener('DOMContentLoaded', doLoad);
        } else {
            doLoad();
        }
    })();

    // 监听页面滚动，控制按钮显示
    window.addEventListener('DOMContentLoaded', () => {
        window.addEventListener('scroll', () => {
            const scrollTop = window.scrollY || document.documentElement.scrollTop;

            // 懒加载触发逻辑保持不变
            const windowHeight = window.innerHeight;
            const documentHeight = document.documentElement.scrollHeight;
            if (scrollTop + windowHeight >= documentHeight - 50) {
                loadMoreQuestions();
            }

            // 控制返回顶部按钮显示
            if (scrollTop > 300) {
                document.getElementById('back_to_top').style.display = 'block';
                document.getElementById('back_to_top').style.opacity = '1';
            } else {
                document.getElementById('back_to_top').style.opacity = '0';
                setTimeout(() => {
                    if (window.scrollY < 300) document.getElementById('back_to_top').style.display = 'none';
                }, 300);
            }
        });

        // 点击回到顶部
        document.getElementById('back_to_top').addEventListener('click', () => {
            window.scrollTo({
                top: 0,
                behavior: 'smooth'
            });
        });

        document.querySelectorAll('#sidebarMenu .nav-link').forEach(link => {
            link.addEventListener('click', () => {
                const offcanvasEl = document.getElementById('sidebarMenu');
                const bsOffcanvas = bootstrap.Offcanvas.getInstance(offcanvasEl);
                if (bsOffcanvas) {
                    bsOffcanvas.hide();
                }
            });
        });
    });

    let lastProxyStatus = null;
    window.lastProxyStatus = lastProxyStatus;

    // 首次检测
    detectLocalProxy();
    // 每10秒检测一次
    setInterval(detectLocalProxy, 10000);


    //     showGg(`<p><b>公告</b></p>
    // <p>网站新域名上线：zytb.loshop.com.cn</p>
    // <p>QQ群：1067807011</p>
    // `);

}
)();
(function () {
    document.addEventListener('DOMContentLoaded', () => {
        // 一、点击 tab 时，记录 hash（方便刷新时恢复）
        document.querySelectorAll('#sidebarMenu a.nav-link[data-bs-toggle="tab"]').forEach(link => {
            link.addEventListener('shown.bs.tab', e => {
                const target = e.target.getAttribute('href');
                if (target && target.startsWith('#')) {
                    history.replaceState(null, '', target); // 更新地址栏 hash
                }
            });
        });

        // 二、页面加载时，根据 hash 激活对应 tab
        const currentHash = window.location.hash;
        if (currentHash) {
            const tabLink = document.querySelector(`#sidebarMenu a.nav-link[href="${currentHash}"]`);
            if (tabLink) {
                // 激活 tab（Bootstrap 5）
                const tabTrigger = new bootstrap.Tab(tabLink);
                tabTrigger.show();

                // 触发绑定的 onclick 逻辑（如 loadPictures()）
                if (typeof tabLink.onclick === 'function') {
                    tabLink.onclick();
                }
            }
        } else {
            // 没有 hash 时默认显示第一个（登录）
            const defaultTab = document.querySelector('#sidebarMenu a.nav-link[href="#Login"]');
            if (defaultTab) {
                const tabTrigger = new bootstrap.Tab(defaultTab);
                tabTrigger.show();
            }
        }

        // 三、监听 hashchange（用户手动改地址或浏览器前进/后退时也能切换）
        window.addEventListener('hashchange', () => {
            const newHash = window.location.hash;
            const tabLink = document.querySelector(`#sidebarMenu a.nav-link[href="${newHash}"]`);
            if (tabLink) {
                const tabTrigger = new bootstrap.Tab(tabLink);
                tabTrigger.show();
                if (typeof tabLink.onclick === 'function') {
                    tabLink.onclick();
                }
            }
        });
    });
})();
(function () {
    const iframeId = 'ck_iframe';
    const targetClass = 'header-box';
    const targetId = 'actScrollList';
    const intervalMs = 100; // 每1s执行一次检查（作为保险）
    let intervalHandle = null;
    let observerInstalled = false;

    function applyOnce(doc) {
        let changed = false;
        // 1) 删除 header-box（如果存在）
        const header = doc.querySelector('.' + targetClass);
        if (header) {
            header.remove();
            console.log(`[${new Date().toLocaleTimeString()}] 已移除 .${targetClass}`);
            changed = true;
        }

        // 2) 注入 CSS（带 !important，覆盖其它规则）
        //    若已存在同 id 的 style，则覆盖其内容
        const styleId = 'injected-actScrollList-style';
        let styleEl = doc.getElementById(styleId);
        const cssText = `#${targetId} { height: 70vh !important; max-height: 70vh !important; min-height: 70vh !important; overflow: auto !important; }`;
        if (!styleEl) {
            styleEl = doc.createElement('style');
            styleEl.id = styleId;
            styleEl.type = 'text/css';
            styleEl.appendChild(doc.createTextNode(cssText));
            // 插入到 head 或 documentElement
            const head = doc.head || doc.getElementsByTagName('head')[0] || doc.documentElement;
            head.appendChild(styleEl);
            console.log(`[${new Date().toLocaleTimeString()}] 已注入样式，强制 #${targetId} = 70vh`);
            changed = true;
        } else if (styleEl.textContent !== cssText) {
            styleEl.textContent = cssText;
            console.log(`[${new Date().toLocaleTimeString()}] 已更新注入样式`);
            changed = true;
        }

        // 3) 直接设置元素内联高度（作为额外保险）
        const act = doc.getElementById(targetId);
        if (act) {
            // 设置内联样式并通过 setProperty 带 !important
            const before = act.style.getPropertyValue('height');
            act.style.setProperty('height', '71vh', 'important');
            act.style.setProperty('max-height', '71vh', 'important');
            act.style.setProperty('min-height', '71vh', 'important');
            if (before !== '70vh') {
                console.log(`[${new Date().toLocaleTimeString()}] 已设置 #${targetId} style.height = 70vh (inline important)`);
                changed = true;
            }
        } else {
            // 若尚未找到元素，仅记录
            // console.log(`#${targetId} 尚未找到`);
        }

        return changed;
    }

    function installObserver(doc) {
        if (observerInstalled) return;
        try {
            // 观察 body 下的子树变化：新增/移除节点或属性变化
            const root = doc.body || doc.documentElement;
            if (!root) return;
            const mo = new MutationObserver((mutations) => {
                let need = false;
                for (const m of mutations) {
                    // 如果有新节点被添加，或 class/id/属性变化，就尝试执行一次 applyOnce
                    if (m.addedNodes && m.addedNodes.length) {
                        need = true; break;
                    }
                    if (m.type === 'attributes') {
                        need = true; break;
                    }
                }
                if (need) {
                    try {
                        applyOnce(doc);
                    } catch (e) {
                        console.warn('observer 执行 applyOnce 时出错:', e);
                    }
                }
            });
            mo.observe(root, { childList: true, subtree: true, attributes: true, attributeFilter: ['class', 'id', 'style'] });
            // 将 observer 引用挂到 document 上，以便未来可以断开（如果需要）
            doc._injectedMutationObserver = mo;
            observerInstalled = true;
            console.log('已在 iframe 内部安装 MutationObserver，用于动态内容监控。');
        } catch (e) {
            console.warn('安装 MutationObserver 失败:', e);
        }
    }

    function start() {
        const iframe = document.getElementById(iframeId);
        if (!iframe) {
            console.warn(`找不到 iframe#${iframeId}，将继续每 ${intervalMs}ms 重试...`);
        }

        let attempts = 0;
        const maxAttempts = 0; // 0 = 不限制；如需限制可设大于0的次数

        intervalHandle = setInterval(() => {
            attempts++;
            try {
                const node = document.getElementById(iframeId);
                if (!node) {
                    if (attempts % 10 === 0) console.log(`等待 iframe#${iframeId} 出现... (尝试 ${attempts})`);
                    if (maxAttempts && attempts >= maxAttempts) {
                        console.warn('达到最大尝试次数，停止定时器。');
                        clearInterval(intervalHandle);
                    }
                    return;
                }

                const win = node.contentWindow;
                const doc = node.contentDocument || (win && win.document);
                if (!doc) {
                    if (attempts % 10 === 0) console.log('iframe 文档尚不可访问或尚未加载，继续等待...');
                    return;
                }

                // 确认 iframe 已加载（readyState）
                const ready = doc.readyState;
                if (ready !== 'complete' && ready !== 'interactive') {
                    // 还在加载，继续下一轮
                    // console.log('iframe 正在加载，等待 complete...');
                    return;
                }

                // 执行一次修改
                applyOnce(doc);
                // 安装 observer（只安装一次）
                installObserver(doc);

                // 还可以额外监听 iframe 的 load 事件，确保当 iframe 重新加载时重新应用
                if (!node._listenerAttached) {
                    node.addEventListener('load', () => {
                        try {
                            const d = node.contentDocument;
                            applyOnce(d);
                            // 重新安装 observer（先断开旧的）
                            if (d && d._injectedMutationObserver) {
                                try { d._injectedMutationObserver.disconnect(); } catch (e) { }
                            }
                            observerInstalled = false;
                            installObserver(d);
                        } catch (e) {
                            console.warn('iframe load 事件处理失败:', e);
                        }
                    });
                    node._listenerAttached = true;
                }

                // 如果你想在成功第一次后停止轮询，可以取消下面注释：
                // clearInterval(intervalHandle);

            } catch (err) {
                console.error('尝试访问/修改 iframe 时发生错误:', err);
            }

            if (maxAttempts && attempts >= maxAttempts) {
                console.warn('达到最大尝试次数，停止定时器。');
                clearInterval(intervalHandle);
            }
        }, intervalMs);
    }

    // 提供停止函数
    window.stopIframeAdjust = function () {
        try {
            if (intervalHandle) clearInterval(intervalHandle);
            const node = document.getElementById(iframeId);
            const doc = node && (node.contentDocument || node.contentWindow && node.contentWindow.document);
            if (doc && doc._injectedMutationObserver) {
                try { doc._injectedMutationObserver.disconnect(); } catch (e) { }
            }
            observerInstalled = false;
            console.log('已停止 iframe 调整和 observer。');
        } catch (e) {
            console.warn('停止时发生异常:', e);
        }
    };

    // 启动
    start();
    console.log(`已启动针对 iframe#${iframeId} 的每 ${intervalMs}ms 调整器（同源）。`);
})();



async function detectLocalProxy() {
    // 0) 同源转发（页面自己那个 http 服务的 /proxy/）——最优先，且不需要额外进程
    let pageOk = false;
    if (window.PAGE_PROXY_BASE) {
        try {
            const r = await fetch(window.PAGE_PROXY_BASE + "ping", { cache: "no-store" });
            pageOk = !!r.ok;
        } catch (e) { /* 同源转发没开 */ }
    }
    window.__pageProxyAlive = pageOk;

    let localOk = false;
    try {
        let resp = await fetch(window.LOCAL_PROXY_BASE + "ping", { method: "GET", mode: "cors", cache: "no-store" });
        if (resp.ok) {
            localOk = true;
        }
    } catch (e) {
        // 本地服务不可用
    }
    window.__localProxyAlive = localOk;

    // 公网中转是否还活着（每 10 秒复查一次，它若恢复会自动用回它）
    // 公网中转属于作者的服务器：不再每次加载都探活，只有在本地代理与同源转发都不可用、
    // 且确实需要代理时才探一次（隐私 + 少一次外部请求）。
    if (!localOk && !pageOk && window.__relayAlive === null) {
        await window.__probeRelay();
    }

    // 本地代理优先 → 仍存活的公网中转 → 空串（让 `proxyBaseUrl + url` 这类旧写法退化成直链）
    window.proxyBaseUrl = window.proxyBase() || "";

    let userAgent = navigator.userAgent;
    let isWindows = userAgent.indexOf("Windows") !== -1;
    let isAndroid = userAgent.indexOf("Android") !== -1;

    // 同源转发或本地代理任一可用，就不必再提示“本地服务未运行”
    const proxied = pageOk || localOk;
    if (lastProxyStatus !== proxied) {
        lastProxyStatus = proxied;

        const createToast = (id, title, message, btnHtml) => {
            if (document.getElementById(id)) return;
            let toastHtml = `
            <div id="${id}" style="
                position:fixed;
                bottom:32px;
                right:32px;
                z-index:9999;
                width:auto;
                max-width:400px;
                background:#333;
                color:#fff;
                padding:16px 24px;
                border-radius:8px;
                box-shadow:0 4px 12px rgba(0,0,0,0.5);
                opacity:0.95;
                font-size:clamp(14px, 3vw, 18px);
                line-height:1.4;
                box-sizing:border-box;
                word-wrap:break-word;
            ">
                <div style="font-weight:bold;margin-bottom:8px;font-size:clamp(16px, 3.5vw, 20px);">${title}</div>
                <div style="margin-bottom:12px;">${message}</div>
                <div style="display:flex;gap:8px;flex-wrap:wrap;">
                    ${btnHtml}
                    <button style="
                        padding:6px 12px;
                        font-size:clamp(12px, 3vw, 16px);
                        border:none;
                        border-radius:4px;
                        background:#555;
                        color:#fff;
                        cursor:pointer;
                    " onclick="document.getElementById('${id}').remove()">关闭</button>
                </div>
            </div>`;
            let div = document.createElement('div');
            div.innerHTML = toastHtml;
            document.body.appendChild(div);
        };

        if (false) { /* 按要求移除加速插件提示 */
            if (isWindows) {
                createToast(
                    'proxyToast',
                    '加速插件未检测到',
                    '检测到您使用的是 Windows 系统，建议下载并运行加速插件以提升资源加载速度。不使用加速插件不会影响使用。',
                    '<a href="https://wumama.lanzouw.com/iG92334tbeeb" style="color:#fff;text-decoration:none;background:#007bff;padding:6px 12px;border-radius:4px;font-size:clamp(12px, 3vw, 16px);">下载 tbHelperInstaller.exe</a>'
                );
            } else if (isAndroid) {
                // createToast(
                //     'proxyToast',
                //     '加速服务未检测到',
                //     '检测到您使用的是安卓设备，建议下载并安装加速插件以提升资源加载速度。不使用加速插件不会影响使用。',
                //     '<a href="/tbHelper.apk" style="color:#fff;text-decoration:none;background:#007bff;padding:6px 12px;border-radius:4px;font-size:clamp(12px, 3vw, 16px);" download>下载 tbHelper.apk</a>'
                // );
            }
        } else if (false) { createToast('proxyToast','本地加速服务已启用',
                '',
                ''
            );
            setTimeout(() => {
                let toast = document.getElementById('proxyToast');
                if (toast) toast.remove();
            }, 3000);
        }
    }
}



/*ques_subject.onchange = function() {
    if (this.value == "-1") return;
    $.ajax({
        type: "GET",
        headers: {
            "token": localStorage.getItem("ezyToken"),
            "id": this.value
        },
        url: location.origin + `/getCatalogs`,
        dataType: "json",
        success: function(data) {
            ques_topic.innerHTML = `<option value="-1">请选择</option>`;
            for (i in data) {
                $(ques_topic).append(`<option value="${data[i].id}">${data[i].name}</option>`)
            }
        }
    })
};*/

async function loadPictures() {
    const token = localStorage.getItem("token");
    if (!token) {
        console.error("Token not found in localStorage");
        return;
    }

    const maxCount = 5;
    let state = {
        normal: { skip: 0, total: 0 },
        recycle: { skip: 0, total: 0 }
    };

    async function fetchPictures(isRecycleBin, skip) {
        const url = `${window.API_BASE_URL}/api/services/app/PictureLibrary/GetAllPicturesFromLibrary?SkipCount=${skip}&MaxResultCount=${maxCount}&IsRecycleBin=${isRecycleBin}`;
        const res = await fetch(url, {
            headers: { "Authorization": "Bearer " + token }
        });
        const data = await res.json();
        return data.result;
    }


    function renderPagination(containerId, currentSkip, total, onPageChange) {
        const container = document.getElementById(containerId);
        if (!container) return;

        const currentPage = Math.floor(currentSkip / maxCount) + 1;
        const totalPages = Math.ceil(total / maxCount) || 1;

        let html = `<div class="btn-group" role="group" aria-label="分页">`;

        for (let i = 1; i <= totalPages; i++) {
            html += `
      <button type="button" 
        class="btn btn-sm ${i === currentPage ? 'btn-primary' : 'btn-secondary'}"
        data-page="${i}">
        ${i}
      </button>`;
        }

        html += `</div>`;
        container.innerHTML = html;

        container.querySelectorAll("button[data-page]").forEach(btn => {
            btn.addEventListener("click", e => {
                const page = parseInt(e.target.getAttribute("data-page"), 10);
                if (!isNaN(page) && page >= 1 && page <= totalPages) {
                    onPageChange((page - 1) * maxCount);
                }
            });
        });
    }
    function renderSkeleton(containerId, rows = maxCount) {
        const container = document.getElementById(containerId);
        if (!container) return;

        let html = `
      <div class="table-responsive">
      <table class="table table-bordered table-hover align-middle text-center">
        <thead class="table-light">
          <tr>
            <th style="width:120px">图片</th>
            <th>名称</th>
            <th>大小</th>
            <th>时间</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
    `;

        for (let i = 0; i < rows; i++) {
            html += `
          <tr>
            <td>
              <div class="skeleton-box" style="width:100px; height:100px;"></div>
            </td>
            <td><div class="skeleton-line" style="width:80px"></div></td>
            <td><div class="skeleton-line" style="width:60px"></div></td>
            <td><div class="skeleton-line" style="width:120px"></div></td>
            <td><div class="skeleton-line" style="width:50px"></div></td>
          </tr>
        `;
        }

        html += "</tbody></table></div>";
        container.innerHTML = html;
    }

    function renderTable(items, containerId) {
        const container = document.getElementById(containerId);
        if (!container) return;

        let html = `
      <div class="table-responsive">
      <table class="table table-bordered table-hover align-middle text-center">
        <thead class="table-light">
          <tr>
            <th style="width:120px">图片</th>
            <th>名称</th>
            <th>大小</th>
            <th>时间</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
    `;

        items.forEach(item => {
            const imgUrl = proxyImgSrc(item.picture);
            const aUrl = (typeof proxyUrl === 'function') ? proxyUrl(proxyImgSrc(item.picture)) : imgUrl;

            html += `
        <tr>
          <td>
            <div style="width:100px; height:100px; overflow:hidden; display:flex; align-items:center; justify-content:center; background:#f8f9fa;">
              <img src="${imgUrl}" alt="${item.name}" style="object-fit:cover; width:100%; height:100%;">
            </div>
          </td>
          <td>${item.name}</td>
          <td>${item.size}</td>
          <td>${item.createTime}</td>
          <td><a href="${aUrl}" target="_blank" class="btn btn-sm btn-primary">查看</a></td>
        </tr>
      `;
        });

        html += "</tbody></table></div>";
        container.innerHTML = html;
    }


    // skeleton 的 CSS
    const style = document.createElement("style");
    style.innerHTML = `
  .skeleton-box {
    background: linear-gradient(90deg, #e0e0e0 25%, #f0f0f0 37%, #e0e0e0 63%);
    background-size: 400% 100%;
    animation: skeleton-loading 1.4s ease infinite;
    border-radius: 4px;
  }
  .skeleton-line {
    height: 16px;
    margin: 6px auto;
    background: linear-gradient(90deg, #e0e0e0 25%, #f0f0f0 37%, #e0e0e0 63%);
    background-size: 400% 100%;
    animation: skeleton-loading 1.4s ease infinite;
    border-radius: 4px;
  }
  @keyframes skeleton-loading {
    0% { background-position: 200% 0; }
    100% { background-position: -200% 0; }
  }
`;
    document.head.appendChild(style);


    async function loadSection(isRecycleBin, tableId, paginationId, key) {
        renderSkeleton(tableId, maxCount);  // 先显示骨架屏

        try {
            const result = await fetchPictures(isRecycleBin, state[key].skip);
            state[key].total = result.totalCount;

            renderTable(result.items, tableId);
            renderPagination(paginationId, state[key].skip, state[key].total, newSkip => {
                state[key].skip = newSkip;
                loadSection(isRecycleBin, tableId, paginationId, key);
            });
        } catch (e) {
            document.getElementById(tableId).innerHTML =
                `<div class="text-danger p-3 text-center">加载失败，请重试</div>`;
            console.error(e);
        }
    }



    // 初始加载
    loadSection(false, "pictureTable", "picturePagination", "normal");
    loadSection(true, "recycleTable", "recyclePagination", "recycle");
}


// ==================== 图库上传图片 ====================
async function uploadPictureBtn() {
    // 用隐藏的 file input 选择文件
    let input = document.getElementById('pictureFileInput');
    if (!input) {
        input = document.createElement('input');
        input.type = 'file';
        input.id = 'pictureFileInput';
        input.accept = 'image/*';
        input.style.display = 'none';
        document.body.appendChild(input);
        input.addEventListener('change', function () {
            if (input.files[0]) doUploadPicture(input.files[0]);
        });
    }
    input.click();
}

async function doUploadPicture(file) {
    const token = localStorage.getItem("token");
    if (!token) return swal("请先登录", "", "warning");

    let userId = window.currentUserId;
    if (!userId) {
        try { userId = await getUserId(); window.currentUserId = userId; } catch (e) { return swal("无法获取用户ID", "", "warning"); }
    }

    const btn = document.getElementById('btnUploadPicture');
    btn.disabled = true;
    btn.textContent = '上传中...';

    try {
        // 用已验证的 note_v2 fc 上传（imagestore_v2 的 fc 映射未知）
        const url = await uploadFile(file, userId, 'note_v2', '', file.name);

        const sizeStr = formatFileSize(file.size);
        // 从 URL 提取 nonce：路径最后一段的前半部分 (nonce/文件名 中的 nonce)
        const parts = url.split('/');
        const nonce = parts[parts.length - 2] || generateNonce();

        // 记录到图库（与抓包对齐：PictureLibrary/AddPictureAsync）
        const recordResp = await fetch(`${window.API_BASE_URL}/api/services/app/PictureLibrary/AddPictureAsync`, {
            method: "POST",
            headers: {
                "Accept": "application/json",
                "Authorization": `Bearer ${token}`,
                "Content-Type": "application/json",
                "AppName": "com.zykj.manage",
                "AppVersion": "32"
            },
            body: JSON.stringify({
                picture: url,
                name: nonce,
                size: sizeStr
            })
        });

        const recordData = await recordResp.json();
        if (!recordData.success) throw new Error(recordData.error?.message || "记录失败");

        swal("上传成功", "", "success");
        setTimeout(() => loadPictures(), 500);
    } catch (e) {
        console.error(e);
        swal("上传失败", e.message, "error");
    } finally {
        btn.disabled = false;
        btn.textContent = '上传图片';
        const input = document.getElementById('pictureFileInput');
        if (input) input.value = '';
    }
}

function formatFileSize(bytes) {
    if (bytes < 1024) return bytes + 'B';
    if (bytes < 1024 * 1024) return (bytes / 1024).toFixed(2) + 'KB';
    return (bytes / 1024 / 1024).toFixed(2) + 'MB';
}



function showGg(str) {
    const key = 'noticeDismissedAt';
    const oneWeek = 7 * 24 * 60 * 60 * 1000;
    const lastTime = localStorage.getItem(key);

    if (lastTime && Date.now() - Number(lastTime) < oneWeek) return;
    if (document.getElementById('ggModal')) return;

    const modalHTML = `
    <div class="modal fade show" id="ggModal" tabindex="-1" style="display: block; background-color: rgba(0,0,0,0.5);" aria-modal="true" role="dialog">
      <div class="modal-dialog modal-fullscreen">
        <div class="modal-content">
          <div class="modal-header">
            <h5 class="modal-title">📢 公告</h5>
          </div>
          <div class="modal-body">
            <div>${str}</div>
            <div class="form-check mt-3">
              <input class="form-check-input" type="checkbox" id="dont-remind">
              <label class="form-check-label" for="dont-remind">
                一周内不再提醒
              </label>
            </div>
          </div>
          <div class="modal-footer">
            <button id="gg-ok-btn" class="btn btn-primary">我知道了</button>
          </div>
        </div>
      </div>
    </div>
  `;

    const div = document.createElement('div');
    div.innerHTML = modalHTML;
    document.body.appendChild(div);

    document.getElementById('gg-ok-btn').onclick = () => {
        if (document.getElementById('dont-remind').checked) {
            localStorage.setItem(key, Date.now().toString());
        }
        const modal = document.getElementById('ggModal');
        if (modal) modal.remove();
    };
}
let quesSkip = 0;
const quesTake = 12;
let quesLoading = false;
let quesAllLoaded = false;
let quesParams = {};  // 保存当前的查询条件
function quesTopicSelect(el) {
    $('#ques_topic .ques-topic-tab').removeClass('btn-primary active').addClass('btn-outline-secondary');
    $(el).removeClass('btn-outline-secondary').addClass('btn-primary active');
    ques_query();
}
function quesWatchToggle(el, val) {
    if (val === 0) {
        if (el.checked) {
            for (let i = 1; i <= 4; i++) document.getElementById('ques_watch_' + i).checked = false;
        } else {
            // 不限不允许取消，至少选一个
            el.checked = true;
            return;
        }
    } else {
        if (el.checked) {
            document.getElementById('ques_watch_0').checked = false;
        }
    }
    ques_query();
}
async function ques_query() {
    quesSkip = 0;
    quesAllLoaded = false;
    $(ques_list).html("");

    let topicRaw = $('#ques_topic .active').data('topic');
    const topic = (topicRaw !== undefined && topicRaw !== null) ? topicRaw : '';
    const subject = $(ques_subject).val();
    const keyword = document.getElementById("ques_search").value.trim();
    const updateStart = document.getElementById("ques_update_start").value;
    const updateEnd = document.getElementById("ques_update_end").value;
    const joinStart = document.getElementById("ques_join_start").value;
    const joinEnd = document.getElementById("ques_join_end").value;

    quesParams = {
        "keyword": keyword,
        "orderBy": 0,
        "skip": quesSkip,
        "take": quesTake,
        "updateTime": {
            "start": updateStart ? updateStart + "T00:00:00" : "",
            "end": updateEnd ? updateEnd + "T23:59:59" : ""
        },
        "joinTime": {
            "start": joinStart ? joinStart + "T00:00:00" : "",
            "end": joinEnd ? joinEnd + "T23:59:59" : ""
        },
        "justWatch": document.getElementById('ques_watch_0').checked ? [0] : [1,2,3,4].filter(v => document.getElementById('ques_watch_'+v).checked)
    };
    quesParams.catalogId = parseInt(topic, 10);
    quesParams.topicId = parseInt(subject, 10);

    await loadMoreQuestions();
}

// 加载一页数据
async function loadMoreQuestions() {
    if (quesLoading || quesAllLoaded) return;
    quesLoading = true;

    quesParams.skip = quesSkip;
    quesParams.take = quesTake;

    let resp = await fetch(`${window.API_BASE_URL}/api/services/app/Quora/GetSessions`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${localStorage.getItem("token")}`
        },
        body: JSON.stringify(quesParams)
    });
    let json = await resp.json();
    let data = json.result || [];

    if (data.length === 0) {
        quesAllLoaded = true;
        quesLoading = false;
        return;
    }

    data.forEach((item) => {
        const col = $(`
        <div class="col-12 col-md-6 col-lg-4">
            <div class="ques-card card h-100" 
                style="cursor:pointer; background:rgba(255,255,255,0.9); box-shadow:0 2px 6px rgba(0,0,0,0.1);">
                ${item.unRead ? '<div class="ques-unread-ribbon">未读</div>' : ''}
                <div class="card-body d-flex align-items-center mb-2">
                    <img src="${item.askUserPhoto || 'default-avatar.svg'}"
                        class="avatar me-2" 
                        style="width:40px;height:40px;border-radius:50%;object-fit:cover;">
                    <div class="overflow-hidden" style="white-space:nowrap;text-overflow:ellipsis;">
                        <div class="fw-bold">${item.askUserName}</div>
                        <div class="text-secondary small">${item.summary}</div>
                    </div>
                </div>
                <div class="card-img-container" style="max-height:250px; overflow:hidden;">
                    <img src="${proxyImgSrc(item.snapshot)}" class="card-img-bottom w-100" style="object-fit:cover;">
                </div>
            </div>
        </div>
    `);

        col.find('.ques-card').data("id", item.id);
        col.find('.ques-card').click(() => {
            col.find('.ques-unread-ribbon').remove();
            fetch(`${window.API_BASE_URL}/api/services/app/Quora/ResetReadState?sessionId=${item.id}`, {
                method: "GET",
                headers: { "Authorization": `Bearer ${localStorage.getItem("token")}` }
            });
            previewQuestion(item.id);
        });

        $(ques_list).append(col);
    });

    quesSkip += data.length;
    if (data.length < quesTake) {
        quesAllLoaded = true;
    }
    quesLoading = false;
}

// 预览详情
async function previewQuestion(sessionId) {
    ques_focus = sessionId;
    let resp = await fetch(`${window.API_BASE_URL}/api/services/app/Quora/GetMessages`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${localStorage.getItem("token")}`
        },
        body: JSON.stringify({
            "SessionId": sessionId,
            "Skip": 0,
            "Take": 1000
        })
    });
    let json = await resp.json();
    let data = json.result || [];
    if (!data.length) return;

    // 左侧消息列表
    let listHtml = data.map((d, i) => {
        let badgeClass = d.isPrimary ? 'bg-success' : 'bg-secondary';
        let badgeText = d.isPrimary ? '公开' : '不公开';
        return `
        <button class="list-group-item list-group-item-action d-flex justify-content-between align-items-center ${i === 0 ? 'active' : ''}"
             data-index="${i}"
             data-snapshot="${d.snapShot}"
             data-content="${d.content}"
             data-username="${d.userName}"
             data-sendtime="${d.sendTime}"
             onclick="quesSelectMsg(this)">
            <span class="ques-msg-name">${d.userName}</span>
            <span class="badge rounded-pill ${badgeClass}">${badgeText}</span>
        </button>`;
    }).join('');

    // 右侧详情（默认首条）
    let first = data[0];
    let rightHtml = data.length ? `
        <div id="ques_detail_user" class="fw-bold mb-1">${first.userName}</div>
        <div id="ques_detail_time" class="text-muted small mb-3">${first.sendTime}</div>
        <img id="ques_detail_img" src="${proxyImgSrc(first.snapShot)}"
             data-raw-snapshot="${first.snapShot}"
             data-content="${first.content}"
             class="img-fluid rounded"
             style="max-height:55vh; object-fit:contain;">
    ` : '';

    $(ques_preview_body).html(`
        <div class="row g-0 position-relative ques-preview-row" style="margin:-16px;">
            <button id="quesToggleBtn" class="btn btn-sm btn-outline-secondary d-md-none position-absolute top-0 start-0 m-2" style="z-index:1;" type="button" data-bs-toggle="collapse" data-bs-target="#quesSidebar">
                ☰ 问题列表
            </button>
            <div id="quesSidebar" class="col-md-4 col-lg-3 bg-body-tertiary border-end collapse d-md-flex flex-column">
                <div class="px-3 py-2 fw-bold fs-5 border-bottom d-flex justify-content-between align-items-center">
                    问题列表
                    <button class="btn-close d-md-none" type="button" data-bs-toggle="collapse" data-bs-target="#quesSidebar" aria-label="Close"></button>
                </div>
                <div class="list-group list-group-flush ques-sidebar-scroll">
                    ${listHtml}
                </div>
            </div>
            <div class="col-md-8 col-lg-9 d-flex flex-column align-items-center justify-content-center p-4">
                <div class="w-100 text-end mb-1">
                    <span class="share-quora-btn btn btn-sm btn-outline-primary"
                    data-session-id="${sessionId}"
                    style="cursor:pointer;" title="分享">分享</span>
                </div>
                ${rightHtml}
            </div>
        </div>`);

    ques_preview.click();

    // 窄屏：sidebar 展开/收起时切换按钮可见性
    $('#quesSidebar').off('show.bs.collapse hidden.bs.collapse').on('show.bs.collapse', function () {
        $('#quesToggleBtn').hide();
    }).on('hidden.bs.collapse', function () {
        $('#quesToggleBtn').show();
    });
}

// 选中消息切换右侧详情
function quesSelectMsg(el) {
    $('.list-group-item').removeClass('active');
    $(el).addClass('active');
    $('#ques_detail_user').text(el.dataset.username);
    $('#ques_detail_time').text(el.dataset.sendtime);
    $('#ques_detail_img').attr('src', proxyImgSrc(el.dataset.snapshot));
    $('#ques_detail_img').attr('data-raw-snapshot', el.dataset.snapshot);
    $('#ques_detail_img').attr('data-content', el.dataset.content);
}

// 🔸 核心：监听整页滚动
window.addEventListener('scroll', () => {
    const scrollTop = window.scrollY || document.documentElement.scrollTop;
    const windowHeight = window.innerHeight;
    const documentHeight = document.documentElement.scrollHeight;

    if (scrollTop + windowHeight >= documentHeight - 50) {
        loadMoreQuestions();
    }
});

ques_download.onclick = function () {
    download($('#ques_detail_img').attr('data-content'), 'test.zip');
};

async function mistake_query() {
    var subject = $(mistake_subject).val();
    let data = await fetch(`${window.API_BASE_URL}/api/services/app/MistakeBook/SearchMistakeQstItemsAsync`, {
        method: "POST",
        headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${localStorage.getItem("token")}`
        },
        body: JSON.stringify({
            "attainedLevel": [],
            "bookId": subject,
            "diff": [],
            "errorReason": [],
            "haveNoTag": false,
            "maxResultCount": 1000,
            "skipCount": 0,
            "tagIdList": []
        })
    })
        .then(response => response.json());
    data = data.result;
    console.log(data);
    data = data.items;

    $(mistake_list).html("");
    for (i in data) {
        var tb = $(`<tr class="table" background-color: rgba(255,255,255,0.8) !important;>
                    <th scope="row">${Number(i) + 1}</th>
                    <td>${data[i].source}</td>
                    <td><img src=${data[i].stemShoot} width=100%></img></td>
                    <td>${data[i].creationTime}</td>
                </tr>`)
        tb.data("id", data[i].id);
        tb.click(async function () {
            try {
                // 显示 loading
                $("#screenshotImg").attr("src", "");
                $("#mistakeQstCard").hide(); $("#mistakeQstBody").html("");
                $("#mistakeAnsCard").hide(); $("#mistakeAnsBody").html("");
                $("#mistakeExpCard").hide(); $("#mistakeExpBody").html("");
                $("#mistakeNoteCard").hide();
                $("#mistakePicCard").hide(); $("#mistakePicBody").html("");
                const modalBody = document.querySelector("#screenshotModal .modal-body");
                const origHtml = modalBody.innerHTML;
                modalBody.innerHTML = '<div class="text-center py-5"><div class="spinner-border text-primary" role="status"></div><div class="mt-2 text-muted">加载中...</div></div>';
                $("#screenshotModal").modal("show");

                // 获取题目详情
                let res = await fetch(`${window.API_BASE_URL}/api/services/app/MistakeBook/GetMistakeQstItemDetailInfoAsync?itemId=` + $(this).data("id"), {
                    method: "GET",
                    headers: {
                        "Content-Type": "application/json",
                        "Authorization": `Bearer ${localStorage.getItem("token")}`
                    },
                });
                let detail = await res.json();
                detail = detail.result;
                if (!detail) { modalBody.innerHTML = origHtml; swal("无数据"); return; }

                modalBody.innerHTML = origHtml;

                // 1. 题目 & 答案 & 解析
                if (detail.qstPath) {
                    try {
                        const qstHtml = await (await fetch(`${window.API_BASE_URL}${detail.qstPath}?showAnalysis=true`)).text();
                        const parser = new DOMParser();
                        const doc = parser.parseFromString(qstHtml, "text/html");
                        // 题干
                        const stem = doc.querySelector('.stem')?.innerHTML || '';
                        if (stem) {
                            $("#mistakeQstBody").html(stem);
                            $("#mistakeQstCard").show();
                        }
                        // 答案
                        const answerEl = doc.querySelector('.answers');
                        if (answerEl) {
                            answerEl.querySelectorAll('h3').forEach(h => h.remove());
                            const answerHTML = answerEl.innerHTML.trim();
                            if (answerHTML) {
                                $("#mistakeAnsBody").html((window.answerChipsHTML ? window.answerChipsHTML(answerHTML, stem) : null) || answerHTML);
                                $("#mistakeAnsCard").show();
                            }
                        }
                        // 解析 & 知识点
                        const analysisEls = doc.querySelectorAll('.analysis');
                        if (analysisEls.length > 0) {
                            let expParts = [];
                            analysisEls.forEach(el => {
                                const clone = el.cloneNode(true);
                                clone.querySelectorAll('h3').forEach(h => h.remove());
                                const html = clone.innerHTML.trim();
                                if (html) expParts.push(html);
                            });
                            if (expParts.length > 0) {
                                $("#mistakeExpBody").html(expParts.join('<hr>'));
                                $("#mistakeExpCard").show();
                            }
                        }
                    } catch (e) { console.warn("获取题目失败:", e); }
                }

                // 2. 笔记（fileList.json → screenshot.png）
                if (detail.note) {
                    try {
                        const fileListUrl = proxyUrl(detail.note);
                        const flResp = await fetch(fileListUrl);
                        if (flResp.ok) {
                            const fileList = await flResp.json();
                            const pngEntry = fileList.find(f => f.url && f.url.toLowerCase().endsWith("screenshot.png"));
                            if (pngEntry) {
                                const pngUrl = proxyUrl(pngEntry.url);
                                const pngResp = await fetch(pngUrl);
                                if (pngResp.ok) {
                                    const pngBlob = await pngResp.blob();
                                    $("#screenshotImg").attr("src", URL.createObjectURL(pngBlob));
                                    $("#mistakeNoteCard").show();
                                }
                            }
                        }
                    } catch (e) { console.warn("获取笔记失败:", e); }
                }

                // 3. 图片笔记
                if (detail.pictureNote && detail.pictureNote.length > 0) {
                    let picHtml = '<div class="row g-2">';
                    detail.pictureNote.forEach(url => {
                        picHtml += `<div class="col-6 col-md-4"><img src="${proxyUrl(url)}" class="img-fluid rounded border" style="cursor:pointer;" onclick="window.open('${proxyUrl(url)}')" loading="lazy"></div>`;
                    });
                    picHtml += '</div>';
                    $("#mistakePicBody").html(picHtml);
                    $("#mistakePicCard").show();
                }

                // 如果没有任何内容展示
                if (!$("#mistakeQstCard").is(":visible") && !$("#mistakeAnsCard").is(":visible") && !$("#mistakeExpCard").is(":visible") && !$("#mistakeNoteCard").is(":visible") && !$("#mistakePicCard").is(":visible")) {
                    swal("无详情内容");
                }

            } catch (err) {
                console.error(err);
                swal("出现错误");
            }
        });

        $(mistake_list).append(tb);
    }
}
//mistake_query.onclick = mistake_query;

var downloading = 0,
    ques_focus,
    isiOS = !!navigator.userAgent.match(/\(i[^;]+;( U;)? CPU.+Mac OS X/);
(function () {
    var file_count = 1;
    upload_button.onclick = () => {
        var files = upload_file.files;
        for (var i = 0; i < files.length; ++i) {
            var tb = $(`<tr>
                <th scope="row">${file_count++}</th>
                <td>${files[i].name}</td>
                <td>${files[i].size} Byte</td>
                <td class="status">Uploading</td>
              </tr>`)
            $(upload_msg).append(tb);
            upload(files[i], tb.children(".status"));
        }
    }

    function upload(file, msg) {
        var form = new FormData();
        form.append("file", file);
        var x = new XMLHttpRequest();
        x.open("post", location.origin + "/upload", true);
        x.setRequestHeader("name", encodeURIComponent(localStorage.getItem("realName")));
        x.setRequestHeader("token", localStorage.getItem("token"));
        x.setRequestHeader("userid", localStorage.getItem("id"))
        x.send(form);
        x.onreadystatechange = () => {
            if (x.readyState == 4)
                if (x.status == 200)
                    $(msg).text(x.response);
                else $(msg).text("Unknown Error");
        };
    }
})


// 学校代码 → 真实 API 地址
// 少数学校的服务端只给 http，这里交给 https 中转；其余直接用 discovery 返回的 server
const SCHOOL_DISCOVERY_BASE = "https://hagateway.zykj.org";
const SCHOOL_HTTP_FALLBACK = {
    "http://sxz.api.zykj.org": "https://zyapi.loshop.com.cn",
    "http://sxzsyxx.api.zykj.org": "https://zyapi-sxzsyxx.loshop.com.cn",
    "http://bjbsz.api2.zykj.org": "https://zyapi-bjbsz.loshop.com.cn",
};
function resolveSchoolApiBase(server) {
    const s = String(server || "").trim().replace(/\/+$/, "");
    // 直连模式：用 discovery 返回的真实学校源站（http），不再换成作者 https 中转。
    // 回退模式（useSchoolDirect=0）：恢复旧的 SCHOOL_HTTP_FALLBACK 映射。
    if (window.SCHOOL_DIRECT) return s;
    return SCHOOL_HTTP_FALLBACK[s] || s;
}

// 回填上次用过的学校代码
document.addEventListener("DOMContentLoaded", function () {
    const el = document.getElementById("school_code");
    if (el && !el.value) {
        const saved = localStorage.getItem("schoolCode");
        if (saved) el.value = saved;
    }
});

// 登录
login_btn.onclick = async () => {
    $("#login_btn").prop("disabled", true);
    $("#login_btn").text("登录中");

    let message;
    let accountVal = account.value;
    let passwordVal = password.value;
    let schoolCode = (document.getElementById("school_code").value || "").trim().toLowerCase();
    let currentApiBaseUrl = window.API_BASE_URL;
    let schoolName = "";
    let schoolWebBase = "";

    if (!schoolCode) {
        swal("请输入学校代码");
        $("#login_btn").prop("disabled", false);
        $("#login_btn").text("登录");
        return;
    }
    if (!accountVal || !passwordVal) {
        swal("请输入用户名和密码");
        $("#login_btn").prop("disabled", false);
        $("#login_btn").text("登录");
        return;
    }

    $("#login_btn").text("获取学校信息...");
    try {
        const resp = await fetch(`${SCHOOL_DISCOVERY_BASE}/api/discovery/${encodeURIComponent(schoolCode)}`);
        if (!resp.ok) throw new Error("code");

        const schoolInfo = await resp.json();
        schoolName = schoolInfo.name || schoolCode;
        schoolWebBase = schoolInfo.webServer || "";
        currentApiBaseUrl = resolveSchoolApiBase(schoolInfo.server);
        // 直连学校时源站是 http，允许；回退到中转时仍要求 https。
        if (!window.SCHOOL_DIRECT && !currentApiBaseUrl.startsWith("https://")) throw new Error("http");

        $("#welc").text(schoolName);
    } catch (e) {
        swal(e.message === "http" ? "该校服务器只支持 http，暂时无法在线登录" : "学校代码无效或网络错误");
        $("#login_btn").prop("disabled", false);
        $("#login_btn").text("登录");
        return;
    }

    // 登录获取 token
    let data = await fetch(`${currentApiBaseUrl}/api/TokenAuth/Login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
            userName: accountVal,
            password: passwordVal,
            clientType: 1
        })
    }).then(r => r.json());

    if (!data.result) {
        message = data.error.message;

        $("#login_btn").prop("disabled", false);
        $("#login_btn").text("登录");

        $("#welc").empty()
            .append($("<span>").text(schoolName ? schoolName + " · " : ""))
            .append($("<small>").addClass("text-danger").text(String(message)));
    } else {
        let token = data.result.accessToken;
        let refreshToken = data.result.refreshToken;
        let expireTime = Date.now() + data.result.expireInSeconds * 1000; // accessToken 过期时间
        let refreshExpireTime = Date.now() + data.result.refreshExpireInSeconds * 1000; // refreshToken 过期时间

        // 获取用户信息
        let info = await fetch(`${currentApiBaseUrl}/api/services/app/User/GetInfoAsync`, {
            method: "GET",
            headers: {
                "Content-Type": "application/json",
                "Authorization": `Bearer ${token}`
            }
        }).then(r => r.json());

        info = info.result;
        info["token"] = token;

        if (!info.photo || /anilist\.co/.test(info.photo))
            info.photo = "default-avatar.svg";

        for (let i in info) localStorage.setItem(i, info[i]);

        // 只有主登录成功才切换学校；旧专栏凭据不能带到新学校/账号。
        if (localStorage.getItem("colSchool") !== schoolCode ||
            localStorage.getItem("navTokenUser") !== accountVal.trim()) {
            window.clearNavColumnSession();
        }
        localStorage.setItem("schoolCode", schoolCode);
        localStorage.setItem("schoolWebBase", schoolWebBase);
        // 保存 token 信息到 localStorage
        localStorage.setItem("token", token);
        localStorage.setItem("refreshToken", refreshToken);
        localStorage.setItem("tokenExpire", expireTime);
        localStorage.setItem("refreshTokenExpire", refreshExpireTime);
        localStorage.setItem("apiBaseUrl", currentApiBaseUrl);
        localStorage.setItem("apiBaseOrigin", currentApiBaseUrl); // 保存原始地址用于判断 special 路径

        // 更新全局变量
        window.API_BASE_URL = currentApiBaseUrl;
        window.API_BASE_BASE_URL = currentApiBaseUrl; // 用于判断是否使用 special 路径
        window.syncColumnSchool();
        const columnFrame = document.getElementById("zxzl_iframe");
        if (columnFrame && columnFrame.hasAttribute("src")) columnFrame.src = window.navSrc();


        $("#login_btn").prop("disabled", false);
        $("#login_btn").text("重新登录");

        message = `你好！<img src="${avatarSrc()}" style="height:calc(1.425rem + 2.5vw);margin-right:2%;margin-bottom:0.5vh;">${localStorage.getItem("realName")}`;
        $("#logoutc").show();
        $("#loginc").hide();
        // 启动 token 自动刷新
        startTokenRefresh();

        $("#welc2").html(message);
    }

    $(".ball").fadeOut(500);
}
async function logout() {
    $('#loginc').show();
    $('#logoutc').hide();
    clearInterval(window.tokenRefresh);
    localStorage.setItem("token", "");
    localStorage.setItem("refreshToken", "");
    localStorage.setItem("tokenExpire", "");
    localStorage.setItem("refreshTokenExpire", "");
    window.clearNavColumnSession();
    window.syncColumnSchool();
    const columnFrame = document.getElementById("zxzl_iframe");
    if (columnFrame) columnFrame.src = "about:blank";
}
function startTokenRefresh() {
    window.tokenRefresh = setInterval(async () => {
        let tokenExpire = parseInt(localStorage.getItem("tokenExpire") || 0);
        let refreshTokenExpire = parseInt(localStorage.getItem("refreshTokenExpire") || 0);
        let now = Date.now();

        // 如果 accessToken 已过期但 refreshToken 还有效
        if (tokenExpire - now <= 10000 && now < refreshTokenExpire) {
            try {
                let refreshToken = localStorage.getItem("refreshToken");
                let apiBaseUrl = localStorage.getItem("apiBaseUrl")
                    || (window.SCHOOL_DIRECT ? window.SCHOOL_API_BASE : window.RELAY_API_BASE);
                let data = await fetch(`${apiBaseUrl}/api/TokenAuth/RefreshToken`, {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "refreshtoken": `${refreshToken}`, // refreshToken 放在请求头
                        "Authorization": `Bearer ${localStorage.getItem("token")}`
                    }
                }).then(r => r.json());

                if (data.result) {
                    let newToken = data.result.accessToken;
                    let newRefreshToken = data.result.refreshToken;
                    let newExpire = Date.now() + data.result.expireInSeconds * 1000;
                    let newRefreshExpire = Date.now() + data.result.refreshExpireInSeconds * 1000;

                    localStorage.setItem("token", newToken);
                    localStorage.setItem("refreshToken", newRefreshToken);
                    localStorage.setItem("tokenExpire", newExpire);
                    localStorage.setItem("refreshTokenExpire", newRefreshExpire);

                    console.log("Token 已刷新:", newToken);
                    var iframe = document.getElementById("zxzl_iframe");
                    iframe.src = window.navSrc();

                }
            } catch (e) {
                console.error("刷新 token 失败:", e);
            }
        }
    }, 1000); // 每 1 秒检查一次
}
let noteGetAllRunning = false;
let currentPage = 1;      // 当前页码
let pageSize = 50;        // 每页显示数量
let allNotes = [];        // 存储解密后的所有笔记

async function noteGetAll(page = 1) {
    if (noteGetAllRunning) return;
    noteGetAllRunning = true;

    try {
        $(".ball").fadeIn(100);
        $('#note_search').fadeOut(100);
        $("#noteList2").html(""); // 清空

        // 第一次加载才请求 API
        if (allNotes.length === 0) {
            let response = await fetch(`${window.API_BASE_URL}/CloudNotes/api/Notes/GetAll`, {
                method: "GET",
                headers: {
                    "Content-Type": "application/json",
                    "Authorization": `Bearer ${localStorage.getItem("token")}`
                }
            });

            if (response.status == 401) {
                swal("身份失效，请重新登录");
                return;
            }

            let data = await response.json();
            data = JSON.parse(aesDecrypt(data.data));
            let list = data.noteList;

            // 只保留 type = 1 或 12
            allNotes = list.filter(item => item.type == 1 || item.type == 12);
            allNotes = shellsort(allNotes); // 按字母排序
        }

        currentPage = page;
        const start = (currentPage - 1) * pageSize;
        const end = start + pageSize;
        const pageNotes = allNotes.slice(start, end);

        pageNotes.forEach((item, i) => {
            const safeName = (item.fileName || '').replace(/'/g, "\\'").replace(/"/g, '&quot;');
            // 与文件夹视图一致：创建与修改时间都列出来，否则看不出笔记新旧
            const created = String(item.createTime || '未知');
            const updated = String(item.updateTime || '未知');
            const template = `
                <a onclick="if(downloading)swal('你已经在下载一个文件，耐心等待哦');else noteDownload('${item.fileId}','${item.fileName}')"
                   class="list-group-item list-group-item-action py-3 lh-tight a-note"
                   aria-current="true"
                   data-file-id="${String(item.fileId ?? '').replace(/"/g, '&quot;')}"
                   data-file-name="${safeName}"
                   data-note-type="${String(item.type ?? '').replace(/"/g, '&quot;')}"
                   style="background:rgba(255,255,255,0) !important;">
                        <div class="d-flex w-100 align-items-center justify-content-between gap-3">
                            <strong class="note-name mb-1" style="min-width:0;">${item.fileName}</strong>
                            <div class="d-flex flex-column align-items-end gap-1 flex-shrink-0">
                                <small class="text-muted text-nowrap">创建：${created}</small>
                                <small class="text-nowrap">修改：${updated}</small>
                            </div>
                        </div>
                </a>`;
            $("#noteList2").append(template);
        });

        renderPagination1();
    } catch (err) {
        console.error("noteGetAll 执行出错:", err);
    } finally {
        $(".ball").fadeOut(100);
        $("#ball_T").text("请稍候");
        noteGetAllRunning = false;
    }
}

// 跨文件夹的「全部笔记」原始列表，供 batch_pick.js 的「全选全部」使用。
// 注意：allNotes 是顶层 let，不挂在 window 上，外部读 window.allNotes 恒为 undefined，
// 这正是「全选全部」以前只会选到当前目录（根目录）笔记的原因。
async function fetchAllCloudNotes({ includeFolders = false } = {}) {
    const response = await fetch(`${window.API_BASE_URL}/CloudNotes/api/Notes/GetAll`, {
        method: "GET",
        headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${localStorage.getItem("token")}`
        }
    });
    if (response.status == 401) throw new Error("登录已失效（401）");
    const json = await response.json();
    const data = JSON.parse(window.aesDecrypt(json.data) || "{}");
    const list = Array.isArray(data.noteList) ? data.noteList : [];
    return list.filter(item => item && (item.type == 1 || item.type == 12 || (includeFolders && String(item.type) === "0")));
}
window.fetchAllCloudNotes = fetchAllCloudNotes;

// 渲染分页控件
// 渲染分页控件（输入框 onchange 跳页）
function renderPagination1() {
    const total = allNotes.length;
    const totalPages = Math.max(1, Math.ceil(total / pageSize));
    // 只有一页时不挂分页条，和文件夹视图、任务中心保持一致
    if (totalPages <= 1) return;

    const offset = (currentPage - 1) * pageSize;
    let html = `
    <div id="noteAllPager" class="mt-3 px-2 pb-2">
        <nav class="d-flex flex-wrap align-items-center gap-2" aria-label="全部笔记分页">
            <button type="button" class="btn btn-sm btn-outline-primary" ${currentPage === 1 ? 'disabled' : ''}
                    onclick="noteGetAll(1)">首页</button>
            <button type="button" class="btn btn-sm btn-outline-primary" ${currentPage === 1 ? 'disabled' : ''}
                    onclick="noteGetAll(${currentPage - 1})">上一页</button>
            <span class="small text-muted">第 ${currentPage} / ${totalPages} 页 · 第 ${offset + 1}–${Math.min(offset + pageSize, total)} 条，共 ${total} 条</span>
            <button type="button" class="btn btn-sm btn-outline-primary" ${currentPage === totalPages ? 'disabled' : ''}
                    onclick="noteGetAll(${currentPage + 1})">下一页</button>
            <button type="button" class="btn btn-sm btn-outline-primary" ${currentPage === totalPages ? 'disabled' : ''}
                    onclick="noteGetAll(${totalPages})">末页</button>
        </nav>
        <div class="d-flex flex-wrap align-items-center justify-content-between gap-2 mt-2">
            <ul id="noteAllPageNums" class="pagination pagination-sm mb-0 flex-wrap" aria-label="页码"></ul>
            <div class="d-flex align-items-center gap-2">
                <label for="pageInput" class="small text-muted mb-0">跳转到第</label>
                <input type="number" id="pageInput" min="1" max="${totalPages}" step="1" value="${currentPage}"
                       class="form-control form-control-sm text-center" style="width: 78px;" inputmode="numeric"
                       aria-label="页码"
                       onkeydown="if(event.key==='Enter'){event.preventDefault();goToPage();}">
                <span class="small text-muted">页</span>
                <button type="button" class="btn btn-sm btn-outline-primary" onclick="goToPage()">跳转</button>
            </div>
        </div>
    </div>
    `;

    $("#noteList2").append(html);

    // 页码条用 DOM 构建，页码序列复用 notePageNumbers()（与文件夹视图同一套规则）
    const nums = document.getElementById('noteAllPageNums');
    if (!nums) return;
    nums.replaceChildren();
    for (const item of notePageNumbers(currentPage, totalPages)) {
        const li = document.createElement('li');
        if (typeof item !== 'number') {
            li.className = 'page-item disabled';
            const span = document.createElement('span');
            span.className = 'page-link';
            span.textContent = item;
            li.append(span);
        } else {
            li.className = `page-item${item === currentPage ? ' active' : ''}`;
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'page-link';
            button.textContent = String(item);
            button.setAttribute('aria-label', `第 ${item} 页`);
            if (item === currentPage) button.setAttribute('aria-current', 'page');
            button.addEventListener('click', () => noteGetAll(item));
            li.append(button);
        }
        nums.append(li);
    }
}

// 处理页码跳转
function goToPage() {
    const input = document.getElementById('pageInput');
    if (!input) return;
    let page = parseInt(input.value, 10);
    const totalPages = Math.max(1, Math.ceil(allNotes.length / pageSize));

    if (!Number.isFinite(page) || page < 1) page = 1;
    if (page > totalPages) page = totalPages;

    // noteGetAll 会整片重绘，越界输入夹紧后的页码会自然回填到输入框
    noteGetAll(page);
}





async function noteDownload(fileId, name) {
    if (this.downloading) return;
    this.downloading = 1;

    let response = await fetch(getCloudNoteApiPathR("GetByFileId", aesEncrypt("fileId=" + fileId)), {
        method: "GET",
        headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${localStorage.getItem("token")}`
        }
    })
    if (response.status == 401) {
        swal("身份失效，请重新登录");
        this.downloading = 0;
        return;
    }
    let data = await response.json();
    let list = JSON.parse(aesDecrypt(data.data)).resourceList;

    // 按页分组
    let pageMap = {};
    for (let i = 0; i < list.length; i++) {
        let item = list[i];
        let page = item.pageIndex + 1;
        let ext = item.ossImageUrl.split('.').pop();
        let isThumbnail = item.resourceType == 2;
        if (!pageMap[page]) pageMap[page] = { originals: [] };
        if (isThumbnail) {
            pageMap[page].thumbnail = {
                url: item.ossImageUrl.startsWith('http')
                    ? proxyUrl(item.ossImageUrl)
                    : proxyUrl("http://friday-note.oss-cn-hangzhou.aliyuncs.com/" + item.ossImageUrl),
                imgSrc: item.ossImageUrl.startsWith('http')
                    ? proxyImgSrc(item.ossImageUrl)
                    : proxyImgSrc("http://friday-note.oss-cn-hangzhou.aliyuncs.com/" + item.ossImageUrl),
                ext
            };
        } else {
            pageMap[page].originals.push({
                url: item.ossImageUrl.startsWith('http')
                    ? proxyUrl(item.ossImageUrl)
                    : proxyUrl("http://friday-note.oss-cn-hangzhou.aliyuncs.com/" + item.ossImageUrl),
                imgSrc: item.ossImageUrl.startsWith('http')
                    ? proxyImgSrc(item.ossImageUrl)
                    : proxyImgSrc("http://friday-note.oss-cn-hangzhou.aliyuncs.com/" + item.ossImageUrl),
                ext
            });
        }
    }

    // 按 dataURL 的真实 MIME 选 jsPDF 的解码器：写死 'JPEG' 会让 webp/png 走错分支
    function imgFormat(dataUrl) {
        let m = (String(dataUrl).match(/^data:([^;,]+)/) || [])[1] || '';
        if (/png/i.test(m)) return 'PNG';
        if (/webp/i.test(m)) return 'WEBP';
        return 'JPEG';
    }

    // 构建模态框
    if (!document.getElementById('notePreviewModal')) {
        let modalHtml = `
        <div class="modal fade" id="notePreviewModal" tabindex="-1" aria-labelledby="notePreviewModalLabel" aria-hidden="true">
            <div class="modal-dialog modal-xl modal-dialog-centered">
                <div class="modal-content">
                    <div class="modal-header">
                        <h5 class="modal-title" id="notePreviewModalLabel">预览</h5>
                        <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="关闭"></button>
                    </div>
                    <div class="modal-body" id="notePreviewBody" style="min-height:60vh;position:relative;">
                        <div id="notePreviewLoading" style="position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);display:none;">
                            <div class="spinner-border text-primary" role="status"><span class="visually-hidden">加载中...</span></div>
                        </div>
                    </div>
                    <div class="modal-footer d-flex flex-wrap justify-content-between align-items-center" style="gap: 10px;">
                    
        
    <div>
    <button type="button" id="prevPageBtn" class="btn btn-secondary me-2">上一页</button>
        <span id="notePreviewPageInfo" style="margin:0 1em;"></span>
        <button type="button" id="nextPageBtn" class="btn btn-secondary">下一页</button>
    </div>
    <div class="d-flex align-items-center">
        
    <button type="button" class="btn btn-success me-2" id="exportPdfBtn">导出为PDF</button>
        <button type="button" class="btn btn-info me-2" onclick="noteDownload2('${fileId}', '${name}')" data-bs-dismiss="modal">下载笔记</button>
        <button type="button" class="btn btn-outline-primary me-2" id="noteShareBtn" style="display:none;">分享</button>
        <button type="button" class="btn btn-warning" data-bs-dismiss="modal" onclick="$('#notePreviewModal').remove();">关闭</button>
    </div>
</div>
                </div>
            </div>
        </div>`;
        $('body').append(modalHtml);
        $('#exportPdfBtn').off('click').on('click', async function () {
            const { jsPDF } = window.jspdf;
            let pdf = new jsPDF('p', 'pt', 'a4');

            // 创建进度条UI
            if (!document.getElementById("pdfExportProgress")) {
                $("body").append(`
            <div id="pdfExportProgress" style="position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);
                 background:#fff;padding:20px;border-radius:8px;box-shadow:0 2px 10px rgba(0,0,0,0.2);z-index:9999;width:300px;">
                <div style="margin-bottom:10px;">正在导出 PDF...</div>
                <div class="progress" style="height:20px;">
                    <div id="pdfProgressBar" class="progress-bar progress-bar-striped progress-bar-animated" 
                        role="progressbar" style="width:0%">0%</div>
                </div>
            </div>
        `);
            } else {
                $("#pdfProgressBar").css("width", "0%").text("0%");
                $("#pdfExportProgress").show();
            }

            for (let i = 0; i < pages.length; i++) {
                let pageNum = pages[i];
                let pageData = pageMap[pageNum];
                // 用本页自己的整页图（originals 里的 webp）；thumbnail 是整篇笔记的截图，
                // 所有 pageIndex 都指向同一个对象，拿它导出会让每一页都变成第 1 页。
                let imgSrc = (pageData.originals || []).find(o => /^(webp|png|jpe?g|gif)$/i.test(o.ext || "")) || pageData.thumbnail;
                if (!imgSrc) continue;

                // 拉取图片
                let imgUrl = imgSrc.url;
                let img = await loadImageAsDataURL(imgUrl);

                // 计算缩放
                let pageWidth = pdf.internal.pageSize.getWidth();
                let pageHeight = pdf.internal.pageSize.getHeight();
                let imgObj = new Image();
                imgObj.src = img;
                await new Promise(r => { imgObj.onload = r; });

                let ratio = Math.min(pageWidth / imgObj.width, pageHeight / imgObj.height);
                let imgWidth = imgObj.width * ratio;
                let imgHeight = imgObj.height * ratio;
                let x = (pageWidth - imgWidth) / 2;
                let y = (pageHeight - imgHeight) / 2;

                if (i > 0) pdf.addPage();
                pdf.addImage(img, imgFormat(img), x, y, imgWidth, imgHeight);

                // 页脚
                pdf.setFontSize(8);
                pdf.setTextColor(100);
                let footerText = "https://zytb.loshop.com.cn";
                let textWidth = pdf.getTextWidth(footerText);
                pdf.text(footerText, pageWidth - textWidth - 20, pageHeight - 20);

                // 更新进度
                let percent = Math.round(((i + 1) / pages.length) * 100);
                $("#pdfProgressBar").css("width", percent + "%").text(percent + "%");
            }

            // 完成
            $("#pdfExportProgress").fadeOut(500, function () { $(this).hide(); });
            pdf.save(name + '.pdf');
        });


        // 工具函数：把图片转成 DataURL
        async function loadImageAsDataURL(url) {
            const res = await fetch(url);
            const blob = await res.blob();
            return new Promise(resolve => {
                let reader = new FileReader();
                reader.onloadend = () => resolve(reader.result);
                reader.readAsDataURL(blob);
            });
        }
    } else {
        $('#exportPdfBtn').off('click').on('click', async function () {
            const { jsPDF } = window.jspdf;
            let pdf = new jsPDF('p', 'pt', 'a4');

            // 创建进度条UI
            if (!document.getElementById("pdfExportProgress")) {
                $("body").append(`
            <div id="pdfExportProgress" style="position:fixed;top:50%;left:50%;transform:translate(-50%,-50%);
                 background:#fff;padding:20px;border-radius:8px;box-shadow:0 2px 10px rgba(0,0,0,0.2);z-index:9999;width:300px;">
                <div style="margin-bottom:10px;">正在导出 PDF...</div>
                <div class="progress" style="height:20px;">
                    <div id="pdfProgressBar" class="progress-bar progress-bar-striped progress-bar-animated" 
                        role="progressbar" style="width:0%">0%</div>
                </div>
            </div>
        `);
            } else {
                $("#pdfProgressBar").css("width", "0%").text("0%");
                $("#pdfExportProgress").show();
            }

            for (let i = 0; i < pages.length; i++) {
                let pageNum = pages[i];
                let pageData = pageMap[pageNum];
                // 用本页自己的整页图（originals 里的 webp）；thumbnail 是整篇笔记的截图，
                // 所有 pageIndex 都指向同一个对象，拿它导出会让每一页都变成第 1 页。
                let imgSrc = (pageData.originals || []).find(o => /^(webp|png|jpe?g|gif)$/i.test(o.ext || "")) || pageData.thumbnail;
                if (!imgSrc) continue;

                // 拉取图片
                let imgUrl = imgSrc.url;
                let img = await loadImageAsDataURL(imgUrl);

                // 计算缩放
                let pageWidth = pdf.internal.pageSize.getWidth();
                let pageHeight = pdf.internal.pageSize.getHeight();
                let imgObj = new Image();
                imgObj.src = img;
                await new Promise(r => { imgObj.onload = r; });

                let ratio = Math.min(pageWidth / imgObj.width, pageHeight / imgObj.height);
                let imgWidth = imgObj.width * ratio;
                let imgHeight = imgObj.height * ratio;
                let x = (pageWidth - imgWidth) / 2;
                let y = (pageHeight - imgHeight) / 2;

                if (i > 0) pdf.addPage();
                pdf.addImage(img, imgFormat(img), x, y, imgWidth, imgHeight);

                // 页脚
                pdf.setFontSize(8);
                pdf.setTextColor(100);
                let footerText = "https://gl.zytb.loshop.com.cn";
                let textWidth = pdf.getTextWidth(footerText);
                pdf.text(footerText, pageWidth - textWidth - 20, pageHeight - 20);

                // 更新进度
                let percent = Math.round(((i + 1) / pages.length) * 100);
                $("#pdfProgressBar").css("width", percent + "%").text(percent + "%");
            }

            // 完成
            $("#pdfExportProgress").fadeOut(500, function () { $(this).hide(); });
            pdf.save(name + '.pdf');
        });


        // 工具函数：把图片转成 DataURL
        async function loadImageAsDataURL(url) {
            const res = await fetch(url);
            const blob = await res.blob();
            return new Promise(resolve => {
                let reader = new FileReader();
                reader.onloadend = () => resolve(reader.result);
                reader.readAsDataURL(blob);
            });
        }
    }

    // 页码数组
    let pages = Object.keys(pageMap).sort((a, b) => a - b);
    let currentPage = 0;

    async function renderPage(idx) {
        $('#notePreviewLoading').show();
        $('#notePreviewBody').find('.note-page-content').remove();

        let pageNum = pages[idx];
        let pageData = pageMap[pageNum];
        let html = '<div class="note-page-content" style="position:relative;display:none;">';

        // 总览图
        if (pageData.thumbnail) {
            html += `<div style="width:100%;text-align:center;margin-bottom:20px;position:relative;">
                        <img id="thumbImg" src="" alt="页面总览" style="max-width:80%;max-height:350px;object-fit:contain;box-shadow:0 2px 8px #ccc;border-radius:8px;">
                    </div>`;
        }
        // 原图水平滚动
        if (pageData.originals.length > 0) {
            html += `<div style="width:100%;overflow-x:auto;white-space:nowrap;padding:10px 0 0 0;">
                        <div id="originalsRow" style="display:inline-flex;gap:16px;">`;
            for (let j = 0; j < pageData.originals.length; j++) {
                html += `<div class="orig-img-wrap" style="display:inline-block;position:relative;">
                            <img id="origImg${j}" src="" alt="原图${j + 1}" style="height:120px;max-width:180px;object-fit:contain;border-radius:6px;box-shadow:0 1px 4px #bbb;">
                            <div id="origImgLoading${j}" style="position:absolute;top:50%;left:50%;transform:translate(-50%,-50%);">
                                <div class="spinner-border spinner-border-sm text-secondary" role="status"></div>
                            </div>
                        </div>`;
            }
            html += `</div></div>`;
        }
        html += '</div>';

        $('#notePreviewBody').append(html);

        // 懒加载逻辑
        let loadedCount = 0;
        let totalToLoad = (pageData.thumbnail ? 1 : 0) + pageData.originals.length;

        // 所有图片未加载完成时，隐藏图片区
        $('.note-page-content').hide();

        function hideLoading() {
            loadedCount++;
            if (loadedCount >= totalToLoad) {
                $('#notePreviewLoading').hide();
                $('.note-page-content').show();
            }
        }

        // 总览加载
        if (pageData.thumbnail) {
            let thumbImg = new Image();
            thumbImg.onload = function () {
                $('#thumbImg').attr('src', thumbImg.src).show();
                hideLoading();
            };
            thumbImg.onerror = function () {
                $('#thumbImg').hide();
                hideLoading();
            };
            thumbImg.src = pageData.thumbnail.imgSrc || pageData.thumbnail.url;
        }
        // 原图加载
        for (let j = 0; j < pageData.originals.length; j++) {
            let origImg = new Image();
            origImg.onload = function () {
                $('#origImg' + j).attr('src', origImg.src).show();
                $('#origImgLoading' + j).hide();
                hideLoading();
            };
            origImg.onerror = function () {
                $('#origImg' + j).hide();
                $('#origImgLoading' + j).hide();
                hideLoading();
            };
            origImg.src = pageData.originals[j].imgSrc || pageData.originals[j].url;
        }
        if (totalToLoad === 0) {
            $('#notePreviewLoading').hide();
            $('.note-page-content').show();
        }

        $('#notePreviewPageInfo').text(`第 ${pageNum} 页 / 共 ${pages.length} 页`);
        $('#prevPageBtn').prop('disabled', idx === 0);
        $('#nextPageBtn').prop('disabled', idx === pages.length - 1);
    }

    $('#prevPageBtn').off('click').on('click', function () {
        if (currentPage > 0) {
            currentPage--;
            renderPage(currentPage);
        }
    });
    $('#nextPageBtn').off('click').on('click', function () {
        if (currentPage < pages.length - 1) {
            currentPage++;
            renderPage(currentPage);
        }
    });

    // 初始化显示第一页
    currentPage = 0;
    renderPage(currentPage);

    // 设置分享按钮
    $('#noteShareBtn').show().off('click').on('click', function() {
        openShareModal('note', fileId, name);
    });

    $('#notePreviewModal').modal('show');
    this.downloading = 0;
}

async function noteDownload2(fileId, name) {
    $("#notePreviewModal").remove();
    if (this.downloading) return;
    this.downloading = 1;

    try {
        // 路径必须和预览（noteDownload）一致：/special/ 只对 zyapi 中转有效，
        // 其它学校要走 CloudNotes/api/Resources/GetByFileId
        let response = await fetch(getCloudNoteApiPathR("GetByFileId", aesEncrypt("fileId=" + fileId)), {
            method: "GET",
            headers: {
                "Content-Type": "application/json",
                "Authorization": `Bearer ${localStorage.getItem("token")}`
            }
        })
        if (response.status == 401) {
            swal("身份失效，请重新登录");
            return;
        }
        let data = await response.json();
        if (!data || data.data === undefined || data.data === null) {
            throw new Error("接口返回异常 " + (data && (data.error || data.message || data.code) || response.status));
        }
        let zip = new JSZip();
        let list = JSON.parse(aesDecrypt(data.data)).resourceList;
        let count = [];


        $(".ball").fadeIn(100);
        $("#ball_T").text("请稍候");

        ind = 0;

        try {
            for (i in list) {
                ind += 1;
                let ossUrl = list[i].ossImageUrl;
                let url = ossUrl.startsWith('http')
                    ? proxyUrl(ossUrl)
                    : proxyUrl("http://friday-note.oss-cn-hangzhou.aliyuncs.com/" + ossUrl);

                $("#ball_T").text(`正在获取 ${parseInt(ind / list.length * 100)}%`);
                if (url.match(/\.(jpg|jpeg|png|webp)$/)) {
                    // 校验响应类型：中转失效时会返回 200 + text/html，绝不能当图片塞进 zip
                    const resp = await fetch(url);
                    const ct = (resp.headers.get("content-type") || "").toLowerCase();
                    if (!resp.ok || !ct.startsWith("image/")) {
                        throw new Error("图片返回 " + resp.status + " " + (ct || "未知类型") + "，不是图片（可能是中转服务停用）");
                    }
                    let image = await resp.blob();
                    if (!count[list[i].pageIndex])
                        count[list[i].pageIndex] = 1;
                    // 按资源真实扩展名落盘：OSS 里存的是 webp，旧代码一律写成 .jpg，
                    // 按扩展名选解码器的应用（WPS / 系统相册）会直接报「文件损坏」。
                    const rawUrl = String(list[i].ossImageUrl || url);
                    let ext = (rawUrl.split('?')[0].match(/\.(jpg|jpeg|png|webp)$/i) || [])[1];
                    if (!ext) ext = ct.includes('webp') ? 'webp' : ct.includes('png') ? 'png' : 'jpg';
                    zip.file(`${list[i].pageIndex + 1}-${list[i].resourceType == 2 ? "thumbnail" : count[list[i].pageIndex]++}.${ext.toLowerCase()}`, image);
                }
            }
        } catch (e) {
            // 以前这里一旦某张图取不到，异常就跳过了下面的 generateAsync → 转圈永远不消失
            console.error("图片下载失败", e);
            $("#ball_T").text("图片下载失败");
            $(".ball").fadeOut(100);
            swal("图片下载失败：" + ((e && e.message) || e) + "\n（通常是 OSS 图片取不到，与笔记文字无关）");
            return;
        }

        let content = await zip.generateAsync({
            type: "blob"
        });

        $("#ball_T").html(`获取完毕，下载启动<br/><button type="button" class="btn btn-warning" data-bs-dismiss="modal">关闭</button>`);

        download(URL.createObjectURL(content), name + '.zip')
        $("#ball_T").text("请稍候");
        $(".ball").fadeOut(100);
    } catch (e) {
        console.error("下载笔记失败", e);
        $("#ball_T").text("下载失败");
        $(".ball").fadeOut(100);
        swal("下载笔记失败：" + ((e && e.message) || e));
    } finally {
        // 以前请求/解密一出错这里就永远停在 1，之后点“下载笔记”全部被第一行的 if 挡掉，
        // 只能刷新页面——这就是“下载笔记不可用”的直接原因
        this.downloading = 0;
    }
}

function download(url, name) {
    downloadLink = document.createElement('a');
    downloadLink.href = url;
    downloadLink.download = name;
    downloadLink.target = "_blank";
    downloadLink.click();
}

function shellsort(data) {
    var len = data.length,
        gap, i, j, temp;
    for (gap = Math.floor(len / 2); gap > 0; gap = Math.floor(gap / 2))
        for (i = gap; i < len; i++)
            for (j = i - gap; j >= 0 && data[j].updateTime < data[j + gap].updateTime; j -= gap)
                temp = data[j], data[j] = data[j + gap], data[j + gap] = temp;
    return data;
}

async function quoraInit() {
    // 全局事件委托：随答分享按钮（只需绑定一次）
    if (!window._quoraShareDelegated) {
        $(document).off('click.quoraShare').on('click.quoraShare', '.share-quora-btn', function (e) {
            e.stopPropagation();
            e.preventDefault();
            openShareModal('quora', $(this).data('sessionId'), '随身答对话');
        });
        window._quoraShareDelegated = true;
    }

    let data = await fetch(`${window.API_BASE_URL}/api/services/app/Quora/GetCatalogs`, {
        method: "GET",
        headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${localStorage.getItem("token")}`
        }
    }).then(response => response.json());
    data = data.result;
    $('#ques_topic').html("");
    for (i in data) {
        const isFirst = i == 0;
        $(ques_topic).append(`<button class="btn btn-sm ques-topic-tab ${isFirst ? 'btn-primary active' : 'btn-outline-secondary'}" data-topic="${data[i].id}" onclick="quesTopicSelect(this)">${data[i].name}</button>`)
    }
    ques_query();
}

async function mistakeInit() {
    let data = await fetch(`${window.API_BASE_URL}/api/services/app/MistakeBook/GetMyMistakeBooksAsync`, {
        method: "GET",
        headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${localStorage.getItem("token")}`
        }
    }).then(response => response.json());
    data = data.result;
    $(mistake_subject).html(``);
    for (i in data) {
        $(mistake_subject).append(`<option value="${data[i].id}">${data[i].topic.content}</option>`)
    }
    mistake_query();
}


zxzl_login.onclick = (ev) => {
    // 「云笔记·新窗口」：新标签页直接打开教务系统登录页（不再预热 cookie / 不再跳云笔记路由）
    // 注意：这里必须用 DOM 属性重新绑定，否则会覆盖 index.html 上的 onclick 特性
    return window.zxzl_openLoginPage(ev);
}

function zxzl_set_url() {

    var iframe = document.getElementById("zxzl_iframe");
    iframe.src = window.navSrc();
    iframe.onload = function () {
        try {
            if ((iframe.src || "").indexOf("http") === 0) window.__navPrimed = true;
        } catch (e) { /* 跨域时读不到，忽略 */ }
    };

}

/** 教务系统 SPA 的根地址（从 navPage.html 去掉文件名） */
window.navSpaBase = () => {
    if (window.NAV_PAGE_FULL) {
        return window.NAV_PAGE_FULL.split("#")[0].replace(/\/[^/]*$/, "");
    }
    // navPage 实际所在的域最可靠——cookie 就是它写的，SPA 必须同域才能共用
    if (window.NAV_PAGE_BASE) {
        try { return new URL(window.NAV_PAGE_BASE).origin; } catch (e) { /* 继续往下 */ }
    }
    const web = window.navWebFromApi(window.NAV_HOST);
    try { return new URL(web).origin; } catch (e) { return web; }
};

/**
 * 打开「在线专栏」标签页并把 iframe 导航到指定路由。
 * 云笔记的第二个入口就走这里——但它必须用完整 SPA：
 * navPage 自己的路由表只有 /list /ArticlePage /ArticleBody /class /downloadPage，
 * 没有 resourceCenter/cloudNote，所以塞 hash 给 navPage 只会回到首页。
 * SPA 的登录态是 cookie（navpage.js 里 d.a.cookie.set("apiToken"…)），
 * 和 navPage 同域共享，所以先让 navPage 载入一次把 cookie 写进去，再跳 SPA。
 * @param {string} hash 例如 window.CLOUDNOTE_HASH
 * @param {boolean} newTab true 则新窗口打开
 */
window.zxzl_open = (hash, newTab) => {
    // 注意：本函数目前没有调用者（两个入口已改为直接打开登录页），保留备用。
    const tok = localStorage.getItem("token") || localStorage.getItem("navToken");
    if (!tok) {
        alert("请先到「在线专栏」页用学号密码点一次「专栏登录」，再回来打开这个入口。");
        return;
    }
    const spaBase = window.navSpaBase();
    if (!spaBase) {
        alert("请先填写学校代码登录，或设置该校的专栏页面地址。");
        return;
    }
    const spaUrl = spaBase + "/#" + hash;
    const tabLink = document.querySelector('a.nav-link[href="#ZXZL"]');

    // 显式指定了 navPage 地址时，用户可能就想用 navPage 自己（保留原行为）
    if (window.NAV_PAGE_FULL) {
        if (newTab) { window.open(spaUrl); return; }
        if (tabLink) tabLink.click();
        const f0 = document.getElementById("zxzl_iframe");
        if (f0) f0.src = spaUrl;
        return;
    }

    // 预热 cookie：用 1px 隐藏 iframe 载 navPage（navpage.js 会把 apiToken 写进同域 cookie）。
    // 不能复用可见 iframe——标签页自己的 onclick 也会给它设 src/onload，会把回调覆盖掉。
    const primeCookie = (done) => {
        let fired = false;
        const once = () => {
            if (fired) return;
            fired = true;
            try { done(); } catch (e) { console.error("[zxzl_open]", e); }
            setTimeout(() => { try { prime.remove(); } catch (e) { } }, 800);
        };
        const prime = document.createElement("iframe");
        prime.setAttribute("aria-hidden", "true");
        prime.style.cssText = "position:absolute;left:-9999px;top:-9999px;width:1px;height:1px;border:0;opacity:0";
        prime.onload = () => setTimeout(once, 400);   // 再给 navpage.js 写 cookie 留 400ms 余量
        prime.src = window.navSrc();
        document.body.appendChild(prime);
        setTimeout(once, 9000);   // 兜底：navPage 被墙/超时也必须继续
    };

    if (newTab) {
        // 新标签页是独立的会话分区：navpage.js 里有 12 处 sessionStorage，不跨标签页共享，
        // opener 也没法跨标签页写。所以新开的是我们自己的一个薄壳页 cloudnote-window.html，
        // 由它在"新标签页内部"依次载 navPage → 云笔记，登录态就落在同一个标签页里。
        const win = window.open("cloudnote-window.html", "_blank");
        if (!win) {
            alert("浏览器拦下了新标签页。请允许弹出窗口后重试，或直接用「教务系统云笔记」在页面内打开。");
            return;
        }
        const info0 = document.getElementById("col_login_msg");
        if (info0) {
            info0.className = "small text-success";
            info0.textContent = "已在新标签页打开云笔记窗口";
        }
        return;
    }
    if (tabLink) tabLink.click();
    const iframe = document.getElementById("zxzl_iframe");
    primeCookie(() => {
        if (iframe) iframe.src = spaUrl;
        // 把最终地址写出来，方便一眼看出到底载的是哪儿
        const info = document.getElementById("col_login_msg");
        if (info) {
            info.className = "small text-success";
            info.textContent = "已预热 cookie，正在载入：" + spaUrl;
        }
        console.log("[zxzl_open] jump ->", spaUrl);
    });
};

/**
 * 「云笔记·新窗口」用的登录页地址：https://<学校代码>.example.com/#/login
 * 学校代码取自本机登录配置，也可使用当前登录的 API 地址推导学校站点。
 * 注意：这里只拼地址，不做 cookie 预热、不拼云笔记路由。
 */
window.navLoginPage = () => {
    const school = window.navSchoolCode();
    const origin = school ? `https://${school}.zyai.cc` : window.navWebFromApi(window.NAV_HOST);
    return origin ? origin + "/#/login" : "";
};

/**
 * 点击「云笔记·新窗口」：新标签页打开教务系统登录页。
 * 原逻辑（预热 cookie + 跳 #/index/resourceCenter/cloudNote）已按需求移除。
 */
window.zxzl_openLoginPage = (ev, msgId) => {
    if (ev && typeof ev.preventDefault === "function") ev.preventDefault();
    const url = window.navLoginPage();
    if (!url) {
        alert("请先填写学校代码登录。");
        return false;
    }
    const win = window.open(url, "_blank", "noopener");
    if (!win) {
        alert("浏览器拦下了新标签页，请允许弹出窗口后重试。\n地址：" + url);
        return false;
    }
    const info = document.getElementById(msgId || "col_login_msg");
    if (info) {
        info.className = "small text-success";
        info.textContent = "已在新标签页打开：" + url;
    }
    return false;
};

// 让两个入口都具备真实 href：右键「复制链接地址」、中键新标签页都能用
(function () {
    const url = window.navLoginPage();
    ["zxzl_login", "dir_cloudnote"].forEach((id) => {
        const a = document.getElementById(id);
        if (a && url) { a.href = url; a.target = "_blank"; a.rel = "noopener"; }
    });
})();

ck_login = document.getElementById("ck_login");
ck_login.onclick = async () => {
    window.open(window.navSrc(window.CK_HASH));
}

function ck_set_url() {
    var iframe = document.getElementById("ck_iframe");
    iframe.src = window.navSrc(window.CK_HASH);

}


var note_link = "http:\/\/ezy-sxz.oss-cn-hangzhou.aliyuncs.com\/1\/appstore\/云笔记_master_20240513.01_1938_1.9.38.apk";
var test_link = "http:\/\/ezy-sxz.oss-cn-hangzhou.aliyuncs.com\/1\/appstore\/新测评_master_20240304.01_release_215_2.1.5.apk";
var learn_link = "http:\/\/ezy-sxz.oss-cn-hangzhou.aliyuncs.com\/1\/appstore\/云笔记_master_20240513.01_1938_1.9.38.apk";
var user_link = "http:\/\/ezy-sxz.oss-cn-hangzhou.aliyuncs.com\/1\/appstore\/用户中心_master_20240426.01_release_40_2.0.15.apk";
var mistake_link = "http:\/\/ezy-sxz.oss-cn-hangzhou.aliyuncs.com\/1\/appstore\/错题本_master_20240326.01_57_1.0.57.apk";
var web_link = "http:\/\/ezy-sxz.oss-cn-hangzhou.aliyuncs.com\/1\/appstore\/浏览器_master_20240221.01_1211_1.2.11.apk";
var chat_link = "http:\/\/ezy-sxz.oss-cn-hangzhou.aliyuncs.com\/1\/appstore\/随身答(学生版)_master_20240326.01_release_11_1.0.11.apk";

function reload_note_link() {
    $.ajax({
        url: window.API_BASE_URL + '/api/services/app/AppStore/CheckUpdateAsync?packageName=com.friday.cloudsnote&version=11&appType=0',
        type: 'get',
        // 设置的是请求参数
        data: {
            packageName: "com.friday.cloudsnote",
            version: 11,
            appType: 0
        },
        dataType: 'json', // 用于设置响应体的类型 注意 跟 data 参数没关系！！！
        success: function (res) {
            // 一旦设置的 dataType 选项，就不再关心 服务端 响应的 Content-Type 了
            // 客户端会主观认为服务端返回的就是 JSON 格式的字符串
            console.log(res.result.fileUrl);
            note_link = res.result.fileUrl;
        }
    });

}

function download_note() {
    // 创建下载进度模态框
    if (!document.getElementById('noteDownloadModal')) {
        let modalHtml = `
        <div class="modal fade show" id="noteDownloadModal" tabindex="-1" style="display:block;background:rgba(0,0,0,0.5);" aria-modal="true" role="dialog">
            <div class="modal-dialog modal-dialog-centered">
                <div class="modal-content">
                    <div class="modal-header">
                        <h5 class="modal-title">下载进度</h5>
                    </div>
                    <div class="modal-body">
                        <div id="noteDownloadProgress">正在准备下载...</div>
                    </div>
                    <div class="modal-footer">
                        <button type="button" class="btn btn-secondary" onclick="document.getElementById('noteDownloadModal').remove()">关闭</button>
                    </div>
                </div>
            </div>
        </div>`;
        let div = document.createElement('div');
        div.innerHTML = modalHtml;
        document.body.appendChild(div);
    } else {
        document.getElementById('noteDownloadProgress').innerText = "正在准备下载...";
        document.getElementById('noteDownloadModal').style.display = "block";
    }

    // 下载文件并展示进度
    let url = proxyUrl(note_link);
    let filename = note_link.split('/').pop();

    fetch(url)
        .then(response => {
            if (!response.ok) throw new Error("下载失败");
            const contentLength = response.headers.get('Content-Length');
            if (!contentLength) {
                document.getElementById('noteDownloadProgress').innerText = "正在下载...";
            }
            const total = contentLength ? parseInt(contentLength) : 0;
            let loaded = 0;
            const reader = response.body.getReader();
            let chunks = [];
            function read() {
                return reader.read().then(({ done, value }) => {
                    if (done) {
                        // 下载完成
                        let blob = new Blob(chunks);
                        let objectUrl = URL.createObjectURL(blob);
                        let a = document.createElement('a');
                        a.href = objectUrl;
                        a.download = filename;
                        document.body.appendChild(a);
                        a.click();
                        document.body.removeChild(a);
                        document.getElementById('noteDownloadProgress').innerText = "下载完成";
                        setTimeout(() => {
                            let modal = document.getElementById('noteDownloadModal');
                            if (modal) modal.remove();
                            URL.revokeObjectURL(objectUrl);
                        }, 1500);
                        return;
                    }
                    chunks.push(value);
                    loaded += value.length;
                    if (total) {
                        let percent = Math.floor(loaded / total * 100);
                        document.getElementById('noteDownloadProgress').innerText = `下载进度：${percent}%`;
                    } else {
                        document.getElementById('noteDownloadProgress').innerText = `已下载 ${loaded} 字节...`;
                    }
                    return read();
                });
            }
            return read();
        })
        .catch(e => {
            document.getElementById('noteDownloadProgress').innerText = "下载失败：" + e.message;
        });
}

function reload_test_link() {
    $.ajax({
        url: window.API_BASE_URL + '/api/services/app/AppStore/CheckUpdateAsync?packageName=com.zykj.evaluation&version=11&appType=0',
        type: 'get',
        // 设置的是请求参数
        data: {
            packageName: "com.zykj.evaluation",
            version: 11,
            appType: 0
        },
        dataType: 'json', // 用于设置响应体的类型 注意 跟 data 参数没关系！！！
        success: function (res) {
            // 一旦设置的 dataType 选项，就不再关心 服务端 响应的 Content-Type 了
            // 客户端会主观认为服务端返回的就是 JSON 格式的字符串
            console.log(res.result.fileUrl);
            test_link = res.result.fileUrl;
        }
    });

}


function download_test() {
    // 创建下载进度模态框
    if (!document.getElementById('noteDownloadModal')) {
        let modalHtml = `
        <div class="modal fade show" id="noteDownloadModal" tabindex="-1" style="display:block;background:rgba(0,0,0,0.5);" aria-modal="true" role="dialog">
            <div class="modal-dialog modal-dialog-centered">
                <div class="modal-content">
                    <div class="modal-header">
                        <h5 class="modal-title">下载进度</h5>
                    </div>
                    <div class="modal-body">
                        <div id="noteDownloadProgress">正在准备下载...</div>
                    </div>
                    <div class="modal-footer">
                        <button type="button" class="btn btn-secondary" onclick="document.getElementById('noteDownloadModal').remove()">关闭</button>
                    </div>
                </div>
            </div>
        </div>`;
        let div = document.createElement('div');
        div.innerHTML = modalHtml;
        document.body.appendChild(div);
    } else {
        document.getElementById('noteDownloadProgress').innerText = "正在准备下载...";
        document.getElementById('noteDownloadModal').style.display = "block";
    }

    // 下载文件并展示进度
    let url = proxyUrl(test_link);
    let filename = test_link.split('/').pop();

    fetch(url)
        .then(response => {
            if (!response.ok) throw new Error("下载失败");
            const contentLength = response.headers.get('Content-Length');
            if (!contentLength) {
                document.getElementById('noteDownloadProgress').innerText = "正在下载...";
            }
            const total = contentLength ? parseInt(contentLength) : 0;
            let loaded = 0;
            const reader = response.body.getReader();
            let chunks = [];
            function read() {
                return reader.read().then(({ done, value }) => {
                    if (done) {
                        // 下载完成
                        let blob = new Blob(chunks);
                        let objectUrl = URL.createObjectURL(blob);
                        let a = document.createElement('a');
                        a.href = objectUrl;
                        a.download = filename;
                        document.body.appendChild(a);
                        a.click();
                        document.body.removeChild(a);
                        document.getElementById('noteDownloadProgress').innerText = "下载完成";
                        setTimeout(() => {
                            let modal = document.getElementById('noteDownloadModal');
                            if (modal) modal.remove();
                            URL.revokeObjectURL(objectUrl);
                        }, 1500);
                        return;
                    }
                    chunks.push(value);
                    loaded += value.length;
                    if (total) {
                        let percent = Math.floor(loaded / total * 100);
                        document.getElementById('noteDownloadProgress').innerText = `下载进度：${percent}%`;
                    } else {
                        document.getElementById('noteDownloadProgress').innerText = `已下载 ${loaded} 字节...`;
                    }
                    return read();
                });
            }
            return read();
        })
        .catch(e => {
            document.getElementById('noteDownloadProgress').innerText = "下载失败：" + e.message;
        });
}

function reload_learn_link() {
    $.ajax({
        url: window.API_BASE_URL + '/api/services/app/AppStore/CheckUpdateAsync?packageName=com.zhongyukejiao.learningexpert&version=11&appType=0',
        type: 'get',
        // 设置的是请求参数
        data: {
            packageName: "com.zhongyukejiao.learningexpert",
            version: 11,
            appType: 0
        },
        dataType: 'json', // 用于设置响应体的类型 注意 跟 data 参数没关系！！！
        success: function (res) {
            // 一旦设置的 dataType 选项，就不再关心 服务端 响应的 Content-Type 了
            // 客户端会主观认为服务端返回的就是 JSON 格式的字符串
            console.log(res.result.fileUrl);
            learn_link = res.result.fileUrl;
        }
    });

}

function download_learn() {

    // 创建下载进度模态框
    if (!document.getElementById('noteDownloadModal')) {
        let modalHtml = `
        <div class="modal fade show" id="noteDownloadModal" tabindex="-1" style="display:block;background:rgba(0,0,0,0.5);" aria-modal="true" role="dialog">
            <div class="modal-dialog modal-dialog-centered">
                <div class="modal-content">
                    <div class="modal-header">
                        <h5 class="modal-title">下载进度</h5>
                    </div>
                    <div class="modal-body">
                        <div id="noteDownloadProgress">正在准备下载...</div>
                    </div>
                    <div class="modal-footer">
                        <button type="button" class="btn btn-secondary" onclick="document.getElementById('noteDownloadModal').remove()">关闭</button>
                    </div>
                </div>
            </div>
        </div>`;
        let div = document.createElement('div');
        div.innerHTML = modalHtml;
        document.body.appendChild(div);
    } else {
        document.getElementById('noteDownloadProgress').innerText = "正在准备下载...";
        document.getElementById('noteDownloadModal').style.display = "block";
    }

    // 下载文件并展示进度
    let url = proxyUrl(learn_link);
    let filename = learn_link.split('/').pop();

    fetch(url)
        .then(response => {
            if (!response.ok) throw new Error("下载失败");
            const contentLength = response.headers.get('Content-Length');
            if (!contentLength) {
                document.getElementById('noteDownloadProgress').innerText = "正在下载...";
            }
            const total = contentLength ? parseInt(contentLength) : 0;
            let loaded = 0;
            const reader = response.body.getReader();
            let chunks = [];
            function read() {
                return reader.read().then(({ done, value }) => {
                    if (done) {
                        // 下载完成
                        let blob = new Blob(chunks);
                        let objectUrl = URL.createObjectURL(blob);
                        let a = document.createElement('a');
                        a.href = objectUrl;
                        a.download = filename;
                        document.body.appendChild(a);
                        a.click();
                        document.body.removeChild(a);
                        document.getElementById('noteDownloadProgress').innerText = "下载完成";
                        setTimeout(() => {
                            let modal = document.getElementById('noteDownloadModal');
                            if (modal) modal.remove();
                            URL.revokeObjectURL(objectUrl);
                        }, 1500);
                        return;
                    }
                    chunks.push(value);
                    loaded += value.length;
                    if (total) {
                        let percent = Math.floor(loaded / total * 100);
                        document.getElementById('noteDownloadProgress').innerText = `下载进度：${percent}%`;
                    } else {
                        document.getElementById('noteDownloadProgress').innerText = `已下载 ${loaded} 字节...`;
                    }
                    return read();
                });
            }
            return read();
        })
        .catch(e => {
            document.getElementById('noteDownloadProgress').innerText = "下载失败：" + e.message;
        });

}

function reload_user_link() {
    $.ajax({
        url: window.API_BASE_URL + '/api/services/app/AppStore/CheckUpdateAsync?packageName=com.zykj.manage&version=11&appType=0',
        type: 'get',
        // 设置的是请求参数
        data: {
            packageName: "com.zykj.manage",
            version: 11,
            appType: 0
        },
        dataType: 'json', // 用于设置响应体的类型 注意 跟 data 参数没关系！！！
        success: function (res) {
            // 一旦设置的 dataType 选项，就不再关心 服务端 响应的 Content-Type 了
            // 客户端会主观认为服务端返回的就是 JSON 格式的字符串
            console.log(res.result.fileUrl);
            user_link = res.result.fileUrl;
        }
    });

}

function download_user() {

    // 创建下载进度模态框
    if (!document.getElementById('noteDownloadModal')) {
        let modalHtml = `
        <div class="modal fade show" id="noteDownloadModal" tabindex="-1" style="display:block;background:rgba(0,0,0,0.5);" aria-modal="true" role="dialog">
            <div class="modal-dialog modal-dialog-centered">
                <div class="modal-content">
                    <div class="modal-header">
                        <h5 class="modal-title">下载进度</h5>
                    </div>
                    <div class="modal-body">
                        <div id="noteDownloadProgress">正在准备下载...</div>
                    </div>
                    <div class="modal-footer">
                        <button type="button" class="btn btn-secondary" onclick="document.getElementById('noteDownloadModal').remove()">关闭</button>
                    </div>
                </div>
            </div>
        </div>`;
        let div = document.createElement('div');
        div.innerHTML = modalHtml;
        document.body.appendChild(div);
    } else {
        document.getElementById('noteDownloadProgress').innerText = "正在准备下载...";
        document.getElementById('noteDownloadModal').style.display = "block";
    }

    // 下载文件并展示进度
    let url = proxyUrl(user_link);
    let filename = user_link.split('/').pop();

    fetch(url)
        .then(response => {
            if (!response.ok) throw new Error("下载失败");
            const contentLength = response.headers.get('Content-Length');
            if (!contentLength) {
                document.getElementById('noteDownloadProgress').innerText = "正在下载...";
            }
            const total = contentLength ? parseInt(contentLength) : 0;
            let loaded = 0;
            const reader = response.body.getReader();
            let chunks = [];
            function read() {
                return reader.read().then(({ done, value }) => {
                    if (done) {
                        // 下载完成
                        let blob = new Blob(chunks);
                        let objectUrl = URL.createObjectURL(blob);
                        let a = document.createElement('a');
                        a.href = objectUrl;
                        a.download = filename;
                        document.body.appendChild(a);
                        a.click();
                        document.body.removeChild(a);
                        document.getElementById('noteDownloadProgress').innerText = "下载完成";
                        setTimeout(() => {
                            let modal = document.getElementById('noteDownloadModal');
                            if (modal) modal.remove();
                            URL.revokeObjectURL(objectUrl);
                        }, 1500);
                        return;
                    }
                    chunks.push(value);
                    loaded += value.length;
                    if (total) {
                        let percent = Math.floor(loaded / total * 100);
                        document.getElementById('noteDownloadProgress').innerText = `下载进度：${percent}%`;
                    } else {
                        document.getElementById('noteDownloadProgress').innerText = `已下载 ${loaded} 字节...`;
                    }
                    return read();
                });
            }
            return read();
        })
        .catch(e => {
            document.getElementById('noteDownloadProgress').innerText = "下载失败：" + e.message;
        });
}

function reload_mistake_link() {
    $.ajax({
        url: window.API_BASE_URL + '/api/services/app/AppStore/CheckUpdateAsync?packageName=com.zykj.mistake&version=11&appType=0',
        type: 'get',
        // 设置的是请求参数
        data: {
            packageName: "com.zykj.mistake",
            version: 11,
            appType: 0
        },
        dataType: 'json', // 用于设置响应体的类型 注意 跟 data 参数没关系！！！
        success: function (res) {
            // 一旦设置的 dataType 选项，就不再关心 服务端 响应的 Content-Type 了
            // 客户端会主观认为服务端返回的就是 JSON 格式的字符串
            console.log(res.result.fileUrl);
            mistake_link = res.result.fileUrl;
        }
    });

}

function download_mistake() {

    // 创建下载进度模态框
    if (!document.getElementById('noteDownloadModal')) {
        let modalHtml = `
        <div class="modal fade show" id="noteDownloadModal" tabindex="-1" style="display:block;background:rgba(0,0,0,0.5);" aria-modal="true" role="dialog">
            <div class="modal-dialog modal-dialog-centered">
                <div class="modal-content">
                    <div class="modal-header">
                        <h5 class="modal-title">下载进度</h5>
                    </div>
                    <div class="modal-body">
                        <div id="noteDownloadProgress">正在准备下载...</div>
                    </div>
                    <div class="modal-footer">
                        <button type="button" class="btn btn-secondary" onclick="document.getElementById('noteDownloadModal').remove()">关闭</button>
                    </div>
                </div>
            </div>
        </div>`;
        let div = document.createElement('div');
        div.innerHTML = modalHtml;
        document.body.appendChild(div);
    } else {
        document.getElementById('noteDownloadProgress').innerText = "正在准备下载...";
        document.getElementById('noteDownloadModal').style.display = "block";
    }

    // 下载文件并展示进度
    let url = proxyUrl(mistake_link);
    let filename = mistake_link.split('/').pop();

    fetch(url)
        .then(response => {
            if (!response.ok) throw new Error("下载失败");
            const contentLength = response.headers.get('Content-Length');
            if (!contentLength) {
                document.getElementById('noteDownloadProgress').innerText = "正在下载...";
            }
            const total = contentLength ? parseInt(contentLength) : 0;
            let loaded = 0;
            const reader = response.body.getReader();
            let chunks = [];
            function read() {
                return reader.read().then(({ done, value }) => {
                    if (done) {
                        // 下载完成
                        let blob = new Blob(chunks);
                        let objectUrl = URL.createObjectURL(blob);
                        let a = document.createElement('a');
                        a.href = objectUrl;
                        a.download = filename;
                        document.body.appendChild(a);
                        a.click();
                        document.body.removeChild(a);
                        document.getElementById('noteDownloadProgress').innerText = "下载完成";
                        setTimeout(() => {
                            let modal = document.getElementById('noteDownloadModal');
                            if (modal) modal.remove();
                            URL.revokeObjectURL(objectUrl);
                        }, 1500);
                        return;
                    }
                    chunks.push(value);
                    loaded += value.length;
                    if (total) {
                        let percent = Math.floor(loaded / total * 100);
                        document.getElementById('noteDownloadProgress').innerText = `下载进度：${percent}%`;
                    } else {
                        document.getElementById('noteDownloadProgress').innerText = `已下载 ${loaded} 字节...`;
                    }
                    return read();
                });
            }
            return read();
        })
        .catch(e => {
            document.getElementById('noteDownloadProgress').innerText = "下载失败：" + e.message;
        });
}

function reload_web_link() {
    $.ajax({
        url: window.API_BASE_URL + '/api/services/app/AppStore/CheckUpdateAsync?packageName=com.zykj.subscriber&version=11&appType=0',
        type: 'get',
        // 设置的是请求参数
        data: {
            packageName: "com.zykj.subscriber",
            version: 11,
            appType: 0
        },
        dataType: 'json', // 用于设置响应体的类型 注意 跟 data 参数没关系！！！
        success: function (res) {
            // 一旦设置的 dataType 选项，就不再关心 服务端 响应的 Content-Type 了
            // 客户端会主观认为服务端返回的就是 JSON 格式的字符串
            console.log(res.result.fileUrl);
            web_link = res.result.fileUrl;
        }
    });

}

function download_web() {

    // 创建下载进度模态框
    if (!document.getElementById('noteDownloadModal')) {
        let modalHtml = `
        <div class="modal fade show" id="noteDownloadModal" tabindex="-1" style="display:block;background:rgba(0,0,0,0.5);" aria-modal="true" role="dialog">
            <div class="modal-dialog modal-dialog-centered">
                <div class="modal-content">
                    <div class="modal-header">
                        <h5 class="modal-title">下载进度</h5>
                    </div>
                    <div class="modal-body">
                        <div id="noteDownloadProgress">正在准备下载...</div>
                    </div>
                    <div class="modal-footer">
                        <button type="button" class="btn btn-secondary" onclick="document.getElementById('noteDownloadModal').remove()">关闭</button>
                    </div>
                </div>
            </div>
        </div>`;
        let div = document.createElement('div');
        div.innerHTML = modalHtml;
        document.body.appendChild(div);
    } else {
        document.getElementById('noteDownloadProgress').innerText = "正在准备下载...";
        document.getElementById('noteDownloadModal').style.display = "block";
    }

    // 下载文件并展示进度
    let url = proxyUrl(web_link);
    let filename = web_link.split('/').pop();

    fetch(url)
        .then(response => {
            if (!response.ok) throw new Error("下载失败");
            const contentLength = response.headers.get('Content-Length');
            if (!contentLength) {
                document.getElementById('noteDownloadProgress').innerText = "正在下载...";
            }
            const total = contentLength ? parseInt(contentLength) : 0;
            let loaded = 0;
            const reader = response.body.getReader();
            let chunks = [];
            function read() {
                return reader.read().then(({ done, value }) => {
                    if (done) {
                        // 下载完成
                        let blob = new Blob(chunks);
                        let objectUrl = URL.createObjectURL(blob);
                        let a = document.createElement('a');
                        a.href = objectUrl;
                        a.download = filename;
                        document.body.appendChild(a);
                        a.click();
                        document.body.removeChild(a);
                        document.getElementById('noteDownloadProgress').innerText = "下载完成";
                        setTimeout(() => {
                            let modal = document.getElementById('noteDownloadModal');
                            if (modal) modal.remove();
                            URL.revokeObjectURL(objectUrl);
                        }, 1500);
                        return;
                    }
                    chunks.push(value);
                    loaded += value.length;
                    if (total) {
                        let percent = Math.floor(loaded / total * 100);
                        document.getElementById('noteDownloadProgress').innerText = `下载进度：${percent}%`;
                    } else {
                        document.getElementById('noteDownloadProgress').innerText = `已下载 ${loaded} 字节...`;
                    }
                    return read();
                });
            }
            return read();
        })
        .catch(e => {
            document.getElementById('noteDownloadProgress').innerText = "下载失败：" + e.message;
        });
}

function reload_chat_link() {
    $.ajax({
        url: window.API_BASE_URL + '/api/services/app/AppStore/CheckUpdateAsync?packageName=com.zykj.student.dialogue&version=11&appType=0',
        type: 'get',
        // 设置的是请求参数
        data: {
            packageName: "com.zykj.student.dialogue",
            version: 11,
            appType: 0
        },
        dataType: 'json', // 用于设置响应体的类型 注意 跟 data 参数没关系！！！
        success: function (res) {
            // 一旦设置的 dataType 选项，就不再关心 服务端 响应的 Content-Type 了
            // 客户端会主观认为服务端返回的就是 JSON 格式的字符串
            console.log(res.result.fileUrl);
            chat_link = res.result.fileUrl;
        }
    });

}

function download_chat() {

    // 创建下载进度模态框
    if (!document.getElementById('noteDownloadModal')) {
        let modalHtml = `
        <div class="modal fade show" id="noteDownloadModal" tabindex="-1" style="display:block;background:rgba(0,0,0,0.5);" aria-modal="true" role="dialog">
            <div class="modal-dialog modal-dialog-centered">
                <div class="modal-content">
                    <div class="modal-header">
                        <h5 class="modal-title">下载进度</h5>
                    </div>
                    <div class="modal-body">
                        <div id="noteDownloadProgress">正在准备下载...</div>
                    </div>
                    <div class="modal-footer">
                        <button type="button" class="btn btn-secondary" onclick="document.getElementById('noteDownloadModal').remove()">关闭</button>
                    </div>
                </div>
            </div>
        </div>`;
        let div = document.createElement('div');
        div.innerHTML = modalHtml;
        document.body.appendChild(div);
    } else {
        document.getElementById('noteDownloadProgress').innerText = "正在准备下载...";
        document.getElementById('noteDownloadModal').style.display = "block";
    }

    // 下载文件并展示进度
    let url = proxyUrl(chat_link);
    let filename = chat_link.split('/').pop();

    fetch(url)
        .then(response => {
            if (!response.ok) throw new Error("下载失败");
            const contentLength = response.headers.get('Content-Length');
            if (!contentLength) {
                document.getElementById('noteDownloadProgress').innerText = "正在下载...";
            }
            const total = contentLength ? parseInt(contentLength) : 0;
            let loaded = 0;
            const reader = response.body.getReader();
            let chunks = [];
            function read() {
                return reader.read().then(({ done, value }) => {
                    if (done) {
                        // 下载完成
                        let blob = new Blob(chunks);
                        let objectUrl = URL.createObjectURL(blob);
                        let a = document.createElement('a');
                        a.href = objectUrl;
                        a.download = filename;
                        document.body.appendChild(a);
                        a.click();
                        document.body.removeChild(a);
                        document.getElementById('noteDownloadProgress').innerText = "下载完成";
                        setTimeout(() => {
                            let modal = document.getElementById('noteDownloadModal');
                            if (modal) modal.remove();
                            URL.revokeObjectURL(objectUrl);
                        }, 1500);
                        return;
                    }
                    chunks.push(value);
                    loaded += value.length;
                    if (total) {
                        let percent = Math.floor(loaded / total * 100);
                        document.getElementById('noteDownloadProgress').innerText = `下载进度：${percent}%`;
                    } else {
                        document.getElementById('noteDownloadProgress').innerText = `已下载 ${loaded} 字节...`;
                    }
                    return read();
                });
            }
            return read();
        })
        .catch(e => {
            document.getElementById('noteDownloadProgress').innerText = "下载失败：" + e.message;
        });
}



async function reload_all() {
    reload_test_link();
    reload_chat_link();
    reload_learn_link();
    reload_web_link();
    reload_mistake_link();
    reload_note_link();
    reload_user_link();
}

function reload_token() {
    $("#show_token").attr("value", localStorage.getItem("token"));
}

function show_class_table() {
    // 用当前登录学校的 navPage（原来写死某校域名 + zyapi 中转，换学校就串了）
    window.open(window.navSrc("#/class"));
}

function show_online_test() {
    window.open("https:\/\/m.dongni100.com\/system\/login?redirectUrl=%2F");
}

function copy_token() {
    const inputElement = document.querySelector('#show_token');
    inputElement.select();
    document.execCommand('copy');
}

function change_object() {
    var leng = 1;
    var changed = 0;
    while (leng > 0) {
        var ob = document.getElementsByTagName("object");
        leng = ob.length;
        for (i = 0; i < ob.length; i++) {
            var name = ob[i].name;
            var link = proxyUrl(ob[i].data);
            var div = document.getElementById('show');
            //div.innerHTML += '<video src="' + link + '" type="video/mp4"  width="100%" controls="controls" loop="-1">';
            var new_tag_p = document.createElement("p");
            new_tag_p.innerHTML += '附件：' + name + '&emsp;<a teype="button"  class="down" onclick="down_file(this)" type="' + link + '">点击下载</a>' + '&emsp;<a teype="button"  class="down" onclick="set_object(this)" type="' + link + '">在线查看</a>';
            //div.innerHTML += '<p>' + name + '&emsp;<a teype="button"  class="down" onclick="set_object(this)" type="' + link + '">点击</a>';
            div.insertBefore(new_tag_p, ob[i]);
            ob[i].remove();
            changed += 1;
            console.log(name);
            console.log(link);
        }
    }
    return changed;
}

function change_video() {
    var ob = document.getElementsByTagName("video");
    var changed = 0;
    for (i = 0; i < ob.length; i++) {
        if (ob[i].hasAttribute('controls')) {
            console.log("Pass");
        } else {
            var name = ob[i].src;
            var link = proxyUrl(ob[i].src);
            var div = document.getElementById('show');
            //div.innerHTML += '<video src="' + link + '" type="video/mp4"  width="100%" controls="controls" loop="-1">';
            var new_tag_p = document.createElement("p");
            new_tag_p.innerHTML += '附件：' + name + '&emsp;<a teype="button"  class="down" onclick="down_file(this)" type="' + link + '">点击下载</a>' + '&emsp;<a teype="button"  class="down" onclick="set_object(this)" type="' + link + '">在线查看</a>';
            //div.innerHTML += '<p>' + name + '&emsp;<a teype="button"  class="down" onclick="set_object(this)" type="' + link + '">点击</a>';
            div.insertBefore(new_tag_p, ob[i]);
            ob[i].remove();
            changed += 1;
            console.log(name);
            console.log(link);
        }

    }
    return changed;
}

function change_div() {
    var ob = document.getElementsByTagName("div");
    var changed = 0;
    for (i = 0; i < ob.length; i++) {
        if (ob[i].hasAttribute("data-type")) {
            if (ob[i].getAttribute("data-type") == "ppt") {
                var name = ob[i].getAttribute("data-name");
                var link = ob[i].getAttribute("data-url");
                var div = document.getElementById('show');
                //div.innerHTML += '<video src="' + link + '" type="video/mp4"  width="100%" controls="controls" loop="-1">';
                var new_tag_p = document.createElement("p");
                new_tag_p.innerHTML += '附件：' + name + '&emsp;<a teype="button"  class="down" onclick="down_file(this)" type="' + proxyUrl(link) + '">点击下载</a>' + '&emsp;<a teype="button"  class="down" onclick="set_ppt(this)" type="' + link + '">在线查看</a>';
                //div.innerHTML += '<p>' + name + '&emsp;<a teype="button"  class="down" onclick="set_object(this)" type="' + link + '">点击</a>';
                div.insertBefore(new_tag_p, ob[i]);
                ob[i].remove();
                changed += 1;
                //div.innerHTML += '<a teype="button"  class="down" onclick="down_file(this)" type="'+link+'">点击下载</a>'
                console.log(name);
                console.log(link);
            }
            if (ob[i].getAttribute("data-type") == "pdf") {
                var name = ob[i].getAttribute("data-name");
                var link = proxyUrl(ob[i].getAttribute("data-url"));
                var div = document.getElementById('show');
                //div.innerHTML += '<video src="' + link + '" type="video/mp4"  width="100%" controls="controls" loop="-1">';
                var new_tag_p = document.createElement("p");
                new_tag_p.innerHTML += '附件：' + name + '&emsp;<a teype="button"  class="down" onclick="down_file(this)" type="' + link + '">点击下载</a>' + '&emsp;<a teype="button"  class="down" onclick="set_pdf(this)" type="' + link + '">在线查看</a>';
                //div.innerHTML += '<p>' + name + '&emsp;<a teype="button"  class="down" onclick="set_object(this)" type="' + link + '">点击</a>';
                div.insertBefore(new_tag_p, ob[i]);
                ob[i].remove();
                changed += 1;
                //div.innerHTML += '<a teype="button"  class="down" onclick="down_file(this)" type="'+link+'">点击下载</a>'
                console.log(name);
                console.log(link);
            }
            if (ob[i].getAttribute("data-type") == "image-block") {
                console.log("sdsafd");
                ob[i].querySelector('img').setAttribute('width', '100%');
                ob[i].setAttribute('data-type', 'image-block-changed');
                ob[i].querySelector('img').src = proxyImgSrc(ob[i].querySelector('img').src);
                changed += 1;
                console.log(name);
                console.log(link);
            }

        }
        if (ob[i].hasAttribute("data-id")) {
            var name = ob[i].getAttribute("data-title");
            //div.innerHTML += '<a teype="button"  class="down" onclick="down_file(this)" type="'+link+'">点击下载</a>'
            var div = document.getElementById('show');
            //div.innerHTML += '<video src="' + link + '" type="video/mp4"  width="100%" controls="controls" loop="-1">';
            var new_tag_p = document.createElement("p");
            new_tag_p.setAttribute("class", "milky");
            new_tag_p.innerHTML += '无法查看习题：' + name;
            //div.innerHTML += '<p>' + name + '&emsp;<a teype="button"  class="down" onclick="set_object(this)" type="' + link + '">点击</a>';
            div.insertBefore(new_tag_p, ob[i]);
            ob[i].remove();
            changed += 1;
            console.log(name);
            console.log(link);
        }
    }
    return changed;
}

function sleep(time) {
    return new Promise((resolve) => setTimeout(resolve, time));
}

async function change_all() {
    $(".ball").fadeIn(500);
    //change_object();
    while (change_object() != 0) {
        console.log("ag");
    }
    await sleep(100);
    //change_video();
    while (change_video() != 0) {
        console.log("ag");
    }
    await sleep(100);
    //for (i = 1; i < 20; i++) {
    //    change_div();
    //    await sleep(50);
    //}//无动画效果の滚动到顶部 也可解决ios调用键盘之后的空白问题
    while (change_div() != 0) {
        console.log("ag");
    }
    window.scroll(0, 0);
    //有动画效果の滚动到顶部
    $("html,body").animate({
        scrollTop: 0
    }, 500);
    await sleep(50);
    //无动画效果の滚动到顶部 也可解决ios调用键盘之后的空白问题
    window.scroll(0, 0);
    //有动画效果の滚动到顶部
    $("html,body").animate({
        scrollTop: 0
    }, 500);
    $(".ball").fadeOut(500);

}

var page_json = "";
var page_name = "";
let allCourses = [];
let filteredCourses = [];

async function show_lesson() {
    allCourses = [];
    let page = 1;

    while (true) {
        try {
            const res = await $.ajax({
                url: `${window.API_BASE_URL}/SelfStudy/api/Learn/LearningCourses?page=${page}`,
                type: "get",
                dataType: "json",
                beforeSend: function (request) {
                    request.setRequestHeader("Content-Type", "application/json");
                    request.setRequestHeader("Authorization", "Bearer " + localStorage.getItem("token"));
                }
            });

            if (res.data && res.data.length > 0) {
                allCourses = allCourses.concat(res.data);
                page++; // 请求下一页
            } else {
                break; // 数据为空，停止分页
            }
        } catch (err) {
            console.error("课程请求失败:", err);
            $("#courseGrid").html("<p class='text-danger'>加载失败，请重试。</p>");
            return;
        }
    }

    filteredCourses = allCourses;
    renderCourseCards();
}

// 渲染课程卡片
function renderCourseCards() {
    const grid = $("#courseGrid");
    grid.empty();

    if (!filteredCourses || filteredCourses.length === 0) {
        grid.html("<p class='text-muted'>暂无课程。</p>");
        return;
    }

    filteredCourses.forEach((item) => {
        const isDisabled = item.status === 0;
        // 中转已失效：封面一律走直链（proxyImgSrc），不再拼那个已死的地址
        let coverUrl = proxyImgSrc(item.cover);
        const progress = item.progress || 0;
        const teacher = item.userName || "未知教师";
        const subject = item.subjectName || "未知学科";

        const cardHtml = `
        <div class="col-12 col-md-6 col-lg-4">
            <div class="card shadow-sm ${isDisabled ? "opacity-50" : "hover-shadow"}" 
                style="cursor:${isDisabled ? "not-allowed" : "pointer"};"
                onclick="${isDisabled ? "" : `selectCourse(${item.id}, '${item.title.replace(/'/g, "\\'")}')`}">
                <img src="${coverUrl}" class="card-img-top" alt="封面" style="object-fit:cover; height:180px;">
                <div class="card-body">
                    <h5 class="card-title text-truncate">${item.title}${isDisabled ? "（已下架）" : ""}</h5>
                    <p class="card-text mb-1"><strong>学科：</strong>${subject}</p>
                    <p class="card-text mb-1"><strong>教师：</strong>${teacher}</p>
                    <p class="card-text mb-0"><strong>进度：</strong>${progress}%</p>
                </div>
            </div>
        </div>`;
        grid.append(cardHtml);
    });
}

// 搜索过滤
function filterCourses() {
    const keyword = $("#courseSearch").val().toLowerCase();
    filteredCourses = allCourses.filter(c => c.title.toLowerCase().includes(keyword));
    renderCourseCards();
}


function selectCourse(id, title) {
    $("#course_input").val(title);
    $("#id_input").val(id);
    $("#courseModal").modal("hide");
    window._currentShare = { type: 'course', id: id, title: title };
    $('#courseShareBtn').show();
    // 加载课程详情
    show_class();
}

function show_class() {
    const courseId = $("#id_input").val();
    if (!courseId) return;

    $.ajax({
        url: `${window.API_BASE_URL}/SelfStudy/api/Learn/CourseDetail?id=` + courseId,
        type: "get",
        dataType: "json",
        beforeSend: function (request) {
            request.setRequestHeader("Content-Type", "application/json");
            request.setRequestHeader("Authorization", "Bearer " + localStorage.getItem("token"));
        },
        success: function (res) {
            const container = $("#cid_card");
            container.empty();

            const catalogs = res.data.catalogs;
            if (!catalogs || catalogs.length === 0) {
                container.append(`<div class="text-muted">该课程暂无章节</div>`);
                $("#cid_input").val("");
                return;
            }

            function renderChapter(chapters, parent) {
                chapters.forEach(c => {
                    const div = $("<div>").addClass("chapter-item");
                    let prefix;

                    if (c.isLeaf) {
                        prefix = ''; // 叶子章节用原点
                    } else {
                        prefix = '<span class="triangle">●</span>'; // 文件夹用三角
                        div.addClass("folder");
                    }

                    div.append(`<span class="title">${prefix} ${c.title}</span>`);

                    if (c.isLeaf) {
                        div.css("cursor", "pointer");
                        div.on("click", function (e) {
                            e.stopPropagation(); // 阻止事件冒泡到父节点
                            $("#cid_card .chapter-item").removeClass("selected");
                            $(this).addClass("selected");
                            $("#cid_input").val(c.id);
                            window._currentShare = { type: 'chapter', id: $("#id_input").val(), chapterId: c.id, title: c.title };
                            $('#courseShareBtn').show();
                            show_page();
                        });
                    } else {
                        div.css("cursor", "default");

                        // 可折叠子节点
                        if (c.children && c.children.length > 0) {
                            const childContainer = $("<div>").addClass("chapter-children");
                            div.append(childContainer);

                            div.on("click", function (e) {
                                e.stopPropagation(); // 阻止事件冒泡
                                const expanded = div.hasClass("expanded");
                                div.toggleClass("expanded");
                                childContainer.slideToggle(150);
                            });

                            renderChapter(c.children, childContainer);
                        }
                    }


                    parent.append(div);
                });
            }

            renderChapter(catalogs, container);
        },
        error: function () {
            const container = $("#cid_card");
            container.empty();
            container.append(`<div class="text-danger">章节加载失败，请重试</div>`);
            $("#cid_input").val("");
        }
    });
}


function set_ids() {
    $("#cid_input").val($("#cid_c").val());
    show_page();
}

function show_page() {
    $.ajax({
        url:
            `${window.API_BASE_URL}/SelfStudy/api/learn/readContent?catalogId=` +
            $("#cid_input").val() +
            "&courseId=" +
            $("#id_input").val(),
        type: "get",
        dataType: "json",
        beforeSend: function (request) {
            request.setRequestHeader("Content-Type", "application/json");
            request.setRequestHeader("Authorization", "Bearer " + localStorage.getItem("token"));
        },
        success: function (res) {
            page_json = JSON.stringify(res.data.content);
            page_name = $("#course_input").val();
            const div = document.getElementById("show");
            div.replaceChildren();
            div.innerHTML += res.data.content;
            change_all();
        },
    });
}

function down_file(data) {
    let url = data.type;
    if (url && typeof url === 'string' && url.startsWith('http://')) {
        url = proxyUrl(url);
    }
    window.open(url);
    console.log(data.type);
}

function output_file(data) {
    // 要保存的字符串
    const stringData = data;
    // dada 表示要转换的字符串数据，type 表示要转换的数据格式
    const blob = new Blob([stringData], {
        type: "text/plain;charset=utf-8"
    })
    // 根据 blob生成 url链接
    const objectURL = URL.createObjectURL(blob)

    // 创建一个 a 标签Tag
    const aTag = document.createElement('a')
    // 设置文件的下载地址
    aTag.href = objectURL
    // 设置保存后的文件名称
    aTag.download = page_name + "_raw.rcf";
    // 给 a 标签添加点击事件
    aTag.click()
    // 释放一个之前已经存在的、通过调用 URL.createObjectURL() 创建的 URL 对象。
    // 当你结束使用某个 URL 对象之后，应该通过调用这个方法来让浏览器知道不用在内存中继续保留对这个文件的引用了。
    URL.revokeObjectURL(objectURL)
}

function down_adv() {
    output_file(page_json);
}

function back_to_lesson() {
    $('#lessonModal').modal('hide');
}

$('#lessonModal').modal('hide');

function go_to_picture() {
    $('#lessonModal').modal('show');
}

function set_object(data) {
    console.log(data);

    const src = data.type;

    // 清空原来的内容
    $("#show_re").find("*").remove();

    // 创建一个用于 DPlayer 的容器
    $('#show_re').append('<div id="dplayer_container"></div>');

    // 初始化 DPlayer
    const dp = new DPlayer({
        container: document.getElementById('dplayer_container'),
        autoplay: true,
        video: {
            url: src,       // 视频地址
            type: 'auto',   // 自动识别视频类型
            pic: '',        // 可选封面
        },
        loop: true,        // 循环播放
        preload: 'auto',   // 自动预加载，边下边播
    });

    go_to_picture();

    // 滚动到顶部，带动画效果
    $("html,body").animate({ scrollTop: 0 }, 500);
}


function set_ppt(data) {
    console.log(data)
    link = data.type;
    ////div.innerHTML += '<iframe src="https://view.officeapps.live.com/op/embed.aspx?src=' + link + '" width="100%" height="600"></iframe>';
    $("#show_re").find("*").remove();
    $('#show_re').append('<iframe src="https://view.officeapps.live.com/op/embed.aspx?src=' + link + '" width="100%" height="600"></iframe>');
    go_to_picture();
    window.scroll(0, 0);
    //有动画效果の滚动到顶部
    $("html,body").animate({
        scrollTop: 0
    }, 500);
}

//
function set_pdf(data) {
    console.log(data)
    link = data.type;
    //div.innerHTML += '<embed src="' + link + '" width="100%" height="1000" type="application/pdf">';
    $("#show_re").find("*").remove();

    $('#show_re').append('<iframe src="./web/viewer.html?file=' + link + '" width="100%" height="600"></iframe>');
    go_to_picture();
    window.scroll(0, 0);
    //有动画效果の滚动到顶部
    $("html,body").animate({
        scrollTop: 0
    }, 500);
}

//===============================================


// 生成 nonce
function generateNonce() {
    return ([1e7] + -1e3 + -4e3 + -8e3 + -1e11).replace(/[018]/g, c =>
        (c ^ crypto.getRandomValues(new Uint8Array(1))[0] & 15 >> c / 4).toString(16)
    );
}

// MD5
function md5(str) {
    return CryptoJS.MD5(str).toString().toUpperCase();
}

// 获取用户ID
async function getUserId() {
    const token = localStorage.getItem("token");
    if (!token) throw new Error("localStorage 中未找到 token");

    const url = `${window.API_BASE_URL}/api/services/app/User/GetInfoAsync`;
    const headers = {
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        "Authorization": `Bearer ${token}`
    };

    const resp = await fetch(url, { method: "GET", headers });
    if (!resp.ok) throw new Error("请求用户信息失败: " + resp.status);

    const data = await resp.json();
    if (data.result && data.result.id) return String(data.result.id);
    throw new Error("无法获取用户ID: " + JSON.stringify(data));
}

// 更新 URL 预览
function updateUrlPreview() {
    const prefix = window.ossBaseUrl || "https://ezy-sxz.oss-cn-hangzhou.aliyuncs.com/";
    const fc = document.getElementById("selectFc").value;
    const userId = document.getElementById("urlUserId").textContent;
    const nonce = document.getElementById("inputNonce").value || "自动生成";
    const fileName = document.getElementById("inputFileName").value || "文件名.ext";
    document.getElementById("urlPreview").textContent = `${prefix}${fc}${userId}${nonce}/${fileName}`;
}

// 按指定时区取 yyyyMMdd。en-CA 的日期格式恰好是 YYYY-MM-DD。
function ymdInTimeZone(date, tz) {
    try {
        return date.toLocaleDateString("en-CA", { timeZone: tz }).replace(/-/g, "");
    } catch (e) {
        return date.toISOString().slice(0, 10).replace(/-/g, "");
    }
}

// 上传文件
// OSS STS 令牌缓存（见 uploadFile 里的说明）
var __ossTokenCache = { key: "", at: 0, result: null };
var OSS_TOKEN_TTL_MS = 10 * 60 * 1000;

async function uploadFile(file, userId, fc, nonceInput, fileNameInput) {
    const V_MAP = {
        note_v2: 1, eval_v2: 2, quora_v2: 3, mistake_v2: 4,
        study_v2: 5, column_v2: 6, paper_v2: 7, revise_v2: 8,
        selection_v2: 9, manage_v2: 19
    };
    const G_MAP = { res: 1 };
    const fr = "res", ft = 2, fe = "", fo = "0";

    const nonce = nonceInput.trim() || generateNonce();
    const remoteFileName = fileNameInput.trim() || file.name;
    const ts = Date.now();
    // 对象路径里的日期必须与后端签发 STS 策略时用的日期一致。后端在国内机房，
    // 按北京时间取 yyyyMMdd；而 toISOString() 是 UTC，于是每天 00:00–08:00
    // 客户端会少算一天，PUT 被策略拒绝（"Access denied by authorizer's policy."）。
    const dateStr = ymdInTimeZone(new Date(), "Asia/Shanghai");
    const dateStrUtc = new Date().toISOString().slice(0, 10).replace(/-/g, "");

    const raw_str = `${userId}+${fc}+${fr}+${ft}+${fe}+${fo}+${nonce}+${ts}`;
    const sign = md5(raw_str);

    const token = localStorage.getItem("token");
    const json_data = { fc: V_MAP[fc], fr: G_MAP[fr], ft, fe, fo, nonce, ts, sign };

    // STS 令牌一次上传只该换一次：原来每传一个对象就调一次 GenerateTokenV2Async，
    // 并发上传会瞬时打出一串请求，服务端直接回 503「操作太频繁」。
    // 这里按「账号 + 分类」缓存 10 分钟，过期再换。
    // 缓存键带上 nonce（同一篇笔记的 customFileId）：STS 策略是围着这次 nonce 签的，
    // 跨笔记复用会被 OSS 判 AccessDenied。这样一篇笔记只换一次令牌（16 次 → 1 次）。
    const cacheKey = (token || "").slice(-24) + "|" + fc + "|" + nonce;
    let result = null;
    if (__ossTokenCache.key === cacheKey && Date.now() - __ossTokenCache.at < OSS_TOKEN_TTL_MS) {
        result = __ossTokenCache.result;
    } else {
        const resp = await fetch(`${window.API_BASE_URL}/api/services/app/ObjectStorage/GenerateTokenV2Async`, {
            method: "POST",
            headers: { "Accept": "application/json", "Authorization": `Bearer ${token}`, "Content-Type": "application/json" },
            body: JSON.stringify(json_data)
        });

        if (!resp.ok) {
            const errorText = await resp.text();
            throw new Error(`服务器响应错误(${resp.status}): ${errorText.substring(0, 100)}`);
        }

        const responseText = await resp.text();
        let data;
        try {
            data = JSON.parse(responseText);
        } catch (parseError) {
            console.error('JSON解析失败:', parseError, '响应内容:', responseText);
            throw new Error('服务器返回数据格式错误，请重新登录后再试');
        }

        if (!data.result) throw new Error("获取 token 失败: " + JSON.stringify(data));
        result = data.result;
        __ossTokenCache = { key: cacheKey, at: Date.now(), result: result };
    }

    const client = new OSS({
        region: result.region || "oss-cn-hangzhou",
        accessKeyId: result.accessKeyId,
        accessKeySecret: result.accessKeySecret,
        stsToken: result.securityToken,
        bucket: result.bucket
    });

    const keyFor = (d) => `${fc}/${fr}/${userId}/${d}/${nonce}/${remoteFileName}`;
    let usedDate = dateStr;
    try {
        await client.put(keyFor(dateStr), file);
    } catch (e) {
        const msg = String((e && e.message) || "");
        const code = String((e && e.code) || "");
        const policyDenied = code === "AccessDenied" || /authorizer's policy/i.test(msg);
        if (!policyDenied || dateStrUtc === dateStr) {
            throw new Error(
                `OSS 上传失败（bucket=${result.bucket || "?"}, region=${result.region || "?"}, ` +
                `key=${keyFor(dateStr)}, code=${code || "?"}）: ${msg}`
            );
        }
        // 后端若按 UTC 取日期，则退回 UTC 再试一次（两次都失败才会报错）
        console.warn(`[uploadFile] 日期 ${dateStr} 被策略拒绝，改用 UTC 日期 ${dateStrUtc} 重试`);
        usedDate = dateStrUtc;
        await client.put(keyFor(usedDate), file);
    }
    // 供 pdf-upload.js 构造 ossBase 与笔记 fileUrl 时复用，保证与实际对象路径一致
    window.ossDateStr = usedDate;

    const endpoint = (result.endpoint || `https://${result.bucket}.oss-cn-hangzhou.aliyuncs.com`);
    return (endpoint.replace(/\/+$/, '') + '/' + keyFor(usedDate));
}

// 页面加载时获取用户ID并更新前缀
async function loadRoot() {
    try {
        const userId = await getUserId();
        window.currentUserId = userId;
        document.getElementById("urlUserId").textContent = "/res/" + userId + "/";

        // 通过 API 获取 OSS bucket/region，构建根 URL
        await fetchOssBaseUrl(userId);
        document.getElementById("ossPrefix").textContent = window.ossBaseUrl;

        // 监听变化更新预览
        document.getElementById("inputNonce").addEventListener("input", updateUrlPreview);
        document.getElementById("inputFileName").addEventListener("input", updateUrlPreview);
        document.getElementById("selectFc").addEventListener("change", updateUrlPreview);

        updateUrlPreview();
    } catch (e) {
        console.error(e);
        document.getElementById("urlUserId").textContent = "无法获取用户ID";
        document.getElementById("ossPrefix").textContent = "获取失败";
    }
};

// 调用 GenerateTokenV2Async 获取 bucket/region 并缓存根 URL
async function fetchOssBaseUrl(userId) {
    if (window.ossBaseUrl) return;
    const token = localStorage.getItem("token");
    if (!token) throw new Error("未登录");
    const nonce = generateNonce();
    const ts = Date.now();
    const raw_str = `${userId}+note_v2+res+1++0+${nonce}+${ts}`;
    const sign = md5(raw_str);
    const resp = await fetch(`${window.API_BASE_URL}/api/services/app/ObjectStorage/GenerateTokenV2Async`, {
        method: "POST",
        headers: {
            "Accept": "application/json",
            "Authorization": `Bearer ${token}`,
            "Content-Type": "application/json"
        },
        body: JSON.stringify({ fc: 1, fr: 1, ft: 2, fe: "", fo: "0", nonce, ts, sign })
    });
    const data = await resp.json();
    if (!data.result) throw new Error("获取 OSS 配置失败");
    const r = data.result;
    const region = r.region || "oss-cn-hangzhou";
    const bucket = r.bucket || "ezy-sxz";
    window.ossBaseUrl = `https://${bucket}.${region}.aliyuncs.com/`;
}

// 上传按钮事件
async function uploadFileBtn() {
    const file = document.getElementById("fileInput").files[0];
    const fc = document.getElementById("selectFc").value;
    const nonce = document.getElementById("inputNonce").value;
    const fileName = document.getElementById("inputFileName").value;

    if (!file) return swal("请选择文件");
    if (!window.currentUserId) return swal("未获取用户ID，无法上传");

    const resultEl = document.getElementById("uploadResult");
    resultEl.textContent = "上传中...";
    try {
        const fullUrl = await uploadFile(file, window.currentUserId, fc, nonce, fileName);
        resultEl.innerHTML = `上传成功: <a href="${fullUrl}" target="_blank">${fullUrl}</a>`;
    } catch (e) {
        console.error(e);
        resultEl.textContent = "上传失败: " + e.message;
    }
};


// ============ 状态 ============


// ============ 获取笔记列表 ============
// 判断是否使用 special 中转路径
// special 路径只存在于 zyapi.loshop.com.cn（学校代理服务器）
function useSpecialPath() {
    const baseUrl = window.API_BASE_BASE_URL || window.API_BASE_URL;
    // special 路径只支持走 zyapi 中转的部署（通过 zyapi.loshop.com.cn 访问）
    return baseUrl && baseUrl.includes("zyapi.loshop.com.cn");
}

// 获取云笔记 API 路径（自适应：走中转时用 special 代理，否则用原路径）Resources
function getCloudNoteApiPath(endpoint, encryptedParams) {
    const specialUrl = `${window.API_BASE_URL}/special/${endpoint}?${encryptedParams}`;
    const directUrl = `${window.API_BASE_URL}/CloudNotes/api/Notes/${endpoint}?${encryptedParams}`;
    return useSpecialPath() ? specialUrl : directUrl;
}
function getCloudNoteApiPathR(endpoint, encryptedParams) {
    const specialUrl = `${window.API_BASE_URL}/special/${endpoint}?${encryptedParams}`;
    const directUrl = `${window.API_BASE_URL}/CloudNotes/api/Resources/${endpoint}?${encryptedParams}`;
    return useSpecialPath() ? specialUrl : directUrl;
}

async function fetchCloudNotesByParent(parentId = "0") {
    const params = `parentid=${parentId}&isNoteNode=true`;
    const encryptedParams = window.aesEncrypt(params);
    const response = await fetch(getCloudNoteApiPath("GetByParentId", encryptedParams), {
        headers: { "Authorization": `Bearer ${localStorage.getItem("token")}` }, cache: "no-store"
    });
    if (!response.ok) throw new Error(`Cloud note list failed (HTTP ${response.status})`);
    const json = await response.json();
    if (!(json.code === 0 || json.code === "0")) throw new Error(json.msg || "Cloud note list failed");
    const data = JSON.parse(window.aesDecrypt(json.data) || "{}");
    if (!Array.isArray(data.noteList)) throw new Error("Invalid cloud note list response");
    return data.noteList;
}
window.fetchCloudNotesByParent = fetchCloudNotesByParent;

let cloudNoteRequest = 0;

async function loadNotes(parentId = "0") {
    const parent = String(parentId);
    const request = ++cloudNoteRequest;
    window._cloudNoteParent = parent;
    window._cloudNoteNodes = [];
    window._cloudNoteLoadedParent = null;
    const container = document.getElementById("noteList");
    if (container) container.textContent = "正在读取云笔记…";
    try {
        const rows = await fetchCloudNotesByParent(parent);
        if (request === cloudNoteRequest) {
            renderNotes(rows);
            window._cloudNoteLoadedParent = parent;
        }
        return rows;
    } catch (err) {
        if (request === cloudNoteRequest) {
            window._cloudNoteLoadedParent = null;
            console.error("Cloud note read failed", err);
            if (container) container.textContent = `Cloud note read failed: ${err.message}`;
        }
        return null;
    }
}

async function readCloudOperationResult(parent) {
    if (String(window._cloudNoteParent || "0") === parent) return loadNotes(parent);
    return fetchCloudNotesByParent(parent);
}

// ============ 云笔记列表：排序与分页 ============
// 排序方向写进选项文案（从 A 到 Z / 从新到旧），所以这里只需按 key 排序。
// 文件夹始终排在笔记前面，与排序方式无关 —— 这是原有行为，保持不变。
const cloudNoteSortKey = "cloudNoteSort";
const cloudNoteSortOptions = ["name-asc", "name-desc", "update-desc", "update-asc", "create-desc", "create-asc"];
const cloudNotePageSize = 50;
let cloudNoteSort = (() => {
    try {
        const saved = localStorage.getItem(cloudNoteSortKey);
        return cloudNoteSortOptions.includes(saved) ? saved : "name-asc";
    } catch (e) { return "name-asc"; }
})();
let cloudNotePage = 1;
let cloudNotePagerParent = null;

// createTime / updateTime 可能是 "2024-10-06 12:34:56"、ISO 串或毫秒时间戳，统一转成数值再比。
function noteTimeValue(note, key) {
    const raw = note ? note[key] : null;
    if (raw === undefined || raw === null || raw === "") return NaN;
    if (typeof raw === "number") return raw;
    const text = String(raw).trim();
    if (/^\d+$/.test(text)) return Number(text);
    let parsed = Date.parse(text);
    if (Number.isNaN(parsed)) parsed = Date.parse(text.replace(" ", "T"));
    return Number.isNaN(parsed) ? NaN : parsed;
}

function compareCloudNotes(a, b, sort) {
    const af = String(a.type) === "0", bf = String(b.type) === "0";
    if (af && !bf) return -1;
    if (!af && bf) return 1;
    const [field, direction] = String(sort || "name-asc").split("-");
    const sign = direction === "desc" ? -1 : 1;
    const byName = () => String(a.fileName || "").localeCompare(String(b.fileName || ""), "zh-Hans-CN");
    if (field === "name") return byName() * sign;
    const key = field === "create" ? "createTime" : "updateTime";
    const av = noteTimeValue(a, key), bv = noteTimeValue(b, key);
    const am = Number.isNaN(av), bm = Number.isNaN(bv);
    // 缺时间的条目固定沉底，不随正倒序翻转；两边都缺就退回按名称
    if (am && bm) return byName();
    if (am) return 1;
    if (bm) return -1;
    if (av === bv) return byName();
    return (av < bv ? -1 : 1) * sign;
}

function renderNotes(notes) {
    const container = document.getElementById("noteList");
    if (!container) return;
    const rows = Array.isArray(notes) ? [...notes] : [];
    window._cloudNoteNodes = rows;
    // 换目录回到第 1 页；同一目录内的刷新（新建文件夹、移入回收站）保持当前页
    const parent = String(window._cloudNoteParent || "0");
    if (parent !== cloudNotePagerParent) { cloudNotePagerParent = parent; cloudNotePage = 1; }
    const select = document.getElementById("noteSort");
    if (select && select.value !== cloudNoteSort) select.value = cloudNoteSort;
    container.replaceChildren();
    if (rows.length === 0) {
        container.textContent = "\uFF08\u6B64\u6587\u4EF6\u5939\u4E3A\u7A7A\uFF09";
        container.className = "list-group list-group-flush text-center text-muted py-4";
        renderNotePager(0);
        return;
    }
    container.className = "list-group list-group-flush";
    rows.sort((a, b) => compareCloudNotes(a, b, cloudNoteSort));
    const pageCount = Math.max(1, Math.ceil(rows.length / cloudNotePageSize));
    if (cloudNotePage > pageCount) cloudNotePage = pageCount;
    if (cloudNotePage < 1) cloudNotePage = 1;
    const offset = (cloudNotePage - 1) * cloudNotePageSize;
    for (const note of rows.slice(offset, offset + cloudNotePageSize)) {
        const isFolder = String(note.type) === "0";
        const row = document.createElement("div");
        row.className = "list-group-item d-flex justify-content-between align-items-center gap-2";
        // batch_pick.js 靠这三个 data-* 注入勾选框与做范围选择。
        // 以前它用 a.list-group-item 选择器 + __bpLastNotes 下标对齐，
        // 行改成 div 且加了排序/分页之后两边就对不上了（文件夹页勾选框整个消失）。
        row.dataset.fileId = String(note.fileId ?? "");
        row.dataset.fileName = String(note.fileName ?? "");
        row.dataset.noteType = String(note.type ?? "");
        const open = document.createElement("button");
        open.type = "button";
        open.className = "btn btn-link link-body-emphasis text-decoration-none text-start flex-grow-1 p-0";
        open.addEventListener("click", () => isFolder ? enterFolder(note.fileId, note.fileName) : noteDownload(note.fileId, note.fileName));
        const main = document.createElement("span");
        main.className = "d-flex align-items-center gap-2";
        const icon = document.createElement("img");
        icon.src = isFolder ? "/folder.svg" : "/note.svg";
        icon.alt = "";
        icon.width = 20;
        icon.height = 20;
        const info = document.createElement("span");
        const title = document.createElement("strong");
        title.textContent = String(note.fileName || "\u672A\u547D\u540D");
        const meta = document.createElement("small");
        meta.className = "d-block text-muted";
        // 排序里有「按修改时间」，所以行内也要把修改时间显示出来，否则排完看不出依据
        const created = String(note.createTime || "\u672A\u77E5");
        const updated = String(note.updateTime || "").trim();
        meta.textContent = updated
            ? `\u521B\u5EFA\uFF1A${created}\u3000\u4FEE\u6539\uFF1A${updated}`
            : `\u521B\u5EFA\u65F6\u95F4\uFF1A${created}`;
        info.append(title, meta);
        main.append(icon, info);
        open.append(main);
        row.append(open);
        const badge = document.createElement("span");
        badge.className = `badge bg-${isFolder ? "secondary" : "primary"} rounded-pill flex-shrink-0`;
        badge.textContent = isFolder ? "\u6587\u4EF6\u5939" : "\u7B14\u8BB0";
        row.append(badge);
        const isNote = ["1", "12"].includes(String(note.type));
        const isShared = note.shared === true || note.shared === 1 || note.shared === "1";
        if (isNote && !isShared) {
            const recycle = document.createElement("button");
            recycle.type = "button";
            recycle.className = "btn btn-sm btn-outline-danger flex-shrink-0";
            recycle.textContent = "\u79FB\u81F3\u56DE\u6536\u7AD9";
            recycle.title = "\u79FB\u5165\u56DE\u6536\u7AD9\u540E\u53EF\u5728\u5B98\u65B9\u4E91\u7B14\u8BB0\u5BA2\u6237\u7AEF\u6062\u590D";
            recycle.addEventListener("click", event => {
                event.stopPropagation();
                moveCloudNoteToRecycleBin(note);
            });
            row.append(recycle);
        }
        container.append(row);
    }
    renderNotePager(rows.length);
}

// 页码序列：首 3 页 + 末 3 页 + 当前页邻域，中间用省略号接起来（与任务中心一致）
function notePageNumbers(current, total) {
    if (total <= 9) return Array.from({ length: total }, (_, i) => i + 1);
    const wanted = [1, 2, 3, total - 2, total - 1, total, current - 1, current, current + 1]
        .filter(n => n >= 1 && n <= total);
    const list = [...new Set(wanted)].sort((a, b) => a - b);
    const out = [];
    let prev = 0;
    for (const n of list) {
        if (prev && n - prev > 1) out.push("\u2026");
        out.push(n);
        prev = n;
    }
    return out;
}

function renderNotePager(total) {
    const nav = document.getElementById("notePager");
    const bar = document.getElementById("notePagerBar");
    if (!nav || !bar) return;
    const pageCount = Math.max(1, Math.ceil(total / cloudNotePageSize));
    // 只有一页时整条收起，免得每层文件夹底下都挂一行空导航
    if (total <= cloudNotePageSize) {
        nav.classList.add("d-none");
        bar.classList.add("d-none");
        return;
    }
    nav.classList.remove("d-none");
    bar.classList.remove("d-none");
    const offset = (cloudNotePage - 1) * cloudNotePageSize;
    const info = document.getElementById("notePagerInfo");
    if (info) {
        info.textContent = `\u7B2C ${cloudNotePage} / ${pageCount} \u9875 \u00B7 \u7B2C ${offset + 1}\u2013${Math.min(offset + cloudNotePageSize, total)} \u6761\uFF0C\u5171 ${total} \u6761`;
    }
    for (const id of ["notePagerFirst", "notePagerPrev"]) {
        const el = document.getElementById(id);
        if (el) el.disabled = cloudNotePage === 1;
    }
    for (const id of ["notePagerNext", "notePagerLast"]) {
        const el = document.getElementById(id);
        if (el) el.disabled = cloudNotePage === pageCount;
    }
    const nums = document.getElementById("notePagerNums");
    if (nums) {
        nums.replaceChildren();
        for (const item of notePageNumbers(cloudNotePage, pageCount)) {
            const li = document.createElement("li");
            const ellipsis = typeof item !== "number";
            li.className = `page-item${ellipsis ? " disabled" : ""}${item === cloudNotePage ? " active" : ""}`;
            if (ellipsis) {
                const span = document.createElement("span");
                span.className = "page-link";
                span.textContent = item;
                li.append(span);
                nums.append(li);
                continue;
            }
            const button = document.createElement("button");
            button.type = "button";
            button.className = "page-link";
            button.textContent = String(item);
            button.setAttribute("aria-label", `\u7B2C ${item} \u9875`);
            if (item === cloudNotePage) button.setAttribute("aria-current", "page");
            button.addEventListener("click", () => noteGoToPage(item));
            li.append(button);
            nums.append(li);
        }
    }
    const input = document.getElementById("notePagerInput");
    if (input) {
        input.max = String(pageCount);
        // 正在输入时别覆盖用户敲的内容
        if (document.activeElement !== input) input.value = String(cloudNotePage);
    }
}

function noteRepaint() {
    // 走 window.renderNotes：batch_pick.js 会包一层做勾选框装饰，绕过它会掉装饰
    if (typeof window.renderNotes === "function") window.renderNotes(window._cloudNoteNodes || []);
}

function noteGoToPage(target) {
    const rows = window._cloudNoteNodes || [];
    const pageCount = Math.max(1, Math.ceil(rows.length / cloudNotePageSize));
    let page = parseInt(target, 10);
    if (!Number.isFinite(page)) page = cloudNotePage;
    cloudNotePage = Math.max(1, Math.min(pageCount, page));
    noteRepaint();
    const list = document.getElementById("noteList");
    if (list && typeof list.scrollIntoView === "function") list.scrollIntoView({ block: "nearest" });
}

function noteStepPage(delta) { noteGoToPage(cloudNotePage + delta); }
function noteLastPage() {
    const rows = window._cloudNoteNodes || [];
    noteGoToPage(Math.max(1, Math.ceil(rows.length / cloudNotePageSize)));
}
function noteJumpFromInput() {
    const input = document.getElementById("notePagerInput");
    // 先失焦，render 才会把输入框同步回实际页码（越界输入要能看到被夹到哪一页）
    if (input) input.blur();
    noteGoToPage(input ? input.value : cloudNotePage);
}
function noteSortChange(value) {
    if (!cloudNoteSortOptions.includes(value)) return;
    cloudNoteSort = value;
    cloudNotePage = 1;
    try { localStorage.setItem(cloudNoteSortKey, value); } catch (e) { /* 无痕模式下忽略 */ }
    noteRepaint();
}
window.noteGoToPage = noteGoToPage;
window.noteStepPage = noteStepPage;
window.noteLastPage = noteLastPage;
window.noteJumpFromInput = noteJumpFromInput;
window.noteSortChange = noteSortChange;

async function createCloudFolder() {
    const parent = String(window._cloudNoteParent || "0");
    if (window._cloudNoteLoadedParent !== parent) return window.alert("请等待当前目录加载成功。");
    const name = window.prompt("\u65B0\u6587\u4EF6\u5939\u540D\u79F0\uFF08\u5728\u5F53\u524D\u76EE\u5F55\u521B\u5EFA\uFF09\uFF1A", "");
    if (name === null) return;
    const clean = name.trim();
    if (!clean) return window.alert("\u6587\u4EF6\u5939\u540D\u79F0\u4E0D\u80FD\u4E3A\u7A7A\u3002");
    const rows = window._cloudNoteNodes || [];
    if (rows.some(note => String(note.type) === "0" && String(note.fileName || "").trim().toLocaleLowerCase() === clean.toLocaleLowerCase())) {
        return window.alert("\u5F53\u524D\u76EE\u5F55\u5DF2\u6709\u540C\u540D\u6587\u4EF6\u5939\u3002");
    }
    if (!window.confirm(`\u5C06\u5728\u5F53\u524D\u76EE\u5F55\u65B0\u5EFA\u6587\u4EF6\u5939\u300C${clean}\u300D\u3002\u7EE7\u7EED\uFF1F`)) return;
    try {
        const id = await window.cloudNoteActions.createFolder({ base: window.API_BASE_URL, token: localStorage.getItem("token"),
            name: clean, parentId: parent, encrypt: window.aesEncrypt,
            usedIds: new Set(rows.map(note => String(note.fileId || ""))) });
        const result = await readCloudOperationResult(parent).catch(() => null);
        const found = result?.some(note => String(note.fileId) === String(id));
        window.alert(found ? `\u6587\u4EF6\u5939\u300C${clean}\u300D\u5DF2\u521B\u5EFA\u3002`
            : "\u521B\u5EFA\u8BF7\u6C42\u5DF2\u53D1\u9001\u4F46\u5217\u8868\u6682\u672A\u786E\u8BA4\uFF1B\u8BF7\u5148\u5237\u65B0\uFF0C\u4E0D\u8981\u91CD\u590D\u521B\u5EFA\u3002");
    } catch (error) {
        window.alert(`\u65B0\u5EFA\u6587\u4EF6\u5939\u5931\u8D25\uFF1A${error.message}`);
    }
}
window.createCloudFolder = createCloudFolder;

async function moveCloudNoteToRecycleBin(note) {
    if (!note || !["1", "12"].includes(String(note.type)) || !note.fileId) return;
    const parent = String(note.parentId ?? window._cloudNoteParent ?? "0");
    const name = String(note.fileName || "\u672A\u547D\u540D");
    if (!window.confirm(`\u786E\u5B9A\u5C06\u7B14\u8BB0\u300C${name}\u300D\u79FB\u81F3\u4E91\u7B14\u8BB0\u56DE\u6536\u7AD9\u5417\uFF1F\u53EF\u5728\u5B98\u65B9\u5BA2\u6237\u7AEF\u6062\u590D\u3002`)) return;
    try {
        await window.cloudNoteActions.moveToRecycleBin({ base: window.API_BASE_URL, token: localStorage.getItem("token"),
            ids: [String(note.fileId)], encrypt: window.aesEncrypt });
        const rows = await readCloudOperationResult(parent).catch(() => null);
        const unconfirmed = !rows || rows.some(row => String(row.fileId) === String(note.fileId));
        window.alert(unconfirmed
            ? "\u8BF7\u6C42\u5DF2\u63D0\u4EA4\uFF0C\u4F46\u5217\u8868\u4ECD\u663E\u793A\u8BE5\u7B14\u8BB0\uFF1B\u8BF7\u5237\u65B0\u5E76\u68C0\u67E5\u5B98\u65B9\u56DE\u6536\u7AD9\uFF0C\u4E0D\u8981\u91CD\u590D\u64CD\u4F5C\u3002"
            : `\u7B14\u8BB0\u300C${name}\u300D\u5DF2\u79FB\u81F3\u56DE\u6536\u7AD9\u3002`);
    } catch (error) {
        window.alert(`\u79FB\u81F3\u56DE\u6536\u7AD9\u5931\u8D25\uFF1A${error.message}`);
    }
}
window.moveCloudNoteToRecycleBin = moveCloudNoteToRecycleBin;

function enterFolder(folderId, folderName) {
    breadcrumbStack.push({ id: folderId, name: folderName });
    updateBreadcrumb();
    loadNotes(folderId);
}

// ============ 更新面包屑 ============
function updateBreadcrumb() {
    const nav = document.getElementById("breadcrumbNav");
    nav.innerHTML = "";

    breadcrumbStack.forEach((item, index) => {
        const li = document.createElement("li");
        li.className = `breadcrumb-item ${index === breadcrumbStack.length - 1 ? 'active' : ''}`;
        li.textContent = item.name;
        li.style.cursor = "pointer";
        li.dataset.id = item.id;

        if (index !== breadcrumbStack.length - 1) {
            li.addEventListener("click", () => {
                breadcrumbStack = breadcrumbStack.slice(0, index + 1);
                updateBreadcrumb();
                loadNotes(item.id);
            });
        }

        nav.appendChild(li);
    });
}




async function fetchExams(page = 1) {
    const token = localStorage.getItem("token");
    if (!token) return alert("未找到 token，请先登录");

    currentExamPage = page;
    const skipCount = (currentExamPage - 1) * examPageSize;

    const res = await fetch(`${window.API_BASE_URL}/api/services/app/Task/GetStudentTaskListAsync`, {
        method: 'POST',
        headers: {
            'Authorization': `Bearer ${token}`,
            'Content-Type': 'application/json; charset=UTF-8'
        },
        body: JSON.stringify({
            maxResultCount: examPageSize,
            skipCount: skipCount,
            taskListType: 0
        })
    });
    const data = await res.json();
    const exams = data.result.items || [];
    totalExamCount = data.result.totalCount || 0;

    renderExamPage(exams);
    renderExamPagination();
}

// 测评时间显示：统一 YYYY-MM-DD HH:mm；空值 / 全零日期显示「待定」
function fmtExamTime(v) {
    if (v === null || v === undefined) return '待定';
    var s = String(v).trim();
    if (!s || /^(null|undefined)$/i.test(s)) return '待定';
    if (/^0{4}-0{1,2}-0{1,2}/.test(s)) return '待定';
    var m = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})[ T](\d{1,2}):(\d{2})/);
    var p = function (n) { return String(n).padStart(2, '0'); };
    if (!m) return s.replace('T', ' ').slice(0, 16);
    if (Number(m[1]) < 1900) return '待定';   // 0001-01-01 这类「未设置」的默认值
    return m[1] + '-' + p(m[2]) + '-' + p(m[3]) + ' ' + p(m[4]) + ':' + m[5];
}

function renderExamPage(exams) {
    const examList = document.getElementById('examList');
    examList.innerHTML = '';

    if (!exams.length) {
        examList.innerHTML = `<div class="text-center text-muted py-3">暂无作业任务</div>`;
        return;
    }

    exams.forEach(e => {
        const examId = e.examId || e.testPagerId || e.id;
        const examTaskId = e.examTaskId || e.id;
        const div = document.createElement('div');
        div.className = 'list-group-item d-flex justify-content-between align-items-center flex-wrap';
        if (e.examState == 2) { div.classList.add('disabled', 'text-muted'); }

        const nameSpan = document.createElement('span');
        nameSpan.textContent = e.examName;
        nameSpan.style.cursor = 'pointer';
        nameSpan.onclick = () => showExamQuestions(e.examName, examTaskId, examId);
        nameSpan.setAttribute('data-bs-toggle', 'modal');
        nameSpan.setAttribute('data-bs-target', '#examModal');

        // 时间行：统一 YYYY-MM-DD HH:mm，缺失显示「待定」
        const metaSpan = document.createElement('small');
        metaSpan.className = 'text-muted d-block mt-1';
        metaSpan.textContent = '开始 ' + fmtExamTime(e.startTime) + ' · 结束 ' + fmtExamTime(e.endTime);

        const wrap = document.createElement('div');
        wrap.style.flex = '1 1 auto';
        wrap.style.minWidth = '120px';
        wrap.appendChild(nameSpan);
        wrap.appendChild(metaSpan);
        div.appendChild(wrap);
        if (window.examSubmit?.canOpen(e)) {
            const button = document.createElement('button');
            button.type = 'button';
            button.className = 'btn btn-sm btn-outline-primary ms-2';
            button.textContent = '在线作答';
            button.addEventListener('click', () => {
                window.examSubmit.open(e, button, () => fetchExams(currentExamPage));
            });
            div.appendChild(button);
        }
        examList.appendChild(div);
    });
}

function renderExamPagination() {
    const pagination = document.getElementById('examPagination');
    const totalPages = Math.ceil(totalExamCount / examPageSize);
    if (totalPages <= 1) {
        pagination.innerHTML = '';
        return;
    }

    pagination.innerHTML = `
                <button class="btn btn-sm btn-outline-primary" ${currentExamPage === 1 ? 'disabled' : ''} onclick="fetchExams(${currentExamPage - 1})">上一页</button>
                <div class="d-flex align-items-center gap-1">
                    <input type="number" id="examPageInput" min="1" max="${totalPages}" value="${currentExamPage}" 
                           class="form-control form-control-sm text-center" style="width:60px;" onchange="goToExamPage(${totalPages})">
                    <span>/ ${totalPages}</span>
                </div>
                <button class="btn btn-sm btn-outline-primary" ${currentExamPage === totalPages ? 'disabled' : ''} onclick="fetchExams(${currentExamPage + 1})">下一页</button>
            `;
}

function goToExamPage(totalPages) {
    let page = parseInt(document.getElementById('examPageInput').value);
    if (isNaN(page) || page < 1) page = 1;
    if (page > totalPages) page = totalPages;
    fetchExams(page);
}

// 快捷对答案：只显示「题号.答案」，每行 5 题，顿号分隔；再点一次返回题目
let examPracticeContext;
let examDetailLoad = 0;

function startExamPractice() {
    const context = examPracticeContext;
    if (!context || context.token !== localStorage.getItem('token') || context.base !== window.API_BASE_URL) return;
    window.examPractice.open(document.getElementById('examModalBody'), context, window.__examQuestions);
}

window.toggleQuickAnswers = function () {
    var body = document.getElementById('examModalBody');
    if (!body) return;
    if (body.dataset.qa === '1') {
        body.innerHTML = window.__examBodyBackup || '';
        body.dataset.qa = '';
        return;
    }
    var qs = window.__examQuestions || [];
    if (!qs.length) { alert('题目还没加载完，稍等一下再点'); return; }
    window.__examBodyBackup = body.innerHTML;
    body.dataset.qa = '1';
    body.innerHTML = '<div class="qa-panel">'
        + '<div class="qa-head"><span class="qa-title">快捷对答案（共 ' + qs.length + ' 题）</span>'
        + '<button class="btn btn-sm btn-outline-primary" onclick="toggleQuickAnswers()">返回题目</button></div>'
        + window.answerQuickViewHTML(qs.map(function (q) {
            return { number: q.number, answer: q.answerRaw || q.answer };
        }), 5)
        + '<div class="qa-tip">每行 5 题，格式为「题号.答案」；多选题连写（如 ABC）。</div></div>';
};

async function showExamQuestions(examName, examTaskId, examId) {
    const token = localStorage.getItem("token");
    const modalLabel = document.getElementById('examModalLabel');
    const modalBody = document.getElementById('examModalBody');
    const load = ++examDetailLoad;
    const base = window.API_BASE_URL;
    examPracticeContext = null;
    window.__examQuestions = [];
    window.__examBodyBackup = '';
    delete modalBody.dataset.qa;

    modalLabel.innerHTML = `${examName}
        <div class="d-inline-flex gap-1 ms-3" style="font-size:0.85rem;">
            <button class="btn btn-outline-info btn-sm" onclick="event.stopPropagation();showExamOverview('${examName.replace(/'/g, "\\'")}', ${examId || examTaskId})">概览</button>
            <button class="btn btn-outline-warning btn-sm" onclick="event.stopPropagation();showQuestionAnalysis('${examName.replace(/'/g, "\\'")}', ${examId || examTaskId})">题目分析</button>
            <button class="btn btn-outline-success btn-sm" onclick="event.stopPropagation();exportObjectiveAnswers(${examId || examTaskId}, '${examName.replace(/'/g, "\\'")}')">导出班级作答答案</button>
        </div>`;
    window._currentShare = { type: 'evaluation', id: examTaskId, title: examName };
    $('#examShareBtn').show();
    modalBody.innerHTML = `<div class="text-center py-3 text-muted"><div class="spinner-border text-primary" role="status"></div><div class="mt-2">加载中...</div></div>`;

    const exam = await fetchExamTask(token, examTaskId);
    if (load !== examDetailLoad) return;
    const r0 = (exam && exam.result) || {};
    const metaHtml = `<div class="d-flex flex-wrap gap-3 small text-muted mb-2">
            <span>开始 <span class="text-body fw-semibold">${fmtExamTime(r0.startTime)}</span></span>
            <span>结束 <span class="text-body fw-semibold">${fmtExamTime(r0.endTime)}</span></span>
            <span>题量 <span class="text-body fw-semibold">${(r0.qstCount === null || r0.qstCount === undefined) ? '-' : r0.qstCount}</span></span>
            <button class="btn btn-sm btn-outline-secondary" onclick="event.stopPropagation();toggleQuickAnswers()">快捷对答案</button>
        </div>`;
    const questions = [];
    let idx = 1;

    for (const group of exam.result.groups || []) {
        for (const q of group.questions) {
            let content = await fetchQstAnswerView(q.id);
            if (load !== examDetailLoad) return;

            // 删除 toolBar
            const parser = new DOMParser();
            const doc = parser.parseFromString(content, "text/html");
            doc.querySelectorAll('.toolBar').forEach(el => el.remove());

            // 题干
            const stem = doc.querySelector('.stem')?.innerHTML || '';

            // 答案
            const answerEl = doc.querySelector('.answers');
            let answerHTML = '';
            if (answerEl) {
                answerEl.querySelectorAll('h3').forEach(h => h.remove());
                answerHTML = answerEl.innerHTML.trim();
            }

            // 解析 & 知识点
            const analysisEls = doc.querySelectorAll('.analysis');
            let explanationHTML = '', knowledgeHTML = '';
            if (analysisEls.length > 0) {
                const first = analysisEls[0];
                first.querySelectorAll('h3').forEach(h => h.remove());
                explanationHTML = first.innerHTML.trim();
                if (analysisEls[1]) {
                    const second = analysisEls[1];
                    second.querySelectorAll('h3').forEach(h => h.remove());
                    knowledgeHTML = second.innerHTML.trim();
                }
            }

            const answerView = (window.answerChipsHTML ? window.answerChipsHTML(answerHTML, stem) : null) || answerHTML;
            questions.push({ id: q.id, number: idx, stem, answer: answerView, answerRaw: answerHTML, explanation: explanationHTML, knowledge: knowledgeHTML });
            idx++;
        }
    }

    window.__examQuestions = questions;

    if (!questions.length) {
        modalBody.innerHTML = metaHtml + `<div class="text-center text-muted py-3">没有题目</div>`;
        return;
    }

    examPracticeContext = { taskId: examTaskId, base, token };
    let html = metaHtml + '<button type="button" class="btn btn-primary btn-sm mb-3" onclick="startExamPractice()">本地作答</button>'
        + '<div class="container-fluid">';
    questions.forEach(q => {
        html += `
                    <div class="card mb-3">
                        <div class="card-header fw-bold">题目 ${q.number}</div>
                        <div class="card-body">
                            <div class="mb-2"><strong>题干:</strong><br>${q.stem}</div>
                            <div class="mb-2"><strong>答案:</strong><br>${q.answer}</div>
                            <div class="mb-2"><strong>解析:</strong><br>${q.explanation}</div>
                            <div class="mb-2"><strong>知识点:</strong><br>${q.knowledge}</div>
                        </div>
                    </div>
                `;
    });
    html += '</div>';
    modalBody.innerHTML = html;
}

async function fetchExamTask(token, examId) {
    const res = await fetch(`${window.API_BASE_URL}/api/services/app/Task/GetExamTaskAsync?id=${examId}`, {
        headers: { 'Authorization': `Bearer ${token}` }
    });
    return await res.json();
}

async function fetchQstAnswerView(qstId) {
    const res = await fetch(`${window.API_BASE_URL}/Question/View/${qstId}?showAnalysis=true`);
    return await res.text();
}

// ========== 新测评增强 API ==========

// 获取考试概览（学生成绩、提交统计等）
async function fetchExamOverview(examId) {
    const token = localStorage.getItem("token");
    const res = await fetch(`${window.API_BASE_URL}/api/services/app/LearningSituations/GetExamOverviewAsync?examId=${examId}`, {
        headers: {
            'Authorization': `Bearer ${token}`,
            'AppName': 'WebClient',
            'AppVersion': '0'
        }
    });
    return await res.json();
}

async function showExamOverview(examName, examId) {
    const modalLabel = document.getElementById('examOverviewLabel');
    const modalBody = document.getElementById('examOverviewBody');
    modalLabel.textContent = examName + ' - 考试概览';
    modalBody.innerHTML = `<div class="text-center py-4"><div class="spinner-border text-primary" role="status"></div><div class="mt-2">加载中...</div></div>`;

    const bsModal = new bootstrap.Modal(document.getElementById('examOverviewModal'));
    bsModal.show();

    try {
        const data = await fetchExamOverview(examId);
        const r = data.result;
        if (!r) { modalBody.innerHTML = '<div class="text-center text-muted py-3">无数据</div>'; return; }

        let html = '<div class="container-fluid">';

        // 统计卡片
        html += `<div class="row g-2 mb-3">
            <div class="col-6 col-md-3"><div class="card bg-light"><div class="card-body text-center p-2"><small class="text-muted">总分</small><h5 class="mb-0">${r.examTotalScore ?? '-'}</h5></div></div></div>
            <div class="col-6 col-md-3"><div class="card bg-light"><div class="card-body text-center p-2"><small class="text-muted">平均分</small><h5 class="mb-0">${r.averageScoreOfCourse ?? '-'}</h5></div></div></div>
            <div class="col-6 col-md-3"><div class="card bg-light"><div class="card-body text-center p-2"><small class="text-muted">最高分</small><h5 class="mb-0">${r.highestScoreOfCourse ?? '-'}</h5></div></div></div>
            <div class="col-6 col-md-3"><div class="card bg-light"><div class="card-body text-center p-2"><small class="text-muted">最低分</small><h5 class="mb-0">${r.lowestScoreOfCourse ?? '-'}</h5></div></div></div>
        </div>`;

        // 进度统计
        html += `<div class="row g-2 mb-3">`;
        const items = ['unSubmitItem', 'unCorrectItem', 'unRevisingItem', 'unRevisingCorrectItem', 'finishItem'];
        const labels = ['未提交', '未批改', '未修订', '修订未批', '已完成'];
        const colors = ['danger', 'warning', 'info', 'secondary', 'success'];
        items.forEach((key, i) => {
            const item = r[key] || {};
            html += `<div class="col-6 col-sm-4 col-md-2"><div class="card border-${colors[i]}"><div class="card-body text-center p-2">
                <small class="text-muted">${labels[i]}</small><h6 class="mb-0 text-${colors[i]}">${item.count ?? 0} <small>(${((item.rate ?? 0)*100).toFixed(0)}%)</small></h6>
            </div></div></div>`;
        });
        html += '</div>';

        // 未提交学生
        if (r.unSubmitStudents && r.unSubmitStudents.length > 0) {
            html += `<div class="mb-2"><strong class="text-danger">未提交学生 (${r.unSubmitStudents.length}人):</strong> ${r.unSubmitStudents.join(', ')}</div>`;
        }
        if (r.unRevisingStudents && r.unRevisingStudents.length > 0) {
            html += `<div class="mb-2"><strong class="text-info">未修订学生 (${r.unRevisingStudents.length}人):</strong> ${r.unRevisingStudents.join(', ')}</div>`;
        }

        // 学生成绩表
        if (r.studentGrades && r.studentGrades.length > 0) {
            html += `<div class="table-responsive mt-3"><table class="table table-sm table-striped table-hover">
                <thead class="table-dark"><tr><th>学号</th><th>姓名</th><th>班级</th><th>得分</th><th>得分率</th><th>课程排名</th></tr></thead><tbody>`;
            r.studentGrades.forEach(s => {
                html += `<tr>
                    <td>${s.studentNumber ?? ''}</td>
                    <td>${s.studentName ?? ''}</td>
                    <td>${s.className ?? ''}</td>
                    <td>${s.score ?? 0}</td>
                    <td>${(s.scoreRate ?? 0).toFixed(2)}%</td>
                    <td>${s.rankingOfCourse ?? '-'}</td>
                </tr>`;
            });
            html += '</tbody></table></div>';
        }

        html += '</div>';
        modalBody.innerHTML = html;
    } catch (e) {
        modalBody.innerHTML = `<div class="text-center text-danger py-3">加载失败: ${e.message}</div>`;
        console.error('ExamOverview error:', e);
    }
}

// 获取题目分析（按题目查看错误学生）
async function fetchQuestionAnalysis(examId) {
    const token = localStorage.getItem("token");
    const res = await fetch(`${window.API_BASE_URL}/api/services/app/LearningSituations/GetQuestionAnalysisAsync?examId=${examId}`, {
        headers: {
            'Authorization': `Bearer ${token}`,
            'AppName': 'WebClient',
            'AppVersion': '0'
        }
    });
    return await res.json();
}

async function showQuestionAnalysis(examName, examId) {
    const modalLabel = document.getElementById('examAnalysisLabel');
    const modalBody = document.getElementById('examAnalysisBody');
    modalLabel.textContent = examName + ' - 题目分析';
    modalBody.innerHTML = `<div class="text-center py-4"><div class="spinner-border text-primary" role="status"></div><div class="mt-2">加载中...</div></div>`;

    const bsModal = new bootstrap.Modal(document.getElementById('examAnalysisModal'));
    bsModal.show();

    try {
        // 先获取概览数据，建立 studentId → studentName 映射
        const overviewData = await fetchExamOverview(examId);
        const studentMap = {};
        if (overviewData.result?.studentGrades) {
            overviewData.result.studentGrades.forEach(s => {
                studentMap[String(s.studentId)] = s.studentName || s.studentId;
            });
        }

        const data = await fetchQuestionAnalysis(examId);
        const groups = data.result?.testGroupAnalysis;
        if (!groups || groups.length === 0) {
            modalBody.innerHTML = '<div class="text-center text-muted py-3">无题目分析数据</div>';
            return;
        }

        const studentName = (sid) => studentMap[String(sid)] || sid;

        let html = '<div class="container-fluid">';
        groups.forEach(group => {
            html += `<div class="card mb-3"><div class="card-header fw-bold">${group.number}、${group.title} <span class="text-muted">(共${group.score}分)</span></div><div class="card-body">`;
            (group.testQuestionAnalysis || []).forEach(q => {
                const errCount = q.errorCount || 0;
                const errStudents = q.errorStudents || [];
                const badgeClass = errCount > 0 ? 'text-danger' : 'text-success';
                html += `<div class="mb-2 p-2 border rounded">
                    <span class="fw-bold">题${q.number}</span>
                    <span class="${badgeClass} ms-2">错误: ${errCount}人</span>
                    <span class="text-muted ms-2">得分: ${q.score}分</span>
                    ${q.name ? `<span class="text-muted ms-2">(${q.name})</span>` : ''}`;
                if (errStudents.length > 0) {
                    const names = errStudents.map(sid => studentName(sid)).join(', ');
                    html += `<br><small class="text-danger">错误学生: ${names}</small>`;
                }
                if (q.childrenAnalysis && q.childrenAnalysis.length > 0) {
                    html += '<div class="ms-3 mt-1">';
                    q.childrenAnalysis.forEach(child => {
                        const cErr = child.errorCount || 0;
                        const cStudents = child.errorStudents || [];
                        html += `<div class="mb-1"><small>
                            <span class="fw-bold">${child.number}</span>
                            <span class="${cErr > 0 ? 'text-danger' : 'text-success'} ms-2">错误: ${cErr}人</span>
                            <span class="text-muted ms-2">得分: ${child.score}分</span>
                            ${cStudents.length > 0 ? `<br><span class="text-danger">错误学生: ${cStudents.map(sid => studentName(sid)).join(', ')}</span>` : ''}
                        </small></div>`;
                    });
                    html += '</div>';
                }
                html += '</div>';
            });
            html += '</div></div>';
        });
        html += '</div>';
        modalBody.innerHTML = html;
    } catch (e) {
        modalBody.innerHTML = `<div class="text-center text-danger py-3">加载失败: ${e.message}</div>`;
        console.error('QuestionAnalysis error:', e);
    }
}

// 导出客观题答案（xlsx）
async function exportObjectiveAnswers(examId, examName) {
    const token = localStorage.getItem("token");
    if (!token) return alert("请先登录");
    try {
        const res = await fetch(`${window.API_BASE_URL}/api/services/app/Exam/ExportObjectiveAnswersAsync?examId=${examId}`, {
            headers: {
                'Authorization': `Bearer ${token}`,
                'AppName': 'WebClient',
                'AppVersion': '0'
            }
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = `${examName}_客观题答案.xlsx`;
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        URL.revokeObjectURL(url);
    } catch (e) {
        alert('导出客观题答案失败: ' + e.message);
        console.error('ExportObjectiveAnswers error:', e);
    }
}





// 调用云笔记搜索 API（自适应）
async function searchNotes(page = 1) {
    if (searchNotesRunning) return;
    searchNotesRunning = true;
    searchKeyword = document.getElementById("note_search_input").value.trim();
    if (!searchKeyword) return alert("请输入搜索关键词");

    $("#noteSearchList").html("");
    $("#searchPagination").html("");

    try {
        // 构造完整 query 字符串
        const query = `fileName=${searchKeyword}`;
        const encryptedQuery = aesEncrypt(query);

        // 自适应：走中转时用 special 代理，否则用原路径
        const url = getCloudNoteApiPath("Search", encryptedQuery);

        const response = await fetch(url, {
            method: "GET",
            headers: {
                "Content-Type": "application/json",
                "Authorization": `Bearer ${localStorage.getItem("token")}`
            }
        });

        if (response.status === 401) {
            swal("身份失效，请重新登录");
            return;
        }

        let data = await response.json();
        data = JSON.parse(aesDecrypt(data.data));
        let list = data.noteList || [];

        // 只保留 type = 1 或 12
        searchResults = list.filter(item => item.type == 1 || item.type == 12);
        searchResults = shellsort(searchResults); // 按字母排序
        searchCurrentPage = page;

        renderSearchResults();
    } catch (err) {
        console.error("searchNotes 出错:", err);
    } finally {
        searchNotesRunning = false;
    }
}

function renderSearchResults() {
    const $list = $("#noteSearchList");
    if ($list.length === 0) {
        console.warn("#noteSearchList 不存在");
        return;
    }

    const start = (searchCurrentPage - 1) * searchPageSize;
    const end = start + searchPageSize;
    const pageNotes = searchResults.slice(start, end);

    console.log("pageNotes:", pageNotes);

    $list.html(""); // 先清空

    if (pageNotes.length === 0) {
        $list.html('<div class="text-center p-3">没有找到笔记</div>');
        $("#searchPagination").html("");
        return;
    }

    pageNotes.forEach(item => {
        const safeName = (item.fileName || '').replace(/'/g, "\\'").replace(/"/g, '&quot;');
        const template = `
        <a onclick="if(downloading)swal('你已经在下载一个文件，耐心等待哦');else noteDownload('${item.fileId}','${item.fileName}')"
           class="list-group-item list-group-item-action py-3 lh-tight a-note"
           aria-current="true" 
           style="background:rgba(255,255,255,0) !important;">
            <div class="d-flex w-100 align-items-center justify-content-between">
                <strong class="note-name mb-1">${item.fileName}</strong>
                <div class="d-flex align-items-center gap-2">
                    <small>${item.updateTime}</small>
                </div>
            </div>
        </a>`;
        $list.append(template);
    });

    renderSearchPagination();
}


function renderSearchPagination() {
    const totalPages = Math.ceil(searchResults.length / searchPageSize);
    if (totalPages <= 1) return;

    let html = `
    <div class="mt-3 d-flex justify-content-center align-items-center gap-3 flex-wrap">
        <button class="btn btn-sm btn-outline-primary"
                ${searchCurrentPage === 1 ? 'disabled' : ''}
                onclick="searchNotes(${searchCurrentPage - 1})">
            上一页
        </button>

        <div class="d-flex align-items-center gap-1">
            <input type="number" id="searchPageInput" min="1" max="${totalPages}" value="${searchCurrentPage}"
                   class="form-control form-control-sm text-center"
                   style="width: 60px;"
                   onchange="goToSearchPage()">
            <span>/ ${totalPages}</span>
        </div>

        <button class="btn btn-sm btn-outline-primary"
                ${searchCurrentPage === totalPages ? 'disabled' : ''}
                onclick="searchNotes(${searchCurrentPage + 1})">
            下一页
        </button>
    </div>`;

    $("#searchPagination").html(html);
}

function goToSearchPage() {
    let page = parseInt(document.getElementById('searchPageInput').value);
    const totalPages = Math.ceil(searchResults.length / searchPageSize);
    if (isNaN(page) || page < 1) page = 1;
    if (page > totalPages) page = totalPages;
    searchNotes(page);
}
function renderChangelog(data) {
    const $accordion = $("#accordionExample");
    $accordion.html(""); // 清空原有内容

    // 可选：按日期倒序排列
    data.sort((a, b) => new Date(b.date) - new Date(a.date));

    data.forEach((entry, index) => {
        const collapseId = "collapse" + index;
        const headingId = "heading" + index;

        const itemsHtml = entry.items.map(item => `<li>${item}</li>`).join("");

        const accordionItem = `
        <div class="accordion-item">
            <h2 class="accordion-header" id="${headingId}">
                <button class="accordion-button collapsed" type="button" data-bs-toggle="collapse"
                    data-bs-target="#${collapseId}" aria-expanded="false" aria-controls="${collapseId}">
                    ${entry.date}
                </button>
            </h2>
            <div id="${collapseId}" class="accordion-collapse collapse" aria-labelledby="${headingId}"
                 data-bs-parent="#accordionExample">
                <div class="accordion-body">
                    <ul>
                        ${itemsHtml}
                    </ul>
                </div>
            </div>
        </div>`;

        $accordion.append(accordionItem);
    });
}

async function loadChangelog() {
    try {
        const res = await fetch("update.json");
        if (!res.ok) throw new Error("无法获取更新日志");
        const data = await res.json();
        renderChangelog(data);
    } catch (err) {
        console.error("加载更新日志失败:", err);
        $("#accordionExample").html('<div class="text-center text-muted py-3">无法加载更新日志</div>');
    }
}
// 返回顶部按钮

// ==================== 分享功能函数 ====================

// 当前正在创建的分享参数
var _shareData = {};

function openShareModal(resourceType, resourceId, title, chapterId) {
    _shareData = { resourceType, resourceId, title, chapterId };
    $('#shareResType').val(resourceType === 'evaluation' ? '新测评' :
        resourceType === 'quora' ? '随身答' :
        resourceType === 'course' ? '课程' :
        resourceType === 'chapter' ? '章节' :
        resourceType === 'note' ? '笔记' : resourceType);
    $('#shareTitle').val(title || '');
    $('#sharePwd').val('');
    $('#shareExpiry').val('0');
    $('#shareMaxViews').val('0');
    $('#shareResultBox').hide();
    $('#shareCreateBtn').prop('disabled', false).text('生成分享链接');
    
    // 隐藏其他模态框（避免层级问题）
    $('#notePreviewModal').modal('hide');
    
    $('#shareCreateModal').modal('show');
}

// 分享模态框关闭时，如果是从笔记模态框打开的，则重新显示笔记模态框
$('#shareCreateModal').on('hidden.bs.modal', function () {
    if (_shareData.resourceType === 'note') {
        $('#notePreviewModal').modal('show');
    }
});

async function createShare() {
    const btn = $('#shareCreateBtn');
    btn.prop('disabled', true).text('生成中...');
    $('#shareResultBox').hide();

    try {
        const resp = await fetch(`${window.SHARE_SERVER}/api/share/create`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                api_base: window.API_BASE_URL,
                token: localStorage.getItem('token'),
                resource_type: _shareData.resourceType,
                resource_id: _shareData.resourceId,
                chapter_id: _shareData.chapterId || '',
                title: $('#shareTitle').val() || _shareData.title,
                password: $('#sharePwd').val(),
                expires_hours: parseInt($('#shareExpiry').val()) || 0,
                max_views: parseInt($('#shareMaxViews').val()) || 0,
            })
        });
        const data = await resp.json();
        if (!data.success) { swal('创建失败: ' + data.error); btn.prop('disabled', false).text('生成分享链接'); return; }

        // 分享链接统一指向 index.html
        const link = `${location.origin}${location.pathname.replace(/\/[^/]*$/, '/index.html')}#share=${data.share_id}`;
        $('#shareLinkInput').val(link);
        $('#shareResultBox').show();
        btn.text('已生成');
    } catch (e) {
        console.error(e);
        swal('无法连接分享服务器 (' + window.SHARE_SERVER + ')');
        btn.prop('disabled', false).text('生成分享链接');
    }
}

function copyShareLink() {
    const input = $('#shareLinkInput');
    input.select();
    document.execCommand('copy');
    swal({ title: '已复制', text: '分享链接已复制到剪贴板', timer: 1500 });
}


// 全局变量，用于保存分享加载的回调函数
window._sharePwdCallback = null;

async function loadSharedContent(shareId) {
    try {
        // 先获取分享信息
        const infoResp = await fetch(`${window.SHARE_SERVER}/api/share/${shareId}/info`);
        const info = await infoResp.json();
        if (!info.success) { swal('分享不存在或已过期: ' + info.error); return; }

        // 如果需要密码
        if (info.has_password) {
            // 显示密码输入模态框
            $('#sharePwdInput').val('').removeClass('is-invalid');
            $('#sharePwdError').hide();
            $('#sharePwdModal').modal('show');
            
            // 保存 shareId，等待用户输密码后回调
            window._sharePwdCallback = async (password) => {
                await loadSharedContentWithPwd(shareId, password);
            };
            return;
        }

        // 不需要密码，直接获取内容
        await loadSharedContentWithPwd(shareId, '');
    } catch (e) {
        console.error('加载分享失败:', e);
        swal('无法连接到分享服务器 (' + window.SHARE_SERVER + ')');
    }
}

// 带密码参数加载分享内容（供回调使用）
async function loadSharedContentWithPwd(shareId, password) {
    try {
        // 获取内容
        const resp = await fetch(`${window.SHARE_SERVER}/api/share/${shareId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ password })
        });
        const data = await resp.json();
        if (!data.success) { 
            // 密码错误，提示用户
            if (data.error && data.error.includes('密码')) {
                $('#sharePwdInput').addClass('is-invalid');
                $('#sharePwdError').show();
                return;
            }
            swal('获取分享失败: ' + data.error); 
            return; 
        }

        // 关闭密码模态框
        $('#sharePwdModal').modal('hide');
        
        // 显示内容
        showSharedContent(data.content);
    } catch (e) {
        console.error('加载分享失败:', e);
        swal('无法连接到分享服务器 (' + window.SHARE_SERVER + ')');
    }
}

// 用户点击密码模态框的"确认"按钮
function submitSharePwd() {
    const pwd = $('#sharePwdInput').val();
    if (!pwd) {
        $('#sharePwdInput').addClass('is-invalid');
        $('#sharePwdError').text('请输入密码').show();
        return;
    }
    if (window._sharePwdCallback) {
        window._sharePwdCallback(pwd);
    }
}

// 显示分享内容（复用错题弹窗结构）
async function showSharedContent(content) {
    const meta = content._meta || {};
    var _rendered = false;  // 标志：是否已有分支成功渲染（避免 :visible 被父级 modal 隐藏误判）
    // 复用 #screenshotModal
    $("#screenshotImg").attr("src", "");
    $("#mistakeQstCard").hide(); $("#mistakeQstBody").html("");
    $("#mistakeAnsCard").hide(); $("#mistakeAnsBody").html("");
    $("#mistakeExpCard").hide(); $("#mistakeExpBody").html("");
    $("#mistakeNoteCard").hide();
    $("#mistakePicCard").hide(); $("#mistakePicBody").html("");
    $(".modal-title").text(meta.title || '分享内容');

    // 题干
    if (content.stem) {
        $("#mistakeQstBody").html(content.stem);
        $("#mistakeQstCard").show();
        _rendered = true;
    }
    // 答案
    if (content.answers) {
        $("#mistakeAnsBody").html(content.answers);
        $("#mistakeAnsCard").show();
        _rendered = true;
    }
    // 解析
    if (content.analysis && content.analysis.length > 0) {
        $("#mistakeExpBody").html(content.analysis.join('<hr>'));
        $("#mistakeExpCard").show();
        _rendered = true;
    }
    // 笔记截图（server 端已解压 zip 存为 base64 data URL）
    if (content.note_screenshot) {
        $("#screenshotImg").attr("src", content.note_screenshot);
        $("#mistakeNoteCard").show();
        _rendered = true;
    }
    // 图片笔记
    if (content.pictureNote && content.pictureNote.length > 0) {
        let picHtml = '<div class="row g-2">';
        content.pictureNote.forEach(url => {
            const proxyUrl = window.proxyUrl ? window.proxyUrl(url) : url;
            picHtml += `<div class="col-6 col-md-4"><img src="${proxyUrl}" class="img-fluid rounded border" style="cursor:pointer;" onclick="window.open('${proxyUrl}')" loading="lazy"></div>`;
        });
        picHtml += '</div>';
        $("#mistakePicBody").html(picHtml);
        $("#mistakePicCard").show();
        _rendered = true;
    }
    // 新测评（多题目）
    if (meta.resource_type === 'evaluation' && content.questionUrls && content.questionUrls.length > 0) {
        if (content.examName) $(".modal-title").text(content.examName);
        $("#mistakeQstBody").html('<div class="text-center py-3 text-muted"><div class="spinner-border text-primary" role="status"></div><div class="mt-2">加载题目中...</div></div>');
        $("#mistakeQstCard").show();
        $("#mistakeQstCard .card-header").text('新测评');
        $("#screenshotModal").modal("show");
        loadEvaluationQuestions(content.questionUrls);
        return;  // 异步渲染完成后会填充内容
    }
    // 随身答对话（显示快照图片）
    if (meta.resource_type === 'quora' && content.items && content.items.length > 0) {
        let imgsHtml = '';
        content.items.forEach((m, idx) => {
            const snapShot = m.snapShot || '';
            if (snapShot) {
                const userName = m.userName || '';
                const sendTime = m.sendTime || '';
                // 使用代理URL
                const proxyUrl = window.proxyUrl ? window.proxyUrl(snapShot) : snapShot;
                imgsHtml += `
                    <div class="mb-3">
                        <div class="card">
                            <img src="${proxyUrl}" class="card-img-top" alt="问题快照" style="cursor:pointer;" onclick="window.open('${proxyUrl}')">
                            <div class="card-footer small text-muted">
                                ${userName ? '提问者: ' + userName + ' ' : ''}${sendTime}
                            </div>
                        </div>
                    </div>`;
            }
        });
        $("#mistakeQstBody").html(imgsHtml);
        $("#mistakeQstCard").show();
        $("#mistakeQstCard .card-header").text('随身答对话');
        _rendered = true;
    }
    // 云笔记 / 笔记文件夹（复制 noteDownload 的渲染逻辑）
    if ((meta.resource_type === 'note' || meta.resource_type === 'note_folder') && content.resourceList && content.resourceList.length > 0) {
        if (content.fileName) $(".modal-title").text(content.fileName);
        window._shareNotePages = buildShareNotePages(content.resourceList);
        window._shareNoteIdx = 0;
        $("#mistakeQstCard .card-header").text('云笔记');
        $("#mistakeQstCard").show();
        renderShareNotePage();
        return;  // 跳过末尾 .modal("show")，由 renderShareNotePage 控制显示
    }
    // 课程/章节（完全复制 show_page + change_all 渲染逻辑）
    if (meta.resource_type === 'course' || meta.resource_type === 'chapter') {
        var courseTitle = content.title || meta.title || '';
        var courseBodyHtml = '';
        if (courseTitle) courseBodyHtml += '<h5>' + courseTitle + '</h5>';
        if (content.description) courseBodyHtml += '<p class="text-muted">' + content.description + '</p>';
        if (content.content) courseBodyHtml += '<div id="shareCourseContent">' + content.content + '</div>';
        if (courseBodyHtml) {
            $("#mistakeQstBody").html(courseBodyHtml);
            $("#mistakeQstCard").show();
            $("#mistakeQstCard .card-header").text('课程内容');
            _rendered = true;
            setTimeout(function() { applyShareCourseTransforms(); }, 50);
        }
    }
    // 兜底：只有前面没有任何分支命中时才显示 JSON
    if (!_rendered) {
        $("#mistakeQstBody").html('<pre class="json-view">' + JSON.stringify(content, null, 2) + '</pre>');
        $("#mistakeQstCard").show();
    }

    $("#screenshotModal").modal("show");
}

async function loadEvaluationQuestions(urls) {
    try {
        const promises = urls.map(async (url) => {
            const resp = await fetch(url);
            const html = await resp.text();
            const parser = new DOMParser();
            const doc = parser.parseFromString(html, "text/html");
            doc.querySelectorAll('.toolBar').forEach(el => el.remove());
            const stem = doc.querySelector('.stem')?.innerHTML || '';
            const answerEl = doc.querySelector('.answers');
            let answerHTML = '';
            if (answerEl) {
                answerEl.querySelectorAll('h3').forEach(h => h.remove());
                answerHTML = answerEl.innerHTML.trim();
            }
            const analysisEls = doc.querySelectorAll('.analysis');
            let explanationHTML = '', knowledgeHTML = '';
            if (analysisEls.length > 0) {
                const first = analysisEls[0];
                first.querySelectorAll('h3').forEach(h => h.remove());
                explanationHTML = first.innerHTML.trim();
                if (analysisEls[1]) {
                    const second = analysisEls[1];
                    second.querySelectorAll('h3').forEach(h => h.remove());
                    knowledgeHTML = second.innerHTML.trim();
                }
            }
            const answerView = (window.answerChipsHTML ? window.answerChipsHTML(answerHTML, stem) : null) || answerHTML;
            return { stem, answerHTML: answerView, explanationHTML, knowledgeHTML };
        });
        const questions = await Promise.all(promises);
        let qHtml = '<div class="container-fluid">';
        questions.forEach((q, idx) => {
            qHtml += `<div class="card mb-3"><div class="card-header fw-bold">题目 ${idx + 1}</div><div class="card-body">`;
            if (q.stem) qHtml += `<div class="mb-2"><strong>题干:</strong><br>${q.stem}</div>`;
            if (q.answerHTML) qHtml += `<div class="mb-2"><strong>答案:</strong><br>${q.answerHTML}</div>`;
            if (q.explanationHTML) qHtml += `<div class="mb-2"><strong>解析:</strong><br>${q.explanationHTML}</div>`;
            if (q.knowledgeHTML) qHtml += `<div class="mb-2"><strong>知识点:</strong><br>${q.knowledgeHTML}</div>`;
            qHtml += '</div></div>';
        });
        qHtml += '</div>';
        $("#mistakeQstBody").html(qHtml);
    } catch (e) {
        console.error(e);
        $("#mistakeQstBody").html('<div class="alert alert-danger">加载题目失败: ' + e.message + '</div>');
    }
}

// ---- 分享笔记分页渲染（复制 noteDownload 逻辑） ----
function buildShareNotePages(resourceList) {
    const pageMap = {};
    const IMG_RE = /\.(jpg|jpeg|png|webp|gif|bmp|svg)$/i;
    for (let i = 0; i < resourceList.length; i++) {
        const item = resourceList[i];
        const ossUrl = item.ossImageUrl || item.url || '';
        if (!ossUrl || !IMG_RE.test(ossUrl)) continue;  // 非图片跳过
        const page = (item.pageIndex || 0) + 1;
        if (!pageMap[page]) pageMap[page] = { originals: [] };
        const fullUrl = ossUrl.startsWith('http')
            ? (window.proxyUrl ? window.proxyUrl(ossUrl) : ossUrl)
            : (window.proxyUrl ? window.proxyUrl('http://friday-note.oss-cn-hangzhou.aliyuncs.com/' + ossUrl) : 'http://friday-note.oss-cn-hangzhou.aliyuncs.com/' + ossUrl);
        const imgSrc = ossUrl.startsWith('http')
            ? (window.proxyImgSrc ? window.proxyImgSrc(ossUrl) : ossUrl)
            : (window.proxyImgSrc ? window.proxyImgSrc('http://friday-note.oss-cn-hangzhou.aliyuncs.com/' + ossUrl) : 'http://friday-note.oss-cn-hangzhou.aliyuncs.com/' + ossUrl);
        if (item.resourceType == 2) {
            pageMap[page].thumbnail = { url: fullUrl, imgSrc: imgSrc };
        } else {
            pageMap[page].originals.push({ url: fullUrl, imgSrc: imgSrc, ext: ossUrl.split('.').pop() });
        }
    }
    const pages = Object.keys(pageMap).sort((a, b) => a - b);
    return pages.map(p => pageMap[p]);
}

function renderShareNotePage() {
    const pages = window._shareNotePages || [];
    const idx = window._shareNoteIdx || 0;
    if (pages.length === 0) {
        $("#mistakeQstBody").html('<p class="text-muted text-center py-4">无页面内容</p>');
        $("#screenshotModal").modal("show");
        return;
    }
    const page = pages[idx];
    const pageNum = idx + 1;
    let html = `<div class="d-flex justify-content-between align-items-center mb-3">
        <button class="btn btn-sm btn-outline-primary" ${idx === 0 ? 'disabled' : ''} onclick="window._shareNoteIdx--;renderShareNotePage();">上一页</button>
        <span class="text-muted">第 ${pageNum} / ${pages.length} 页</span>
        <button class="btn btn-sm btn-outline-primary" ${idx === pages.length - 1 ? 'disabled' : ''} onclick="window._shareNoteIdx++;renderShareNotePage();">下一页</button>
    </div>`;

    // 缩略图
    if (page.thumbnail) {
        html += `<div class="text-center mb-3">
            <img src="${page.thumbnail.imgSrc || page.thumbnail.url}" class="img-fluid rounded" style="max-width:80%;max-height:350px;object-fit:contain;box-shadow:0 2px 8px #ccc;" alt="页面总览">
        </div>`;
    }
    // 原图
    if (page.originals && page.originals.length > 0) {
        html += '<div class="d-flex flex-wrap justify-content-center gap-3">';
        page.originals.forEach((orig, j) => {
            html += `<img src="${orig.imgSrc || orig.url}" class="img-fluid rounded" style="max-height:200px;object-fit:contain;box-shadow:0 1px 4px #bbb;cursor:pointer;" onclick="window.open('${orig.url}')" loading="lazy" alt="原图${j + 1}">`;
        });
        html += '</div>';
    }

    $("#mistakeQstBody").html(html);
    $("#screenshotModal").modal("show");
}

// ---- 分享课程/章节 DOM 变换（复制 change_all 逻辑） ----
function applyShareCourseTransforms() {
    var container = document.getElementById('shareCourseContent');
    if (!container) return;
    changeShareObjects(container);
    changeShareVideos(container);
    changeShareDivs(container);
}

function changeShareObjects(container) {
    var objs = container.getElementsByTagName('object');
    while (objs.length > 0) {
        var obj = objs[0];
        var name = obj.name || '';
        var link = obj.data || '';
        var p = document.createElement('p');
        p.innerHTML = '附件：' + name + ' <a href="' + link + '" target="_blank">点击下载</a>';
        obj.parentNode.insertBefore(p, obj);
        obj.remove();
    }
}

function changeShareVideos(container) {
    var vids = container.getElementsByTagName('video');
    for (var i = vids.length - 1; i >= 0; i--) {
        var vid = vids[i];
        if (!vid.hasAttribute('controls')) {
            var link = vid.src || '';
            var p = document.createElement('p');
            p.innerHTML = '视频附件：<a href="' + link + '" target="_blank">点击下载</a>';
            vid.parentNode.insertBefore(p, vid);
            vid.remove();
        }
    }
}

function changeShareDivs(container) {
    var divs = container.getElementsByTagName('div');
    for (var i = divs.length - 1; i >= 0; i--) {
        var d = divs[i];
        if (d.hasAttribute('data-type')) {
            var type = d.getAttribute('data-type');
            if (type === 'ppt' || type === 'pdf') {
                var name = d.getAttribute('data-name') || '';
                var link = d.getAttribute('data-url') || '';
                var p = document.createElement('p');
                p.innerHTML = '附件：' + name + ' <a href="' + link + '" target="_blank">点击下载</a>';
                d.parentNode.insertBefore(p, d);
                d.remove();
            } else if (type === 'image-block') {
                var img = d.querySelector('img');
                if (img) img.setAttribute('width', '100%');
                d.setAttribute('data-type', 'image-block-changed');
            }
        }
        if (d.hasAttribute('data-id')) {
            var title = d.getAttribute('data-title') || '';
            var p = document.createElement('p');
            p.className = 'text-muted';
            p.textContent = '无法查看习题：' + title;
            d.parentNode.insertBefore(p, d);
            d.remove();
        }
    }
    var imgs = container.getElementsByTagName('img');
    for (var j = 0; j < imgs.length; j++) {
        if (!imgs[j].hasAttribute('width')) imgs[j].style.maxWidth = '100%';
    }
}






