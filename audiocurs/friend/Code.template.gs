/**
 * AudioCurs: the storage behind your friend's page. It runs in your own Google account and keeps everything in one Drive folder.
 * The AudioCurs app on your computer generated this file, so don't edit it by hand.
 */
const CONFIG = /*{{CONFIG}}*/{};

const INBOX = '1. De convertit';
const AUDIO = '2. Audio';
const ORIGINALS = '3. Originale';
const SAMPLES = 'Mostre de voce';
const EXTENSIONS = /\.(pdf|pptx|docx|txt|md|ppt|doc)$/i;
const STALE_MS = 10 * 60 * 1000;
const MAX_WRONG_PASSWORDS = 10; // then nobody can log in for 15 minutes
const MAX_WAITING = 30;
const MAX_UPLOAD = 36 * 1024 * 1024;
const MAX_DEVICES = 10;

/** The page used to be here. Old links lead to the new one. */
function doGet(e) {
  const known = CONFIG.page && e && e.parameter && e.parameter.k === CONFIG.friendKey;
  return HtmlService.createHtmlOutput(known
    ? `<h1>Pagina s-a mutat</h1><p style="font-size:28px"><a target="_top" href="${CONFIG.page}">Deschide noua pagină</a></p>`
    : '<h1>Link incorect</h1><p>Cere din nou linkul complet.</p>')
    .setTitle('AudioCurs')
    .addMetaTag('viewport', 'width=device-width, initial-scale=1');
}

/** What the friend's page may ask. Everything except logging in needs a session from the right password. */
function friend_(key, session, action, data) {
  if (key !== CONFIG.friendKey) throw new Error('Link incorect');
  if (action === 'login') return login_(data || {});
  if (typeof session !== 'string' || !session || !props_().getProperty('session_' + hash_(session))) throw new Error('LOGIN_REQUIRED');
  const actions = { state: friendState_, saveVoices: saveVoices_, upload: upload_, audio: audio_, sample: sample_, remove: remove_ };
  if (!Object.prototype.hasOwnProperty.call(actions, action)) throw new Error('Unknown action');
  return actions[action](data || {});
}

/** The friend's page and the app on the computer both call this, each with its own key. */
function doPost(e) {
  let reply;
  try {
    const request = JSON.parse(e.postData.contents);
    const answer = 'friendKey' in request ? friend_(request.friendKey, request.session, request.action, request.data)
      : computer_(request.key, request.action, request.data);
    reply = { ok: true, data: answer };
  } catch (error) {
    reply = { ok: false, error: String((error && error.message) || error) };
  }
  return ContentService.createTextOutput(JSON.stringify(reply)).setMimeType(ContentService.MimeType.JSON);
}

function computer_(key, action, data) {
  if (key !== CONFIG.serverKey) throw new Error('wrong key');
  const actions = {
    poll: poll_, claim: claim_, download: download_, progress: progress_, addAudio: addAudio_,
    finish: finish_, fail: fail_, putSample: putSample_, setPassword: setPassword_
  };
  if (!Object.prototype.hasOwnProperty.call(actions, action)) throw new Error('unknown action');
  return actions[action](data || {});
}

// ---------------------------------------------------------------- Storage

function root_() { return DriveApp.getFolderById(CONFIG.folderId); }

function folder_(parent, name) {
  const found = parent.getFoldersByName(name);
  return found.hasNext() ? found.next() : parent.createFolder(name);
}

function props_() { return PropertiesService.getScriptProperties(); }

function readJob_(id) {
  const raw = props_().getProperty('job_' + id);
  return raw ? JSON.parse(raw) : null;
}

function writeJob_(job) { props_().setProperty('job_' + job.id, JSON.stringify(job)); }

function newJob_(file, priv) {
  const job = { id: file.getId(), name: file.getName(), status: 'waiting', priv: !!priv, added: Date.now(), parts: 0 };
  writeJob_(job);
  return job;
}

function ownJob_(data) {
  const job = readJob_(data.id);
  if (!job) throw new Error('unknown file');
  if (job.host !== data.host) throw new Error('taken by another computer');
  return job;
}

function locked_(work) {
  const lock = LockService.getScriptLock();
  lock.waitLock(20000);
  try { return work(); } finally { lock.releaseLock(); }
}

// ---------------------------------------------------------------- Password

function hash_(text) {
  return Utilities.computeDigest(Utilities.DigestAlgorithm.SHA_256, text, Utilities.Charset.UTF_8)
    .map(b => ((b + 256) % 256).toString(16).padStart(2, '0')).join('');
}

