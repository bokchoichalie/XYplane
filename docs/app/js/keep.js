// Files the application wants back at the next visit: its recovery backups (PROTOCOL.md, `keep`).
// The worker cannot finish an IndexedDB request while Python runs, so the page keeps the files for it.

const DB_NAME = "xyplane";
const STORE = "kept";
const SAFE_NAME = /^[\w.-]+$/;

function done(req) {
  return new Promise((resolve, reject) => {
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

// The files of one session of the application share the part of the name before the first dot.
function sessionOf(name) {
  return name.split(".")[0];
}

export class Kept {
  constructor(log) {
    this.log = log;
    this.db = null;
    this.held = new Set();
    this.last = Promise.resolve();
  }

  store(mode) {
    return this.db.transaction(STORE, mode).objectStore(STORE);
  }

  // A tab holds a lock for each session whose files it wrote or took over, until the tab goes. So another tab
  // leaves the backups of a tab that still runs alone, and two tabs never take the same backup.
  claim(session) {
    if (this.held.has(session)) return Promise.resolve(true);
    if (!navigator.locks) {
      this.held.add(session);
      return Promise.resolve(true);
    }
    return new Promise((resolve) => {
      navigator.locks.request("xyplane.kept." + session, { ifAvailable: true }, (lock) => {
        if (lock) this.held.add(session);
        resolve(!!lock);
        return lock ? new Promise(() => {}) : undefined;
      });
    });
  }

  // The files this tab may take over: `[{name, at, bytes}]`.
  async load() {
    try {
      const opening = indexedDB.open(DB_NAME, 1);
      opening.onupgradeneeded = () => opening.result.createObjectStore(STORE);
      this.db = await done(opening);
      const store = this.store("readonly");
      const [names, files] = await Promise.all([done(store.getAllKeys()), done(store.getAll())]);
      const out = [];
      for (let i = 0; i < names.length; i++) {
        if (SAFE_NAME.test(names[i]) && (await this.claim(sessionOf(names[i])))) out.push({ name: names[i], ...files[i] });
      }
      return out;
    } catch (err) {
      this.log("warn", "kept files are not available: " + err);
      return [];
    }
  }

  // `{name, at, bytes}` stores a file; without `bytes` the application deleted it. One after the other, so a
  // delete never overtakes the write before it.
  update(msg) {
    if (!this.db || !SAFE_NAME.test(msg.name)) return;
    this.last = this.last.then(async () => {
      try {
        if (msg.bytes) {
          await this.claim(sessionOf(msg.name));
          await done(this.store("readwrite").put({ at: msg.at, bytes: msg.bytes }, msg.name));
        } else {
          await done(this.store("readwrite").delete(msg.name));
        }
      } catch (err) {
        this.log("warn", "could not keep " + msg.name + ": " + err);
      }
    });
  }
}
