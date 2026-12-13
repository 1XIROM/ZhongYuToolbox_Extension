// Run with node pipeline/test-sync-browser.cjs <Chrome executable>.
const assert = require('node:assert/strict');
const { spawn, execFile } = require('node:child_process');
const { once } = require('node:events');
const fs = require('node:fs/promises');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const { promisify } = require('node:util');
const { setTimeout: sleep } = require('node:timers/promises');

async function main(chrome, webRoot) {
    assert.ok(chrome, 'Pass the full Chrome executable path');
    const workspace = await fs.mkdtemp(path.join(os.tmpdir(), 'zy-browser-'));
    const web = webRoot ? path.resolve(webRoot) : path.resolve(__dirname, '../web-toolbox');
    const recorded = [];
    let browser;
    let browserClosed;
    const server = http.createServer(async (req, res) => {
        try {
            if (req.url === '/sync-fixture') {
                const expiry = Math.floor(Date.now() / 1000) + 3600;
                const token = 'x.' + Buffer.from(JSON.stringify({exp:expiry})).toString('base64url') + '.x';
                res.setHeader('Content-Type','text/html; charset=utf-8');
                res.end(`<script>localStorage.setItem('token',${JSON.stringify(token)});var API_BASE_URL=location.origin;function aesDecrypt(s){return s}</script>
                    <script src="/crypto-js.js"></script><script src="/pdf.min.js"></script><script src="/pdf-upload.js"></script>
                    <script>
                    getUserId = async () => 'fixture-account';
                    uploadToOss = async blob => { if (!blob?.size) throw Error('empty resource'); return location.origin + '/fixture-store'; };
                    saveResourceList = async (_, rows) => {
                        if (!rows.some(row => row.resourceType === 0)) throw Error('missing PDF page image');
                    };
                    saveNote = async (_, fileId, fileName) => {
                        const response = await fetch('/fixture-note', {method:'POST',body:JSON.stringify({fileId,fileName,type:12})});
                        if (!response.ok) throw Error('fixture store failed');
                    };
                    </script>`);
            } else if (req.url === '/fixture-note' && req.method === 'POST') {
                let body = '';
                for await (const chunk of req) body += chunk;
                recorded.push(JSON.parse(body));
                res.end('ok');
            } else if (req.url === '/CloudNotes/api/Notes/GetAll') {
                res.end(JSON.stringify({data:JSON.stringify({noteList:[{fileId:'unrelated',type:12},...recorded]})}));
            } else if (/^\/(pdf\.min\.js|pdf\.worker\.min\.js|pdf-upload\.js|crypto-js\.js)$/.test(req.url) || /^\/example\/[^?]+$/.test(req.url)) {
                const file = path.resolve(web, '.' + req.url);
                if (!file.startsWith(web + path.sep)) throw Error('outside fixture');
                if (file.endsWith('.js')) res.setHeader('Content-Type','application/javascript');
                res.end(await fs.readFile(file));
            } else {
                res.writeHead(404).end();
            }
        } catch (error) {
            res.writeHead(500).end(error.name);
        }
    });
    try {
        server.listen(0,'127.0.0.1');
        await once(server,'listening');
        const url = `http://127.0.0.1:${server.address().port}/sync-fixture`;
        const profile = path.join(workspace,'profile');
        browser = spawn(chrome, ['--headless=new','--disable-gpu','--disable-background-networking','--disable-component-update',
            '--no-first-run','--no-proxy-server','--remote-debugging-port=0',`--user-data-dir=${profile}`,url],
            {stdio:'ignore',windowsHide:true});
        browserClosed = once(browser, 'close');
        const activePort = path.join(profile,'DevToolsActivePort');
        let port;
        for (let i=0; i<60; i++) {
            try { port = (await fs.readFile(activePort,'utf8')).split('\n')[0]; break; }
            catch (error) { if (error.code !== 'ENOENT') throw error; await sleep(250); }
        }
        assert.match(port || '', /^\d+$/, 'Chrome did not expose a debugging port');
        await fs.copyFile(path.join(__dirname,'html2note.js'),path.join(workspace,'html2note.js'));
        await fs.writeFile(path.join(workspace,'config.json'),JSON.stringify({outputDir:'out',pdfDir:'pdf',stateFile:'state.json',
            cdpEndpoint:`http://127.0.0.1:${port}`,toolboxUrlPart:url}));
        await fs.mkdir(path.join(workspace,'out'));
        await fs.writeFile(path.join(workspace,'out','smoke.html'), '<!doctype html><title>Fixture</title><section class="page"><h1>Local PDF sync fixture</h1></section>');
        const run = args => promisify(execFile)(process.execPath, ['html2note.js',...args], {cwd:workspace,windowsHide:true,timeout:75_000});
        console.log((await run(['--dry'])).stdout.trim());
        assert.equal(recorded.length,0);
        assert.ok((await fs.readFile(path.join(workspace,'pdf','smoke.pdf'))).subarray(0,5).equals(Buffer.from('%PDF-')));
        console.log((await run([])).stdout.trim());
        assert.equal(recorded.length,1);
        const state = JSON.parse(await fs.readFile(path.join(workspace,'state.json'),'utf8'));
        assert.equal(state['out/smoke.html'].note.fileId, recorded[0].fileId);
        await run([]);
        assert.equal(recorded.length,1);
        console.log('PASS: real headless Chrome + pdf.js converted one page; loopback registration, exact ID readback and duplicate suppression passed.');
    } finally {
        if (browser?.pid) {
            // Request a graceful close of the dedicated browser to release the temporary profile.
            try {
                const port = (await fs.readFile(path.join(workspace,'profile','DevToolsActivePort'),'utf8')).split('\n')[0];
                const info = await (await fetch(`http://127.0.0.1:${port}/json/version`, {signal:AbortSignal.timeout(2000)})).json();
                const socket = new WebSocket(info.webSocketDebuggerUrl);
                await Promise.race([once(socket,'open'),sleep(2000).then(() => { throw Error('close timeout'); })]);
                socket.send(JSON.stringify({id:1,method:'Browser.close'}));
                await Promise.race([once(socket,'close'),sleep(2500)]);
                socket.close();
                await Promise.race([browserClosed,sleep(2500)]);
            } catch (_) { /* fall back to stopping this fixture's browser */ }
            if (browser.exitCode === null) browser.kill();
        }
        server.close();
        server.closeAllConnections();
        const resolved = await fs.realpath(workspace);
        const temporary = await fs.realpath(os.tmpdir());
        const relative = path.relative(temporary, resolved);
        assert.match(relative, /^zy-browser-[a-z0-9]+$/i);
        await fs.rm(resolved,{recursive:true,force:true,maxRetries:4,retryDelay:250});
    }
}
main(process.argv[2], process.argv[3]).catch(error => { console.error(error.stdout || '',error.stderr || '',error.message); process.exitCode=1; });
