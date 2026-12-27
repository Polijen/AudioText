// Runs the generated Apps Script code with small stand-ins for Google's services.
// Usage: node google_emulator.js Code.gs   (prints the port it listens on)
const fs = require('fs'), http = require('http'), vm = require('vm'), crypto = require('crypto');

const nodes = new Map();
const iterator = list => { let i = 0; return { hasNext: () => i < list.length, next: () => list[i++] }; };
const add = node => { nodes.set(node.id, node); return node; };
const children = (parent, type) => [...nodes.values()].filter(n => n.parent === parent && n.type === type && !n.trashed);
const asFile = n => ({
  getId: () => n.id, getName: () => n.name, setTrashed: v => { n.trashed = v; },
  getBlob: () => ({ getBytes: () => n.bytes }), moveTo: folder => { n.parent = folder.getId(); }
});
const asFolder = n => ({
  getId: () => n.id, setTrashed: v => { n.trashed = v; children(n.id, 'file').forEach(c => { c.trashed = v; }); }, getUrl: () => 'https://drive.google.com/drive/folders/' + n.id,
  getFoldersByName: name => iterator(children(n.id, 'folder').filter(c => c.name === name).map(asFolder)),
  getFilesByName: name => iterator(children(n.id, 'file').filter(c => c.name === name).map(asFile)),
  getFiles: () => iterator(children(n.id, 'file').map(asFile)),
  createFolder: name => asFolder(add({ id: crypto.randomUUID(), type: 'folder', name, parent: n.id })),
  createFile: blob => asFile(add({ id: crypto.randomUUID(), type: 'file', name: blob.name, bytes: blob.bytes, parent: n.id }))
});
const get = (id, type) => { const n = nodes.get(id); if (!n || n.type !== type) throw new Error('No item with the given ID'); return n; };

const properties = new Map(), cache = new Map();
const store = {
  getProperty: k => properties.has(k) ? properties.get(k) : null, deleteProperty: k => properties.delete(k),
  getProperties: () => Object.fromEntries(properties), getKeys: () => [...properties.keys()],
  setProperty: (k, v) => { if (typeof v !== 'string' || Buffer.byteLength(v) > 9216) throw new Error('Argument too large: value'); properties.set(k, v); }
};
const output = content => ({ content, setTitle() { return this; }, addMetaTag() { return this; }, setMimeType() { return this; } });
const google = {
  DriveApp: { getFolderById: id => asFolder(get(id, 'folder')), getFileById: id => asFile(get(id, 'file')) },
  PropertiesService: { getScriptProperties: () => store },
  CacheService: { getScriptCache: () => ({ get: k => cache.get(k) || null, put: (k, v) => cache.set(k, v), remove: k => cache.delete(k) }) },
  LockService: { getScriptLock: () => ({ waitLock() {}, releaseLock() {} }) },
  Utilities: {
    newBlob: (bytes, type, name) => ({ bytes, name }), base64Decode: s => Buffer.from(s, 'base64'), base64Encode: b => b.toString('base64'),
    getUuid: () => crypto.randomUUID(), DigestAlgorithm: { SHA_256: 'sha256' }, Charset: { UTF_8: 'utf8' },
    computeDigest: (algorithm, text) => [...new Int8Array(crypto.createHash(algorithm).update(text, 'utf8').digest())] // signed, like Google's
  },
  HtmlService: { createHtmlOutput: output },
  ContentService: { createTextOutput: output, MimeType: { JSON: 'json' } }
};

const code = fs.readFileSync(process.argv[2], 'utf8');
const sandbox = vm.createContext({ ...google, console });
vm.runInContext(code, sandbox);
const rootId = vm.runInContext('CONFIG.folderId', sandbox);
add({ id: rootId, type: 'folder', name: 'root', parent: null });

const replies = new Map();

const server = http.createServer(async (request, response) => {
  const url = new URL(request.url, 'http://localhost');
  let body = '';
  for await (const chunk of request) body += chunk;
  const reply = (type, text) => { response.writeHead(200, { 'Content-Type': type, 'Access-Control-Allow-Origin': '*' }); response.end(text); };
  if (url.pathname.endsWith('/exec') && request.method === 'GET') {
    reply('text/html; charset=utf-8', sandbox.doGet({ parameter: Object.fromEntries(url.searchParams) }).content);
  } else if (url.pathname.endsWith('/exec')) { // Google answers a POST with a redirect to the real reply
    const id = crypto.randomUUID();
    replies.set(id, sandbox.doPost({ postData: { contents: body } }).content);
    response.writeHead(302, { 'Access-Control-Allow-Origin': '*', Location: '/echo?id=' + id });
    response.end();
  } else if (url.pathname === '/echo') {
    reply('application/json', replies.get(url.searchParams.get('id')));
  } else if (url.pathname === '/drop') { // test helper: a file put straight into the Drive folder
    add({ id: crypto.randomUUID(), type: 'file', name: url.searchParams.get('name'), bytes: Buffer.from(body), parent: rootId });
    reply('text/plain', 'ok');
  } else if (url.pathname === '/tree') { // test helper
    const path = n => n.parent && n.parent !== rootId ? path(nodes.get(n.parent)) + '/' + n.name : n.name;
    reply('application/json', JSON.stringify([...nodes.values()].filter(n => n.type === 'file' && !n.trashed).map(path).sort()));
  } else { response.writeHead(404); response.end(); }
});
server.listen(Number(process.argv[3] || 0), '127.0.0.1', () => console.log(server.address().port));
