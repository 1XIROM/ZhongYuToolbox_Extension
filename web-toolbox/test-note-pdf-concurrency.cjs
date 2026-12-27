const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function script(name) { return fs.readFileSync(path.join(__dirname,name), 'utf8'); }
function deferred() { let resolve, reject; const promise = new Promise((a,b) => { resolve=a; reject=b; }); return {promise,resolve,reject}; }

test('B11 old successes/failures leave current folder intact and write confirms the exact ID in its original folder', async () => {
    const src = script('index.js');
    const requests = [];
    const visible = [];
    const alerts = [];
    const container = {};
    const create = deferred();
    let write;
    const context = vm.createContext({window:{prompt:()=> 'created', confirm:()=>true, alert:text=>alerts.push(text),
        cloudNoteActions:{createFolder: params => { write=params; return create.promise; }}},
        document:{getElementById:()=>container},localStorage:{getItem:()=> 'test-token'},console,
        fetchCloudNotesByParent: parent => {const request=deferred(); requests.push({parent,...request}); return request.promise;},
        renderNotes: rows => {context.window._cloudNoteNodes=rows; visible.push(rows);}});
    vm.runInContext(src.slice(src.indexOf('let cloudNoteRequest'),src.indexOf('function renderNotes(')) +
        src.slice(src.indexOf('async function createCloudFolder('),src.indexOf('function enterFolder(')),context);
    const old = context.loadNotes('A');
    const current = context.loadNotes('B');
    requests[1].resolve([{fileId:'b'}]);
    await current;
    requests[0].resolve([{fileId:'a'}]); await old;
    assert.deepEqual(visible,[[{fileId:'b'}]]);
    const stale = context.loadNotes('C');
    const b = context.loadNotes('B'); requests[3].resolve([]); await b;
    requests[2].reject(Error('stale')); await stale;
    assert.notEqual(container.textContent,'Cloud note read failed: stale');
    const operation = context.createCloudFolder();
    assert.equal(write.parentId,'B');
    const a = context.loadNotes('A'); requests[4].resolve([{fileId:'a'}]); await a;
    create.resolve('created-id'); await new Promise(resolve=>setImmediate(resolve));
    assert.equal(requests[5].parent,'B');
    requests[5].resolve([{fileId:'created-id',fileName:'created'}]); await operation;
    assert.equal(context.window._cloudNoteParent,'A');
    assert.match(alerts[0],/已创建/);
});

test('B12 old PDF validation and an old thumbnail never replace the latest selection', async () => {
    const button = {};
    const panels = {btnUploadPdf:button};
    const context = vm.createContext({console,setTimeout,clearTimeout,URL,window:{API_BASE_URL:"https://school.invalid"},document:{addEventListener(){},getElementById:id=>panels[id]},swal(){}});
    vm.runInContext(script('pdf-upload.js'),context);
    const old = deferred();
    context.looksLikePdf = file => file.name === 'A.pdf' ? old.promise : true;
    const a = context.handlePdfSelect({target:{files:[{name:'A.pdf',size:42}]}});
    await context.handlePdfSelect({target:{files:[{name:'B.pdf',size:64}]}});
    old.resolve(true); await a;
    assert.equal(vm.runInContext('currentPdfFile.name',context),'B.pdf');
    assert.equal(button.disabled,false);
    const oldDoc=deferred(); const nextDoc=deferred();
    const docs=[oldDoc,nextDoc]; let released=0;
    context.window.pdfjsLib={getDocument:()=>docs.shift()};
    function file(name){return {name,size:64,arrayBuffer:async()=>new ArrayBuffer(8)};}
    context.looksLikePdf=()=>true;
    const c=context.handlePdfSelect({target:{files:[file('C.pdf')]}});
    await new Promise(resolve=>setImmediate(resolve));
    const d=context.handlePdfSelect({target:{files:[file('D.pdf')]}});
    await new Promise(resolve=>setImmediate(resolve));
    assert.equal(button.disabled,true);
    const doc={numPages:0,destroy:async()=>{released++;}};
    nextDoc.resolve(doc); await d;
    oldDoc.resolve(doc); await c;
    assert.equal(vm.runInContext('pdfRotState.file.name',context),'D.pdf');
    assert.equal(released,1);
    assert.equal(button.disabled,false);
});

test('R02/B04 manual and automatic PDF upload share a lock and keep a per-call file, rotation and result ID', async () => {
    const button={}; const status={};
    const elements={btnUploadPdf:button,pdfProgressText:status,pdfNoteName:{value:'manual'},pdf_fillrotate:{checked:true}};
    const context=vm.createContext({console,setTimeout,clearTimeout,URL,window:{API_BASE_URL:"https://school.invalid"},document:{addEventListener(){},getElementById:id=>elements[id]},
        localStorage:{getItem:()=> 'token'},swal(){}});
    vm.runInContext(script('pdf-upload.js'),context);
    const conversions=[]; const saved=[]; const wait=deferred(); let savedResources=[];
    const page = { blob: new Blob(["webp"], {type:"image/webp"}), pngBlob: new Blob(["png"], {type:"image/png"}) };
    Object.assign(context,{isTokenValid:()=>true, getUserId:async()=> 'fake-user',
        loadTemplateFiles:async()=>({'page_router.bin':page.blob}),
        createImageBitmap:async()=>({width:2880,height:1759,close(){}}),
        patchTemplatesForPage:async()=>new Proxy({}, {get:()=>page.blob}),
        blobToMd5:async()=>"fixture",
        convertPdfToImages:async (file,onProgress,auto,rotation)=>{conversions.push({file,auto,rotation});return wait.promise;},
        uploadToOss:async()=> 'https://storage.invalid/fixture',
        saveResourceList:async(userId,rows)=>{savedResources=rows;},
        saveNote:async(user,id,title)=>{saved.push({id,title});}, updatePdfProgress(){}});
    context.fetchViaProxy=async()=>page.blob;
    context.window.aesEncrypt=value=>value;
    context.window.aesDecrypt=value=>value;
    context.fetch=async()=>({ok:true,json:async()=>({code:0,data:JSON.stringify({resourceList:savedResources})})});
    vm.runInContext("currentPdfFile={name:'manual.pdf'}; pdfSelectionReady=true; pdfRotState={file:currentPdfFile,angles:[90]}",context);
    const manual = context.uploadPdfAsNote();
    await new Promise(resolve=>setImmediate(resolve));
    elements.pdf_fillrotate.checked=false;
    vm.runInContext("currentPdfFile={name:'another.pdf'}; pdfRotState.angles[0]=180",context);
    const busy = await context.uploadPdfFile({name:'auto.pdf'},'auto','auto-id-123');
    assert.equal(busy.ok,false);
    assert.equal(button.disabled,true);
    wait.resolve([page]);
    const result=await manual;
    assert.equal(result.ok,true);
    assert.equal(result.fileId,saved[0].id);
    assert.equal(saved[0].title,'manual');
    assert.equal(conversions[0].file.name,'manual.pdf');
    assert.equal(conversions[0].rotation.angles[0],90);
    assert.equal(conversions[0].rotation.fillRotate,true);
    assert.equal(button.disabled,false);
    context.saveNote=async()=>{throw Error('lost acknowledgement');};
    const uncertain=await context.uploadPdfFile({name:'auto.pdf'},'auto','auto-id-123');
    assert.equal(uncertain.pending,true);
    assert.equal(button.disabled,false);
});