function login_(data) {
  return locked_(() => {
    const cache = CacheService.getScriptCache(), props = props_();
    const wrong = Number(cache.get('wrong_passwords') || 0);
    if (wrong >= MAX_WRONG_PASSWORDS) throw new Error('Prea multe încercări. Încearcă din nou peste 15 minute.');
    const saved = JSON.parse(props.getProperty('password') || 'null');
    if (!saved) throw new Error('Pagina nu este încă pregătită. Calculatorul trebuie pornit o dată.');
    if (hash_(saved.salt + ':' + String(data.password || '').replace(/\s/g, '')) !== saved.hash) {
      cache.put('wrong_passwords', String(wrong + 1), 900);
      throw new Error('Parolă greșită.');
    }
    cache.remove('wrong_passwords');
    const all = props.getProperties();
    const old = Object.keys(all).filter(k => k.indexOf('session_') === 0).sort((a, b) => Number(all[a]) - Number(all[b]));
    old.slice(0, Math.max(0, old.length - MAX_DEVICES + 1)).forEach(k => props.deleteProperty(k));
    const session = Utilities.getUuid() + Utilities.getUuid();
    props.setProperty('session_' + hash_(session), String(Date.now()));
    return session;
  });
}

/** The computer sends only a salted hash. A new password logs every device out. */
function setPassword_(data) {
  const props = props_(), next = JSON.stringify({ salt: String(data.salt), hash: String(data.hash) });
  if (props.getProperty('password') === next) return;
  props.setProperty('password', next);
  props.getKeys().filter(k => k.indexOf('session_') === 0).forEach(k => props.deleteProperty(k));
}

// ---------------------------------------------------------------- Friend

function friendState_() {
  const all = props_().getProperties();
  const jobs = Object.keys(all).filter(k => k.indexOf('job_') === 0).map(k => JSON.parse(all[k]));
  jobs.sort((a, b) => b.added - a.added);
  return {
    voices: all.voices ? JSON.parse(all.voices) : null,
    computerOn: !!CacheService.getScriptCache().get('heartbeat'),
    folderUrl: root_().getUrl(),
    jobs: jobs.slice(0, 30).map(j => ({
      id: j.id, name: j.name, status: j.status, percent: j.percent || 0, error: j.error || '', fellBack: !!j.fellBack,
      audio: Array.from({ length: j.parts }, (_, n) => JSON.parse(all['part_' + j.id + '_' + n] || 'null')).filter(Boolean)
    }))
  };
}

function saveVoices_(data) {
  const clean = v => String(v || '').replace(/[^a-z0-9]/g, '').slice(0, 20);
  const voices = { online: clean(data.online), offline: clean(data.offline), prefer_online: !!data.prefer_online };
  if (!voices.online || !voices.offline) throw new Error('Alege ambele voci');
  props_().setProperty('voices', JSON.stringify(voices));
  return voices;
}

function upload_(data) {
  const name = String(data.name || '').replace(/[\\/]/g, ' ').slice(0, 150);
  if (!EXTENSIONS.test(name)) throw new Error('Tip de fișier neacceptat');
  if (String(data.base64 || '').length > MAX_UPLOAD * 4 / 3) throw new Error('Fișierul este prea mare');
  const all = props_().getProperties();
  const waiting = Object.keys(all).filter(k => k.indexOf('job_') === 0 && JSON.parse(all[k]).status === 'waiting').length;
  if (waiting >= MAX_WAITING) throw new Error('Sunt deja prea multe fișiere în așteptare');
  const blob = Utilities.newBlob(Utilities.base64Decode(data.base64), 'application/octet-stream', name);
  return locked_(() => newJob_(folder_(root_(), INBOX).createFile(blob), data.priv).id);
}

function audio_(data) {
  // Only files this script made are served, because the script itself can read the whole Drive.
  const raw = props_().getProperty('part_' + data.job + '_' + Number(data.n));
  if (!raw) throw new Error('Fișierul nu mai există');
  return Utilities.base64Encode(DriveApp.getFileById(JSON.parse(raw).id).getBlob().getBytes());
}

/** Moves a finished document and its audio to the Drive trash, where they stay for 30 days, and takes it off the page. */
function remove_(data) {
  locked_(() => {
    const job = readJob_(String(data.id));
    if (!job) return; // already removed on another device
    if (job.status !== 'done' && job.status !== 'error') throw new Error('Documentul este încă în lucru. Îl poți șterge după ce este gata.');
    const trash = find => { try { find().setTrashed(true); } catch (gone) { /* deleted by hand, or it belongs to someone else */ } };
    if (job.folder) trash(() => DriveApp.getFolderById(job.folder));
    trash(() => DriveApp.getFileById(job.id));
    props_().getKeys().filter(k => k === 'job_' + job.id || k.indexOf('part_' + job.id + '_') === 0).forEach(k => props_().deleteProperty(k));
  });
}

