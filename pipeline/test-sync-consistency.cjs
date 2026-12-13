const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, 'html2note.js'), 'utf8');
function fixture(t) {
    const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'zy-sync-test-'));
    t.after(() => fs.rmSync(dir, {recursive: true, force: true}));
    fs.writeFileSync(path.join(dir, 'config.json'), JSON.stringify({outputDir:'out', pdfDir:'pdf', stateFile:'state.json', cloud:{title:'', folder:'source', dir:'in'}}));
    fs.mkdirSync(path.join(dir, 'out'));
    fs.mkdirSync(path.join(dir, 'pdf'));
    const context = vm.createContext({require, Buffer, console, setTimeout: fn => setTimeout(fn, 0), clearTimeout,
        __dirname:dir, module:{}, process:{argv:[], pid:process.pid, once:process.once.bind(process), removeListener:process.removeListener.bind(process)}, global:{}});
    vm.runInContext(source, context);
    return {dir, context, run: expression => vm.runInContext(expression, context)};
}

test('B01/B02 failed or partial downloads stay pending, successful assets are reused, and body-only edits stay skipped', async t => {
    const {dir, context, run} = fixture(t);
    const note = {fileId:'fixture123',fileName:'sample',parentId:'folder',type:'12'};
    context.notes = [{fileId:'folder',fileName:'source',parentId:'0',type:'0'}];
    context.resources = [0,2].map((type, index) => ({page:0,type,url:`https://fixture.invalid/${index}.png`}));
    context.fail = [0,1];
    context.calls = [];
    run(`fetchCloudNotes = async () => notes; fetchResourceList = async () => resources;
        fetchOssBuffer = async (_, url) => {
            const index = Number(url.match(/([01])\.png/)[1]);
            calls.push(index);
            if (fail.includes(index)) throw Error('offline');
            return Buffer.from([137,80,78,71,13,10,26,10]);
        };`);
    await run('cloudRound(null)');
    context.notes.push(note);
    assert.equal((await run('cloudRound(null)')).failed, 1);
    assert.equal(fs.existsSync(path.join(dir,'in')), false);
    context.fail = [1];
    assert.equal((await run('cloudRound(null)')).failed, 1);
    context.fail = [];
    context.calls.length = 0;
    assert.equal((await run('cloudRound(null)')).downloaded, 1);
    assert.deepEqual(context.calls, [1]);
    assert.equal(run('loadCloudState().seen.fixture123.files'), 2);
    note.body = 'changed';
    assert.equal((await run('cloudRound(null)')).downloaded, 0);
    note.fileName = 'renamed';
    assert.equal((await run('cloudRound(null)')).downloaded, 1);
});

test('B03/B04 conversion tracks the exact snapshot and uncertain uploads only read back their own ID', async t => {
    const {dir,context,run} = fixture(t);
    const html = path.join(dir,'out','answer.html');
    fs.writeFileSync(html,'A');
    context.html = html;
    context.committed = [];
    context.other = [{fileId:'a-note-from-another-device',fileName:'same title'}];
    context.state = {};
    run(`ensureAuth = async () => {}; evalIn = async () => 'planned-note-'+(committed.length+1);
        convertOne = async (_, snapshot, pdf) => { fs.writeFileSync(pdf, fs.readFileSync(snapshot)); return {pages:1,bytes:1}; };
        uploadPdf = async (_, pdf, target) => { committed.push([fs.readFileSync(pdf,'utf8'),target.fileId]); fs.writeFileSync(html,'B'); };
        getAllNotes = async () => other;`);
    const first = await run('processOne(null,null,"answer.html",state)');
    assert.equal(first.pending,true);
    assert.equal(run('loadState()["out/answer.html"].pending.fileId'),'planned-note-1');
    assert.equal((await run('processOne(null,null,"answer.html",state)')).failed,'readback');
    assert.equal(context.committed.length,1);
    context.other.push({fileId:'planned-note-1',fileName:'A'}, {fileId:'planned-note-2',fileName:'B'});
    const next = await run('processOne(null,null,"answer.html",state)');
    assert.equal(next.note.fileId,'planned-note-2');
    assert.deepEqual(JSON.parse(JSON.stringify(context.committed)),[['A','planned-note-1'],['B','planned-note-2']]);
    assert.equal(run('loadState()["out/answer.html"].htmlSha === sha256File(html)'),true);
    assert.deepEqual(fs.readdirSync(path.join(dir,'out')),['answer.html']);
});

test('R01 corrupted state is preserved and simultaneous writers cannot acquire the same lock', t => {
    const {dir,run} = fixture(t);
    const state = path.join(dir,'state.json');
    run('saveState({known:1})');
    assert.equal(run('loadState().known'),1);
    fs.writeFileSync(state,'{"known":');
    assert.throws(() => run('loadState()'),/状态无效/);
    assert.equal(fs.readFileSync(state,'utf8'),'{"known":');
    run('const release = lockState(STATE_FILE)');
    try { assert.throws(() => run('lockState(STATE_FILE)'),/锁定/); }
    finally { run('release()'); }
    run('lockState(STATE_FILE)()');
});
