const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, 'pdf-upload.js'), 'utf8');

function makeContext() {
  const context = vm.createContext({
    window: { API_BASE_URL: 'https://school.invalid', aesEncrypt: value => value, aesDecrypt: value => value },
    document: { addEventListener() {}, getElementById() { return null; } },
    localStorage: { getItem: () => 'fixture-token' },
    location: { protocol: 'https:', origin: 'https://school.invalid' },
    URL,
    Blob,
    setTimeout,
    console
  });
  vm.runInContext(source, context, { filename: 'pdf-upload.js' });
  return context;
}

test('uploaded page and thumbnail bytes must match their source blobs', async () => {
  const context = makeContext();
  const expectedPage = new Blob(['page bytes'], { type: 'image/webp' });
  const expectedThumb = new Blob(['thumbnail bytes'], { type: 'image/png' });
  let nextBlob = expectedPage;
  context.blobToMd5 = async blob => blob === expectedPage ? 'PAGE-MD5' : blob === expectedThumb ? 'THUMB-MD5' : 'BAD-MD5';
  context.fetchViaProxy = async () => nextBlob;

  assert.equal(await context.verifyUploadedImage('https://oss.invalid/page.webp', expectedPage, 0, '页面图片'), 'PAGE-MD5');
  nextBlob = expectedThumb;
  assert.equal(await context.verifyUploadedImage('https://oss.invalid/thumb.png', expectedThumb, 0, '缩略图'), 'THUMB-MD5');
  nextBlob = new Blob(['corrupt'], { type: 'image/webp' });
  await assert.rejects(context.verifyUploadedImage('https://oss.invalid/page.webp', expectedPage, 0, '页面图片'), /回读校验失败/);
});

test('registered cloud resource list must match IDs, types, and MD5 values', async () => {
  const context = makeContext();
  const expected = [
    { id: 'page/image.webp', md5: 'abc123', resourceType: 0 },
    { id: 'page/screenshot.png', md5: 'def456', resourceType: 2 }
  ];
  let returned = expected;
  context.fetch = async () => ({ ok: true, json: async () => ({ code: 0, data: JSON.stringify({ resourceList: returned }) }) });
  await context.verifyRegisteredResources('note-id-123', expected);
  returned = [expected[0], { ...expected[1], md5: 'wrong' }];
  await assert.rejects(context.verifyRegisteredResources('note-id-123', expected), /资源登记回读校验失败/);
  returned = [...expected, { id: 'extra', md5: 'extra', resourceType: 0 }];
  await assert.rejects(context.verifyRegisteredResources('note-id-123', expected), /资源登记回读校验失败/);
});