function sample_(data) {
  if (!/^[a-z0-9]+$/.test(data.voice)) throw new Error('Unknown voice');
  const files = folder_(root_(), SAMPLES).getFilesByName(data.voice + '.mp3');
  if (!files.hasNext()) throw new Error('Mostra nu este încă disponibilă');
  return Utilities.base64Encode(files.next().getBlob().getBytes());
}

// ---------------------------------------------------------------- Computer

function poll_(data) {
  CacheService.getScriptCache().put('heartbeat', String(data.host), 120);
  const waiting = [];
  locked_(() => {
    // Files dropped straight into the Drive folder count too.
    [folder_(root_(), INBOX), root_()].forEach(place => {
      const files = place.getFiles();
      while (files.hasNext()) {
        const file = files.next();
        if (!EXTENSIONS.test(file.getName())) continue;
        const job = readJob_(file.getId()) || newJob_(file, false);
        const abandoned = job.status === 'working' && (job.host === data.host || Date.now() - job.touched > STALE_MS);
        if (job.status === 'waiting' || abandoned) waiting.push({ id: job.id, name: job.name, priv: job.priv, added: job.added });
      }
    });
  });
  waiting.sort((a, b) => a.added - b.added);
  const result = { waiting: waiting, voices: JSON.parse(props_().getProperty('voices') || 'null') };
  if (data.wantSamples) {
    result.samples = [];
    const files = folder_(root_(), SAMPLES).getFiles();
    while (files.hasNext()) result.samples.push(files.next().getName());
  }
  return result;
}

function claim_(data) {
  return locked_(() => {
    const job = readJob_(data.id);
    if (!job) return false;
    const free = job.status === 'waiting' || job.host === data.host || Date.now() - job.touched > STALE_MS;
    if (!free || job.status === 'done' || job.status === 'error') return false;
    for (let n = 0; n < job.parts; n++) { // left over from an interrupted attempt
      const old = JSON.parse(props_().getProperty('part_' + job.id + '_' + n) || 'null');
      if (old) try { DriveApp.getFileById(old.id).setTrashed(true); } catch (gone) { /* already removed */ }
      props_().deleteProperty('part_' + job.id + '_' + n);
    }
    Object.assign(job, { status: 'working', host: data.host, touched: Date.now(), percent: 0, parts: 0 });
    writeJob_(job);
    return true;
  });
}

function download_(data) {
  ownJob_(data);
  return Utilities.base64Encode(DriveApp.getFileById(data.id).getBlob().getBytes());
}

function progress_(data) {
  const job = ownJob_(data);
  job.percent = data.percent;
  job.touched = Date.now();
  writeJob_(job);
  CacheService.getScriptCache().put('heartbeat', String(data.host), 120);
}

function addAudio_(data) {
  const job = ownJob_(data);
  if (!job.folder) job.folder = folder_(root_(), AUDIO).createFolder(data.folder).getId();
  const blob = Utilities.newBlob(Utilities.base64Decode(data.base64), 'audio/mpeg', data.name);
  const file = DriveApp.getFolderById(job.folder).createFile(blob);
  props_().setProperty('part_' + job.id + '_' + job.parts,
    JSON.stringify({ id: file.getId(), title: String(data.title).slice(0, 120), file: data.name, minutes: data.minutes }));
  job.parts += 1;
  job.touched = Date.now();
  writeJob_(job);
}

function finish_(data) {
  const job = ownJob_(data);
  Object.assign(job, { status: 'done', percent: 100, fellBack: !!data.fellBack });
  writeJob_(job);
  DriveApp.getFileById(job.id).moveTo(folder_(root_(), ORIGINALS));
}

function fail_(data) {
  const job = ownJob_(data);
  Object.assign(job, { status: 'error', error: String(data.message).slice(0, 300) });
  writeJob_(job);
  DriveApp.getFileById(job.id).moveTo(folder_(root_(), ORIGINALS));
}

function putSample_(data) {
  const folder = folder_(root_(), SAMPLES);
  if (!folder.getFilesByName(data.name).hasNext()) {
    folder.createFile(Utilities.newBlob(Utilities.base64Decode(data.base64), 'audio/mpeg', data.name));
  }
}
